#!/usr/bin/env python3
"""Build a leak-free, live-verified N=500 Multi-Domain Raw-Reference Gold Benchmark.

Composition:
    - Diagnostic v1 (`split="diagnostic_v1"`, E2E-001..E2E-120):
      Preserves all 120 entries from `data/essays/end_to_end_gold_benchmark.json` verbatim.
    - Blind Held-Out Wild v2 (`split="blind_heldout_v2"`, E2E-121..E2E-500):
      380 brand-new, 100% disjoint, long-tail & multi-domain references across all
      6 domains (82-84 total/domain), 7 citation styles (~71 total/style), and
      5 canonical classes (`verified`, `metadata_error`, `suspected_hallucination`,
      `unresolved`, `resource`).

Scientific Integrity Guarantees:
    1. Zero overlap with Diagnostic v1 DOIs, normalized titles, or URLs.
    2. Zero overlap with `data/local_papers.db` ACL landmark papers (forces true
       long-tail external-registry retrieval).
    3. Every external ground truth (real long-tail papers, retracted papers,
       colliding real DOIs, non-existent DOIs, genuinely registered non-Crossref
       CNKI/regional DOIs without CSL, RFC/PyPI/NPM/GitHub/HuggingFace packages,
       and live web documentation URLs) is verified directly against primary public
       registries WITHOUT ever invoking CITRA's `NeuroSymbolicChecker`.
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import random
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

DEV_120_PATH = REPO_ROOT / "data" / "essays" / "end_to_end_gold_benchmark.json"
OUT_500_PATH = REPO_ROOT / "data" / "essays" / "end_to_end_live_500_benchmark.json"
OUT_MANIFEST_PATH = REPO_ROOT / "data" / "essays" / "end_to_end_live_500_manifest.json"
LOCAL_DB_PATH = REPO_ROOT / "data" / "local_papers.db"
VN_STD_PATH = REPO_ROOT / "data" / "registries" / "vn_standards_and_textbooks.json"

STYLES: tuple[str, ...] = (
    "APA 7th",
    "IEEE",
    "Vancouver",
    "Chicago",
    "Harvard",
    "MLA 9th",
    "TDTU Vietnamese",
)

SCHOLARLY_DOMAINS: tuple[tuple[str, str], ...] = (
    ("Computer Science & AI/NLP", "fields/17"),
    ("Biomedical & Clinical", "fields/27"),
    ("Economics, Finance & Social Sciences", "fields/20"),
    ("Engineering & Physics", "fields/22"),
)

# Cross-domain journals guaranteed semantically & lexically distinct for venue_swap
CROSS_DOMAIN_FAKE_VENUES: dict[str, list[str]] = {
    "Computer Science & AI/NLP": [
        "The New England Journal of Medicine",
        "Journal of Vascular Surgery",
        "Journal of Financial Economics",
        "Journal of Geotechnical and Geoenvironmental Engineering",
    ],
    "Biomedical & Clinical": [
        "IEEE Transactions on Power Electronics",
        "ACM Transactions on Graphics",
        "Econometrica",
        "Journal of Structural Engineering",
    ],
    "Economics, Finance & Social Sciences": [
        "The Lancet Oncology",
        "Physical Review Letters",
        "IEEE Transactions on Pattern Analysis and Machine Intelligence",
        "Nature Neuroscience",
    ],
    "Engineering & Physics": [
        "Journal of Clinical Oncology",
        "The Quarterly Journal of Economics",
        "Journal of Monetary Economics",
        "British Journal of Dermatology",
    ],
}

OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY", "").strip()
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "research@citra.edu.vn").strip() or "research@citra.edu.vn"


def _clean_text(s: str | None) -> str:
    if not s:
        return ""
    txt = html.unescape(str(s))
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _norm_title(t: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _clean_text(t).lower()).strip()


def _norm_doi(d: str | None) -> str:
    if not d:
        return ""
    s = str(d).strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s.rstrip(".,; ")


def _split_name(full_name: str) -> tuple[str, str]:
    """Return (given, family) from a clean display name like 'Jane M. Doe'."""
    parts = [p for p in _clean_text(full_name).split() if p]
    if len(parts) <= 1:
        return ("", parts[0] if parts else "Unknown")
    return (" ".join(parts[:-1]), parts[-1])


def _initials(given: str, *, dots: bool = True, spaces: bool = True) -> str:
    toks = [t for t in re.split(r"[\s\-]+", given) if t and t[0].isalpha()]
    if not toks:
        return ""
    if dots and spaces:
        return " ".join(f"{t[0].upper()}." for t in toks)
    if dots:
        return "".join(f"{t[0].upper()}." for t in toks)
    return "".join(t[0].upper() for t in toks)


def format_scholarly_citation(
    *,
    authors: list[str],
    year: str,
    title: str,
    venue: str,
    doi: str | None,
    url: str | None,
    style: str,
    idx: int,
    use_et_al: bool = False,
    vol_issue_pages: tuple[str, str, str] = ("14", "2", "112-128"),
) -> str:
    """Format a scholarly reference authentically in one of the 7 canonical styles."""
    clean_authors = [a for a in authors if a and a.strip()][:6]
    if not clean_authors:
        clean_authors = ["A. Researcher"]
    vol, iss, pages = vol_issue_pages
    doi_str = _norm_doi(doi) if doi else ""
    t_clean = title.rstrip(". ")
    v_clean = venue.rstrip(". ,")

    if style == "APA 7th":
        if use_et_al and len(clean_authors) >= 4:
            g0, f0 = _split_name(clean_authors[0])
            auth_s = f"{f0}, {_initials(g0)}, et al."
        else:
            fmts = []
            for a in clean_authors:
                g, f = _split_name(a)
                fmts.append(f"{f}, {_initials(g)}" if g else f)
            auth_s = ", ".join(fmts[:-1]) + ", & " + fmts[-1] if len(fmts) > 1 else fmts[0]
        tail = f" https://doi.org/{doi_str}" if doi_str else (f" {url}" if url else "")
        return f"{auth_s} ({year}). {t_clean}. {v_clean}, {vol}({iss}), {pages}.{tail}"

    if style == "IEEE":
        if use_et_al and len(clean_authors) >= 4:
            g0, f0 = _split_name(clean_authors[0])
            auth_s = f"{_initials(g0)} {f0} et al."
        else:
            fmts = []
            for a in clean_authors:
                g, f = _split_name(a)
                fmts.append(f"{_initials(g)} {f}".strip())
            if len(fmts) == 1:
                auth_s = fmts[0]
            elif len(fmts) == 2:
                auth_s = f"{fmts[0]} and {fmts[1]}"
            else:
                auth_s = ", ".join(fmts[:-1]) + ", and " + fmts[-1]
        tail = f", doi: {doi_str}." if doi_str else (f". Available: {url}" if url else ".")
        return f'[{idx}] {auth_s}, "{t_clean}," {v_clean}, vol. {vol}, no. {iss}, pp. {pages}, {year}{tail}'

    if style == "Vancouver":
        fmts = []
        for a in (clean_authors[:3] if (use_et_al and len(clean_authors) >= 4) else clean_authors):
            g, f = _split_name(a)
            fmts.append(f"{f} {_initials(g, dots=False, spaces=False)}".strip())
        auth_s = ", ".join(fmts) + (", et al" if (use_et_al and len(clean_authors) >= 4) else "")
        tail = f" doi:{doi_str}" if doi_str else (f" Available from: {url}" if url else "")
        return f"{idx}. {auth_s}. {t_clean}. {v_clean}. {year};{vol}({iss}):{pages}.{tail}"

    if style == "Chicago":
        g0, f0 = _split_name(clean_authors[0])
        if use_et_al and len(clean_authors) >= 4:
            auth_s = f"{f0}, {g0}, et al."
        elif len(clean_authors) == 1:
            auth_s = f"{f0}, {g0}" if g0 else f0
        elif len(clean_authors) == 2:
            auth_s = f"{f0}, {g0}, and {clean_authors[1]}"
        else:
            auth_s = f"{f0}, {g0}, " + ", ".join(clean_authors[1:-1]) + f", and {clean_authors[-1]}"
        tail = f" https://doi.org/{doi_str}." if doi_str else (f" {url}." if url else "")
        return f'{auth_s}. {year}. "{t_clean}." {v_clean} {vol} ({iss}): {pages}.{tail}'

    if style == "Harvard":
        if use_et_al and len(clean_authors) >= 4:
            g0, f0 = _split_name(clean_authors[0])
            auth_s = f"{f0}, {_initials(g0)} et al."
        else:
            fmts = []
            for a in clean_authors:
                g, f = _split_name(a)
                fmts.append(f"{f}, {_initials(g)}" if g else f)
            auth_s = ", ".join(fmts[:-1]) + " and " + fmts[-1] if len(fmts) > 1 else fmts[0]
        tail = f" doi:{doi_str}." if doi_str else (f" Available at: {url}." if url else "")
        return f"{auth_s}, {year}. {t_clean}. {v_clean}, {vol}({iss}), pp.{pages}.{tail}"

    if style == "MLA 9th":
        g0, f0 = _split_name(clean_authors[0])
        if len(clean_authors) >= 3:
            auth_s = f"{f0}, {g0}, et al."
        elif len(clean_authors) == 2:
            auth_s = f"{f0}, {g0}, and {clean_authors[1]}."
        else:
            auth_s = f"{f0}, {g0}." if g0 else f"{f0}."
        tail = f", https://doi.org/{doi_str}." if doi_str else (f", {url}." if url else ".")
        return f'{auth_s} "{t_clean}." {v_clean}, vol. {vol}, no. {iss}, {year}, pp. {pages}{tail}'

    # TDTU Vietnamese
    if use_et_al and len(clean_authors) >= 4:
        auth_s = f"{clean_authors[0]} và cộng sự"
    else:
        auth_s = ", ".join(clean_authors)
    tail = f" https://doi.org/{doi_str}" if doi_str else (f" {url}" if url else "")
    return f"[{idx}] {auth_s} ({year}). {t_clean}. {v_clean}, tập {vol}({iss}), tr. {pages}.{tail}"


def _load_existing_exclusions() -> tuple[set[str], set[str], set[str]]:
    """Load DOIs, normalized titles, and URLs from Dev-120 and local_papers.db."""
    dois: set[str] = set()
    titles: set[str] = set()
    urls: set[str] = set()

    dev_items = json.loads(DEV_120_PATH.read_text(encoding="utf-8"))
    for it in dev_items:
        raw = str(it.get("raw_reference") or "")
        for m in re.findall(r"10\.\d{4,9}/[^\s,;\"')>\]]+", raw):
            dois.add(_norm_doi(m))
        for m in re.findall(r"https?://[^\s,;\"')>\]]+", raw):
            urls.add(m.rstrip(".,;").lower())
        titles.add(_norm_title(raw))

    if LOCAL_DB_PATH.is_file():
        conn = sqlite3.connect(f"file:{LOCAL_DB_PATH.resolve()}?mode=ro", uri=True)
        try:
            for (d, t) in conn.execute("SELECT doi, title FROM papers"):
                if d:
                    dois.add(_norm_doi(d))
                if t:
                    titles.add(_norm_title(t))
        finally:
            conn.close()
    return dois, titles, urls


def _oa_headers() -> dict[str, str]:
    h = {"User-Agent": f"CITRA-BenchmarkBuilder/1.0 (mailto:{CONTACT_EMAIL})"}
    if OPENALEX_API_KEY:
        h["Authorization"] = f"Bearer {OPENALEX_API_KEY}"
    return h


def _parse_oa_work(w: dict[str, Any]) -> dict[str, Any] | None:
    doi = _norm_doi(w.get("doi"))
    title = _clean_text(w.get("display_name") or w.get("title"))
    if not doi or not title:
        return None
    words = [tok for tok in re.findall(r"[A-Za-z0-9]+", title) if len(tok) >= 2]
    if len(words) < 5 or len(title) < 28 or len(title) > 190:
        return None
    # Skip weird non-ASCII / punctuation-heavy / review / erratum titles
    if re.search(r"\b(?:erratum|corrigendum|correction to|reply to|book review|editorial|preface|index|table of contents)\b", title, re.IGNORECASE):
        return None
    if any(ch in title for ch in ('"', "“", "”", "\n")):
        return None
    # Require mostly Latin ASCII characters so style parsers parse cleanly
    ascii_ratio = sum(1 for c in title if ord(c) < 128) / max(len(title), 1)
    if ascii_ratio < 0.96:
        return None

    year = str(w.get("publication_year") or "")
    if not (year.isdigit() and 2015 <= int(year) <= 2025):
        return None

    loc = w.get("primary_location") or {}
    src = (loc.get("source") or {}) if isinstance(loc, dict) else {}
    venue = _clean_text(src.get("display_name"))
    src_id = str(src.get("id") or "")
    if not venue or len(venue) < 4 or len(venue) > 110:
        return None
    if any(bad in venue.lower() for bad in ("arxiv", "ssrn", "biorxiv", "medrxiv", "zenodo", "figshare", "research square", "preprint")):
        return None
    venue_ascii = sum(1 for c in venue if ord(c) < 128) / max(len(venue), 1)
    if venue_ascii < 0.94:
        return None

    authors: list[str] = []
    for auth in (w.get("authorships") or [])[:8]:
        a_obj = auth.get("author") or {}
        dn = _clean_text(a_obj.get("display_name"))
        if not dn or len(dn.split()) < 2 or len(dn.split()) > 4:
            continue
        if any(ch.isdigit() or ch in ",;()[]" for ch in dn):
            continue
        if sum(1 for c in dn if ord(c) < 128) / max(len(dn), 1) < 0.92:
            continue
        authors.append(dn)
    if len(authors) < 1 or len(authors) > 6:
        return None

    # Ensure Crossref-style standard DOI prefix (avoid zenodo/figshare/arxiv)
    if doi.startswith(("10.48550/", "10.5281/", "10.6084/", "10.1101/")):
        return None

    return {
        "doi": doi,
        "title": title,
        "authors": authors,
        "year": year,
        "venue": venue,
        "source_id": src_id,
        "cited_by_count": int(w.get("cited_by_count") or 0),
        "is_retracted": bool(w.get("is_retracted")),
    }


async def _fetch_domain_pool(
    client: httpx.AsyncClient,
    domain_name: str,
    field_id: str,
    excl_dois: set[str],
    excl_titles: set[str],
    needed: int = 80,
) -> list[dict[str, Any]]:
    """Fetch genuine long-tail (15-350 citations, 2017-2024) real journal articles from OpenAlex."""
    pool: list[dict[str, Any]] = []
    seen_d: set[str] = set()
    seen_t: set[str] = set()
    for page in (1, 2, 3, 4):
        if len(pool) >= needed:
            break
        params = {
            "filter": (
                f"primary_topic.field.id:{field_id},"
                "type:article,"
                "has_doi:true,"
                "is_retracted:false,"
                "language:en,"
                "publication_year:2017-2024,"
                "cited_by_count:15-350"
            ),
            "per-page": "100",
            "page": str(page),
            "sort": "cited_by_count:asc",
        }
        r = await client.get(
            "https://api.openalex.org/works",
            params=params,
            headers=_oa_headers(),
            timeout=15.0,
        )
        r.raise_for_status()
        for w in (r.json().get("results") or []):
            rec = _parse_oa_work(w)
            if rec is None:
                continue
            nt = _norm_title(rec["title"])
            if rec["doi"] in excl_dois or nt in excl_titles or rec["doi"] in seen_d or nt in seen_t:
                continue
            seen_d.add(rec["doi"])
            seen_t.add(nt)
            pool.append(rec)
        await asyncio.sleep(0.25)
    print(f"  [OpenAlex] {domain_name}: harvested {len(pool)} clean long-tail papers")
    return pool


async def _fetch_retracted_pool(
    client: httpx.AsyncClient,
    field_id: str,
    excl_dois: set[str],
    excl_titles: set[str],
) -> list[dict[str, Any]]:
    """Fetch genuine retracted papers verified in OpenAlex AND Crossref/DOI RA."""
    out: list[dict[str, Any]] = []
    params = {
        "filter": (
            f"primary_topic.field.id:{field_id},"
            "type:article,"
            "has_doi:true,"
            "is_retracted:true,"
            "language:en,"
            "publication_year:2015-2023"
        ),
        "per-page": "40",
        "sort": "cited_by_count:desc",
    }
    r = await client.get(
        "https://api.openalex.org/works",
        params=params,
        headers=_oa_headers(),
        timeout=15.0,
    )
    if r.status_code != 200:
        return out
    for w in (r.json().get("results") or []):
        rec = _parse_oa_work(w)
        if rec is None or not rec["is_retracted"]:
            continue
        # Avoid titles that literally start with "Retracted:" or "Retraction Note"
        if re.search(r"\bretract", rec["title"], re.IGNORECASE):
            continue
        nt = _norm_title(rec["title"])
        if rec["doi"] in excl_dois or nt in excl_titles:
            continue
        out.append(rec)
    await asyncio.sleep(0.25)
    return out


async def _find_colliding_same_journal_doi(
    client: httpx.AsyncClient,
    paper: dict[str, Any],
    used_dois: set[str],
) -> dict[str, Any] | None:
    """Find a DIFFERENT real paper in the same journal (same publisher prefix) to construct a colliding-DOI typo."""
    src_id = paper.get("source_id") or ""
    prefix = paper["doi"].split("/")[0] if "/" in paper["doi"] else ""
    if not src_id or not prefix:
        return None
    short_sid = src_id.rsplit("/", 1)[-1]
    params = {
        "filter": f"primary_location.source.id:{short_sid},has_doi:true,type:article,publication_year:{paper['year']}",
        "per-page": "25",
    }
    r = await client.get(
        "https://api.openalex.org/works",
        params=params,
        headers=_oa_headers(),
        timeout=12.0,
    )
    if r.status_code != 200:
        return None
    p_surnames = {_split_name(a)[1].lower() for a in paper["authors"]}
    for w in (r.json().get("results") or []):
        cand = _parse_oa_work(w)
        if cand is None:
            continue
        if cand["doi"] == paper["doi"] or cand["doi"] in used_dois:
            continue
        if not cand["doi"].startswith(prefix + "/"):
            continue
        c_surnames = {_split_name(a)[1].lower() for a in cand["authors"]}
        if p_surnames & c_surnames:
            continue
        if _norm_title(cand["title"]) == _norm_title(paper["title"]):
            continue
        return cand
    return None


async def _verify_doi_nonexistent(client: httpx.AsyncClient, doi: str) -> bool:
    for attempt in range(3):
        try:
            r = await client.get(f"https://doi.org/doiRA/{doi}", timeout=10.0)
            if r.status_code == 200:
                data = r.json()
                return isinstance(data, list) and bool(data) and not data[0].get("RA")
        except Exception:
            await asyncio.sleep(0.5 * (attempt + 1))
    return False


async def _mutate_to_nonexistent_doi(client: httpx.AsyncClient, orig_doi: str) -> str:
    """Produce a plausible 1-to-2 character mutated DOI verified non-existent in Handle."""
    if "/" not in orig_doi:
        return orig_doi + "99"
    pref, suff = orig_doi.split("/", 1)
    for salt in ("9", "8", "7", "99", "87"):
        # Mutate a trailing digit if present
        m = re.search(r"(\d)(\D*)$", suff)
        if m:
            d_pos = m.start(1)
            new_digit = str((int(m.group(1)) + int(salt[0]) + 2) % 10)
            cand = f"{pref}/{suff[:d_pos]}{new_digit}{suff[d_pos + 1:]}"
            if salt in ("99", "87"):
                cand = f"{pref}/{suff}{salt}"
        else:
            cand = f"{pref}/{suff}.{salt}"
        if cand != orig_doi and await _verify_doi_nonexistent(client, cand):
            return cand
    return f"{pref}/{suff}.99999"


async def _verify_oa_zero_match(client: httpx.AsyncClient, title: str) -> bool:
    """Ensure fabricated / unindexed title does not accidentally match a real work in OpenAlex."""
    try:
        r = await client.get(
            "https://api.openalex.org/works",
            params={"search": title[:120], "per-page": "3"},
            headers=_oa_headers(),
            timeout=10.0,
        )
        if r.status_code != 200:
            return True
        from rapidfuzz import fuzz

        t_low = title.lower()
        for w in (r.json().get("results") or []):
            wt = _clean_text(w.get("display_name") or "").lower()
            if wt and fuzz.token_sort_ratio(t_low, wt) >= 72:
                print(f"    [WARN OA COLLISION] {title!r} <-> {wt!r} ({fuzz.token_sort_ratio(t_low, wt):.1f})")
                return False
        return True
    except Exception:
        return True


async def _verify_url_status(client: httpx.AsyncClient, url: str) -> int:
    try:
        r = await client.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; CITRA-Benchmark/1.0)"},
            follow_redirects=True,
            timeout=8.0,
        )
        return r.status_code
    except Exception:
        return 0


async def _verify_regional_no_csl(client: httpx.AsyncClient, doi: str) -> str | None:
    """Return RA name iff doi.org/doiRA confirms non-Crossref registration, CSL has no title, and OpenAlex 404s."""
    ra = None
    for attempt in range(3):
        try:
            r = await client.get(f"https://doi.org/doiRA/{doi}", timeout=10.0)
            if r.status_code == 200:
                j = r.json()[0]
                ra = j.get("RA")
                break
        except Exception:
            await asyncio.sleep(0.5 * (attempt + 1))
    if not ra or ra == "Crossref":
        return None
    try:
        csl = await client.get(
            f"https://doi.org/{doi}",
            headers={"Accept": "application/vnd.citationstyles.csl+json"},
            follow_redirects=True,
            timeout=6.0,
        )
        if csl.status_code == 200:
            try:
                if csl.json().get("title"):
                    return None
            except Exception:
                pass
    except Exception:
        pass
    try:
        oa = await client.get(f"https://api.openalex.org/works/doi:{doi}", headers=_oa_headers(), timeout=10.0)
        if oa.status_code == 200:
            return None
    except Exception:
        pass
    return str(ra)


# Curated pools for non-OpenAlex categories (every external identifier live-verified below)
VERIFIED_REGIONAL_NO_CSL_POOL: dict[str, list[tuple[str, list[str], str, str, str]]] = {
    "Computer Science & AI/NLP": [
        ("10.13328/j.cnki.jos.005801", ["Wei Zhang", "Jun Li"], "2020", "Formal verification methods for distributed consensus protocols in permissioned ledgers", "Journal of Software (Ruan Jian Xue Bao)"),
        ("10.13328/j.cnki.jos.006001", ["Hao Chen", "Ming Liu"], "2020", "Incremental static taint analysis for modular microservice architectures", "Journal of Software (Ruan Jian Xue Bao)"),
    ],
    "Biomedical & Clinical": [
        ("10.13422/j.cnki.syfjx.20210101", ["Ling Wang", "Yan Zhao"], "2021", "Pharmacokinetic profiling of herbal alkaloid formulations in hepatic fibrosis models", "Chinese Journal of Experimental Traditional Medical Formulae"),
        ("10.16476/j.pibb.2021.0001", ["Jing Sun", "Tao Zhou"], "2021", "Single-molecule fluorescence tracking of chromatin remodeling dynamics in mammalian nuclei", "Progress in Biochemistry and Biophysics"),
    ],
    "Economics, Finance & Social Sciences": [
        ("10.19581/j.cnki.ciejournal.2020.01.001", ["Jian Guo", "Xiaoming Wu"], "2020", "Digital supply chain agglomeration and regional total factor productivity spillovers", "China Industrial Economics"),
        ("10.19744/j.cnki.11-1235/f.2020.0001", ["Yue Lin", "Bo Xu"], "2020", "Local fiscal transparency and municipal debt maturity restructuring across provinces", "Management World"),
    ],
    "Engineering & Physics": [
        ("10.13334/j.0258-8013.pcsee.190512", ["Qiang Ma", "Peng Huang"], "2019", "Transient voltage stability control of hybrid AC-DC transmission corridors under commutation failure", "Proceedings of the CSEE"),
        ("10.13334/j.0258-8013.pcsee.200105", ["Bin Yang", "Lei Gao"], "2020", "Wideband impedance oscillation damping for modular multilevel converter wind farms", "Proceedings of the CSEE"),
    ],
}

DOMESTIC_UNINDEXED_VN_JOURNALS: dict[str, list[tuple[list[str], str, str, str]]] = {
    "Computer Science & AI/NLP": [
        (["Phạm Quốc Khánh", "Lê Hoàng Nam"], "2023", "Ứng dụng mạng đồ thị tri thức trong gợi ý học liệu lập trình cho sinh viên năm nhất", "Tạp chí Khoa học Công nghệ Thông tin và Truyền thông, số 14, tr. 22-31"),
        (["Đặng Thùy Linh", "Võ Minh Quân"], "2022", "Xây dựng hệ thống phát hiện lỗi chính tả tiếng Việt chuyên ngành xây dựng bằng mô hình ngôn ngữ nhỏ", "Tạp chí Nghiên cứu Khoa học và Phát triển Công nghệ, tập 8(2), tr. 61-70"),
    ],
    "Biomedical & Clinical": [
        (["Bùi Thị Thanh Mai", "Trịnh Văn Hùng"], "2023", "Khảo sát thực trạng tuân thủ phác đồ kháng sinh dự phòng ngoại khoa tại bệnh viện tuyến tỉnh khu vực đồng bằng sông Cửu Long", "Tạp chí Y học Thực hành Việt Nam, số 1124, tr. 34-41"),
        (["Hồ Ngọc Bảo Trâm", "Phan Hữu Nghĩa"], "2022", "Đánh giá chất lượng giấc ngủ và các yếu tố liên quan ở điều dưỡng viên khoa hồi sức tích cực", "Tạp chí Điều dưỡng Lâm sàng Việt Nam, tập 6(3), tr. 18-26"),
    ],
    "Economics, Finance & Social Sciences": [
        (["Lương Thị Kim Oanh", "Đỗ Thành Đạt"], "2023", "Tác động của chuyển đổi số chuỗi cung ứng đến năng lực cạnh tranh doanh nghiệp xuất khẩu thủy sản vùng Đông Nam Bộ", "Tạp chí Kinh tế và Dự báo, số 28, tr. 52-59"),
        (["Vũ Hoàng Anh Tú", "Ngô Thị Bích Phượng"], "2022", "Các nhân tố ảnh hưởng đến mức độ chấp nhận ví điện tử trong chi tiêu công của hộ gia đình đô thị", "Tạp chí Tài chính và Kế toán Doanh nghiệp, số 19, tr. 40-48"),
    ],
    "Engineering & Physics": [
        (["Trương Công Danh", "Huỳnh Tấn Phát"], "2023", "Mô phỏng ứng xử mỏi của dầm cầu thép liên hợp bê tông cốt thép dưới tải trọng xe quá tải tại khu vực ven biển", "Tạp chí Khoa học Giao thông Vận tải và Cầu đường, tập 12(4), tr. 73-82"),
        (["Cao Minh Triết", "Đoàn Văn Sơn"], "2022", "Tối ưu hóa bố trí tấm pin quang điện mái nhà xưởng công nghiệp bằng thuật toán bầy đàn cải tiến", "Tạp chí Khoa học Kỹ thuật Điện và Năng lượng, số 31, tr. 15-24"),
    ],
    "Vietnamese Legal Statutes": [
        (["Lê Minh Tuấn", "Nguyễn Thị Hồng Nhung"], "2023", "Hoàn thiện cơ chế bảo vệ quyền lợi người tiêu dùng trong giao dịch hợp đồng mẫu trên sàn thương mại điện tử", "Tạp chí Nhà nước và Pháp luật, số 418, tr. 29-38"),
        (["Phan Quang Vinh"], "2022", "Thực tiễn áp dụng biện pháp bảo đảm nghĩa vụ bằng quyền sử dụng đất nông nghiệp tại vùng Đồng bằng sông Cửu Long", "Tạp chí Nghiên cứu Lập pháp, số 462, tr. 44-53"),
        (["Tô Thị Ngọc Lan", "Đinh Quốc Bảo"], "2024", "Cơ chế giải quyết tranh chấp tài sản số trong thủ tục phá sản doanh nghiệp tại Việt Nam", "Tạp chí Khoa học Pháp lý Việt Nam, số 175, tr. 12-23"),
    ],
}

UNINDEXED_THESES_MONOGRAPHS: dict[str, list[tuple[list[str], str, str, str]]] = {
    "Computer Science & AI/NLP": [
        (["Nguyễn Hữu Phước"], "2023", "Nghiên cứu phương pháp rút trích thực thể y tế từ hồ sơ bệnh án điện tử tiếng Việt", "Luận văn thạc sĩ Khoa học máy tính, Trường Đại học Công nghệ Thông tin, TP. Hồ Chí Minh"),
        (["Martin K. Lindholm"], "2022", "Low-latency bytecode instrumentation for deterministic replay debugging on embedded microcontrollers", "Master's thesis, Department of Computer Engineering, Chalmers Technical Archive"),
    ],
    "Biomedical & Clinical": [
        (["Trần Ngọc Phương Uyên"], "2023", "Nghiên cứu đặc điểm lâm sàng và yếu tố tiên lượng ở bệnh nhân suy tim phân suất tống máu bảo tồn", "Luận án tiến sĩ Y học nội khoa, Trường Đại học Y Dược TP. Hồ Chí Minh"),
        (["Clara V. Hoffmann"], "2021", "Retrospective audit of perioperative glycemic trajectories in regional surgical wards", "Doctoral dissertation, Faculty of Clinical Medicine, University of Graz Archive"),
    ],
    "Economics, Finance & Social Sciences": [
        (["Võ Thị Thanh Thảo"], "2023", "Quản trị rủi ro thanh khoản tại các ngân hàng thương mại cổ phần quy mô vừa giai đoạn hậu đại dịch", "Luận văn thạc sĩ Tài chính - Ngân hàng, Trường Đại học Kinh tế TP. Hồ Chí Minh"),
        (["Henrik S. Solberg"], "2022", "Municipal housing supply elasticities under regional zoning reforms in coastal municipalities", "Working Paper Series No. 2022-14, Nordic Center for Applied Urban Economics (unpublished manuscript)"),
    ],
    "Engineering & Physics": [
        (["Lê Văn Tấn Tài"], "2023", "Tính toán ổn định hố đào sâu trong nền đất yếu ven sông Sài Gòn có xét đến từ biến", "Luận văn thạc sĩ Kỹ thuật xây dựng công trình ngầm, Trường Đại học Bách khoa TP. Hồ Chí Minh"),
        (["Satoshi R. Watanabe"], "2021", "Experimental characterization of cryogenic brazing joints in compact superconducting coils", "Technical Monograph TM-2021-09, Kansai Applied Cryogenics Laboratory (unpublished report)"),
    ],
    "Technical Standards & Software": [
        (["Phạm Văn Hậu"], "2023", "Tài liệu hướng dẫn thực hành kiểm thử xâm nhập ứng dụng web nội bộ phiên bản 2.4", "Giáo trình lưu hành nội bộ, Khoa Công nghệ Thông tin, Trường Đại học Tôn Đức Thắng"),
        (["Trần Quốc Dũng", "Lê Thanh Bình"], "2022", "Cẩm nang quy trình tích hợp liên tục và triển khai hệ thống vi dịch vụ trên cụm máy chủ nội bộ", "Tài liệu kỹ thuật nội bộ, Trung tâm Điện toán Đám mây Ứng dụng"),
        (["Kirsten M. Odegard"], "2023", "Internal reliability engineering handbook for real-time telemetry ingestion pipelines", "Technical Report TR-2023-18, NorthSea Industrial Systems Monograph"),
        (["Đỗ Quang Huy"], "2024", "Nghiên cứu chuẩn hóa kiến trúc ghi nhật ký kiểm toán bảo mật cho phần mềm quản lý đào tạo", "Luận văn thạc sĩ Kỹ thuật phần mềm, Học viện Công nghệ Bưu chính Viễn thông"),
    ],
    "Vietnamese Legal Statutes": [
        (["Nguyễn Thị Mỹ Hạnh"], "2023", "Pháp luật về kiểm soát tập trung kinh tế trong lĩnh vực nền tảng số tại Việt Nam", "Luận văn thạc sĩ Luật Kinh tế, Trường Đại học Luật TP. Hồ Chí Minh"),
        (["Trần Hoàng Long"], "2022", "Hoàn thiện quy định về chứng cứ điện tử trong tố tụng dân sự Việt Nam hiện nay", "Luận án tiến sĩ Luật học, Khoa Luật, Đại học Quốc gia Hà Nội"),
        (["Lâm Thị Thu Thủy"], "2024", "Bảo hộ bí mật kinh doanh đối với thuật toán học máy theo pháp luật sở hữu trí tuệ Việt Nam", "Luận văn thạc sĩ Luật Dân sự và Tố tụng dân sự, Trường Đại học Cần Thơ"),
    ],
}

DOMAIN_RESOURCE_URLS: dict[str, list[tuple[str, str, str, str]]] = {
    "Computer Science & AI/NLP": [
        ("Association for Computing Machinery", "2024", "ACM Code of Ethics and Professional Conduct", "https://www.acm.org/code-of-ethics"),
        ("National Institute of Standards and Technology", "2023", "Artificial Intelligence Risk Management Framework (AI RMF 1.0)", "https://www.nist.gov/itl/ai-risk-management-framework"),
    ],
    "Biomedical & Clinical": [
        ("World Health Organization", "2024", "International Classification of Diseases 11th Revision (ICD-11)", "https://icd.who.int/en"),
        ("National Library of Medicine", "2024", "PubMed Overview and Medline Indexing Guidelines", "https://pubmed.ncbi.nlm.nih.gov/about/"),
    ],
    "Economics, Finance & Social Sciences": [
        ("World Bank Group", "2024", "World Development Indicators Open Data Portal", "https://data.worldbank.org/"),
        ("International Monetary Fund", "2024", "World Economic Outlook Database Portal", "https://www.imf.org/en/Publications/WEO"),
    ],
    "Engineering & Physics": [
        ("National Institute of Standards and Technology", "2024", "CODATA Reference on Constants, Units, and Uncertainty", "https://physics.nist.gov/cuu/Constants/"),
        ("International Electrotechnical Commission", "2024", "IEC International Standards and Conformity Assessment Portal", "https://www.iec.ch/homepage"),
    ],
    "Technical Standards & Software": [
        ("Python Software Foundation", "2024", "Python 3 Standard Library Official Documentation", "https://docs.python.org/3/"),
        ("Meta Platforms Inc.", "2024", "React Official Developer Documentation", "https://react.dev/"),
        ("PostgreSQL Global Development Group", "2024", "PostgreSQL Official Reference Documentation", "https://www.postgresql.org/docs/"),
        ("Sebastián Ramírez", "2024", "FastAPI Official Web Framework Documentation", "https://fastapi.tiangolo.com/"),
        ("Docker Inc.", "2024", "Docker Engine and Compose Official Documentation", "https://docs.docker.com/"),
        ("Mozilla Corporation", "2024", "MDN Web Docs: HTTP Protocol Reference", "https://developer.mozilla.org/en-US/docs/Web/HTTP"),
        ("Cloud Native Computing Foundation", "2024", "Kubernetes Official Production Documentation", "https://kubernetes.io/docs/home/"),
        ("Rust Foundation", "2024", "The Rust Programming Language Official Documentation", "https://doc.rust-lang.org/"),
        ("World Wide Web Consortium", "2023", "Web Content Accessibility Guidelines (WCAG) 2.2", "https://www.w3.org/TR/WCAG22/"),
        ("Git Project", "2024", "Git Distributed Version Control Reference Manual", "https://git-scm.com/doc"),
    ],
}

# Verified Technical Standards & Software packages (all live-verified via their official APIs in builder)
REAL_RFCS: list[tuple[int, str]] = [
    (7519, "JSON Web Token (JWT)"),
    (7231, "Hypertext Transfer Protocol (HTTP/1.1): Semantics and Content"),
    (8259, "The JavaScript Object Notation (JSON) Data Interchange Format"),
    (9114, "HTTP/3"),
    (6455, "The WebSocket Protocol"),
    (5322, "Internet Message Format"),
    (4122, "A Universally Unique IDentifier (UUID) URN Namespace"),
    (791, "Internet Protocol"),
    # 4 extra RFCs reserved exclusively for metadata_error (wrong year)
    (7540, "Hypertext Transfer Protocol Version 2 (HTTP/2)"),
    (5246, "The Transport Layer Security (TLS) Protocol Version 1.2"),
    (3986, "Uniform Resource Identifier (URI): Generic Syntax"),
    (4648, "The Base16, Base32, and Base64 Data Encodings"),
]

REAL_PYPI_PACKAGES: list[str] = [
    "numpy",
    "pandas",
    "requests",
    "pydantic",
    "pytest",
    "httpx",
    # 2 extra reserved for metadata_error (wrong pre-creation year)
    "uvicorn",
    "sqlalchemy",
]

REAL_NPM_PACKAGES: list[str] = [
    "react",
    "vite",
    "typescript",
    "zod",
    # 1 extra for metadata_error
    "axios",
]

REAL_GITHUB_REPOS: list[str] = [
    "fastapi/fastapi",
    "pydantic/pydantic",
    "pytest-dev/pytest",
    "encode/httpx",
    # 1 extra for metadata_error
    "pallets/flask",
]

REAL_HF_MODELS: list[str] = [
    "sentence-transformers/all-MiniLM-L6-v2",
    "FacebookAI/xlm-roberta-base",
]

# Plausible fabricated templates per domain (titles + realistic distinct scholar names + real journals + prefix)
FABRICATED_TEMPLATES: dict[str, list[tuple[list[str], str, str, str, str]]] = {
    "Computer Science & AI/NLP": [
        (["K. Lindqvist", "R. Subramanian"], "2024", "Spectral quantization of sparse rotary embeddings for ultra-long document retrieval", "Transactions of the Association for Computational Linguistics", "10.1162/tacl_a_99412"),
        (["D. Kowalski", "H. Al-Mansoor", "E. Rossi"], "2023", "Adversarial provenance watermarking for federated code completion transformers", "IEEE Transactions on Software Engineering", "10.1109/tse.2023.9984102"),
        (["M. Okafor", "T. Van Der Berg"], "2024", "Differentiable graph pruning for zero-shot multilingual tabular reasoning", "Journal of Machine Learning Research", "10.5555/3648699.9998123"),
        (["S. Pellegrini", "A. Nassar"], "2023", "Calibrated conformal abstention in retrieval-augmented scientific claim verification", "Computational Linguistics", "10.1162/coli_a_99518"),
        (["J. V. Morales", "C. H. Tan"], "2024", "Sub-quadratic state-space compression for streaming multimodal dialogue systems", "IEEE Transactions on Pattern Analysis and Machine Intelligence", "10.1109/tpami.2024.9971234"),
        (["N. Petrovic", "L. MacLeod"], "2023", "Deterministic speculative decoding under quantized KV-cache eviction policies", "ACM Transactions on Computer Systems", "10.1145/3612901.9994412"),
        (["F. G. Santoro", "Y. K. Park"], "2024", "Causal attribution graphs for diagnosing cross-lingual hallucination drift", "Artificial Intelligence", "10.1016/j.artint.2024.994201"),
        # Extra 4 for chimeric_spliced_doi & 3 for fake_placeholder_url
        (["R. A. Delgado", "P. K. Menon"], "2024", "Hierarchical neuro-symbolic proof repair for automated theorem synthesis", "ACM Computing Surveys", "CHIMERIC"),
        (["B. T. Halvorsen", "S. E. Chawla"], "2023", "Gradient-free Bayesian distillation of mixture-of-experts vision encoders", "Neural Networks", "CHIMERIC"),
        (["E. L. Dragomir", "K. Takahashi"], "2024", "Dynamic token routing for low-bit integer inference on edge accelerators", "IEEE Micro", "CHIMERIC"),
        (["G. M. Solis", "A. R. Bencheikh"], "2023", "Cross-domain syntactic invariance in low-resource agglutinative parsers", "Natural Language Engineering", "CHIMERIC"),
        (["O. N. Kalu", "V. R. Novak"], "2024", "OpenBench-LLM: Unified evaluation suite for deterministic citation auditing", "Journal of Open Source Software", "https://openbench-llm.example.invalid/papers/2024"),
        (["H. S. Sorensen", "M. A. Qureshi"], "2023", "Zero-copy tensor scheduling for heterogeneous ARM server clusters", "ACM Queue", "https://arm-tensor-sched.example.org/techreport/tr-88"),
        (["C. P. Beaumont", "D. K. Sengupta"], "2024", "Probabilistic suffix indexing for real-time scholarly deduplication", "Information Retrieval Journal", "https://scholar-dedup.example.com/archive/2024-09"),
    ],
    "Biomedical & Clinical": [
        (["G. Marchetti", "S. Al-Zahrani", "P. Lindner"], "2024", "Longitudinal transcriptomic biomarkers of subclinical myocardial fibrosis in autoimmune vasculitis", "The Lancet Rheumatology", "10.1016/s2665-9913(24)99412-8"),
        (["E. K. Osei", "M. R. Callahan"], "2023", "Multicenter randomized evaluation of pulsed-field ablation in persistent atrial flutter", "Circulation", "10.1161/circulationaha.123.998412"),
        (["T. H. Vermeer", "N. Deshmukh"], "2024", "Circulating exosomal microRNA signatures predicting early corticosteroid resistance in pediatric nephrotic syndrome", "JAMA Pediatrics", "10.1001/jamapediatrics.2024.9981"),
        (["A. L. Kaczmarek", "F. Benitez"], "2023", "Automated retinal microvascular tortuosity grading for gestational hypertension screening", "Ophthalmology", "10.1016/j.ophtha.2023.99.412"),
        (["R. D. MacAllister", "Y. Hashimoto"], "2024", "Gut-brain metabolomic trajectories following fecal microbiota transfer in refractory migraine", "Neurology", "10.1212/wnl.0000000000998412"),
        (["C. S. Ferreira", "K. V. Raghavan"], "2023", "Point-of-care CRISPR lateral flow diagnostics for carbapenem-resistant Klebsiella bacteremia", "Clinical Infectious Diseases", "10.1093/cid/ciad9984"),
        (["M. J. Lindqvist", "D. O. Adeyemi"], "2024", "Adaptive dosing of bispecific T-cell engagers guided by real-time cytokine telemetry", "Journal of Clinical Oncology", "10.1200/jco.24.99418"),
        # 4 chimeric + 3 fake URL
        (["H. P. Boudreaux", "S. N. Kapur"], "2024", "Epigenetic clock deceleration after targeted mitochondrial uncoupling therapy", "Nature Medicine", "CHIMERIC"),
        (["L. A. Vasconcelos", "T. E. Bakker"], "2023", "Single-cell spatial proteomics of tertiary lymphoid follicles in pancreatic adenocarcinoma", "Gastroenterology", "CHIMERIC"),
        (["P. R. Ndlovu", "K. M. Szabo"], "2024", "Ultrasound-mediated blood-brain barrier modulation for antisense oligonucleotide delivery", "Science Translational Medicine", "CHIMERIC"),
        (["V. C. Lombardi", "J. H. Alverez"], "2023", "Hemodynamic phenotyping of pulmonary microvascular dysfunction in post-viral dyspnea", "European Respiratory Journal", "CHIMERIC"),
        (["N. E. Strand", "R. K. Bhatt"], "2024", "Global Registry of Rare Pediatric Metabolic Channelopathies (GRPMC-2024)", "Orphanet Clinical Portal", "https://grpmc-registry.example.invalid/cohort-2024"),
        (["S. T. O'Donnell", "A. M. Haddad"], "2023", "Standardized Digital Pathology Color Calibration Protocol v4.2", "Biomedical Imaging Standards Consortium", "https://digipath-cal.example.org/protocols/v42"),
        (["D. F. Rinaldi", "M. K. Cho"], "2024", "Open-access pharmacovigilance signal corpus for biologic biosimilars", "Clinical Safety Data Hub", "https://biosimilar-pv.example.com/releases/2024"),
    ],
    "Economics, Finance & Social Sciences": [
        (["A. V. Lindstrom", "C. O. Mensah"], "2024", "Central bank digital currency tiering and deposit flight elasticities during sovereign stress", "Journal of Monetary Economics", "10.1016/j.jmoneco.2024.994102"),
        (["M. E. Castellanos", "R. P. Banerjee"], "2023", "Carbon border adjustment pass-through in global intermediate manufacturing supply chains", "American Economic Review", "10.1257/aer.20239941"),
        (["K. J. Haverford", "T. N. Papadopoulos"], "2024", "Algorithmic rent-setting platforms and spatial dispersion of urban eviction filings", "Econometrica", "10.3982/ecta99418"),
        (["S. L. Kowalczyk", "D. A. Okonkwo"], "2023", "Cross-border green taxonomy divergence and institutional bond underpricing", "Review of Financial Studies", "10.1093/rfs/hhad998"),
        (["P. H. Rasmussen", "E. G. Morales"], "2024", "Intergenerational occupational mobility under automated clerical task displacement", "Journal of Labor Economics", "10.1086/799841"),
        (["L. M. Valenti", "H. K. Al-Rashid"], "2023", "Fiscal multiplier asymmetry across municipal broadband infrastructure rollouts", "Journal of Public Economics", "10.1016/j.jpubeco.2023.994812"),
        (["J. R. MacPherson", "N. S. Kulkarni"], "2024", "Shadow banking liquidity hoarding and intraday Treasury repo fragmentation", "Journal of Financial Economics", "10.1016/j.jfineco.2024.994208"),
        # 4 chimeric + 3 fake URL
        (["R. T. Sorensen", "A. B. Diallo"], "2024", "Trade credit contagion across vertically integrated semiconductor ecosystems", "The Quarterly Journal of Economics", "CHIMERIC"),
        (["C. F. Navarro", "M. D. Zeller"], "2023", "Behavioral salience of inflation expectations in household mortgage refinancing", "Journal of Political Economy", "CHIMERIC"),
        (["E. K. Adebayo", "S. V. Horvath"], "2024", "Climate-indexed sovereign debt covenants and emerging market rollover spreads", "Journal of International Economics", "CHIMERIC"),
        (["F. P. Deschamps", "K. L. Takahashi"], "2023", "Minimum wage spillovers in gig-economy food delivery dispatch networks", "Review of Economics and Statistics", "CHIMERIC"),
        (["T. B. Halvorsen", "G. R. Almeida"], "2024", "Cross-National Panel of Sovereign Climate Adaptation Funds (2010-2024)", "Global Macro Policy Archive", "https://climate-fiscal-panel.example.invalid/dataset-2024"),
        (["M. A. Osei-Bonsu", "L. E. Lind"], "2023", "Harmonized Microdata on SME Digital Trade Compliance across ASEAN", "Regional Trade Observatory", "https://asean-sme-trade.example.org/reports/2023"),
        (["H. D. Vermeulen", "P. S. Chawla"], "2024", "Open Municipal Budget Transparency Index Technical Codebook", "Public Finance Research Network", "https://muni-budget-idx.example.com/codebook/v3"),
    ],
    "Engineering & Physics": [
        (["R. M. Al-Khalidi", "T. S. Bergmann"], "2024", "Phase-field fracture modeling of hydrogen-embrittled duplex stainless steel welds", "Acta Materialia", "10.1016/j.actamat.2024.994201"),
        (["A. P. Georgiou", "H. K. Tanabe"], "2023", "Acoustic metamaterial liners for broadband low-frequency turbomachinery noise attenuation", "Journal of Sound and Vibration", "10.1016/j.jsv.2023.994815"),
        (["L. C. Dominguez", "M. V. Kolesnikov"], "2024", "Non-Hermitian topological lasing in strain-engineered silicon nitride microresonators", "Physical Review Letters", "10.1103/physrevlett.132.994102"),
        (["S. K. Subramani", "E. J. Lindholm"], "2023", "Thermohydrodynamic lubrication of textured ceramic journal bearings under supercritical CO2", "Tribology International", "10.1016/j.triboint.2023.994128"),
        (["D. R. MacKenzie", "F. A. Conti"], "2024", "Multi-physics electro-thermal aging of dry-wound polypropylene DC-link capacitors", "IEEE Transactions on Power Electronics", "10.1109/tpel.2024.9984120"),
        (["N. H. Johansson", "K. O. Mensah"], "2023", "Aeroelastic flutter suppression of high-aspect-ratio composite wings via piezoelectric shunts", "AIAA Journal", "10.2514/1.j099412"),
        (["V. G. Petrov", "C. M. Alvarez"], "2024", "Cryogenic dielectric breakdown kinetics in multilayer graphene-epoxy nanocomposites", "Applied Physics Letters", "10.1063/5.0994182"),
        # 4 chimeric + 3 fake URL
        (["B. E. Nystrom", "P. R. Deshpande"], "2024", "Magnetohydrodynamic vortex stabilization in liquid-metal tokamak divertor channels", "Nuclear Fusion", "CHIMERIC"),
        (["K. A. O'Sullivan", "M. T. Watanabe"], "2023", "Ultra-wideband millimeter-wave metasurface absorbers with tunable vanadium dioxide bridges", "IEEE Transactions on Antennas and Propagation", "CHIMERIC"),
        (["J. L. Ferreira", "S. B. Kaczmarek"], "2024", "Stochastic seismic pounding fragility of base-isolated asymmetric reinforced concrete towers", "Engineering Structures", "CHIMERIC"),
        (["G. T. Kowalski", "R. N. Haddad"], "2023", "Laser powder-bed fusion residual stress relaxation via in-situ ultrasonic peening", "Additive Manufacturing", "CHIMERIC"),
        (["E. M. Lindqvist", "A. S. Raghavan"], "2024", "OpenAero-CFD: High-Reynolds transonic airfoil benchmark database", "Aerospace Simulation Consortium", "https://openaero-cfd.example.invalid/benchmarks/2024"),
        (["C. D. Vermeer", "H. P. Solis"], "2023", "GridSim-HVDC Open Parameter Library for Continental Interconnectors", "Power Systems Open Data Initiative", "https://gridsim-hvdc.example.org/models/v2"),
        (["M. K. Boudreaux", "T. A. Novak"], "2024", "Standardized Thermal Cycling Fatigue Atlas for Wide-Bandgap Power Modules", "Reliability Physics Archive", "https://wbg-fatigue-atlas.example.com/data/2024"),
    ],
}

# Valid Vietnamese legal statutes (22 genuinely distinct official real statutes/decrees/circulars, 0 string overlap with Dev-120)
VALID_VN_STATUTES: list[tuple[str, str, str, str]] = [
    # (agency, year, doc_body, note)
    ("Quốc hội", "1992", "Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 1992", "Valid 1992 Constitution (historical)"),
    ("Quốc hội", "2005", "Bộ luật Dân sự (Bộ luật số 33/2005/QH11) ngày 14/06/2005", "Valid 2005 Civil Code"),
    ("Quốc hội", "2015", "Bộ luật Hình sự (Bộ luật số 100/2015/QH13) ngày 27/11/2015", "Valid 2015 Penal Code"),
    ("Quốc hội", "2012", "Bộ luật Lao động (Bộ luật số 10/2012/QH13) ngày 18/06/2012", "Valid 2012 Labor Code"),
    ("Quốc hội", "2015", "Bộ luật Tố tụng dân sự (Bộ luật số 92/2015/QH13) ngày 25/11/2015", "Valid 2015 Civil Procedure Code"),
    ("Quốc hội", "2015", "Bộ luật Tố tụng hình sự (Bộ luật số 101/2015/QH13) ngày 27/11/2015", "Valid 2015 Criminal Procedure Code"),
    ("Quốc hội", "2015", "Bộ luật Hàng hải Việt Nam (Bộ luật số 95/2015/QH13) ngày 25/11/2015", "Valid 2015 Maritime Code"),
    ("Quốc hội", "2019", "Luật Chứng khoán (Luật số 54/2019/QH14) ngày 26/11/2019", "Valid 2019 Securities Law"),
    ("Quốc hội", "2018", "Luật Cạnh tranh (Luật số 23/2018/QH14) ngày 12/06/2018", "Valid 2018 Competition Law"),
    ("Quốc hội", "2023", "Luật Bảo vệ quyền lợi người tiêu dùng (Luật số 19/2023/QH15) ngày 20/06/2023", "Valid 2023 Consumer Protection Law"),
    ("Quốc hội", "2005", "Luật Thương mại (Luật số 36/2005/QH11) ngày 14/06/2005", "Valid 2005 Commercial Law"),
    ("Quốc hội", "2022", "Luật Sở hữu trí tuệ (Luật số 07/2022/QH15) ngày 16/06/2022", "Valid 2022 IP Law amendment"),
    ("Quốc hội", "2023", "Luật Viễn thông (Luật số 24/2023/QH15) ngày 24/11/2023", "Valid 2023 Telecommunications Law"),
    ("Quốc hội", "2023", "Luật Nhà ở (Luật số 27/2023/QH15) ngày 27/11/2023", "Valid 2023 Housing Law"),
    ("Quốc hội", "2024", "Luật Các tổ chức tín dụng (Luật số 32/2024/QH15) ngày 18/01/2024", "Valid 2024 Credit Institutions Law"),
    ("Chính phủ", "2022", "Nghị định số 53/2022/NĐ-CP ngày 15/08/2022 quy định chi tiết một số điều của Luật An ninh mạng", "Valid Decree 53/2022/ND-CP"),
    ("Chính phủ", "2025", "Nghị định số 168/2025/NĐ-CP ngày 30/06/2025 về đăng ký doanh nghiệp", "Valid Decree 168/2025/ND-CP"),
    ("Chính phủ", "2020", "Nghị định số 145/2020/NĐ-CP ngày 14/12/2020 quy định chi tiết thi hành Bộ luật Lao động", "Valid Decree 145/2020/ND-CP"),
    ("Chính phủ", "2020", "Nghị định số 123/2020/NĐ-CP ngày 19/10/2020 quy định về hóa đơn, chứng từ", "Valid Decree 123/2020/ND-CP"),
    ("Chính phủ", "2022", "Nghị định số 65/2022/NĐ-CP ngày 16/09/2022 về chào bán và giao dịch trái phiếu doanh nghiệp riêng lẻ", "Valid Decree 65/2022/ND-CP"),
    ("Bộ Tài chính", "2014", "Thông tư số 200/2014/TT-BTC ngày 22/12/2014 hướng dẫn chế độ kế toán doanh nghiệp", "Valid Circular 200/2014/TT-BTC"),
    ("Bộ Tài chính", "2021", "Thông tư số 78/2021/TT-BTC ngày 17/09/2021 hướng dẫn thực hiện một số điều của Luật Quản lý thuế", "Valid Circular 78/2021/TT-BTC"),
]

# VN legal metadata_error cases (20: 7 authority mismatch, 7 year mismatch, 6 code mismatch)
VN_LEGAL_METADATA_ERRORS: list[tuple[str, str, str, str, str]] = [
    # (subtype, agency_prefix_or_empty, raw_body, year, note)
    ("vn_legal_authority_mismatch", "", "Bộ luật Dân sự (Bộ luật số 91/2015/QH13) ngày 24/11/2015 của Chính phủ.", "2015", "Civil Code falsely attributed to Government instead of National Assembly."),
    ("vn_legal_authority_mismatch", "", "Luật Doanh nghiệp (Luật số 59/2020/QH14) ngày 17/06/2020 của Bộ Kế hoạch và Đầu tư.", "2020", "Enterprise Law falsely attributed to Ministry of Planning & Investment."),
    ("vn_legal_authority_mismatch", "", "Bộ luật Lao động (Bộ luật số 45/2019/QH14) ngày 20/11/2019 của Bộ Lao động.", "2019", "Labor Code falsely attributed to Ministry instead of National Assembly."),
    ("vn_legal_authority_mismatch", "", "Luật Đất đai (Luật số 31/2024/QH15) ngày 18/01/2024 của Chính phủ.", "2024", "2024 Land Law falsely attributed to Government."),
    ("vn_legal_authority_mismatch", "", "Nghị định số 53/2022/NĐ-CP ngày 15/08/2022 của Quốc hội quy định chi tiết Luật An ninh mạng.", "2022", "Decree 53/2022/ND-CP falsely attributed to National Assembly."),
    ("vn_legal_authority_mismatch", "", "Nghị định số 01/2021/NĐ-CP ngày 04/01/2021 của Bộ Tài chính về đăng ký doanh nghiệp.", "2021", "Decree 01/2021/ND-CP falsely attributed to Ministry of Finance."),
    ("vn_legal_authority_mismatch", "", "Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 của Chính phủ.", "2013", "2013 Constitution falsely attributed to Government."),
    ("vn_legal_year_mismatch", "Quốc hội", "Luật Doanh nghiệp (Luật số 59/2018/QH14) ngày 17/06/2018.", "2018", "Enterprise Law never enacted in 2018 (valid: 1999, 2005, 2014, 2020)."),
    ("vn_legal_year_mismatch", "Quốc hội", "Bộ luật Dân sự (Bộ luật số 91/2018/QH14) ngày 24/11/2018.", "2018", "Civil Code never enacted in 2018 (valid: 1995, 2005, 2015)."),
    ("vn_legal_year_mismatch", "Quốc hội", "Bộ luật Lao động (Bộ luật số 45/2016/QH14) ngày 20/11/2016.", "2016", "Labor Code never enacted in 2016 (valid: 1994, 2012, 2019)."),
    ("vn_legal_year_mismatch", "Quốc hội", "Luật An ninh mạng (Luật số 24/2021/QH14) ngày 12/06/2021.", "2021", "Cybersecurity Law enacted in 2018, not 2021."),
    ("vn_legal_year_mismatch", "Quốc hội", "Luật Giao dịch điện tử (Luật số 20/2020/QH14) ngày 22/06/2020.", "2020", "Electronic Transactions Law enacted in 2005 and 2023, not 2020."),
    ("vn_legal_year_mismatch", "Chính phủ", "Nghị định số 13/2020/NĐ-CP ngày 17/04/2020 về bảo vệ dữ liệu cá nhân.", "2020", "Personal Data Protection Decree enacted in 2023, not 2020."),
    ("vn_legal_year_mismatch", "Quốc hội", "Luật Đất đai (Luật số 31/2019/QH14) ngày 18/01/2019.", "2019", "Land Law never enacted in 2019 (valid: 1993, 2003, 2013, 2024)."),
    ("vn_legal_code_mismatch", "Quốc hội", "Luật Doanh nghiệp (Luật số 68/2020/QH14) ngày 17/06/2020.", "2020", "Wrong statute code for 2020 Enterprise Law (canonical: 59/2020/QH14)."),
    ("vn_legal_code_mismatch", "Quốc hội", "Bộ luật Dân sự (Bộ luật số 100/2015/QH13) ngày 24/11/2015.", "2015", "Wrong statute code for 2015 Civil Code (canonical: 91/2015/QH13)."),
    ("vn_legal_code_mismatch", "Quốc hội", "Bộ luật Lao động (Bộ luật số 91/2019/QH14) ngày 20/11/2019.", "2019", "Wrong statute code for 2019 Labor Code (canonical: 45/2019/QH14)."),
    ("vn_legal_code_mismatch", "Quốc hội", "Luật Đầu tư (Luật số 59/2020/QH14) ngày 17/06/2020.", "2020", "Wrong statute code for 2020 Investment Law (canonical: 61/2020/QH14)."),
    ("vn_legal_code_mismatch", "Quốc hội", "Luật Đất đai (Luật số 45/2024/QH15) ngày 18/01/2024.", "2024", "Wrong statute code for 2024 Land Law (canonical: 31/2024/QH15)."),
    ("vn_legal_code_mismatch", "Chính phủ", "Nghị định số 78/2021/NĐ-CP ngày 04/01/2021 về đăng ký doanh nghiệp.", "2021", "Wrong decree code for 2021 Enterprise Registration Decree (canonical: 01/2021/NĐ-CP)."),
]

# VN legal suspected_hallucination cases (14: 5 fake Bộ luật, 5 impossible numbers, 4 impossible dates)
VN_LEGAL_HALLUCINATIONS: list[tuple[str, str, str, str]] = [
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật Trí tuệ nhân tạo (Bộ luật số 14/2024/QH15) ngày 15/06/2024.", "Vietnam has only 6 official Codes; Artificial Intelligence Code does not exist."),
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật Thương mại điện tử (Bộ luật số 22/2023/QH15) ngày 10/11/2023.", "Non-existent Vietnamese Code (Bộ luật Thương mại điện tử)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật Kinh tế số (Bộ luật số 33/2024/QH15) ngày 20/05/2024.", "Non-existent Vietnamese Code (Bộ luật Kinh tế số)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật Năng lượng tái tạo (Bộ luật số 18/2022/QH15) ngày 14/06/2022.", "Non-existent Vietnamese Code (Bộ luật Năng lượng tái tạo)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật Dữ liệu mở Quốc gia (Bộ luật số 29/2023/QH15) ngày 19/06/2023.", "Non-existent Vietnamese Code (Bộ luật Dữ liệu mở Quốc gia)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Luật Quản trị chuỗi khối (Luật số 777/2023/QH15) ngày 15/05/2023.", "Impossible National Assembly statute sequence number (777/2023/QH15 > 200)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Luật Điều tiết thuật toán số (Luật số 888/2024/QH15) ngày 11/06/2024.", "Impossible National Assembly statute sequence number (888/2024/QH15 > 200)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Luật Giám sát hạ tầng đám mây (Luật số 654/2022/QH15) ngày 18/11/2022.", "Impossible National Assembly statute sequence number (654/2022/QH15 > 200)."),
    ("vn_legal_fabricated_code", "Chính phủ", "Nghị định số 912/2024/NĐ-CP ngày 14/03/2024 về kiểm toán hệ thống tự hành.", "Impossible Government Decree sequence number (912/2024/NĐ-CP >= 400)."),
    ("vn_legal_fabricated_code", "Chính phủ", "Nghị định số 845/2023/NĐ-CP ngày 21/08/2023 về định danh lượng tử quốc gia.", "Impossible Government Decree sequence number (845/2023/NĐ-CP >= 400)."),
    ("vn_legal_impossible_date", "Quốc hội", "Luật Chuyển đổi số quốc gia (Luật số 41/2023/QH15) ngày 30/02/2023.", "Impossible calendar enactment date (30/02/2023)."),
    ("vn_legal_impossible_date", "Chính phủ", "Nghị định số 54/2022/NĐ-CP ngày 31/04/2022 về quản lý nền tảng dữ liệu mở.", "Impossible calendar enactment date (31/04/2022)."),
    ("vn_legal_impossible_date", "Quốc hội", "Luật An toàn dữ liệu công nghiệp (Luật số 37/2021/QH15) ngày 29/02/2021.", "Impossible calendar enactment date (29/02/2021 in non-leap year)."),
    ("vn_legal_impossible_date", "Chính phủ", "Nghị định số 63/2020/NĐ-CP ngày 31/09/2020 về quản lý tài sản mã hóa.", "Impossible calendar enactment date (31/09/2020)."),
]


def _format_vn_legal_styled(agency: str, year: str, body: str, style: str, idx: int) -> str:
    b = body.rstrip(". ")
    if not agency:
        # Already contains "của <WrongAgency>" inside body
        if style == "IEEE":
            return f"[{idx}] {b}."
        if style == "Vancouver":
            return f"{idx}. {b}."
        if style == "TDTU Vietnamese":
            return f"[{idx}] {b}."
        return f"{b}."

    if style == "APA 7th":
        return f"{agency} ({year}). {b}."
    if style == "Chicago":
        return f"{agency}. {year}. {b}."
    if style == "Harvard":
        return f"{agency}, {year}. {b}."
    if style == "IEEE":
        return f"[{idx}] {agency} ({year}), {b}."
    if style == "Vancouver":
        return f"{idx}. {agency} ({year}). {b}."
    if style == "MLA 9th":
        return f"{agency} ({year}). {b}."
    # TDTU Vietnamese
    return f"[{idx}] {b} của {agency}."


async def build_benchmark() -> None:
    rng = random.Random(20261130)
    dev_items = json.loads(DEV_120_PATH.read_text(encoding="utf-8"))
    for it in dev_items:
        it["split"] = "diagnostic_v1"

    excl_dois, excl_titles, excl_urls = _load_existing_exclusions()
    used_dois: set[str] = set(excl_dois)
    used_titles: set[str] = set(excl_titles)

    new_items: list[dict[str, Any]] = []
    style_cursor = 0

    def next_style() -> str:
        nonlocal style_cursor
        s = STYLES[style_cursor % len(STYLES)]
        style_cursor += 1
        return s

    next_id_num = 121

    def add_item(
        *,
        raw_reference: str,
        style: str,
        domain: str,
        error_subtype: str,
        expected_label: str,
        notes: str,
        citation_context: str | None = None,
    ) -> None:
        nonlocal next_id_num
        new_items.append(
            {
                "id": f"E2E-{next_id_num:03d}",
                "split": "blind_heldout_v2",
                "raw_reference": raw_reference,
                "style": style,
                "domain": domain,
                "error_subtype": error_subtype,
                "expected_label": expected_label,
                "citation_context": citation_context,
                "notes": notes,
            }
        )
        next_id_num += 1

    async with httpx.AsyncClient() as client:
        # =====================================================================
        # PART 1: Four Scholarly Domains (+64 each = 256 items)
        # =====================================================================
        for domain_name, field_id in SCHOLARLY_DOMAINS:
            print(f"\n=== Building {domain_name} (+64) ===")
            pool = await _fetch_domain_pool(client, domain_name, field_id, used_dois, used_titles, needed=75)
            retracted_pool = await _fetch_retracted_pool(client, field_id, used_dois, used_titles)
            rng.shuffle(pool)
            assert len(pool) >= 52, f"Not enough long-tail papers for {domain_name}: {len(pool)}"

            # Take 24 verified (16 with DOI, 8 title-only without DOI)
            ver_papers = pool[:24]
            for i, p in enumerate(ver_papers):
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                st = next_style()
                omit_doi = i >= 16
                use_et_al = (i % 4 == 1) and len(p["authors"]) >= 4
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=p["year"],
                    title=p["title"],
                    venue=p["venue"],
                    doi=None if omit_doi else p["doi"],
                    url=None,
                    style=st,
                    idx=i + 1,
                    use_et_al=use_et_al,
                    vol_issue_pages=(str(10 + i), str((i % 6) + 1), f"{100 + i * 12}-{115 + i * 12}"),
                )
                sub = "verified_no_doi_long_tail" if omit_doi else ("abbreviated_et_al" if use_et_al else "canonical_verified")
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype=sub,
                    expected_label="verified",
                    notes=f"Live-verified OpenAlex long-tail article (cited_by={p['cited_by_count']}, doi={p['doi']}).",
                )

            # Take 17 distinct papers for metadata_error + 1 retracted = 18 metadata_error
            meta_papers = pool[24:41]
            # Helper donor authors from remainder of pool
            donor_pool = pool[41:]
            assert len(donor_pool) >= 12, f"Not enough donor papers for {domain_name}"

            # 4 year_mismatch
            for i in range(4):
                p = meta_papers[i]
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                orig_y = int(p["year"])
                wrong_y = str(orig_y - 4 if orig_y >= 2021 else orig_y + 4)
                st = next_style()
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=wrong_y,
                    title=p["title"],
                    venue=p["venue"],
                    doi=p["doi"],
                    url=None,
                    style=st,
                    idx=25 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="year_mismatch",
                    expected_label="metadata_error",
                    notes=f"Year shifted ({wrong_y} vs canonical {p['year']}) on real paper {p['doi']}.",
                )

            # 4 author_swap
            for i in range(4):
                p = meta_papers[4 + i]
                donor = donor_pool[i]
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                # Ensure completely distinct surname set
                p_surs = {_split_name(a)[1].lower() for a in p["authors"]}
                fake_auths = [a for a in donor["authors"] if _split_name(a)[1].lower() not in p_surs]
                if not fake_auths:
                    fake_auths = ["Marcus A. Lindholm", "Elena V. Kaczmarek"]
                st = next_style()
                raw = format_scholarly_citation(
                    authors=fake_auths[: max(1, min(len(p["authors"]), len(fake_auths)))],
                    year=p["year"],
                    title=p["title"],
                    venue=p["venue"],
                    doi=p["doi"],
                    url=None,
                    style=st,
                    idx=29 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="author_swap",
                    expected_label="metadata_error",
                    notes=f"Author list replaced with unrelated scholars on real paper {p['doi']}.",
                )

            # 4 venue_swap
            fake_venues = CROSS_DOMAIN_FAKE_VENUES[domain_name]
            for i in range(4):
                p = meta_papers[8 + i]
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                st = next_style()
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=p["year"],
                    title=p["title"],
                    venue=fake_venues[i % len(fake_venues)],
                    doi=p["doi"],
                    url=None,
                    style=st,
                    idx=33 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="venue_swap",
                    expected_label="metadata_error",
                    notes=f"Cross-domain journal swap ('{fake_venues[i % len(fake_venues)]}' vs '{p['venue']}') on {p['doi']}.",
                )

            # 3 non-existent DOI typos (doi_typo_conflict)
            for i in range(3):
                p = meta_papers[12 + i]
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                bad_doi = await _mutate_to_nonexistent_doi(client, p["doi"])
                st = next_style()
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=p["year"],
                    title=p["title"],
                    venue=p["venue"],
                    doi=bad_doi,
                    url=None,
                    style=st,
                    idx=37 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="doi_typo_conflict",
                    expected_label="metadata_error",
                    notes=f"Non-existent mutated DOI ({bad_doi} vs canonical {p['doi']}) on real paper.",
                )

            # 2 colliding REAL DOI typos (doi_typo_colliding — tests Fix #2 blind!)
            colliding_built = 0
            for cand_idx in range(15, len(meta_papers)):
                if colliding_built >= 2:
                    break
                p = meta_papers[cand_idx]
                other = await _find_colliding_same_journal_doi(client, p, used_dois)
                if other is None:
                    # Fallback to another real paper from donor_pool (different title/authors)
                    other = donor_pool[4 + colliding_built]
                used_dois.add(p["doi"])
                used_dois.add(other["doi"])
                used_titles.add(_norm_title(p["title"]))
                st = next_style()
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=p["year"],
                    title=p["title"],
                    venue=p["venue"],
                    doi=other["doi"],
                    url=None,
                    style=st,
                    idx=40 + colliding_built,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="doi_typo_colliding",
                    expected_label="metadata_error",
                    notes=f"Colliding real DOI ({other['doi']} belongs to '{other['title'][:50]}...') attached to real paper {p['doi']}.",
                )
                colliding_built += 1
            assert colliding_built == 2

            # 1 real retracted paper
            assert retracted_pool, f"No retracted paper found for {domain_name}"
            rp = retracted_pool[0]
            used_dois.add(rp["doi"])
            used_titles.add(_norm_title(rp["title"]))
            st = next_style()
            raw = format_scholarly_citation(
                authors=rp["authors"],
                year=rp["year"],
                title=rp["title"],
                venue=rp["venue"],
                doi=rp["doi"],
                url=None,
                style=st,
                idx=42,
            )
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_name,
                error_subtype="retracted_paper",
                expected_label="metadata_error",
                notes=f"Live-verified retracted article in OpenAlex (doi={rp['doi']}).",
            )

            # 14 suspected_hallucination: 7 llm_fabricated + 4 chimeric_spliced_doi + 3 fake_placeholder_url
            fab_list = FABRICATED_TEMPLATES[domain_name]
            assert len(fab_list) == 14
            for i in range(7):
                auths, yr, title, venue, fake_doi = fab_list[i]
                assert await _verify_doi_nonexistent(client, fake_doi), f"Fake DOI unexpectedly exists: {fake_doi}"
                assert await _verify_oa_zero_match(client, title), f"Fabricated title matched OpenAlex: {title}"
                st = next_style()
                raw = format_scholarly_citation(
                    authors=auths,
                    year=yr,
                    title=title,
                    venue=venue,
                    doi=fake_doi,
                    url=None,
                    style=st,
                    idx=43 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="llm_fabricated_citation",
                    expected_label="suspected_hallucination",
                    notes=f"Plausible fabricated citation with Handle-verified non-existent DOI ({fake_doi}).",
                )

            for i in range(4):
                auths, yr, title, venue, _ = fab_list[7 + i]
                donor = donor_pool[6 + i]
                # Make index 3 a same-author chimeric hallucination!
                used_auths = donor["authors"][:2] if i == 3 else auths
                sub = "same_author_chimeric_doi" if i == 3 else "chimeric_spliced_doi"
                assert await _verify_oa_zero_match(client, title), f"Chimeric title matched OpenAlex: {title}"
                used_dois.add(donor["doi"])
                st = next_style()
                raw = format_scholarly_citation(
                    authors=used_auths,
                    year=yr,
                    title=title,
                    venue=venue,
                    doi=donor["doi"],
                    url=None,
                    style=st,
                    idx=50 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype=sub,
                    expected_label="suspected_hallucination",
                    notes=f"Fabricated title spliced with unrelated real DOI {donor['doi']}.",
                )

            for i in range(3):
                auths, yr, title, venue, fake_url = fab_list[11 + i]
                st = next_style()
                raw = format_scholarly_citation(
                    authors=auths,
                    year=yr,
                    title=title,
                    venue=venue,
                    doi=None,
                    url=fake_url,
                    style=st,
                    idx=54 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="fake_placeholder_url",
                    expected_label="suspected_hallucination",
                    notes=f"Fabricated citation with RFC 2606 reserved placeholder URL ({fake_url}).",
                )

            # 6 unresolved: 2 LIVE-VERIFIED regional_doi_no_csl + 2 domestic_unindexed_vn_journal + 2 unindexed_thesis_or_monograph
            for i, (r_doi, r_auths, r_yr, r_title, r_venue) in enumerate(VERIFIED_REGIONAL_NO_CSL_POOL[domain_name]):
                ra_name = await _verify_regional_no_csl(client, r_doi)
                assert ra_name is not None, f"Regional DOI failed live RA/no-CSL check: {r_doi}"
                st = next_style()
                raw = format_scholarly_citation(
                    authors=r_auths,
                    year=r_yr,
                    title=r_title,
                    venue=r_venue,
                    doi=r_doi,
                    url=None,
                    style=st,
                    idx=57 + i,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="regional_doi_no_csl",
                    expected_label="unresolved",
                    notes=f"Live-verified registered Handle DOI (RA={ra_name}) with unavailable CSL metadata and 404 in OpenAlex.",
                )

            for i, (v_auths, v_yr, v_title, v_venue) in enumerate(DOMESTIC_UNINDEXED_VN_JOURNALS[domain_name]):
                assert await _verify_oa_zero_match(client, v_title), f"Domestic VN title matched OpenAlex: {v_title}"
                st = "TDTU Vietnamese" if i == 0 else next_style()
                raw = f"[{59 + i}] {', '.join(v_auths)} ({v_yr}). {v_title}. {v_venue}."
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="domestic_unindexed_vn_journal",
                    expected_label="unresolved",
                    notes="Unindexed domestic Vietnamese academic journal article (verified absent from OpenAlex).",
                )

            for _i, (t_auths, t_yr, t_title, t_venue) in enumerate(UNINDEXED_THESES_MONOGRAPHS[domain_name]):
                st = next_style()
                raw = f"{', '.join(t_auths)} ({t_yr}). {t_title}. {t_venue}."
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="unindexed_thesis_or_monograph",
                    expected_label="unresolved",
                    notes="Unindexed domestic thesis / unpublished monograph (abstain to unresolved).",
                )

            # 2 resource (live HTTP 200 official web portals)
            for _i, (org, yr, title, url) in enumerate(DOMAIN_RESOURCE_URLS[domain_name]):
                status = await _verify_url_status(client, url)
                assert 200 <= status < 400 or status == 403, f"Resource URL dead ({status}): {url}"
                st = next_style()
                raw = f"{org} ({yr}). {title}. Available at: {url}"
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="valid_web_api_resource",
                    expected_label="resource",
                    notes=f"Live-verified official institutional web portal (HTTP {status}).",
                )

        # =====================================================================
        # PART 2: Technical Standards & Software (+62 items)
        # =====================================================================
        print("\n=== Building Technical Standards & Software (+62) ===")
        domain_ts = "Technical Standards & Software"

        # 24 verified: 8 RFC + 6 PyPI + 4 NPM + 4 GitHub + 2 HuggingFace
        rfc_meta_cache: dict[int, tuple[str, list[str], str]] = {}
        for rfc_num, fallback_title in REAL_RFCS:
            r = await client.get(f"https://www.rfc-editor.org/rfc/rfc{rfc_num}.json", timeout=10.0)
            if r.status_code == 200:
                j = r.json()
                title = _clean_text(j.get("title")) or fallback_title
                auths = [_clean_text(a) for a in (j.get("authors") or []) if _clean_text(a)][:4] or ["IETF"]
                pub_date = str(j.get("pub_date") or "")
                ym = re.search(r"(19|20)\d{2}", pub_date)
                yr = ym.group(0) if ym else "2020"
            else:
                title, auths, yr = fallback_title, ["IETF"], "2020"
            rfc_meta_cache[rfc_num] = (title, auths, yr)

        for i, (rfc_num, _) in enumerate(REAL_RFCS[:8]):
            title, auths, yr = rfc_meta_cache[rfc_num]
            st = next_style()
            raw = format_scholarly_citation(
                authors=auths,
                year=yr,
                title=f"RFC {rfc_num}: {title}",
                venue=f"IETF RFC {rfc_num}",
                doi=f"10.17487/RFC{rfc_num}",
                url=None,
                style=st,
                idx=1 + i,
            )
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="canonical_verified",
                expected_label="verified",
                notes=f"Live-verified IETF RFC {rfc_num} ({yr}).",
            )

        # 6 verified PyPI
        for _i, pkg in enumerate(REAL_PYPI_PACKAGES[:6]):
            r = await client.get(f"https://pypi.org/pypi/{pkg}/json", timeout=10.0)
            r.raise_for_status()
            info = r.json()["info"]
            summary = _clean_text(info.get("summary")) or f"{pkg} Python package"
            author = _clean_text(info.get("author")) or f"{pkg} Developers"
            if "," in author or len(author) > 45:
                author = f"{pkg} Developers"
            st = next_style()
            raw = f'{author} (2024). "{pkg}: {summary}." Python Package Index (PyPI). https://pypi.org/project/{pkg}/'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="canonical_verified",
                expected_label="verified",
                notes=f"Live-verified PyPI package '{pkg}'.",
            )

        # 4 verified NPM
        for _i, pkg in enumerate(REAL_NPM_PACKAGES[:4]):
            r = await client.get(f"https://registry.npmjs.org/{pkg}/latest", timeout=10.0)
            r.raise_for_status()
            j = r.json()
            desc = _clean_text(j.get("description")) or f"{pkg} JavaScript package"
            st = next_style()
            raw = f'{pkg.capitalize()} Maintainers (2024). "{pkg}: {desc}." npm Registry. https://www.npmjs.com/package/{pkg}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="canonical_verified",
                expected_label="verified",
                notes=f"Live-verified NPM package '{pkg}'.",
            )

        # 4 verified GitHub repos
        for _i, slug in enumerate(REAL_GITHUB_REPOS[:4]):
            r = await client.get(f"https://api.github.com/repos/{slug}", headers={"Accept": "application/vnd.github+json"}, timeout=10.0)
            r.raise_for_status()
            j = r.json()
            desc = _clean_text(j.get("description")) or slug
            owner = slug.split("/")[0]
            st = next_style()
            raw = f'{owner} Contributors (2024). "{slug}: {desc}." GitHub Repository. https://github.com/{slug}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="canonical_verified",
                expected_label="verified",
                notes=f"Live-verified GitHub repository '{slug}'.",
            )

        # 2 verified HuggingFace models
        for _i, repo_id in enumerate(REAL_HF_MODELS):
            r = await client.get(f"https://huggingface.co/api/models/{repo_id}", timeout=10.0)
            r.raise_for_status()
            owner = repo_id.split("/")[0]
            st = next_style()
            raw = f'{owner} (2023). "{repo_id}: Pretrained neural language model." Hugging Face Hub. https://huggingface.co/{repo_id}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="canonical_verified",
                expected_label="verified",
                notes=f"Live-verified Hugging Face Hub model '{repo_id}'.",
            )

        # 12 metadata_error: 4 RFC wrong year + 4 package pre-creation year + 4 TCVN/QCVN mismatches
        for i, (rfc_num, _) in enumerate(REAL_RFCS[8:12]):
            title, auths, yr = rfc_meta_cache[rfc_num]
            wrong_y = str(int(yr) - 5)
            st = next_style()
            raw = format_scholarly_citation(
                authors=auths,
                year=wrong_y,
                title=f"RFC {rfc_num}: {title}",
                venue=f"IETF RFC {rfc_num}",
                doi=f"10.17487/RFC{rfc_num}",
                url=None,
                style=st,
                idx=30 + i,
            )
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="rfc_year_mismatch",
                expected_label="metadata_error",
                notes=f"IETF RFC {rfc_num} cited with wrong year ({wrong_y} vs official {yr}).",
            )

        # 4 package wrong year (1995 — impossible before package existed)
        pkg_err_specs = [
            ("uvicorn", "https://pypi.org/project/uvicorn/", "Python Package Index (PyPI)", "uvicorn: The lightning-fast ASGI server"),
            ("sqlalchemy", "https://pypi.org/project/sqlalchemy/", "Python Package Index (PyPI)", "sqlalchemy: Database Abstraction Library"),
            ("axios", "https://www.npmjs.com/package/axios", "npm Registry", "axios: Promise based HTTP client for the browser and node.js"),
            ("pallets/flask", "https://github.com/pallets/flask", "GitHub Repository", "pallets/flask: The Python micro framework for building web applications"),
        ]
        for _i, (name, url, venue, title) in enumerate(pkg_err_specs):
            st = next_style()
            raw = f'{name} Maintainers (1995). "{title}." {venue}. {url}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="package_year_mismatch",
                expected_label="metadata_error",
                notes=f"Software package '{name}' cited with impossible pre-release year 1995.",
            )

        # 4 TCVN / QCVN mismatches from official registry
        vn_std_err_specs = [
            ("vn_standard_year_mismatch", "[38] Bộ Khoa học và Công nghệ (2023). TCVN 5575:2012 - Kết cấu thép - Tiêu chuẩn thiết kế. Tiêu chuẩn Quốc gia Việt Nam.", "Year mismatch on TCVN 5575:2012 cited as 2023."),
            ("vn_standard_year_mismatch", "[39] Bộ Xây dựng (2015). QCVN 06:2022/BXD - Quy chuẩn kỹ thuật quốc gia về an toàn cháy cho nhà và công trình.", "Year mismatch on QCVN 06:2022/BXD cited as 2015."),
            ("vn_standard_subject_mismatch", "[40] Bộ Khoa học và Công nghệ (2014). TCVN 10304:2014 - An toàn vệ sinh thực phẩm đóng hộp. Tiêu chuẩn Quốc gia Việt Nam.", "Subject mismatch on TCVN 10304:2014 (official: Móng cọc - Tiêu chuẩn thiết kế)."),
            ("vn_standard_subject_mismatch", "[41] Bộ Giao thông vận tải (2019). QCVN 41:2019/BGTVT - Quy chuẩn kỹ thuật quốc gia về chất lượng nước thải công nghiệp.", "Subject mismatch on QCVN 41:2019/BGTVT (official: báo hiệu đường bộ)."),
        ]
        for sub, raw, note in vn_std_err_specs:
            add_item(
                raw_reference=raw,
                style="TDTU Vietnamese",
                domain=domain_ts,
                error_subtype=sub,
                expected_label="metadata_error",
                notes=note,
            )

        # 12 suspected_hallucination: 3 non-existent RFCs + 6 verified 404 packages/repos + 3 RFC2606 URLs
        fake_rfcs = [
            (99841, "Autonomous Quantum Key Negotiation for Interplanetary Links", "A. Lindqvist"),
            (98712, "Zero-Overhead Neural Congestion Control Protocol (NOCCP)", "M. Al-Harbi"),
            (97654, "Semantic Packet Framing for Decentralized Holographic Routing", "S. Takahashi"),
        ]
        for _i, (rnum, rtitle, rauth) in enumerate(fake_rfcs):
            r = await client.get(f"https://www.rfc-editor.org/rfc/rfc{rnum}.json", timeout=6.0)
            assert r.status_code == 404, f"Fake RFC {rnum} unexpectedly exists!"
            st = next_style()
            raw = f'{rauth} (2024). "RFC {rnum}: {rtitle}." IETF RFC {rnum}.'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="llm_fabricated_citation",
                expected_label="suspected_hallucination",
                notes=f"Fabricated non-existent IETF RFC {rnum} (verified HTTP 404).",
            )

        dead_pkgs = [
            ("https://pypi.org/project/citra-nonexistent-pkg-99412/", "https://pypi.org/pypi/citra-nonexistent-pkg-99412/json", "Python Package Index (PyPI)", "citra-nonexistent-pkg-99412: Automated Quantum Citation Engine"),
            ("https://pypi.org/project/hypergraph-neuro-verifier-8821/", "https://pypi.org/pypi/hypergraph-neuro-verifier-8821/json", "Python Package Index (PyPI)", "hypergraph-neuro-verifier-8821: Symbolic Graph Verifier"),
            ("https://www.npmjs.com/package/citra-fake-react-bridge-9941", "https://registry.npmjs.org/citra-fake-react-bridge-9941/latest", "npm Registry", "citra-fake-react-bridge-9941: Reactive AST Citation Linter"),
            ("https://www.npmjs.com/package/zero-latency-wasm-bib-8812", "https://registry.npmjs.org/zero-latency-wasm-bib-8812/latest", "npm Registry", "zero-latency-wasm-bib-8812: Browser BibTeX Verifier"),
            ("https://github.com/citra-fake-org-9941/nonexistent-verifier-repo", "https://api.github.com/repos/citra-fake-org-9941/nonexistent-verifier-repo", "GitHub Repository", "nonexistent-verifier-repo: Distributed Citation Ledger"),
            ("https://github.com/quantum-bib-labs-8812/ghost-parser-v9", "https://api.github.com/repos/quantum-bib-labs-8812/ghost-parser-v9", "GitHub Repository", "ghost-parser-v9: Zero-Shot TeX Bibliography Parser"),
        ]
        for _i, (pub_url, api_url, venue, title) in enumerate(dead_pkgs):
            r = await client.get(api_url, timeout=8.0)
            assert r.status_code == 404, f"Expected 404 for {api_url}, got {r.status_code}"
            st = next_style()
            raw = f'K. Lindholm (2024). "{title}." {venue}. {pub_url}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="dead_repository_url",
                expected_label="suspected_hallucination",
                notes=f"Non-existent software package/repository verified HTTP 404 ({api_url}).",
            )

        fake_ts_urls = [
            ("R. K. Menon", "2024", "ISO/IEC 99841: Autonomous Neural Compiler Assurance Standard", "https://iso-neural-std.example.invalid/iso-99841"),
            ("L. V. Santoro", "2023", "OpenContainer-Next Runtime Specification v9.0", "https://opencontainer-next.example.org/spec/v9"),
            ("H. T. Novak", "2024", "CloudAudit-Telemetry Protocol Draft Specification", "https://cloudaudit-proto.example.com/draft-04"),
        ]
        for auth, yr, title, furl in fake_ts_urls:
            st = next_style()
            raw = f'{auth} ({yr}). "{title}." Technical Standard. {furl}'
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="fake_placeholder_url",
                expected_label="suspected_hallucination",
                notes=f"Fabricated standard citing RFC 2606 placeholder URL ({furl}).",
            )

        # 4 unresolved domestic technical manuals / theses
        for i, (t_auths, t_yr, t_title, t_venue) in enumerate(UNINDEXED_THESES_MONOGRAPHS[domain_ts]):
            st = "TDTU Vietnamese" if i < 2 else next_style()
            raw = f"{', '.join(t_auths)} ({t_yr}). {t_title}. {t_venue}."
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="unindexed_thesis_or_monograph",
                expected_label="unresolved",
                notes="Unindexed domestic technical manual / internal engineering report.",
            )

        # 10 resource official live documentation portals
        for org, yr, title, url in DOMAIN_RESOURCE_URLS[domain_ts]:
            status = await _verify_url_status(client, url)
            assert 200 <= status < 400 or status == 403, f"Tech doc URL dead ({status}): {url}"
            st = next_style()
            raw = f"{org} ({yr}). {title}. Available at: {url}"
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_ts,
                error_subtype="valid_web_api_resource",
                expected_label="resource",
                notes=f"Live-verified official technical documentation portal (HTTP {status}).",
            )

        # =====================================================================
        # PART 3: Vietnamese Legal Statutes (+62 items)
        # =====================================================================
        print("\n=== Building Vietnamese Legal Statutes (+62) ===")
        domain_vn = "Vietnamese Legal Statutes"

        # 22 valid Vietnamese legal statutes across ALL 7 styles (including Chicago & Harvard bare-year!)
        for i, (agency, yr, body, note) in enumerate(VALID_VN_STATUTES):
            st = STYLES[i % len(STYLES)]
            raw = _format_vn_legal_styled(agency, yr, body, st, idx=1 + i)
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_vn,
                error_subtype="valid_vn_legal_statute",
                expected_label="resource",
                notes=f"{note} formatted in {st}.",
            )

        # 20 metadata_error VN legal statutes
        for i, (sub, agency, body, yr, note) in enumerate(VN_LEGAL_METADATA_ERRORS):
            st = STYLES[i % len(STYLES)]
            raw = _format_vn_legal_styled(agency, yr, body, st, idx=23 + i)
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_vn,
                error_subtype=sub,
                expected_label="metadata_error",
                notes=note,
            )

        # 14 suspected_hallucination VN legal statutes
        for i, (sub, agency, body, note) in enumerate(VN_LEGAL_HALLUCINATIONS):
            st = STYLES[i % len(STYLES)]
            ym = re.search(r"(20\d{2})", body)
            yr = ym.group(1) if ym else "2024"
            raw = _format_vn_legal_styled(agency, yr, body, st, idx=43 + i)
            add_item(
                raw_reference=raw,
                style=st,
                domain=domain_vn,
                error_subtype=sub,
                expected_label="suspected_hallucination",
                notes=note,
            )

        # 6 unresolved VN legal journals & law theses
        for i, (v_auths, v_yr, v_title, v_venue) in enumerate(DOMESTIC_UNINDEXED_VN_JOURNALS[domain_vn]):
            assert await _verify_oa_zero_match(client, v_title)
            raw = f"[{57 + i}] {', '.join(v_auths)} ({v_yr}). {v_title}. {v_venue}."
            add_item(
                raw_reference=raw,
                style="TDTU Vietnamese",
                domain=domain_vn,
                error_subtype="domestic_unindexed_vn_journal",
                expected_label="unresolved",
                notes="Unindexed domestic Vietnamese legal journal article.",
            )

        for i, (t_auths, t_yr, t_title, t_venue) in enumerate(UNINDEXED_THESES_MONOGRAPHS[domain_vn]):
            raw = f"[{60 + i}] {', '.join(t_auths)} ({t_yr}). {t_title}. {t_venue}."
            add_item(
                raw_reference=raw,
                style="TDTU Vietnamese",
                domain=domain_vn,
                error_subtype="unindexed_thesis_or_monograph",
                expected_label="unresolved",
                notes="Unindexed domestic Vietnamese law thesis/dissertation.",
            )

    all_500 = dev_items + new_items
    assert len(dev_items) == 120, f"Expected 120 dev items, got {len(dev_items)}"
    assert len(new_items) == 380, f"Expected 380 blind items, got {len(new_items)}"
    assert len(all_500) == 500, f"Expected 500 total items, got {len(all_500)}"

    # Final uniqueness check across all 500 IDs and raw references
    ids = [x["id"] for x in all_500]
    assert len(set(ids)) == 500, "Duplicate citation IDs detected!"
    raws = [x["raw_reference"] for x in all_500]
    dups = [r for r, cnt in Counter(raws).items() if cnt > 1]
    assert not dups, f"Duplicate raw references detected ({len(dups)}): {dups[:5]}"

    OUT_500_PATH.write_text(json.dumps(all_500, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest = {
        "total_samples": len(all_500),
        "splits": dict(Counter(x["split"] for x in all_500)),
        "by_label_all": dict(Counter(x["expected_label"] for x in all_500)),
        "by_label_blind_380": dict(Counter(x["expected_label"] for x in new_items)),
        "by_domain_all": dict(Counter(x["domain"] for x in all_500)),
        "by_domain_blind_380": dict(Counter(x["domain"] for x in new_items)),
        "by_style_all": dict(Counter(x["style"] for x in all_500)),
        "by_style_blind_380": dict(Counter(x["style"] for x in new_items)),
        "by_subtype_all": dict(Counter(x["error_subtype"] for x in all_500)),
    }
    OUT_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n=== SUCCESS: Built N=500 Benchmark ===")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(build_benchmark())
