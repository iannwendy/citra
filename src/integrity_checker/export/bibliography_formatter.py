"""1-Click Bibliography Auto-Remediation & Canonical Reference Formatter (Sprint 3.1).

Transforms extracted / verified references (including METADATA_ERROR entries) into
standardized academic bibliography entries using verified canonical metadata from
Semantic Scholar, OpenAlex, Crossref, PubMed, arXiv, and LocalDB.

Supported output formats:
- `apa`: APA 7th Edition
- `ieee`: IEEE Numeric Style
- `tdtu`: Harvard / TDTU Thesis Guideline Style
- `bibtex`: BibTeX (.bib)
- `ris`: Research Information Systems (.ris)
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})[a-z]?\b")
_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\]\)\,;]+", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s\]\)\,;]+", re.IGNORECASE)
_DOI_ORG_URL_RE = re.compile(r"^https?://(?:www\.)?(?:dx\.)?doi\.org/", re.IGNORECASE)
_REGISTRY_CODE_RE = re.compile(
    r"(?:\b\d{1,4}/\d{4}/[A-ZĐƯƠĂÂÊÔa-zđươăâêô0-9\-]+\b"
    r"|\b(?:ISO(?:/IEC)?|IEEE(?:\s+Std)?|NIST(?:\s+SP|\s+FIPS)?|RFC|TCVN|QCVN|WCAG|OWASP)\s*[\d]+(?:[\.\-:][\w]+)*\b)",
    re.IGNORECASE,
)


@dataclass
class RemediatedEntry:
    """Structured canonical remediation output for a single bibliography entry."""

    index: int
    verdict_id: str
    label: str
    remediation_status: str
    is_error: bool
    is_hallucination: bool
    reasoning: str
    source_used: str | None
    original_raw: str
    remediated_text: str
    apa: str
    ieee: str
    tdtu: str
    bibtex: str
    ris: str
    diff_fields: list[str] = field(default_factory=list)
    was_modified: bool = False
    canonical_metadata: dict[str, Any] = field(default_factory=dict)
    display_index: str = ""
    composite_label: str | None = None
    numeric_index: int | None = None
    sub_index: str | None = None
    triggered_rules: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "display_index": self.display_index or self.composite_label or str(self.index),
            "composite_label": self.composite_label,
            "numeric_index": self.numeric_index,
            "sub_index": self.sub_index,
            "verdict_id": self.verdict_id,
            "label": self.label,
            "remediation_status": self.remediation_status,
            "is_error": self.is_error,
            "is_hallucination": self.is_hallucination,
            "triggered_rules": list(self.triggered_rules),
            "reasoning": self.reasoning,
            "source_used": self.source_used,
            "original_raw": self.original_raw,
            "remediated_text": self.remediated_text,
            "apa": self.apa,
            "ieee": self.ieee,
            "tdtu": self.tdtu,
            "bibtex": self.bibtex,
            "ris": self.ris,
            "diff_fields": list(self.diff_fields),
            "was_modified": self.was_modified,
            "canonical_metadata": dict(self.canonical_metadata),
        }


def _strip_leading_ref_prefix(raw_text: str) -> str:
    """Strip leading numeric/composite markers like [14], [14a], 14., and sub-labels (a), b)."""
    s = _clean_text(raw_text)
    s = re.sub(r"^\s*(?:\[\s*\d+[a-z]?\s*\]|\d+[a-z]?[\.\)])\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^\s*(?:\([a-z]\)|[a-z]\))\s*", "", s, flags=re.IGNORECASE)
    return s.strip()


def _clean_text(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    return " ".join(s.split())


def _strip_doi_prefix(val: Any) -> str:
    """Strip leading doi.org URL or 'doi:' prefix while preserving valid DOI characters."""
    d = _clean_text(val)
    if not d:
        return ""
    d = _DOI_ORG_URL_RE.sub("", d).strip()
    if d.lower().startswith("doi:"):
        d = d[4:].strip()
    return d


def _compact_doi_no_hyphens(val: str) -> str:
    """Normalize a DOI for line-break hyphen comparison (strip spaces and dash variants)."""
    return re.sub(r"[\s\-\u00ad\u2010-\u2015\u2212]+", "", val).lower()


def _sync_doi_url(meta: dict[str, Any]) -> None:
    """Synchronize a doi.org/ URL with canonical/repaired DOI without touching non-DOI URLs."""
    clean_doi = _strip_doi_prefix(meta.get("doi"))
    cur_url = _clean_text(meta.get("url"))
    if clean_doi and cur_url and _DOI_ORG_URL_RE.match(cur_url):
        meta["url"] = f"https://doi.org/{clean_doi}"


_SURNAME_PARTICLES = frozenset({
    "van", "von", "de", "del", "della", "der", "den", "la", "le", "di", "da",
    "dos", "das", "du", "des", "bin", "al", "ben", "st", "st.", "ter", "ten",
})

_CONF_PROCEEDINGS_KEYWORDS_RE = re.compile(
    r"\b(?:proceedings|conference|symposium|workshop|colloquium|"
    r"congress|annual\s+meeting|findings\s+of|"
    r"advances\s+in\s+neural\s+information\s+processing\s+systems|ieee/cvf)\b"
    r"|\b(?:proc|conf)\.",
    re.IGNORECASE,
)
_JOURNAL_VENUE_KEYWORDS_RE = re.compile(
    r"\b(?:journal|transactions|trans\.?|letters|magazine|reviews?|annals|"
    r"quarterly|econometrica|nature|science|lancet|plos|bmc|ieee\s+access|"
    r"ieee\s+std|arxiv\s+preprint)\b",
    re.IGNORECASE,
)
_CONF_ACRONYMS_RE = re.compile(
    r"\b(?:ICLR|NeurIPS|NIPS|ICASSP|ACL|EMNLP|NAACL|EACL|COLING|CVPR|ICCV|ECCV|"
    r"ICML|AAAI|IJCAI|KDD|SIGKDD|SIGIR|SIGMOD|VLDB|WWW|CHI|UIST|CCS|NDSS|USENIX|"
    r"OSDI|SOSP|NSDI|SIGCOMM|INFOCOM|MOBICOM|ICSE|FSE|ASE|ISSTA|PLDI|POPL|OOPSLA|"
    r"INTERSPEECH|WACV|BMVC|MICCAI|AISTATS|UAI|COLT|CIKM|WSDM|RecSys|ICDE|PODS|"
    r"STOC|FOCS|SODA|CRYPTO|EUROCRYPT|ISCA|MICRO|HPCA|ASPLOS|DAC|ICRA|IROS|RSS|"
    r"CoRL|ACMMM|IEEE)\b",
    re.IGNORECASE,
)


def _is_conference_proceedings_venue(venue: str) -> bool:
    """Return True when venue names a conference proceedings rather than a journal (@inproceedings)."""
    v = _clean_text(venue)
    if not v:
        return False
    if _CONF_PROCEEDINGS_KEYWORDS_RE.search(v):
        return True
    if _JOURNAL_VENUE_KEYWORDS_RE.search(v):
        return False
    return bool(_CONF_ACRONYMS_RE.search(v))


def _looks_like_surname_part(part: str) -> bool:
    """Return True if a comma-delimited token looks like a surname in 'Last, First, Last2, First2'."""
    s = part.strip(" .")
    if not s or "." in part:
        return False
    tokens = s.split()
    if len(tokens) == 1:
        return bool(re.fullmatch(r"[A-ZÀ-ÝĂÂĐÊÔƠƯ][A-Za-zÀ-ỹ'\u2019\-]+", tokens[0]))
    if 2 <= len(tokens) <= 3:
        # Allow nobiliary particle(s) + surname (e.g., "van der Maaten", "de la Cruz")
        return all(t.lower() in _SURNAME_PARTICLES for t in tokens[:-1]) and bool(
            re.fullmatch(r"[A-ZÀ-ÝĂÂĐÊÔƠƯ][A-Za-zÀ-ỹ'\u2019\-]+", tokens[-1])
        )
    return False


def _looks_like_given_name_part(part: str) -> bool:
    """Return True if a comma-delimited token looks like given name(s) or initials."""
    s = part.strip()
    if not s:
        return False
    tokens = s.split()
    if not (1 <= len(tokens) <= 3):
        return False
    return all(
        bool(re.fullmatch(r"[A-ZÀ-ÝĂÂĐÊÔƠƯ][A-Za-zÀ-ỹ'\u2019\-\.]*", tok))
        for tok in tokens
    )


def _split_raw_authors_str(raw_auth: str) -> list[str]:
    """Split a raw author string into individual author names across APA/IEEE/Vancouver/Chicago styles."""
    s = _clean_text(raw_auth).strip(" .,;")
    if not s:
        return []
    # Strip trailing et al.
    s = re.sub(r"\s*,?\s*(?:et\s+al\.?|và\s+cộng\s+sự|và\s+cs\.?)\s*$", "", s, flags=re.IGNORECASE).strip(" .,;")
    if not s:
        return []
    if _CORPORATE_AUTHOR_RE.search(s):
        return [s]

    # First split on explicit ";" or "&" or "and" or "và"
    chunks = [c.strip(" ,;") for c in re.split(r"\s*(?:;|&\s*|\band\b|\bvà\b)\s*", s) if c.strip(" ,;")]
    authors: list[str] = []
    for chunk in chunks:
        if _CORPORATE_AUTHOR_RE.search(chunk):
            authors.append(chunk)
            continue
        # Case 1: Multiple "Surname, Initials" pairs separated by commas:
        # e.g. "Vaswani, A., Shazeer, N., Parmar, N." or "Devlin, J., Chang, M.-W."
        # Require each initial to end with '.' or a boundary (never match full given names like "Ashish").
        pair_splits = re.split(
            r",\s*(?=[A-ZÀ-ÝĂÂĐÊÔƠƯ][a-zà-ỹA-ZÀ-Ỹ'\u2019\-]+\s*,\s*(?:[A-ZÀ-ÝĂÂĐÊÔƠƯ](?:\.|(?=\s|$|,))[\-\s]*)+(?=$|,))",
            chunk,
        )
        if len(pair_splits) > 1:
            authors.extend(p.strip(" ,") for p in pair_splits if p.strip(" ,"))
            continue
        # Case 1b: Alternating "Last, First, Last2, First2" full-name pairs separated by commas:
        # e.g. "Vaswani, Ashish, Shazeer, Noam, Parmar, Niki" or "Acemoglu, Daron, Robinson, James A."
        comma_parts = [p.strip() for p in chunk.split(",") if p.strip()]
        if (
            len(comma_parts) >= 4
            and len(comma_parts) % 2 == 0
            and all(_looks_like_surname_part(p) for p in comma_parts[0::2])
            and all(_looks_like_given_name_part(p) for p in comma_parts[1::2])
        ):
            for i in range(0, len(comma_parts), 2):
                authors.append(f"{comma_parts[i]}, {comma_parts[i + 1]}")
            continue
        # Case 2: Comma-separated "I. Surname" or "First Surname" or "Surname AB" (no internal comma in each name)
        if len(comma_parts) > 1 and all(
            len(p.split()) >= 2 or re.fullmatch(r"[A-ZÀ-Ý][a-zà-ỹ]+", p) is None
            for p in comma_parts
        ):
            # Ensure it's not a single "Surname, First Middle" (2 parts where 1st is 1-word surname and 2nd is given name)
            if len(comma_parts) == 2 and len(comma_parts[0].split()) == 1 and not re.search(r"\b[A-Z]\.\s+[A-Z]", comma_parts[0]):
                authors.append(chunk)
            else:
                authors.extend(comma_parts)
        else:
            authors.append(chunk)
    return [a for a in authors if a]


def _clean_venue_str(venue: str) -> str:
    """Clean extracted venue string and remove dangling URL/retrieval prefixes."""
    v = _clean_text(venue).strip(" .,;:")
    v = re.sub(r"^(?:in|trong)\s+", "", v, flags=re.IGNORECASE).strip(" .,;:")
    v = re.sub(
        r"(?:[,;.]?\s*)?\b(?:retrieved\s+from|available\s+(?:online\s+)?at:?|truy\s+cập\s+(?:tại|từ|ngày|lần).*|accessed\s+.*)$",
        "",
        v,
        flags=re.IGNORECASE,
    ).strip(" .,;:")
    v = re.sub(r"\s*(?:https?://\S+|doi:\s*\S+).*$", "", v, flags=re.IGNORECASE).strip(" .,;:")
    v = re.sub(r",\s*(?:vol\.|no\.|pp\.|p\.)\s*\d.*$", "", v, flags=re.IGNORECASE).strip(" .,;:")
    if re.fullmatch(r"(?:retrieved(?:\s+from)?|available(?:\s+at)?|online|truy\s+cập|n\.?d\.?)", v, flags=re.IGNORECASE):
        return ""
    return v


def _extract_raw_fallback_metadata(raw_text: str) -> dict[str, Any]:
    """Best-effort extraction from raw reference text when no external candidate matched."""
    cleaned = _clean_text(raw_text)
    # Strip leading [N], [14a], N., and composite sub-labels (a), b)
    cleaned_no_num = _strip_leading_ref_prefix(cleaned)

    from integrity_checker.extraction.patterns.utils import extract_publication_year

    pub_yr, pub_suf = extract_publication_year(cleaned_no_num, prefer_last=True, allow_1800s=True)
    if pub_yr:
        year = pub_yr + (pub_suf or "")
    else:
        year_m = _YEAR_RE.search(cleaned_no_num)
        year = year_m.group(1) if year_m else ""

    doi_m = _DOI_RE.search(cleaned_no_num)
    doi = doi_m.group(0).rstrip(".,;)") if doi_m else ""

    url_m = _URL_RE.search(cleaned_no_num)
    url = url_m.group(0).rstrip(".,;)") if url_m else ""

    # Try Vietnamese legal reference parser first
    try:
        from integrity_checker.extraction.patterns.apa import (
            is_vn_legal_reference,
            parse_vn_legal_reference,
        )

        if is_vn_legal_reference(cleaned_no_num):
            legal_cit = parse_vn_legal_reference(cleaned_no_num)
            if legal_cit:
                authority = _clean_text(legal_cit.venue) or "Quốc hội / Cơ quan ban hành VBQPPL"
                return {
                    "title": _clean_text(legal_cit.title) or cleaned_no_num,
                    "authors": [authority],
                    "year": str(legal_cit.year) if legal_cit.year else year,
                    "venue": "Hệ thống Pháp luật Việt Nam (VBQPPL)",
                    "doi": doi,
                    "url": _clean_text(legal_cit.url) or url,
                }
    except Exception:
        pass

    authors: list[str] = []
    title = ""
    venue = ""

    # Try Author (Year). Title. Venue. (or Vietnamese: Author (Year), “Title”, Venue)
    apa_m = re.match(
        r"^(?P<authors>[^()]{2,180}?)\s*\(\s*(?:19|20)\d{2}[a-z]?(?:,\s*[A-Za-z]+\.?\s*\d{0,2})?\s*\)[.,:]?\s*(?P<rest>.+)$",
        cleaned_no_num,
    )
    if apa_m:
        raw_auth = apa_m.group("authors").strip(" .,;")
        authors = _split_raw_authors_str(raw_auth)
        rest = apa_m.group("rest").strip()
        # Strip trailing Retrieved from / truy cập tại / DOI / URL
        rest = re.sub(
            r"\s*(?:[,;.]?\s*(?:Retrieved\s+from|Available\s+(?:online\s+)?at:?|truy\s+cập\s+(?:tại|từ):?)\s*)?(?:https?://\S+|doi:\s*\S+).*$",
            "",
            rest,
            flags=re.IGNORECASE,
        ).strip()
        # Check if rest starts with a quoted title: “Title”, Venue
        q_rest_m = re.match(r"^[\"\u201c](?P<qt>[^\"\u201d]{4,240})[\"\u201d]\s*[.,;]\s*(?P<qv>.*)$", rest)
        if q_rest_m:
            title = q_rest_m.group("qt").strip(" .,")
            venue = _clean_venue_str(q_rest_m.group("qv"))
        else:
            parts = [p.strip() for p in rest.split(". ") if p.strip()]
            if parts:
                title = parts[0].strip(" .\"“”'")
                if len(parts) > 1:
                    venue = _clean_venue_str(parts[1])
    else:
        # Try quoted title (IEEE, Chicago, MLA)
        q_m = re.search(r"[\"\u201c]([^\"\u201d]{6,220})[\"\u201d]", cleaned_no_num)
        if q_m:
            title = q_m.group(1).strip(" .,")
            prefix = cleaned_no_num[: q_m.start()].strip(" .,;")
            if prefix:
                authors = _split_raw_authors_str(prefix)
            suffix = cleaned_no_num[q_m.end() :].strip(" .,;\"”'")
            if suffix:
                suffix = re.sub(r"^(?:in|trong)\s+", "", suffix, flags=re.IGNORECASE).strip()
                suffix = re.sub(
                    r"\s*(?:,\s*)?(?:vol\.|no\.|pp\.|p\.|\(\s*(?:19|20)\d{2}\s*\)|(?:19|20)\d{2}\b|doi:\s*\S+|https?://\S+).*$",
                    "",
                    suffix,
                    flags=re.IGNORECASE,
                ).strip(" .,;")
                venue = _clean_venue_str(suffix)
        else:
            parts = [p.strip() for p in cleaned_no_num.split(". ") if p.strip()]
            if len(parts) >= 2:
                authors = _split_raw_authors_str(parts[0])
                title = re.sub(r"\s*(?:https?://\S+|doi:\s*\S+).*$", "", parts[1], flags=re.IGNORECASE).strip(" .")
                if len(parts) >= 3:
                    venue = _clean_venue_str(parts[2])
            else:
                no_url_tail = re.sub(r"\s*(?:https?://\S+|doi:\s*\S+).*$", "", cleaned_no_num, flags=re.IGNORECASE).strip(" .,;")
                title = (no_url_tail or cleaned_no_num)[:160]

    # Supplement missing fields from ReferenceListParser if needed
    if not title or not authors:
        try:
            from integrity_checker.extraction.reference_parser import ReferenceListParser

            parsed_cit = ReferenceListParser()._parse_entry(cleaned_no_num, order_index=1, page_num=1)
            if parsed_cit:
                if parsed_cit.title and (not title or not authors):
                    title = _strip_leading_ref_prefix(_clean_text(parsed_cit.title)).strip(" .\"“”'")
                if not authors and parsed_cit.authors:
                    authors = [
                        _strip_leading_ref_prefix(a)
                        for a in _normalize_author_list(parsed_cit.authors)
                        if _strip_leading_ref_prefix(a)
                    ]
                if not venue and parsed_cit.venue:
                    venue = _clean_venue_str(parsed_cit.venue)
        except Exception:
            pass

    return {
        "title": title,
        "authors": authors,
        "year": str(year) if year else "",
        "venue": venue,
        "doi": doi,
        "url": url,
    }


_parse_raw_citation_fallback = _extract_raw_fallback_metadata


def _capitalize_surname(s: str) -> str:
    s_clean = s.strip()
    if not s_clean:
        return s_clean
    if s_clean[0].islower() and not s_clean.startswith(("van ", "de ", "der ", "von ", "le ", "la ")):
        return s_clean[0].upper() + s_clean[1:]
    return s_clean


def _normalize_author_list(raw_authors: Any) -> list[str]:
    if not raw_authors:
        return []
    if isinstance(raw_authors, str):
        items = _split_raw_authors_str(raw_authors)
    elif isinstance(raw_authors, list):
        items = []
        for item in raw_authors:
            if isinstance(item, dict):
                last = _capitalize_surname(_clean_text(item.get("last_name") or ""))
                first = _clean_text(item.get("first_name") or item.get("initials") or "").rstrip(".")
                if last and first:
                    name = f"{last}, {first}."
                else:
                    name = item.get("name") or item.get("raw") or last or ""
                if name:
                    items.append(re.sub(r"\.{2,}", ".", str(name).strip()))
            elif hasattr(item, "raw") or hasattr(item, "last_name"):
                raw_attr = _clean_text(getattr(item, "raw", "") or "")
                last = _capitalize_surname(_clean_text(getattr(item, "last_name", "") or ""))
                first = _clean_text(getattr(item, "first_name", "") or getattr(item, "initials", "") or "").rstrip(".")
                if raw_attr and not raw_attr.islower():
                    name = raw_attr
                elif last and first:
                    name = f"{last}, {first}."
                else:
                    name = raw_attr or last
                if name:
                    items.append(re.sub(r"\.{2,}", ".", str(name).strip()))
            elif item:
                item_str = re.sub(r"\.{2,}", ".", str(item).strip())
                if (
                    item_str
                    and not _CORPORATE_AUTHOR_RE.search(item_str)
                    and (
                        ";" in item_str
                        or item_str.count(",") >= 2
                        or bool(re.search(r"\s+(?:and|&|và)\s+", item_str, re.IGNORECASE))
                    )
                ):
                    items.extend(_split_raw_authors_str(item_str))
                elif item_str:
                    items.append(item_str)
    else:
        return []
    return [a for a in items if a]


_CORPORATE_AUTHOR_RE = re.compile(
    r"(?:\b(?:quốc\s+hội|chính\s+phủ|thủ\s+tướng(?:\s+chính\s+phủ)?|"
    r"bộ\s+[\wÀ-ỹ]+|ủy\s+ban|uỷ\s+ban|tòa\s+án|toà\s+án|"
    r"viện\s+kiểm\s+sát|viện\s+hàn\s+lâm|viện\s+nghiên\s+cứu|ngân\s+hàng\s+nhà\s+nước|"
    r"tổng\s+cục|trường\s+đại\s+học|đại\s+học|học\s+viện|trung\s+tâm|ban\s+chấp\s+hành|đảng\s+cộng\s+sản|"
    r"hiệp\s+hội|liên\s+đoàn|tập\s+đoàn|công\s+ty|nhà\s+xuất\s+bản|"
    r"world\s+health\s+organization|united\s+nations|european\s+commission|world\s+bank|"
    r"ministry\s+of|national\s+institute|university|institute|institution|foundation|"
    r"association|organization|organisation|society|council|commission|committee|"
    r"department\s+of|agency|bureau|laboratory|labs|archive|consortium|corporation|"
    r"federation|press|library|crossref|openalex|unesco|unicef|oecd|asean|ieee|acm)\b)",
    re.IGNORECASE,
)


def _split_surname_initials(author_str: str) -> tuple[str, str]:
    """Return (Surname, Initials_With_Dots) for a single author string."""
    s = _clean_text(author_str).strip(".,;")
    if not s:
        return ("Unknown", "")
    if _CORPORATE_AUTHOR_RE.search(s):
        return (s, "")
    if "," in s:
        parts = [p.strip() for p in s.split(",", 1)]
        surname = _capitalize_surname(parts[0])
        given = parts[1] if len(parts) > 1 else ""
    else:
        tokens = s.split()
        if len(tokens) == 1:
            return (_capitalize_surname(tokens[0]), "")
        # Check if trailing token is uppercase initials like "Ackerman JD"
        if re.fullmatch(r"[A-Z]{1,3}", tokens[-1]) and len(tokens[0]) > 1:
            surname = _capitalize_surname(" ".join(tokens[:-1]))
            given = " ".join(list(tokens[-1]))
        else:
            surname = _capitalize_surname(tokens[-1])
            given = " ".join(tokens[:-1])

    initials: list[str] = []
    for tok in re.split(r"[\s.]+", given):
        tok = tok.strip()
        if tok and tok[0].isalpha():
            initials.append(f"{tok[0].upper()}.")
    return (surname, " ".join(initials))


def _format_authors_apa(authors: list[str]) -> str:
    if not authors:
        return "Anonymous"
    formatted: list[str] = []
    for a in authors[:20]:
        surname, inits = _split_surname_initials(a)
        formatted.append(f"{surname}, {inits}".strip(", "))
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]}, & {formatted[1]}"
    return ", ".join(formatted[:-1]) + f", & {formatted[-1]}"


def _format_authors_ieee(authors: list[str]) -> str:
    if not authors:
        return "Anonymous"
    if len(authors) > 6:
        surname, inits = _split_surname_initials(authors[0])
        first = f"{inits} {surname}".strip()
        return f"{first} et al."
    formatted: list[str] = []
    for a in authors:
        surname, inits = _split_surname_initials(a)
        formatted.append(f"{inits} {surname}".strip())
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return ", ".join(formatted[:-1]) + f", and {formatted[-1]}"


def _format_authors_tdtu(authors: list[str]) -> str:
    if not authors:
        return "Anonymous"
    formatted: list[str] = []
    for a in authors[:6]:
        surname, inits = _split_surname_initials(a)
        formatted.append(f"{surname}, {inits}".strip(", "))
    if len(authors) > 6:
        return f"{formatted[0]} et al."
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return ", ".join(formatted[:-1]) + f" and {formatted[-1]}"


def _make_bibtex_key(authors: list[str], year: str, title: str, index: int | str) -> str:
    surname = "ref"
    if authors:
        s, _ = _split_surname_initials(authors[0])
        s_ascii = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
        s_clean = re.sub(r"[^a-zA-Z0-9]", "", s_ascii).lower()
        if s_clean:
            surname = s_clean[:18]
    yr = year if year and year.isdigit() else "nd"
    first_word = "work"
    for w in re.findall(r"[A-Za-zÀ-ỹ]{4,}", title or ""):
        w_ascii = unicodedata.normalize("NFKD", w).encode("ascii", "ignore").decode("ascii")
        w_clean = re.sub(r"[^a-zA-Z0-9]", "", w_ascii).lower()
        if len(w_clean) >= 4 and w_clean not in {"with", "from", "that", "this", "using", "based", "study", "analysis"}:
            first_word = w_clean
            break
    idx_clean = re.sub(r"[^a-zA-Z0-9]", "", str(index)) or "1"
    return f"{surname}{yr}{first_word}{idx_clean}"


def format_ieee(
    meta: dict[str, Any],
    display_index: str | int,
) -> str:
    """Format canonical metadata as an IEEE entry using [display_index] (e.g., [14a])."""
    title = _clean_text(meta.get("title")) or "Untitled Source"
    authors = _normalize_author_list(meta.get("authors"))
    year = _clean_text(meta.get("year")) or "n.d."
    venue = _clean_venue_str(meta.get("venue") or "")
    doi = _strip_doi_prefix(meta.get("doi"))
    url = _clean_text(meta.get("url"))

    ieee_authors = _format_authors_ieee(authors)
    ieee_parts = [f"[{display_index}] {ieee_authors}, \"{title.rstrip('.')},\""]
    if venue:
        ieee_parts.append(f"{venue.rstrip('.')},")
    ieee_parts.append(f"{year}.")
    if doi:
        ieee_parts[-1] = f"{year}, doi: {doi}."
    elif url:
        ieee_parts.append(f"[Online]. Available: {url}")
    return " ".join(ieee_parts)


def _sanitize_bibtex_value(val: str, *, escape_percent: bool = True) -> str:
    """Escape unescaped '%' (when escape_percent=True) and strip/balance unmatched '{' / '}'."""
    if not val:
        return ""
    escaped = re.sub(r"(?<!\\)%", r"\%", val) if escape_percent else val
    # Keep balanced {...} pairs intact while stripping unmatched '{' or '}'
    chars = list(escaped)
    open_indices: list[int] = []
    drop_indices: set[int] = set()
    for idx, ch in enumerate(chars):
        if ch == "{" and (idx == 0 or chars[idx - 1] != "\\"):
            open_indices.append(idx)
        elif ch == "}" and (idx == 0 or chars[idx - 1] != "\\"):
            if open_indices:
                open_indices.pop()
            else:
                drop_indices.add(idx)
    drop_indices.update(open_indices)
    if not drop_indices:
        return escaped
    return "".join(ch for idx, ch in enumerate(chars) if idx not in drop_indices)


def format_canonical_entry(
    meta: dict[str, Any],
    index: int,
    style: str = "apa",
    display_index: str | int | None = None,
) -> dict[str, str]:
    """Render a canonical metadata dictionary into APA, IEEE, TDTU, BibTeX, and RIS."""
    disp = str(display_index) if display_index else str(index)
    title = _clean_text(meta.get("title")) or "Untitled Source"
    authors = _normalize_author_list(meta.get("authors"))
    year = _clean_text(meta.get("year")) or "n.d."
    venue = _clean_venue_str(meta.get("venue") or "")
    doi = _strip_doi_prefix(meta.get("doi"))
    url = _clean_text(meta.get("url"))

    # 1. APA 7th
    apa_authors = _format_authors_apa(authors)
    apa_parts = [f"{apa_authors} ({year}). {title.rstrip('.')}."]
    if venue:
        apa_parts.append(f"{venue.rstrip('.')}.")
    if doi:
        apa_parts.append(f"https://doi.org/{doi}")
    elif url:
        apa_parts.append(url)
    apa_str = " ".join(apa_parts)

    # 2. IEEE (uses [display_index], e.g. [14a], [14b], [15])
    ieee_str = format_ieee(meta, display_index=disp)

    # 3. Harvard / TDTU Standard
    tdtu_authors = _format_authors_tdtu(authors)
    tdtu_parts = [f"{tdtu_authors} ({year}), '{title.rstrip('.')}'"]
    if venue:
        tdtu_parts.append(venue.rstrip("."))
    if doi:
        tdtu_parts.append(f"DOI: {doi}")
    elif url:
        tdtu_parts.append(f"URL: {url}")
    tdtu_str = ", ".join(tdtu_parts) + "."

    # 4. BibTeX
    bib_key = _make_bibtex_key(authors, year, title, disp)
    if authors:
        bib_author_items: list[str] = []
        for a in authors:
            if _CORPORATE_AUTHOR_RE.search(a):
                bib_author_items.append(f"{{{a}}}")
            elif "," in a:
                s_part, g_part = a.split(",", 1)
                bib_author_items.append(f"{_capitalize_surname(s_part.strip())}, {g_part.strip()}")
            else:
                parts = a.split()
                if parts:
                    parts[-1] = _capitalize_surname(parts[-1])
                bib_author_items.append(" ".join(parts))
        bib_authors = " and ".join(bib_author_items)
    else:
        bib_authors = "Anonymous"
    is_conf_venue = _is_conference_proceedings_venue(venue)
    bib_entry_type = "inproceedings" if is_conf_venue else "article"
    bib_venue_field = "booktitle" if is_conf_venue else "journal"
    bib_lines = [
        f"@{bib_entry_type}{{{bib_key},",
        f"  author = {{{_sanitize_bibtex_value(bib_authors)}}},",
        f"  title = {{{_sanitize_bibtex_value(title)}}},",
    ]
    if venue:
        bib_lines.append(f"  {bib_venue_field} = {{{_sanitize_bibtex_value(venue)}}},")
    if year and year != "n.d.":
        bib_lines.append(f"  year = {{{_sanitize_bibtex_value(year)}}},")
    if doi:
        bib_lines.append(f"  doi = {{{_sanitize_bibtex_value(doi, escape_percent=False)}}},")
    if url:
        bib_lines.append(f"  url = {{{_sanitize_bibtex_value(url, escape_percent=False)}}},")
    bib_lines.append("}")
    bibtex_str = "\n".join(bib_lines)

    # 5. RIS
    ris_lines = [
        "TY  - JOUR",
        f"TI  - {title}",
    ]
    for a in (authors or ["Anonymous"]):
        surname, inits = _split_surname_initials(a)
        ris_lines.append(f"AU  - {surname}, {inits}".strip(", "))
    if year and year != "n.d.":
        ris_lines.append(f"PY  - {year}")
    if venue:
        ris_lines.append(f"JO  - {venue}")
    if doi:
        ris_lines.append(f"DO  - {doi}")
    if url:
        ris_lines.append(f"UR  - {url}")
    ris_lines.append("ER  - ")
    ris_str = "\n".join(ris_lines)

    by_style = {
        "apa": apa_str,
        "ieee": ieee_str,
        "tdtu": tdtu_str,
        "bibtex": bibtex_str,
        "ris": ris_str,
    }
    selected = by_style.get(style.lower(), apa_str)
    return {
        "remediated_text": selected,
        "apa": apa_str,
        "ieee": ieee_str,
        "tdtu": tdtu_str,
        "bibtex": bibtex_str,
        "ris": ris_str,
    }


def _parse_list_field(raw_val: Any) -> list[str]:
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return [str(f).strip() for f in raw_val if str(f).strip()]
    if isinstance(raw_val, str):
        s_raw = raw_val.strip()
        if not s_raw:
            return []
        if s_raw.startswith("["):
            try:
                parsed = json.loads(s_raw)
                if isinstance(parsed, list):
                    return [str(f).strip() for f in parsed if str(f).strip()]
            except (json.JSONDecodeError, TypeError):
                return []
        return [f.strip() for f in s_raw.split(",") if f.strip()]
    return []


def _surname_tokens(authors: list[str], raw_fallback: str = "") -> set[str]:
    out: set[str] = set()
    for a in authors:
        surname, _ = _split_surname_initials(a)
        s_norm = unicodedata.normalize("NFKD", surname).encode("ascii", "ignore").decode("ascii")
        s_clean = re.sub(r"[^a-z0-9]", "", s_norm.lower())
        if len(s_clean) >= 2 and s_clean != "unknown":
            out.add(s_clean)
    if not out and raw_fallback:
        for tok in re.findall(r"[A-Za-zÀ-ỹ]{3,}", raw_fallback[:80]):
            t_norm = unicodedata.normalize("NFKD", tok).encode("ascii", "ignore").decode("ascii").lower()
            if len(t_norm) >= 3:
                out.add(t_norm)
    return out


def _has_exact_registry_code_match(
    raw_text: str,
    cand_title: str,
    best: dict[str, Any],
) -> bool:
    explicit_code = _clean_text(best.get("code") or best.get("standard_code") or best.get("statute_code") or "")
    if explicit_code and explicit_code.lower() in raw_text.lower():
        return True
    raw_codes = {re.sub(r"\s+", "", m.group(0)).lower() for m in _REGISTRY_CODE_RE.finditer(raw_text)}
    cand_codes = {re.sub(r"\s+", "", m.group(0)).lower() for m in _REGISTRY_CODE_RE.finditer(cand_title)}
    return bool(raw_codes and cand_codes and (raw_codes & cand_codes))


def _infer_tech_standard_org(cand_title: str, cand_venue: str) -> str:
    combined = f"{cand_title} {cand_venue}".upper()
    for prefix, org in (
        ("ISO/IEC", "ISO/IEC"),
        ("ISO ", "International Organization for Standardization (ISO)"),
        ("IEEE", "IEEE"),
        ("NIST", "National Institute of Standards and Technology (NIST)"),
        ("RFC", "Internet Engineering Task Force (IETF)"),
        ("W3C", "World Wide Web Consortium (W3C)"),
        ("WCAG", "World Wide Web Consortium (W3C)"),
        ("OWASP", "OWASP Foundation"),
        ("TCVN", "Bộ Khoa học và Công nghệ"),
        ("QCVN", "Bộ Thông tin và Truyền thông"),
    ):
        if prefix in combined:
            return org
    return "Standards Organization"


def _apply_preserved_raw_strings(
    rendered: dict[str, str],
    *,
    raw_preserved: str,
    raw_text: str,
    display_index: str,
    normalized_style: str,
    note_tag: str,
) -> None:
    rendered["apa"] = raw_preserved
    rendered["tdtu"] = raw_preserved
    rendered["ieee"] = f"[{display_index}] {raw_preserved}"
    rendered["bibtex"] = f"% [{note_tag}]\n% Original: {raw_text}"
    rendered["ris"] = f"TY  - GEN\nTI  - {raw_preserved}\nN1  - [{note_tag}]\nER  - "
    rendered["remediated_text"] = rendered.get(normalized_style, raw_preserved)


def remediate_verdicts(
    verdicts: list[Any],
    style: str = "apa",
    citations: list[Any] | None = None,
) -> list[RemediatedEntry]:
    """Produce structured RemediatedEntry objects for a list of verdicts."""
    normalized_style = (style or "apa").strip().lower()
    if normalized_style not in {"apa", "ieee", "tdtu", "bibtex", "ris"}:
        normalized_style = "apa"

    cit_by_raw: dict[str, Any] = {}
    if citations:
        for c in citations:
            c_raw = _clean_text(getattr(c, "raw_text", "") if not isinstance(c, dict) else c.get("raw_text", ""))
            if c_raw and c_raw not in cit_by_raw:
                cit_by_raw[c_raw] = c

    entries: list[RemediatedEntry] = []
    logical_num_counter = 0
    prev_composite_num: int | None = None

    for idx, v in enumerate(verdicts, start=1):
        raw_text = _clean_text(getattr(v, "citation_raw", "") if not isinstance(v, dict) else v.get("citation_raw", ""))
        raw_label = _clean_text(getattr(v, "label", "") if not isinstance(v, dict) else v.get("label", "")).lower()
        label = "unresolved" if raw_label in ("", "unverified") else raw_label
        verdict_id = getattr(v, "id", idx) if not isinstance(v, dict) else v.get("citation_id", f"v{idx}")
        reasoning = _clean_text(getattr(v, "reasoning", "") if not isinstance(v, dict) else v.get("reasoning", ""))

        mismatched_raw = (
            getattr(v, "mismatched_fields", "")
            if not isinstance(v, dict)
            else v.get("mismatched_fields", [])
        )
        mismatched_fields = _parse_list_field(mismatched_raw)

        rules_raw = (
            getattr(v, "triggered_rules", "")
            if not isinstance(v, dict)
            else v.get("triggered_rules", [])
        )
        triggered_rules = _parse_list_field(rules_raw)

        features_dict: dict[str, Any] = {}
        if isinstance(v, dict):
            raw_v_feat = v.get("features")
            features_dict = raw_v_feat if isinstance(raw_v_feat, dict) else {}
            matched_sources = v.get("matched_sources") or features_dict.get("matched_sources") or []
            raw_v_html = v.get("html_meta")
            html_meta = raw_v_html if isinstance(raw_v_html, dict) else features_dict.get("html_meta")
        else:
            raw_feat = getattr(v, "features", None)
            if raw_feat is None:
                raw_feat = getattr(v, "features_json", None)
            if isinstance(raw_feat, dict):
                features_dict = dict(raw_feat)
            else:
                try:
                    features_dict = json.loads(raw_feat or "{}")
                except (json.JSONDecodeError, TypeError):
                    features_dict = {}
            matched_sources = features_dict.get("matched_sources", [])
            html_meta = features_dict.get("html_meta") if isinstance(features_dict.get("html_meta"), dict) else None

        matched_cit = cit_by_raw.get(raw_text)

        # Resolve composite_label / numeric_index / sub_index
        num_idx: int | None = None
        sub_idx: str | None = None
        comp_lbl: str | None = None
        for src_obj in (
            v if isinstance(v, dict) else None,
            features_dict,
            matched_cit if isinstance(matched_cit, dict) else None,
        ):
            if isinstance(src_obj, dict):
                if num_idx is None and src_obj.get("numeric_index") is not None:
                    try:
                        num_idx = int(src_obj["numeric_index"])
                    except (ValueError, TypeError):
                        pass
                if sub_idx is None and src_obj.get("sub_index"):
                    sub_idx = str(src_obj["sub_index"]).strip()
                if comp_lbl is None and src_obj.get("composite_label"):
                    comp_lbl = str(src_obj["composite_label"]).strip()
        if not isinstance(v, dict):
            if num_idx is None and getattr(v, "numeric_index", None) is not None:
                num_idx = int(v.numeric_index)
            if sub_idx is None and getattr(v, "sub_index", None):
                sub_idx = str(v.sub_index).strip()
            if comp_lbl is None and getattr(v, "composite_label", None):
                comp_lbl = str(v.composite_label).strip()
        if matched_cit is not None and not isinstance(matched_cit, dict):
            if num_idx is None and getattr(matched_cit, "numeric_index", None) is not None:
                num_idx = int(matched_cit.numeric_index)
            if sub_idx is None and getattr(matched_cit, "sub_index", None):
                sub_idx = str(matched_cit.sub_index).strip()
            if comp_lbl is None and getattr(matched_cit, "composite_label", None):
                comp_lbl = str(matched_cit.composite_label).strip()

        if comp_lbl is None:
            m_bracket_sub = re.match(r"^\s*\[\s*(\d+)\s*([a-z])\s*\]", raw_text, flags=re.IGNORECASE)
            if m_bracket_sub:
                num_idx = num_idx if num_idx is not None else int(m_bracket_sub.group(1))
                sub_idx = sub_idx or m_bracket_sub.group(2).lower()
                comp_lbl = f"{num_idx}{sub_idx}"
            else:
                m_bracket_paren = re.match(
                    r"^\s*\[\s*(\d+)\s*\]\s*\(([a-z])\)",
                    raw_text,
                    flags=re.IGNORECASE,
                )
                if m_bracket_paren:
                    num_idx = num_idx if num_idx is not None else int(m_bracket_paren.group(1))
                    sub_idx = sub_idx or m_bracket_paren.group(2).lower()
                    comp_lbl = f"{num_idx}{sub_idx}"
        if comp_lbl is None and num_idx is not None and sub_idx:
            comp_lbl = f"{num_idx}{sub_idx}"
        if comp_lbl and (num_idx is None or sub_idx is None):
            m_cl = re.fullmatch(r"(\d+)([a-z])", comp_lbl, flags=re.IGNORECASE)
            if m_cl:
                if num_idx is None:
                    num_idx = int(m_cl.group(1))
                if sub_idx is None:
                    sub_idx = m_cl.group(2).lower()

        if comp_lbl:
            if num_idx is not None:
                if prev_composite_num != num_idx:
                    logical_num_counter = num_idx
                    prev_composite_num = num_idx
            else:
                logical_num_counter += 1
            display_index = comp_lbl
        elif num_idx is not None:
            logical_num_counter = num_idx
            prev_composite_num = None
            display_index = str(num_idx)
        else:
            logical_num_counter += 1
            prev_composite_num = None
            display_index = str(logical_num_counter)

        fallback_meta = _extract_raw_fallback_metadata(raw_text)
        c_doi = ""
        c_url = ""
        if matched_cit is not None:
            c_title = _clean_text(getattr(matched_cit, "title", "") if not isinstance(matched_cit, dict) else matched_cit.get("title", ""))
            c_authors_raw = getattr(matched_cit, "authors", None) if not isinstance(matched_cit, dict) else matched_cit.get("authors")
            if isinstance(c_authors_raw, str) and c_authors_raw.strip().startswith("["):
                try:
                    c_authors_raw = json.loads(c_authors_raw)
                except (json.JSONDecodeError, TypeError):
                    pass
            c_authors = [
                _strip_leading_ref_prefix(a)
                for a in _normalize_author_list(c_authors_raw)
                if _strip_leading_ref_prefix(a)
            ]
            c_year = _clean_text(getattr(matched_cit, "year", "") if not isinstance(matched_cit, dict) else matched_cit.get("year", ""))
            c_venue = _clean_venue_str(getattr(matched_cit, "venue", "") if not isinstance(matched_cit, dict) else matched_cit.get("venue", ""))
            c_doi = _clean_text(getattr(matched_cit, "doi", "") if not isinstance(matched_cit, dict) else matched_cit.get("doi", ""))
            c_url = _clean_text(getattr(matched_cit, "url", "") if not isinstance(matched_cit, dict) else matched_cit.get("url", ""))
            if c_authors and not fallback_meta["authors"]:
                fallback_meta["authors"] = c_authors
            if c_title and (not fallback_meta["title"] or len(c_title) < len(fallback_meta["title"])):
                fallback_meta["title"] = _strip_leading_ref_prefix(c_title)
            if c_year and not fallback_meta["year"]:
                fallback_meta["year"] = c_year
            if c_venue and not fallback_meta["venue"]:
                fallback_meta["venue"] = c_venue

        raw_feat_lbr = features_dict.get("doi_linebreak_repaired", False)
        raw_cit_lbr = (
            (
                matched_cit.get("doi_linebreak_repaired", False)
                if isinstance(matched_cit, dict)
                else getattr(matched_cit, "doi_linebreak_repaired", False)
            )
            if matched_cit is not None
            else False
        )
        is_doi_lbr = (
            (isinstance(raw_feat_lbr, (bool, int)) and bool(raw_feat_lbr))
            or (isinstance(raw_cit_lbr, (bool, int)) and bool(raw_cit_lbr))
        )
        v_cited_doi = _clean_text(
            v.get("cited_doi", "") if isinstance(v, dict) else getattr(v, "cited_doi", "")
        )
        v_cited_url = _clean_text(
            v.get("cited_url", "") if isinstance(v, dict) else getattr(v, "cited_url", "")
        )
        feat_cited_doi = _clean_text(features_dict.get("cited_doi"))
        feat_cited_url = _clean_text(
            features_dict.get("cited_url")
            or (features_dict.get("checked_url") if is_doi_lbr else "")
        )
        effective_cited_url = c_url or v_cited_url or feat_cited_url
        effective_cited_doi = _strip_doi_prefix(c_doi or v_cited_doi or feat_cited_doi)
        if (
            not effective_cited_doi
            and is_doi_lbr
            and effective_cited_url
            and _DOI_ORG_URL_RE.match(effective_cited_url)
        ):
            derived_doi = _strip_doi_prefix(effective_cited_url)
            if derived_doi.lower().startswith("10."):
                effective_cited_doi = derived_doi

        if effective_cited_doi and (not fallback_meta["doi"] or is_doi_lbr):
            fallback_meta["doi"] = effective_cited_doi
        if effective_cited_url and (
            not fallback_meta["url"]
            or (is_doi_lbr and bool(_DOI_ORG_URL_RE.match(fallback_meta["url"])))
        ):
            fallback_meta["url"] = effective_cited_url
        if is_doi_lbr and fallback_meta["doi"]:
            _sync_doi_url(fallback_meta)

        canonical_meta = dict(fallback_meta)
        diff_fields: list[str] = list(mismatched_fields)
        source_used: str | None = None

        is_hallucination = label == "suspected_hallucination"
        is_metadata_error = label == "metadata_error"
        is_error = is_hallucination or is_metadata_error

        exclude_web_html = (
            label == "metadata_error"
            or "R-URL-CONTENT-MISMATCH" in triggered_rules
            or bool((html_meta or {}).get("is_soft_404"))
        )

        found_candidates: list[dict[str, Any]] = []
        for s in matched_sources:
            if not (isinstance(s, dict) and s.get("found", True) is not False and s.get("title")):
                continue
            cand_src = str(s.get("source_name") or s.get("source") or "").strip().lower()
            cand_soft_404 = bool(
                s.get("is_soft_404")
                or (isinstance(s.get("html_meta"), dict) and s["html_meta"].get("is_soft_404"))
            )
            if cand_src in ("web_html_meta", "wayback_html_meta") and (exclude_web_html or cand_soft_404):
                continue
            found_candidates.append(s)

        if found_candidates and label in ("verified", "metadata_error"):
            def _remediation_cand_rank(s: dict[str, Any]) -> tuple[int, float]:
                c_doi = _clean_text(s.get("doi")).lower()
                c_venue = _clean_text(s.get("venue")).lower()
                is_review = (
                    c_doi.startswith("10.5860/choice")
                    or "choice reviews" in c_venue
                    or "book review" in c_venue
                )
                return (0 if is_review else 1, float(s.get("score") or s.get("confidence") or 0.0))

            best = max(found_candidates, key=_remediation_cand_rank)
            best_score = float(best.get("score") or best.get("confidence") or 0.0)
            best_source = str(best.get("source_name") or best.get("source") or "scholarly_db").strip()
            best_source_low = best_source.lower()
            feat_title_sim = float(features_dict.get("title_sim_fuzzy") or 0.0)
            cand_doi_raw = _clean_text(best.get("doi"))
            cand_title_raw = _clean_text(best.get("title"))

            direct_t_sim = (
                fuzz.token_set_ratio(fallback_meta["title"].lower(), cand_title_raw.lower()) / 100.0
                if (fallback_meta["title"] and cand_title_raw)
                else 0.0
            )
            t_sim = max(feat_title_sim, direct_t_sim)

            t1_words = {
                w for w in re.findall(r"[a-zA-ZÀ-ỹ0-9]{3,}", fallback_meta["title"].lower())
                if w not in {"the", "and", "for", "with", "from", "into", "của", "trong", "các", "với"}
            }
            t2_words = {
                w for w in re.findall(r"[a-zA-ZÀ-ỹ0-9]{3,}", cand_title_raw.lower())
                if w not in {"the", "and", "for", "with", "from", "into", "của", "trong", "các", "với"}
            }
            token_overlap = (
                len(t1_words & t2_words) / max(1, min(len(t1_words), len(t2_words)))
                if (t1_words and t2_words)
                else 0.0
            )

            cited_doi_cmp = (
                effective_cited_doi
                if (is_doi_lbr and effective_cited_doi)
                else _strip_doi_prefix(fallback_meta["doi"])
            )
            cand_doi_cmp = _strip_doi_prefix(cand_doi_raw)
            doi_matches = bool(
                cited_doi_cmp
                and cand_doi_cmp
                and cited_doi_cmp.lower() == cand_doi_cmp.lower()
            )
            if (
                not doi_matches
                and is_doi_lbr
                and bool(features_dict.get("doi_exact_match"))
                and cand_doi_cmp
            ):
                raw_doi_ref = _strip_doi_prefix(
                    features_dict.get("raw_extracted_doi") or fallback_meta["doi"]
                )
                if raw_doi_ref and (
                    _compact_doi_no_hyphens(raw_doi_ref)
                    == _compact_doi_no_hyphens(cand_doi_cmp)
                ):
                    doi_matches = True
            exact_code_match = _has_exact_registry_code_match(raw_text, cand_title_raw, best)

            # Author & year agreement for cross-lingual title healing
            cand_authors_norm = _normalize_author_list(best.get("authors"))
            s1_auth = _surname_tokens(fallback_meta["authors"], raw_text)
            s2_auth = _surname_tokens(cand_authors_norm)
            direct_a_sim = (
                len(s1_auth & s2_auth) / max(1, min(len(s1_auth), len(s2_auth)))
                if (s1_auth and s2_auth)
                else 0.0
            )
            a_sim = max(
                float(features_dict.get("author_jaccard") or features_dict.get("author_sim") or 0.0),
                direct_a_sim,
            )

            cand_year_str = _clean_text(best.get("year"))
            y_match = float(features_dict.get("y_match") or 0.0)
            if fallback_meta["year"] and cand_year_str:
                try:
                    yd = abs(int(str(fallback_meta["year"])[:4]) - int(cand_year_str[:4]))
                    y_match = max(y_match, 1.0 if yd == 0 else (0.5 if yd == 1 else 0.0))
                except ValueError:
                    pass
            elif "year_distance" in features_dict and features_dict.get("year_distance") is not None:
                try:
                    yd = abs(int(features_dict["year_distance"]))
                    y_match = max(y_match, 1.0 if yd == 0 else (0.5 if yd == 1 else 0.0))
                except (ValueError, TypeError):
                    pass

            is_cross_lingual_match = (
                (
                    "R-CROSS-LINGUAL-TITLE-MATCH" in triggered_rules
                    or bool(features_dict.get("cross_lingual_title_detected"))
                )
                and float(features_dict.get("cross_lingual_title_sim") or 0.0) >= 0.58
                and (y_match >= 0.5 or a_sim >= 0.45)
            )

            is_trusted_registry = (
                best_source_low in ("vn_legal_registry", "tech_standard")
                and (t_sim >= 0.72 or exact_code_match)
            )
            is_local_corpus = (
                best_source_low in ("known_papers", "acl", "local_db")
                and (token_overlap >= 0.50 or t_sim >= 0.60 or not fallback_meta["title"])
            )

            is_same_work = (
                is_trusted_registry
                or is_local_corpus
                or is_cross_lingual_match
                or doi_matches
                or token_overlap >= 0.70
                or ((feat_title_sim >= 0.65 or best_score >= 0.65) and token_overlap >= 0.55)
            )
            if is_same_work:
                source_used = best_source
                cand_title = cand_title_raw
                cand_authors = cand_authors_norm
                cand_year = cand_year_str
                cand_venue = _clean_venue_str(best.get("venue") or "")
                cand_doi = cand_doi_raw

                if best_source_low == "tech_standard" and not cand_authors and not canonical_meta["authors"]:
                    cand_authors = [_infer_tech_standard_org(cand_title, cand_venue)]

                if cand_title:
                    if is_metadata_error or is_cross_lingual_match or not fallback_meta["title"]:
                        if fallback_meta["title"] and cand_title.lower() != fallback_meta["title"].lower():
                            if "title" not in diff_fields:
                                diff_fields.append("title")
                        canonical_meta["title"] = cand_title
                    elif label == "verified":
                        canonical_meta["title"] = cand_title

                if cand_authors:
                    cand_has_given = any(" " in a or "," in a for a in cand_authors)
                    fallback_has_given = any(" " in a or "," in a for a in fallback_meta["authors"])
                    has_author_mismatch = "authors" in diff_fields or "author" in diff_fields
                    should_replace_authors = (
                        not fallback_meta["authors"]
                        or has_author_mismatch
                        or best_source_low in ("vn_legal_registry", "tech_standard")
                        or (
                            cand_has_given
                            and (
                                not fallback_has_given
                                or "et al" in raw_text.lower()
                                or len(cand_authors) > len(fallback_meta["authors"])
                            )
                        )
                    )
                    if should_replace_authors:
                        if has_author_mismatch and "authors" not in diff_fields:
                            diff_fields.append("authors")
                        canonical_meta["authors"] = cand_authors

                if cand_year:
                    if fallback_meta["year"] and cand_year[:4] != fallback_meta["year"][:4]:
                        if is_metadata_error and "year" not in diff_fields:
                            diff_fields.append("year")
                    elif not fallback_meta["year"] and is_metadata_error:
                        if "year" not in diff_fields:
                            diff_fields.append("year")
                    if is_metadata_error or not fallback_meta["year"] or cand_year[:4] == fallback_meta["year"][:4]:
                        canonical_meta["year"] = cand_year[:4]

                if cand_venue and (
                    not fallback_meta["venue"]
                    or "venue" in diff_fields
                    or is_metadata_error
                    or label == "verified"
                ):
                    canonical_meta["venue"] = cand_venue

                if cand_doi:
                    cand_doi_clean = _strip_doi_prefix(cand_doi) or cand_doi
                    fallback_doi_clean = _strip_doi_prefix(fallback_meta["doi"])
                    lbr_same_doi = bool(
                        label == "verified"
                        and is_doi_lbr
                        and not effective_cited_doi
                        and (
                            (
                                fallback_doi_clean
                                and _compact_doi_no_hyphens(fallback_doi_clean)
                                == _compact_doi_no_hyphens(cand_doi_clean)
                            )
                            or (
                                features_dict.get("raw_extracted_doi")
                                and _compact_doi_no_hyphens(
                                    _strip_doi_prefix(features_dict.get("raw_extracted_doi"))
                                )
                                == _compact_doi_no_hyphens(cand_doi_clean)
                            )
                        )
                    )
                    if not fallback_doi_clean:
                        if (
                            label in ("verified", "metadata_error")
                            and not lbr_same_doi
                            and "doi" not in diff_fields
                        ):
                            diff_fields.append("doi")
                    elif fallback_doi_clean.lower() != cand_doi_clean.lower():
                        if not lbr_same_doi and "doi" not in diff_fields:
                            diff_fields.append("doi")
                    canonical_meta["doi"] = cand_doi_clean
                    _sync_doi_url(canonical_meta)

        rendered = format_canonical_entry(
            canonical_meta,
            index=idx,
            style=normalized_style,
            display_index=display_index,
        )
        raw_preserved = _strip_leading_ref_prefix(raw_text) or raw_text

        if is_hallucination:
            was_modified = False
            remediation_status = "hallucination"
            if rendered["apa"].startswith("Anonymous"):
                rendered["apa"] = raw_preserved
                rendered["tdtu"] = raw_preserved
                rendered["ieee"] = f"[{display_index}] {raw_preserved}"
                rendered["remediated_text"] = rendered.get(normalized_style, raw_preserved)
            warn_comment = (
                "% [NEEDS REVIEW / CẦN KIỂM TRA: Source not found in academic libraries — please verify against the original work]\n"
            )
            rendered["bibtex"] = warn_comment + rendered["bibtex"]
            rendered["ris"] = rendered["ris"].replace(
                "ER  - ",
                "N1  - [NEEDS REVIEW: Source not found in academic libraries - please verify against the original work]\nER  - ",
            )
            if normalized_style == "bibtex":
                rendered["remediated_text"] = rendered["bibtex"]
            elif normalized_style == "ris":
                rendered["remediated_text"] = rendered["ris"]
        elif is_metadata_error:
            has_canonical_repair = (
                source_used is not None
                and bool(_clean_text(canonical_meta.get("title")))
                and bool(_normalize_author_list(canonical_meta.get("authors")))
                and not rendered["apa"].startswith("Anonymous")
            )
            if has_canonical_repair:
                was_modified = True
                remediation_status = "repaired"
            else:
                _apply_preserved_raw_strings(
                    rendered,
                    raw_preserved=raw_preserved,
                    raw_text=raw_text,
                    display_index=display_index,
                    normalized_style=normalized_style,
                    note_tag="MANUAL REVIEW REQUIRED — INCOMPLETE OR MISMATCHED METADATA",
                )
                was_modified = False
                remediation_status = "manual_review"
                diff_fields = []
        elif label == "unresolved":
            if rendered["apa"].startswith("Anonymous"):
                _apply_preserved_raw_strings(
                    rendered,
                    raw_preserved=raw_preserved,
                    raw_text=raw_text,
                    display_index=display_index,
                    normalized_style=normalized_style,
                    note_tag="UNRESOLVED — MANUAL CHECK REQUIRED",
                )
            was_modified = False
            remediation_status = "manual_review"
            diff_fields = []
        elif label == "resource":
            if rendered["apa"].startswith("Anonymous"):
                _apply_preserved_raw_strings(
                    rendered,
                    raw_preserved=raw_preserved,
                    raw_text=raw_text,
                    display_index=display_index,
                    normalized_style=normalized_style,
                    note_tag="WEB / STATUTORY RESOURCE",
                )
            was_modified = False
            remediation_status = "resource"
            diff_fields = []
        else:
            if rendered["apa"].startswith("Anonymous"):
                _apply_preserved_raw_strings(
                    rendered,
                    raw_preserved=raw_preserved,
                    raw_text=raw_text,
                    display_index=display_index,
                    normalized_style=normalized_style,
                    note_tag="VERIFIED — PRESERVED ORIGINAL",
                )
                was_modified = False
                remediation_status = "verified"
                diff_fields = []
            else:
                was_modified = bool(diff_fields)
                remediation_status = "repaired" if was_modified else "verified"

        entries.append(
            RemediatedEntry(
                index=idx,
                verdict_id=str(verdict_id),
                label=label or "unresolved",
                remediation_status=remediation_status,
                is_error=is_error,
                is_hallucination=is_hallucination,
                reasoning=reasoning,
                source_used=source_used,
                original_raw=raw_text,
                remediated_text=rendered["remediated_text"],
                apa=rendered["apa"],
                ieee=rendered["ieee"],
                tdtu=rendered["tdtu"],
                bibtex=rendered["bibtex"],
                ris=rendered["ris"],
                diff_fields=diff_fields,
                was_modified=was_modified,
                canonical_metadata=canonical_meta,
                display_index=display_index,
                composite_label=comp_lbl,
                numeric_index=num_idx,
                sub_index=sub_idx,
                triggered_rules=triggered_rules,
            )
        )

    return entries


def build_remediated_bibliography(
    essay_id: int,
    verdicts: list[Any],
    style: str = "apa",
    citations: list[Any] | None = None,
) -> dict[str, Any]:
    """Generate auto-remediated bibliography entries and diffs for an essay."""
    normalized_style = (style or "apa").strip().lower()
    if normalized_style not in {"apa", "ieee", "tdtu", "bibtex", "ris"}:
        normalized_style = "apa"

    entry_objs = remediate_verdicts(verdicts=verdicts, style=normalized_style, citations=citations)
    entries = [e.to_dict() for e in entry_objs]
    remediated_count = sum(1 for e in entry_objs if e.was_modified)
    hallucination_count = sum(1 for e in entry_objs if e.is_hallucination)
    error_count = sum(1 for e in entry_objs if e.is_error)

    combined_text = "\n\n".join(e["remediated_text"] for e in entries)
    combined_bibtex = "\n\n".join(e["bibtex"] for e in entries)
    combined_ris = "\n\n".join(e["ris"] for e in entries)

    return {
        "essay_id": essay_id,
        "style": normalized_style,
        "total_entries": len(entries),
        "remediated_count": remediated_count,
        "hallucination_count": hallucination_count,
        "error_count": error_count,
        "entries": entries,
        "combined_text": combined_text,
        "combined_bibtex": combined_bibtex,
        "combined_ris": combined_ris,
    }
