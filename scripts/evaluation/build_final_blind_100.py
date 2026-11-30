#!/usr/bin/env python3
"""Build a fresh, 100% disjoint, post-optimization Final Blind Audit set (N=100).

Purpose & Scientific Hygiene:
    Constructed AFTER all Round-1 and Round-2 code changes are frozen so that final
    system performance is verified on 100 brand-new, live-verified, never-seen
    references with ZERO overlap against:
      - `data/essays/end_to_end_live_500_benchmark.json` (all 500 Dev-120 + Blind-380 items)
      - `data/local_papers.db` (local ACL landmark SQLite DB)

Target Distribution (N = 100):
    - verified                : 30 (16 DOI long-tail + 6 no-DOI long-tail + 8 RFC/PyPI/NPM/GitHub/HF)
    - metadata_error          : 26 (4 year + 4 author + 4 venue_swap + 4 doi_typo + 2 colliding_doi +
                                    2 retracted + 2 RFC/pkg year + 2 TCVN/QCVN + 2 VN legal err)
    - suspected_hallucination : 22 (4 nonexistent_doi + 4 chimeric_doi + 4 fab_no_doi + 2 fake_url +
                                    2 fab_rfc + 2 dead_pkg + 4 VN legal fab/impossible date)
    - unresolved              : 10 (6 unindexed domestic VN journals + 4 unindexed theses/working papers)
    - resource                : 12 (4 institutional web portals + 2 tech docs + 6 real VN legal/decrees)
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "evaluation"))
load_dotenv(REPO_ROOT / ".env")

from build_live_500_benchmark import (  # noqa: E402
    CROSS_DOMAIN_FAKE_VENUES,
    LOCAL_DB_PATH,
    SCHOLARLY_DOMAINS,
    STYLES,
    _clean_text,
    _find_colliding_same_journal_doi,
    _format_vn_legal_styled,
    _mutate_to_nonexistent_doi,
    _norm_doi,
    _norm_title,
    _oa_headers,
    _parse_oa_work,
    _split_name,
    _verify_doi_nonexistent,
    _verify_url_status,
    format_scholarly_citation,
)

LIVE_500_PATH = REPO_ROOT / "data" / "essays" / "end_to_end_live_500_benchmark.json"
OUT_100_PATH = REPO_ROOT / "data" / "essays" / "end_to_end_live_100_final_blind.json"
OUT_100_MANIFEST = REPO_ROOT / "data" / "essays" / "end_to_end_live_100_final_blind_manifest.json"


# Brand-new RFCs, packages, GitHub repos, and HF models (zero overlap with Live-500)
FRESH_RFCS: list[tuple[int, str]] = [
    (6749, "The OAuth 2.0 Authorization Framework"),
    (8446, "The Transport Layer Security (TLS) Protocol Version 1.3"),
    (7230, "Hypertext Transfer Protocol (HTTP/1.1): Message Syntax and Routing"),
]
FRESH_PYPI: list[str] = ["scipy", "scikit-learn"]
FRESH_NPM: list[str] = ["lodash", "express"]
FRESH_GITHUB: list[str] = ["psf/requests"]
FRESH_HF: list[str] = ["google-bert/bert-base-uncased"]

FRESH_FABRICATED: dict[str, list[tuple[list[str], str, str, str, str]]] = {
    "Computer Science & AI/NLP": [
        (["V. K. Lindholm", "R. O. Chawla"], "2024", "Hyperbolic sparse routing for deterministic retrieval-augmented verification", "IEEE Transactions on Knowledge and Data Engineering", "10.1109/tkde.2024.9987123"),
        (["A. M. Solberg", "P. D. Nassar"], "2023", "Compositional proof-tree pruning in multilingual neural theorem checkers", "ACM Transactions on Intelligent Systems and Technology", "CHIMERIC"),
        (["E. R. Castellanos", "K. H. Takahashi"], "2024", "Sub-linear suffix quantization for streaming academic graph indexing", "Information Processing & Management", "NO_DOI"),
    ],
    "Biomedical & Clinical": [
        (["M. L. Boudreaux", "S. P. Deshmukh"], "2024", "Single-nucleus chromatin accessibility landscapes in refractory IgA nephropathy", "Kidney International", "10.1016/j.kint.2024.994812"),
        (["D. F. Kaczmarek", "H. N. Al-Mansoor"], "2023", "Continuous wearable photoplethysmography for early autonomic neuropathy staging", "Diabetes Care", "CHIMERIC"),
        (["T. A. Vermeer", "C. J. Osei"], "2024", "Proteomic risk stratification of acute mesenteric ischemia after cardiac surgery", "Annals of Surgery", "NO_DOI"),
    ],
    "Economics, Finance & Social Sciences": [
        (["H. P. Sorensen", "L. K. Banerjee"], "2024", "Cross-border sovereign greenium persistence under fragmented ESG disclosure mandates", "Journal of Banking & Finance", "10.1016/j.jbankfin.2024.994512"),
        (["R. G. Valenti", "N. O. Adeyemi"], "2023", "Algorithmic dynamic pricing dispersion in deregulated urban electricity retail markets", "RAND Journal of Economics", "CHIMERIC"),
        (["C. E. MacPherson", "J. M. Delgado"], "2024", "Inter-municipal fiscal spillovers from automated property assessment reforms", "National Tax Journal", "NO_DOI"),
    ],
    "Engineering & Physics": [
        (["P. S. Georgiou", "K. V. Kolesnikov"], "2024", "Cryogenic creep-fatigue interaction in additively manufactured Inconel 718 lattices", "International Journal of Fatigue", "10.1016/j.ijfatigue.2024.994301"),
        (["B. R. Nystrom", "F. A. Santoro"], "2023", "Phononic bandgap engineering in graded silicon-carbide MEMS gyroscopes", "Journal of Microelectromechanical Systems", "CHIMERIC"),
        (["G. L. Bergmann", "M. T. Watanabe"], "2024", "Electro-hydrodynamic mist cooling stability on micro-finned power inverter substrates", "International Journal of Heat and Mass Transfer", "NO_DOI"),
    ],
}

FRESH_UNINDEXED_VN_JOURNALS: list[tuple[str, list[str], str, str, str]] = [
    ("Computer Science & AI/NLP", ["Nguyễn Đức Huy", "Phạm Hoàng Nam"], "2023", "Tối ưu hóa mô hình phát hiện gian lận hóa đơn điện tử bằng mạng đồ thị không đồng nhất", "Tạp chí Khoa học Công nghệ Thông tin và Truyền thông, số 12, tr. 45-56"),
    ("Biomedical & Clinical", ["Trần Thị Kim Liên", "Lê Văn Sơn"], "2024", "Khảo sát đặc điểm lâm sàng và đáp ứng điều trị viêm phổi cộng đồng ở người cao tuổi tại Bệnh viện Đa khoa Cần Thơ", "Tạp chí Y học Thực hành Việt Nam, tập 98(3), tr. 112-119"),
    ("Economics, Finance & Social Sciences", ["Võ Minh Tuấn", "Đặng Thị Mai Anh"], "2023", "Tác động của chuyển đổi số chuỗi cung ứng đến hiệu quả xuất khẩu thủy sản vùng Đồng bằng sông Cửu Long", "Tạp chí Kinh tế và Phát triển, số 315, tr. 64-73"),
    ("Engineering & Physics", ["Hoàng Văn Thắng", "Bùi Quang Khải"], "2024", "Nghiên cứu độ bền mỏi của bê tông cốt sợi bazan trong môi trường xâm thực mặn ven biển miền Trung", "Tạp chí Khoa học Công nghệ Xây dựng, tập 18(2), tr. 28-37"),
    ("Vietnamese Legal Statutes", ["Lê Thị Thanh Tâm"], "2023", "Hoàn thiện cơ chế giải quyết tranh chấp hợp đồng thông minh theo pháp luật thương mại Việt Nam", "Tạp chí Nhà nước và Pháp luật, số 9(425), tr. 51-60"),
    ("Vietnamese Legal Statutes", ["Phan Quốc Việt"], "2024", "Trách nhiệm bồi thường thiệt hại ngoài hợp đồng do hệ thống xe tự hành gây ra tại Việt Nam", "Tạp chí Khoa học Pháp lý Việt Nam, số 04(176), tr. 33-42"),
]

FRESH_UNINDEXED_THESES: list[tuple[str, list[str], str, str, str]] = [
    ("Computer Science & AI/NLP", ["M. E. Lindstrom"], "2023", "Deterministic neural grammar checking for low-resource technical documentation", "Technical Report TR-2023-09, Nordic Software Engineering Institute (unpublished manuscript)"),
    ("Economics, Finance & Social Sciences", ["K. A. Mensah"], "2022", "Household savings elasticities under mobile micro-pension enrollment in peri-urban Ghana", "Working Paper Series No. 2022-27, West African Development Policy Center"),
    ("Engineering & Physics", ["Nguyễn Hoàng Phúc"], "2023", "Thiết kế bộ điều khiển thích nghi trượt cho hệ thống truyền động bám sát quỹ đạo đa bậc tự do", "Luận văn thạc sĩ Kỹ thuật Điều khiển và Tự động hóa, Trường Đại học Bách khoa TP. Hồ Chí Minh"),
    ("Biomedical & Clinical", ["Đỗ Thị Thu Hà"], "2024", "Đánh giá chất lượng cuộc sống bệnh nhân suy thận mạn lọc máu chu kỳ tại các bệnh viện tuyến tỉnh", "Luận văn thạc sĩ Điều dưỡng, Trường Đại học Y Dược Huế"),
]

FRESH_RESOURCE_PORTALS: list[tuple[str, str, str, str, str]] = [
    ("Computer Science & AI/NLP", "Linux Foundation", "2024", "Open Source Security Foundation (OpenSSF) Best Practices Guide", "https://openssf.org/"),
    ("Biomedical & Clinical", "Centers for Disease Control and Prevention", "2024", "CDC Public Health Data Modernization Portal", "https://www.cdc.gov/"),
    ("Economics, Finance & Social Sciences", "Organisation for Economic Co-operation and Development", "2024", "OECD Data and Economic Outlook Portal", "https://www.oecd.org/"),
    ("Engineering & Physics", "Institute of Electrical and Electronics Engineers", "2024", "IEEE Standards Association Official Portal", "https://standards.ieee.org/"),
    ("Technical Standards & Software", "Go Programming Language Project", "2024", "The Go Programming Language Official Documentation", "https://go.dev/doc/"),
    ("Technical Standards & Software", "TypeScript Project", "2024", "TypeScript Official Language Handbook Documentation", "https://www.typescriptlang.org/docs/"),
]

FRESH_VN_LEGAL_VALID: list[tuple[str, str, str, str]] = [
    ("Quốc hội", "2020", "Luật Đầu tư (Luật số 61/2020/QH14) ngày 17/06/2020", "Valid 2020 Investment Law"),
    ("Quốc hội", "2014", "Luật Doanh nghiệp (Luật số 68/2014/QH13) ngày 26/11/2014", "Valid historical 2014 Enterprise Law"),
    ("Quốc hội", "2013", "Luật Đất đai (Luật số 45/2013/QH13) ngày 29/11/2013", "Valid historical 2013 Land Law"),
    ("Chính phủ", "2021", "Nghị định số 01/2021/NĐ-CP ngày 04/01/2021 về đăng ký doanh nghiệp", "Valid Decree 01/2021/ND-CP"),
    ("Chính phủ", "2024", "Nghị định số 102/2024/NĐ-CP ngày 30/07/2024 quy định chi tiết thi hành một số điều của Luật Đất đai", "Valid implementing Decree 102/2024/ND-CP citing parent Luật Đất đai"),
    ("Bộ Thông tin và Truyền thông", "2022", "Thông tư số 12/2022/TT-BTTTT ngày 12/08/2022 quy định chi tiết và hướng dẫn một số điều của Nghị định 85/2016/NĐ-CP", "Valid Circular 12/2022/TT-BTTTT"),
]

FRESH_VN_LEGAL_META_ERR: list[tuple[str, str, str, str, str]] = [
    ("vn_legal_year_mismatch", "Quốc hội", "Luật Thương mại (Luật số 36/2019/QH14) ngày 14/06/2019.", "2019", "Commercial Law enacted in 2005, not 2019."),
    ("vn_legal_authority_mismatch", "", "Luật Giao dịch điện tử (Luật số 20/2023/QH15) ngày 22/06/2023 của Chính phủ.", "2023", "Electronic Transactions Law falsely attributed to Government."),
]

FRESH_VN_LEGAL_HAL: list[tuple[str, str, str, str]] = [
    ("vn_legal_fabricated_code", "Quốc hội", "Bộ luật An ninh mạng Quốc gia (Bộ luật số 15/2024/QH15) ngày 18/06/2024.", "Fabricated Code (Vietnam has only 6 official Bộ luật)."),
    ("vn_legal_fabricated_code", "Quốc hội", "Luật Định danh Sinh trắc học (Luật số 812/2023/QH15) ngày 20/11/2023.", "Impossible National Assembly statute sequence number (>200)."),
    ("vn_legal_fabricated_code", "Chính phủ", "Nghị định số 745/2024/NĐ-CP ngày 12/05/2024 về kiểm định mô hình ngôn ngữ.", "Impossible Government Decree sequence number (>=400)."),
    ("vn_legal_impossible_date", "Quốc hội", "Luật Bảo vệ Hạ tầng Số (Luật số 28/2023/QH15) ngày 31/02/2023.", "Impossible calendar date (31/02/2023)."),
]


CROSSREF_DOMAIN_QUERIES: dict[str, str] = {
    "Computer Science & AI/NLP": "deep learning neural network optimization algorithm",
    "Biomedical & Clinical": "clinical trial randomized patients carcinoma therapy",
    "Economics, Finance & Social Sciences": "monetary policy inflation economic growth market",
    "Engineering & Physics": "finite element thermal stress composite structural",
}


def _parse_crossref_item(item: dict[str, Any]) -> dict[str, Any] | None:
    doi = _norm_doi(item.get("DOI"))
    if not doi or doi.startswith(("10.48550/", "10.5281/", "10.6084/", "10.1101/")):
        return None
    titles = item.get("title") or []
    title = _clean_text(titles[0] if titles else "")
    if not title or len(title) < 25 or len(title) > 190:
        return None
    if re.search(r"\b(?:erratum|corrigendum|retract|editorial|comment|reply|letter to|book review)\b", title, re.I):
        return None
    if sum(1 for c in title if ord(c) < 128) / max(len(title), 1) < 0.94:
        return None
    venues = item.get("container-title") or []
    venue = _clean_text(venues[0] if venues else "")
    if not venue or len(venue) < 5 or len(venue) > 100:
        return None
    if any(b in venue.lower() for b in ("arxiv", "ssrn", "biorxiv", "medrxiv", "zenodo", "preprint")):
        return None
    if sum(1 for c in venue if ord(c) < 128) / max(len(venue), 1) < 0.94:
        return None
    date_parts = (
        (item.get("published-print") or {}).get("date-parts")
        or (item.get("published-online") or {}).get("date-parts")
        or (item.get("issued") or {}).get("date-parts")
        or [[None]]
    )
    yr = str(date_parts[0][0]) if date_parts and date_parts[0] and date_parts[0][0] else ""
    if not (yr.isdigit() and 2018 <= int(yr) <= 2024):
        return None
    authors: list[str] = []
    for a in (item.get("author") or [])[:8]:
        g = _clean_text(a.get("given"))
        f = _clean_text(a.get("family"))
        dn = f"{g} {f}".strip()
        if not g or not f or len(dn.split()) < 2 or len(dn.split()) > 4:
            continue
        if any(ch.isdigit() or ch in ",;()[]" for ch in dn):
            continue
        if sum(1 for c in dn if ord(c) < 128) / max(len(dn), 1) < 0.92:
            continue
        authors.append(dn)
    if len(authors) < 1 or len(authors) > 6:
        return None
    return {
        "doi": doi,
        "title": title,
        "authors": authors,
        "year": yr,
        "venue": venue,
        "source_id": "",
        "cited_by_count": int(item.get("is-referenced-by-count") or 0),
        "is_retracted": False,
    }


async def _fetch_fresh_domain_pool(
    client: httpx.AsyncClient,
    domain_name: str,
    field_id: str,
    excl_dois: set[str],
    excl_titles: set[str],
    needed: int = 24,
) -> list[dict[str, Any]]:
    pool: list[dict[str, Any]] = []
    seen_d: set[str] = set()
    seen_t: set[str] = set()
    # Prefer OpenAlex when daily search quota is available; seamlessly fall back to Crossref polite pool.
    oa_quota_ok = True
    for page in (5, 6, 7):
        if len(pool) >= needed or not oa_quota_ok:
            break
        params = {
            "filter": (
                f"primary_topic.field.id:{field_id},"
                "type:article,"
                "has_doi:true,"
                "is_retracted:false,"
                "language:en,"
                "publication_year:2018-2024,"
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
        if r.status_code == 429:
            oa_quota_ok = False
            break
        r.raise_for_status()
        for w in r.json().get("results") or []:
            rec = _parse_oa_work(w)
            if rec is None:
                continue
            nt = _norm_title(rec["title"])
            if rec["doi"] in excl_dois or nt in excl_titles or rec["doi"] in seen_d or nt in seen_t:
                continue
            seen_d.add(rec["doi"])
            seen_t.add(nt)
            pool.append(rec)
        await asyncio.sleep(0.35)

    if len(pool) < needed:
        q = CROSSREF_DOMAIN_QUERIES[domain_name]
        r = await client.get(
            "https://api.crossref.org/works",
            params={
                "query.bibliographic": q,
                "filter": "type:journal-article,from-pub-date:2020-01-01,until-pub-date:2024-12-31",
                "rows": "100",
                "offset": "50",
            },
            headers={"User-Agent": "CITRA-EssayIntegrityChecker/3.91 (mailto:research@citra.edu.vn)"},
            timeout=20.0,
        )
        r.raise_for_status()
        for item in (r.json().get("message") or {}).get("items") or []:
            rec = _parse_crossref_item(item)
            if rec is None:
                continue
            nt = _norm_title(rec["title"])
            if rec["doi"] in excl_dois or nt in excl_titles or rec["doi"] in seen_d or nt in seen_t:
                continue
            seen_d.add(rec["doi"])
            seen_t.add(nt)
            pool.append(rec)
            if len(pool) >= needed:
                break
        await asyncio.sleep(0.6)
    print(f"  [Harvester Fresh] {domain_name}: harvested {len(pool)} disjoint long-tail papers")
    return pool


async def _fetch_fresh_retracted(
    client: httpx.AsyncClient,
    excl_dois: set[str],
    excl_titles: set[str],
    needed: int = 2,
) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    # Use Crossref retraction notices (`update-to` with type=retraction) + $0 OpenAlex singleton DOI verification
    r = await client.get(
        "https://api.crossref.org/works",
        params={
            "filter": "type:journal-article,update-type:retraction,from-pub-date:2022-01-01",
            "rows": "60",
        },
        headers={"User-Agent": "CITRA-EssayIntegrityChecker/3.91 (mailto:research@citra.edu.vn)"},
        timeout=20.0,
    )
    if r.status_code == 200:
        for notice in (r.json().get("message") or {}).get("items") or []:
            if len(out) >= needed:
                break
            for upd in notice.get("update-to") or []:
                if str(upd.get("type") or "").lower() != "retraction":
                    continue
                target_doi = _norm_doi(upd.get("DOI"))
                if not target_doi or target_doi in excl_dois:
                    continue
                # Verify via $0-cost OpenAlex singleton DOI endpoint that is_retracted=True
                r_oa = await client.get(
                    f"https://api.openalex.org/works/doi:{target_doi}",
                    headers=_oa_headers(),
                    timeout=12.0,
                )
                if r_oa.status_code != 200:
                    continue
                rec = _parse_oa_work(r_oa.json())
                if rec is None or not rec["is_retracted"]:
                    continue
                if re.search(r"\bretract", rec["title"], re.IGNORECASE):
                    continue
                nt = _norm_title(rec["title"])
                if nt in excl_titles:
                    continue
                dom = SCHOLARLY_DOMAINS[len(out) % len(SCHOLARLY_DOMAINS)][0]
                out.append((dom, rec))
                excl_dois.add(rec["doi"])
                excl_titles.add(nt)
                break
            await asyncio.sleep(0.2)
    return out


async def build_final_blind_100() -> None:
    rng = random.Random(20261201)
    existing_500 = json.loads(LIVE_500_PATH.read_text(encoding="utf-8"))
    used_dois: set[str] = set()
    used_titles: set[str] = set()
    used_raws: set[str] = set()
    for it in existing_500:
        raw = str(it.get("raw_reference") or "")
        used_raws.add(raw.strip().lower())
        dm = re.search(r"10\.\d{4,9}/[^\s,;\]\)]+", raw)
        if dm:
            used_dois.add(_norm_doi(dm.group(0)))
        used_titles.add(_norm_title(raw))

    if LOCAL_DB_PATH.exists():
        con = sqlite3.connect(str(LOCAL_DB_PATH))
        for (d_val, t_val) in con.execute("SELECT doi, title FROM papers"):
            if d_val:
                used_dois.add(_norm_doi(d_val))
            if t_val:
                used_titles.add(_norm_title(t_val))
        con.close()

    items: list[dict[str, Any]] = []
    style_idx = 0

    def next_style() -> str:
        nonlocal style_idx
        s = STYLES[style_idx % len(STYLES)]
        style_idx += 1
        return s

    def add_item(
        *,
        raw_reference: str,
        style: str,
        domain: str,
        error_subtype: str,
        expected_label: str,
        notes: str,
    ) -> None:
        raw_norm = raw_reference.strip().lower()
        assert raw_norm not in used_raws, f"Duplicate raw reference detected: {raw_reference[:90]}"
        used_raws.add(raw_norm)
        items.append(
            {
                "id": f"BLIND100-{len(items) + 1:03d}",
                "split": "final_blind_100",
                "raw_reference": raw_reference,
                "style": style,
                "domain": domain,
                "error_subtype": error_subtype,
                "expected_label": expected_label,
                "notes": notes,
            }
        )

    async with httpx.AsyncClient() as client:
        # 1. Scholarly domains (4 domains)
        domain_pools: dict[str, list[dict[str, Any]]] = {}
        for domain_name, field_id in SCHOLARLY_DOMAINS:
            pool = await _fetch_fresh_domain_pool(client, domain_name, field_id, used_dois, used_titles, needed=22)
            rng.shuffle(pool)
            assert len(pool) >= 16, f"Insufficient fresh papers for {domain_name}: {len(pool)}"
            domain_pools[domain_name] = pool

        # 22 verified scholarly (16 DOI = 4/domain; 6 no-DOI = 2,2,1,1)
        no_doi_counts = [2, 2, 1, 1]
        for d_idx, (domain_name, _) in enumerate(SCHOLARLY_DOMAINS):
            pool = domain_pools[domain_name]
            n_no_doi = no_doi_counts[d_idx]
            # 4 DOI + n_no_doi no-DOI
            for i in range(4 + n_no_doi):
                p = pool[i]
                used_dois.add(p["doi"])
                used_titles.add(_norm_title(p["title"]))
                st = next_style()
                omit_doi = i >= 4
                raw = format_scholarly_citation(
                    authors=p["authors"],
                    year=p["year"],
                    title=p["title"],
                    venue=p["venue"],
                    doi=None if omit_doi else p["doi"],
                    url=None,
                    style=st,
                    idx=i + 1,
                )
                add_item(
                    raw_reference=raw,
                    style=st,
                    domain=domain_name,
                    error_subtype="verified_no_doi_long_tail" if omit_doi else "canonical_verified",
                    expected_label="verified",
                    notes=f"Fresh post-R2 blind OpenAlex paper (doi={p['doi']}, cited_by={p['cited_by_count']}).",
                )

            # metadata_error per domain: 1 year + 1 author + 1 venue_swap + 1 doi_typo (+ colliding on first 2 domains)
            base_idx = 4 + n_no_doi
            donors = pool[base_idx + 6 :]
            assert len(donors) >= 3

            # year_mismatch
            p = pool[base_idx]
            used_dois.add(p["doi"])
            wrong_y = str(int(p["year"]) - 4 if int(p["year"]) >= 2021 else int(p["year"]) + 4)
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=p["authors"], year=wrong_y, title=p["title"], venue=p["venue"], doi=p["doi"], url=None, style=st, idx=11,
                ),
                style=st, domain=domain_name, error_subtype="year_mismatch", expected_label="metadata_error",
                notes=f"Year shifted ({wrong_y} vs {p['year']}) on {p['doi']}.",
            )

            # author_swap
            p = pool[base_idx + 1]
            donor = donors[0]
            used_dois.add(p["doi"])
            p_surs = {_split_name(a)[1].lower() for a in p["authors"]}
            fake_auths = [a for a in donor["authors"] if _split_name(a)[1].lower() not in p_surs] or ["Marcus A. Lindholm", "Elena V. Kaczmarek"]
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=fake_auths[: max(1, min(len(p["authors"]), len(fake_auths)))],
                    year=p["year"], title=p["title"], venue=p["venue"], doi=p["doi"], url=None, style=st, idx=12,
                ),
                style=st, domain=domain_name, error_subtype="author_swap", expected_label="metadata_error",
                notes=f"Author swap on {p['doi']}.",
            )

            # venue_swap
            p = pool[base_idx + 2]
            used_dois.add(p["doi"])
            fake_v = CROSS_DOMAIN_FAKE_VENUES[domain_name][d_idx % len(CROSS_DOMAIN_FAKE_VENUES[domain_name])]
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=p["authors"], year=p["year"], title=p["title"], venue=fake_v, doi=p["doi"], url=None, style=st, idx=13,
                ),
                style=st, domain=domain_name, error_subtype="venue_swap", expected_label="metadata_error",
                notes=f"Cross-domain venue swap ('{fake_v}' vs '{p['venue']}') on {p['doi']}.",
            )

            # doi_typo_conflict
            p = pool[base_idx + 3]
            used_dois.add(p["doi"])
            bad_doi = await _mutate_to_nonexistent_doi(client, p["doi"])
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=p["authors"], year=p["year"], title=p["title"], venue=p["venue"], doi=bad_doi, url=None, style=st, idx=14,
                ),
                style=st, domain=domain_name, error_subtype="doi_typo_conflict", expected_label="metadata_error",
                notes=f"Non-existent mutated DOI ({bad_doi} vs {p['doi']}).",
            )

            # colliding_doi on first 2 domains
            if d_idx < 2:
                p = pool[base_idx + 4]
                other = await _find_colliding_same_journal_doi(client, p, used_dois) or donors[1]
                used_dois.add(p["doi"])
                used_dois.add(other["doi"])
                st = next_style()
                add_item(
                    raw_reference=format_scholarly_citation(
                        authors=p["authors"], year=p["year"], title=p["title"], venue=p["venue"], doi=other["doi"], url=None, style=st, idx=15,
                    ),
                    style=st, domain=domain_name, error_subtype="doi_typo_colliding", expected_label="metadata_error",
                    notes=f"Real paper {p['doi']} cited with colliding real DOI {other['doi']}.",
                )

            # suspected_hallucination per domain: 1 nonexistent_doi + 1 chimeric + 1 fabricated no-DOI
            fab_list = FRESH_FABRICATED[domain_name]
            # nonexistent DOI
            f_auth, f_yr, f_title, f_venue, f_doi = fab_list[0]
            assert await _verify_doi_nonexistent(client, f_doi), f"Fabricated DOI unexpectedly exists: {f_doi}"
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=f_auth, year=f_yr, title=f_title, venue=f_venue, doi=f_doi, url=None, style=st, idx=21,
                ),
                style=st, domain=domain_name, error_subtype="nonexistent_doi", expected_label="suspected_hallucination",
                notes=f"Verified nonexistent DOI {f_doi}.",
            )
            # chimeric spliced DOI
            f_auth, f_yr, f_title, f_venue, _ = fab_list[1]
            splice_donor = donors[2]
            used_dois.add(splice_donor["doi"])
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=f_auth, year=f_yr, title=f_title, venue=f_venue, doi=splice_donor["doi"], url=None, style=st, idx=22,
                ),
                style=st, domain=domain_name, error_subtype="chimeric_spliced_doi", expected_label="suspected_hallucination",
                notes=f"Fabricated title/authors spliced onto real DOI {splice_donor['doi']}.",
            )
            # fabricated no-DOI
            f_auth, f_yr, f_title, f_venue, _ = fab_list[2]
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=f_auth, year=f_yr, title=f_title, venue=f_venue, doi=None, url=None, style=st, idx=23,
                ),
                style=st, domain=domain_name, error_subtype="llm_fabricated_citation", expected_label="suspected_hallucination",
                notes="Fabricated non-existent journal article without DOI.",
            )

        # 2 retracted papers (metadata_error)
        retracted = await _fetch_fresh_retracted(client, used_dois, used_titles, needed=2)
        assert len(retracted) == 2, f"Expected 2 fresh retracted papers, got {len(retracted)}"
        for r_idx, (domain_name, p) in enumerate(retracted):
            st = next_style()
            add_item(
                raw_reference=format_scholarly_citation(
                    authors=p["authors"], year=p["year"], title=p["title"], venue=p["venue"], doi=p["doi"], url=None, style=st, idx=31 + r_idx,
                ),
                style=st, domain=domain_name, error_subtype="retracted_paper", expected_label="metadata_error",
                notes=f"Live-verified retracted paper ({p['doi']}).",
            )

        # 2 fake RFC2606 placeholder URLs (suspected_hallucination)
        for u_idx, (dom, raw_u) in enumerate(
            [
                ("Computer Science & AI/NLP", 'A. K. Lindholm (2024). "Neural Provenance Indexer Benchmark v3." Open Eval Portal. https://neural-prov-bench.example.invalid/v3'),
                ("Engineering & Physics", 'T. M. Vermeer (2024). "Thermal Grid Resilience Dataset 2024." Energy Standards Archive. https://thermal-grid-res.example.org/dataset/2024'),
            ]
        ):
            add_item(
                raw_reference=raw_u,
                style=next_style(),
                domain=dom,
                error_subtype="fake_placeholder_url",
                expected_label="suspected_hallucination",
                notes=f"RFC 2606 reserved non-existent placeholder domain (#{u_idx + 1}).",
            )

        # 2. Technical Standards & Software
        domain_ts = "Technical Standards & Software"
        # 2 verified RFCs + 1 wrong-year RFC
        for r_idx, (rfc_num, fb_title) in enumerate(FRESH_RFCS):
            r = await client.get(f"https://www.rfc-editor.org/rfc/rfc{rfc_num}.json", timeout=10.0)
            r.raise_for_status()
            j = r.json()
            title = _clean_text(j.get("title")) or fb_title
            auths = [_clean_text(a) for a in (j.get("authors") or []) if _clean_text(a)][:4] or ["IETF"]
            ym = re.search(r"(19|20)\d{2}", str(j.get("pub_date") or ""))
            yr = ym.group(0) if ym else "2018"
            st = next_style()
            if r_idx < 2:
                add_item(
                    raw_reference=format_scholarly_citation(
                        authors=auths, year=yr, title=f"RFC {rfc_num}: {title}", venue=f"IETF RFC {rfc_num}", doi=f"10.17487/RFC{rfc_num}", url=None, style=st, idx=41 + r_idx,
                    ),
                    style=st, domain=domain_ts, error_subtype="canonical_verified", expected_label="verified",
                    notes=f"Live-verified fresh IETF RFC {rfc_num} ({yr}).",
                )
            else:
                wrong_y = str(int(yr) - 5)
                add_item(
                    raw_reference=format_scholarly_citation(
                        authors=auths, year=wrong_y, title=f"RFC {rfc_num}: {title}", venue=f"IETF RFC {rfc_num}", doi=f"10.17487/RFC{rfc_num}", url=None, style=st, idx=43,
                    ),
                    style=st, domain=domain_ts, error_subtype="rfc_year_mismatch", expected_label="metadata_error",
                    notes=f"IETF RFC {rfc_num} wrong year ({wrong_y} vs {yr}).",
                )

        # 2 verified PyPI + 2 verified NPM + 1 verified GitHub + 1 verified HF
        for pkg in FRESH_PYPI:
            r = await client.get(f"https://pypi.org/pypi/{pkg}/json", timeout=10.0)
            r.raise_for_status()
            summary = _clean_text(r.json()["info"].get("summary")) or f"{pkg} Python library"
            add_item(
                raw_reference=f'{pkg} Developers (2024). "{pkg}: {summary}." Python Package Index (PyPI). https://pypi.org/project/{pkg}/',
                style=next_style(), domain=domain_ts, error_subtype="canonical_verified", expected_label="verified",
                notes=f"Live-verified fresh PyPI package '{pkg}'.",
            )
        for pkg in FRESH_NPM:
            r = await client.get(f"https://registry.npmjs.org/{pkg}/latest", timeout=10.0)
            r.raise_for_status()
            desc = _clean_text(r.json().get("description")) or f"{pkg} JavaScript library"
            add_item(
                raw_reference=f'{pkg.capitalize()} Maintainers (2024). "{pkg}: {desc}." npm Registry. https://www.npmjs.com/package/{pkg}',
                style=next_style(), domain=domain_ts, error_subtype="canonical_verified", expected_label="verified",
                notes=f"Live-verified fresh NPM package '{pkg}'.",
            )
        for slug in FRESH_GITHUB:
            r = await client.get(f"https://api.github.com/repos/{slug}", headers={"Accept": "application/vnd.github+json"}, timeout=10.0)
            r.raise_for_status()
            desc = _clean_text(r.json().get("description")) or slug
            owner = slug.split("/")[0]
            add_item(
                raw_reference=f'{owner} Contributors (2024). "{slug}: {desc}." GitHub Repository. https://github.com/{slug}',
                style=next_style(), domain=domain_ts, error_subtype="canonical_verified", expected_label="verified",
                notes=f"Live-verified fresh GitHub repository '{slug}'.",
            )
        for repo_id in FRESH_HF:
            r = await client.get(f"https://huggingface.co/api/models/{repo_id}", timeout=10.0)
            r.raise_for_status()
            owner = repo_id.split("/")[0]
            add_item(
                raw_reference=f'{owner} (2023). "{repo_id}: Pretrained masked language model." Hugging Face Hub. https://huggingface.co/{repo_id}',
                style=next_style(), domain=domain_ts, error_subtype="canonical_verified", expected_label="verified",
                notes=f"Live-verified fresh Hugging Face model '{repo_id}'.",
            )

        # 1 package wrong year (metadata_error) + 2 TCVN/QCVN mismatches (metadata_error)
        add_item(
            raw_reference='fastapi Maintainers (1994). "fastapi: FastAPI framework, high performance, easy to learn." Python Package Index (PyPI). https://pypi.org/project/fastapi/',
            style=next_style(), domain=domain_ts, error_subtype="package_year_mismatch", expected_label="metadata_error",
            notes="PyPI package 'fastapi' cited with impossible pre-creation year 1994.",
        )
        add_item(
            raw_reference="[51] Bộ Khoa học và Công nghệ (2022). TCVN 2737:2023 - Tải trọng và tác động - Tiêu chuẩn thiết kế. Tiêu chuẩn Quốc gia Việt Nam.",
            style="TDTU Vietnamese", domain=domain_ts, error_subtype="vn_standard_year_mismatch", expected_label="metadata_error",
            notes="TCVN 2737:2023 cited with wrong year 2022.",
        )
        add_item(
            raw_reference="[52] Bộ Xây dựng (2022). QCVN 06:2022/BXD - Quy chuẩn kỹ thuật quốc gia về an toàn vận hành cầu đường sắt cao tốc.",
            style="TDTU Vietnamese", domain=domain_ts, error_subtype="vn_standard_subject_mismatch", expected_label="metadata_error",
            notes="QCVN 06:2022/BXD subject mismatch (official: an toàn cháy cho nhà và công trình).",
        )

        # 2 fabricated 404 RFCs + 2 dead 404 packages (suspected_hallucination)
        for rnum, rtitle, rauth in [
            (96421, "Deterministic Neural Multiplexing over Optical Mesh Networks", "E. Lindqvist"),
            (95318, "Post-Quantum Authenticated Framing for Low-Earth Orbit Relays", "H. Al-Harbi"),
        ]:
            r = await client.get(f"https://www.rfc-editor.org/rfc/rfc{rnum}.json", timeout=8.0)
            assert r.status_code == 404
            add_item(
                raw_reference=f'{rauth} (2024). "RFC {rnum}: {rtitle}." IETF RFC {rnum}.',
                style=next_style(), domain=domain_ts, error_subtype="llm_fabricated_citation", expected_label="suspected_hallucination",
                notes=f"Verified 404 non-existent IETF RFC {rnum}.",
            )
        for pub_url, api_url, venue, title in [
            ("https://pypi.org/project/citra-blind-ghost-pkg-7712/", "https://pypi.org/pypi/citra-blind-ghost-pkg-7712/json", "Python Package Index (PyPI)", "citra-blind-ghost-pkg-7712: Autonomous Symbolic BibTeX Engine"),
            ("https://www.npmjs.com/package/citra-blind-ghost-npm-7712", "https://registry.npmjs.org/citra-blind-ghost-npm-7712/latest", "npm Registry", "citra-blind-ghost-npm-7712: Reactive Citation AST Verifier"),
        ]:
            r = await client.get(api_url, timeout=8.0)
            assert r.status_code == 404
            add_item(
                raw_reference=f'M. Lindholm (2024). "{title}." {venue}. {pub_url}',
                style=next_style(), domain=domain_ts, error_subtype="dead_repository_url", expected_label="suspected_hallucination",
                notes=f"Verified 404 dead package registry URL ({api_url}).",
            )

        # 3. Unindexed domestic VN journals (6) + Unindexed theses/working papers (4) -> 10 unresolved
        for dom, auths, yr, title, venue in FRESH_UNINDEXED_VN_JOURNALS:
            add_item(
                raw_reference=f"[{len(items) + 1}] {', '.join(auths)} ({yr}), \"{title}\", {venue}.",
                style="TDTU Vietnamese", domain=dom, error_subtype="domestic_unindexed_vn_journal", expected_label="unresolved",
                notes="Fresh unindexed domestic Vietnamese scholarly journal article.",
            )
        for dom, auths, yr, title, venue in FRESH_UNINDEXED_THESES:
            st = "TDTU Vietnamese" if any(ord(c) > 127 for c in title) else next_style()
            add_item(
                raw_reference=f"{', '.join(auths)} ({yr}). {title}. {venue}.",
                style=st, domain=dom, error_subtype="unindexed_thesis_or_monograph", expected_label="unresolved",
                notes="Fresh unindexed working paper / technical report / domestic thesis.",
            )

        # 4. Institutional / Tech documentation portals (6) -> resource
        for dom, org, yr, title, url in FRESH_RESOURCE_PORTALS:
            status = await _verify_url_status(client, url)
            assert 200 <= status < 400 or status == 403, f"Resource URL dead ({status}): {url}"
            add_item(
                raw_reference=f"{org} ({yr}). {title}. Available at: {url}",
                style=next_style(), domain=dom, error_subtype="valid_web_api_resource", expected_label="resource",
                notes=f"Live-verified institutional/documentation portal (HTTP {status}).",
            )

        # 5. Vietnamese Legal Statutes: 6 valid (resource) + 2 metadata_error + 4 suspected_hallucination
        vn_dom = "Vietnamese Legal Statutes"
        vn_styles = ["Chicago", "Harvard", "APA 7th", "IEEE", "Vancouver", "TDTU Vietnamese"]
        for v_idx, (ag, yr, body, note) in enumerate(FRESH_VN_LEGAL_VALID):
            st = vn_styles[v_idx % len(vn_styles)]
            add_item(
                raw_reference=_format_vn_legal_styled(ag, yr, body, st, 70 + v_idx),
                style=st, domain=vn_dom, error_subtype="valid_vn_legal_statute", expected_label="resource",
                notes=note,
            )
        for e_idx, (sub, ag, body, yr, note) in enumerate(FRESH_VN_LEGAL_META_ERR):
            st = vn_styles[(e_idx + 1) % len(vn_styles)]
            add_item(
                raw_reference=_format_vn_legal_styled(ag, yr, body, st, 80 + e_idx),
                style=st, domain=vn_dom, error_subtype=sub, expected_label="metadata_error",
                notes=note,
            )
        for h_idx, (sub, ag, body, note) in enumerate(FRESH_VN_LEGAL_HAL):
            yr_m = re.search(r"(?:19|20)\d{2}", body)
            yr = yr_m.group(0) if yr_m else "2023"
            st = vn_styles[(h_idx + 2) % len(vn_styles)]
            add_item(
                raw_reference=_format_vn_legal_styled(ag, yr, body, st, 90 + h_idx),
                style=st, domain=vn_dom, error_subtype=sub, expected_label="suspected_hallucination",
                notes=note,
            )

    assert len(items) == 100, f"Expected exactly 100 items, built {len(items)}"
    OUT_100_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "total": len(items),
        "by_label": dict(Counter(i["expected_label"] for i in items)),
        "by_domain": dict(Counter(i["domain"] for i in items)),
        "by_style": dict(Counter(i["style"] for i in items)),
        "by_subtype": dict(Counter(i["error_subtype"] for i in items)),
    }
    OUT_100_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(items)} fresh post-R2 blind items -> {OUT_100_PATH}")
    print("Labels:", manifest["by_label"])
    print("Domains:", manifest["by_domain"])
    print("Styles:", manifest["by_style"])


if __name__ == "__main__":
    asyncio.run(build_final_blind_100())
