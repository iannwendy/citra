"""GROBID adapter — parse TEI XML trả về từ GROBID service (v1.2 §3.4).

GROBID là Java service của Hugues Genthial, trích xuất metadata từ PDF:
    - Header: title, authors, abstract
    - Body sections
    - Citations (in-text + bibliography) với coordinates
    - References (full TEI XML)

Mục tiêu v1.2:
    - Wrapper quanh GROBID HTTP API (POST /api/processFulltextDocument,
      /api/processHeaderDocument).
    - Parser TEI XML → GrobidOutput (dataclass tối giản).
    - Cache theo file SHA256.
    - Graceful fallback: nếu GROBID không available → trả GrobidOutput rỗng,
      caller quyết định dùng heuristic hay fail.

References:
    v1.2 §3.4 (PDF → Document full-text extraction)
    v1.2 §5.2 (GROBID Docker setup)
    config.grobid.{enabled, url, timeout_seconds, cache_by_file_sha256}
    https://grobid.readthedocs.io/en/latest/Grobid-service/

Limitations (v1.2):
    - Chỉ parse TEI XML, không gọi HTTP. Caller cần wrap với requests/httpx.
    - TEI schema coverage: header, abstract, body sections, bibliography.
      Figure captions / tables: out-of-scope v1.2.
    - Citation coordinates (PDF bbox): lưu raw, chưa dùng.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from defusedxml.ElementTree import ParseError, fromstring, tostring

from integrity_checker.config import GrobidConfig
from integrity_checker.extraction.patterns.utils import (
    _ALPHA_LATIN_VN,
    _LOWER_LATIN_VN,
    _UPPER_LATIN_VN,
    _is_valid_wrapped_doi_tail,
    attach_wrap_candidates_from_raw,
    collect_line_wrap_doi_variants,
    collect_line_wrap_url_variants,
    extract_doi,
)
from integrity_checker.retrieval.normalization import normalize_doi

if TYPE_CHECKING:
    import xml.etree.ElementTree as ET  # noqa: N817 - type-only alias

logger = logging.getLogger(__name__)


# TEI XML namespace
_TEI_NS = "http://www.tei-c.org/ns/1.0"
_TEI = "{" + _TEI_NS + "}"

_GROBID_SEM_LOCK = threading.Lock()
_GROBID_SEM: threading.BoundedSemaphore | None = None
_GROBID_SEM_LIMIT: int = 0


def _get_grobid_semaphore() -> threading.BoundedSemaphore:
    """Return a process-wide BoundedSemaphore capping concurrent GROBID PDF calls."""
    global _GROBID_SEM, _GROBID_SEM_LIMIT
    try:
        from integrity_checker.config import get_settings

        desired = max(1, int(get_settings().retrieval.max_concurrent_grobid))
    except Exception:
        desired = 2
    with _GROBID_SEM_LOCK:
        if _GROBID_SEM is None or desired != _GROBID_SEM_LIMIT:
            _GROBID_SEM = threading.BoundedSemaphore(desired)
            _GROBID_SEM_LIMIT = desired
        return _GROBID_SEM


@dataclass
class GrobidAuthor:
    """1 author từ TEI header.

    Attributes:
        full_name: "LeCun, Yann" (canonical).
        first_name, last_name, middle_name: parsed.
        email: optional.
        affiliation: optional.
    """

    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    middle_name: str | None = None
    email: str | None = None
    affiliation: str | None = None


@dataclass
class GrobidBibEntry:
    """1 entry từ <listBibl>/<biblStruct>.

    Attributes:
        id: TEI ID (vd '#b0').
        authors: list[GrobidAuthor].
        title: title.
        year: year (4 chars).
        venue: journal/venue (từ <title level="j">).
        doi: DOI.
        url: URL nếu có.
        raw_reference: raw text từ <note type="raw_reference">.
        raw_xml: lưu xml string để debug / re-parse.
        page: 1-based page number từ thuộc tính coords (khi bật teiCoordinates).
    """

    id: str
    authors: list[GrobidAuthor] = field(default_factory=list)
    title: str | None = None
    year: str | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    raw_reference: str = ""
    raw_xml: str = ""
    doi_wrap_candidates: list[str] = field(default_factory=list)
    url_wrap_candidates: list[str] = field(default_factory=list)
    page: int | None = None


@dataclass
class GrobidCitation:
    """1 in-text citation (từ <body>).

    Attributes:
        raw_text: text nguyên gốc (vd "(Smith, 2020)").
        ref_id: TEI ID trỏ đến <biblStruct> (vd '#b0'). None nếu không match.
        page: page number nếu có.
    """

    raw_text: str
    ref_id: str | None = None
    page: int | None = None


@dataclass
class GrobidSection:
    """1 section trong body.

    Attributes:
        section_type: 'abstract' / 'body' / 'bibliography' / 'footnote' /
                      'appendix' / 'unknown'.
        text: text content.
        page_start: optional page number.
    """

    section_type: str
    text: str
    page_start: int | None = None


@dataclass
class GrobidOutput:
    """Output đầy đủ từ GROBID."""

    header: dict = field(default_factory=dict)
    authors: list[GrobidAuthor] = field(default_factory=list)
    abstract: str | None = None
    sections: list[GrobidSection] = field(default_factory=list)
    citations: list[GrobidCitation] = field(default_factory=list)
    bibliography: list[GrobidBibEntry] = field(default_factory=list)
    is_available: bool = True     # False nếu GROBID fail
    error_message: str | None = None
    sha256: str | None = None
    raw_tei_xml: str | None = None  # cache để debug


# --- HTTP client (caller wrap requests/httpx) ---


def _resolve_consolidate_header(raw_value: object) -> str:
    """Normalize ``GrobidConfig.consolidate_header`` into GROBID's ``"0".."3"`` code.

    - Legacy section-name lists (``["abstract", "body", ...]``) map to ``"0"`` so GROBID
      does not make redundant outbound Crossref calls while CITRA runs its own retrieval.
    - Explicit numeric codes in a list or scalar (``["1"].."["3"]``, ``0..3``, ``"0".."3"``)
      are preserved.
    - Booleans / boolean strings map ``True`` -> ``"1"`` and ``False`` / empty -> ``"0"``.
    """
    if raw_value is None or raw_value is False:
        return "0"
    if raw_value is True:
        return "1"
    if isinstance(raw_value, int):
        s_int = str(raw_value)
        return s_int if s_int in {"0", "1", "2", "3"} else "0"
    if isinstance(raw_value, str):
        s = raw_value.strip().lower()
        if s in {"0", "1", "2", "3"}:
            return s
        if s in {"true", "yes", "on"}:
            return "1"
        return "0"
    if isinstance(raw_value, (list, tuple, set)):
        items = list(raw_value)
        if not items:
            return "0"
        first = items[0]
        if first is True:
            return "1"
        if first is False or first is None:
            return "0"
        s_first = str(first).strip()
        if s_first in {"0", "1", "2", "3"}:
            return s_first
        if len(items) == 1 and s_first.lower() in {"true", "yes", "on"}:
            return "1"
        return "0"
    return "0"


def call_grobid_fulltext(
    pdf_path: str,
    config: GrobidConfig,
    http_post_fn=None,    # injectable cho testing
    *,
    max_attempts: int | None = None,
) -> str:
    """Gọi GROBID /api/processFulltextDocument trả về TEI XML string.

    Args:
        pdf_path: path to PDF file.
        config: GrobidConfig.
        http_post_fn: optional callable(url, files, data, timeout) -> Response
                      để inject trong tests. Mặc định dùng requests.
        max_attempts: optional retry cap (mặc định 3 cho live HTTP, 1 cho injected mock).

    Returns:
        TEI XML string. Rỗng nếu lỗi.
    """
    import time

    _req: Any = None
    try:
        import requests as _requests_import  # type: ignore[import-untyped]

        _req = _requests_import
    except ImportError:
        _req = None

    try:
        from urllib3.exceptions import ReadTimeoutError as _Urllib3ReadTimeout
    except ImportError:
        _Urllib3ReadTimeout = None  # type: ignore[assignment,misc]

    url = f"{config.url.rstrip('/')}/api/processFulltextDocument"
    timeout = config.timeout_seconds

    is_default_http = http_post_fn is None
    if http_post_fn is None:
        if _req is None:
            logger.warning("requests not installed — GROBID disabled")
            return ""

        _requests_mod = _req
        _grobid_sess = getattr(_requests_mod, "_citra_grobid_noenv_session", None)
        if _grobid_sess is None:
            _grobid_sess = _requests_mod.Session()
            _grobid_sess.trust_env = False
            _requests_mod._citra_grobid_noenv_session = _grobid_sess  # type: ignore[attr-defined]

        def _default_post(post_url, files, data, timeout):
            req_timeout: float | tuple[float, float] = timeout
            if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
                read_t = max(1.0, float(timeout))
                connect_t = min(10.0, read_t)
                req_timeout = (connect_t, read_t)
            return _grobid_sess.post(
                post_url,
                files=files,
                data=data,
                timeout=req_timeout,
                allow_redirects=False,
                stream=True,
            )

        http_post_fn = _default_post

    attempts_limit = (
        max(1, int(max_attempts))
        if max_attempts is not None
        else (3 if is_default_http else 1)
    )
    consol_header = _resolve_consolidate_header(getattr(config, "consolidate_header", None))
    data: dict[str, str] = {
        "consolidateHeader": consol_header,
        "consolidateCitations": "0",
        "includeRawCitations": "1",
    }
    raw_tei_coords = getattr(config, "tei_coordinates", "")
    if raw_tei_coords is None or isinstance(raw_tei_coords, bool):
        tei_coords = ""
    elif isinstance(raw_tei_coords, (list, tuple, set)):
        coord_items = [
            str(item).strip()
            for item in raw_tei_coords
            if item is not None and not isinstance(item, bool) and str(item).strip()
        ]
        if isinstance(raw_tei_coords, set):
            coord_items.sort()
        tei_coords = ",".join(coord_items)
    else:
        tei_coords = str(raw_tei_coords).strip()
        if tei_coords.lower() in {"false", "none", "null", "0", "off"}:
            tei_coords = ""
    if tei_coords:
        data["teiCoordinates"] = tei_coords
    filename = Path(pdf_path).name if pdf_path else "document.pdf"

    read_timeout_list: list[type[BaseException]] = []
    if _req is not None:
        read_timeout_list.append(_req.exceptions.ReadTimeout)
    if _Urllib3ReadTimeout is not None:
        read_timeout_list.append(_Urllib3ReadTimeout)
    read_timeout_errors: tuple[type[BaseException], ...] = tuple(read_timeout_list)

    retryable_conn_list: list[type[BaseException]] = [
        ConnectionResetError,
        BrokenPipeError,
        ConnectionRefusedError,
        ConnectionAbortedError,
    ]
    if _req is not None:
        retryable_conn_list.extend(
            [_req.exceptions.ConnectTimeout, _req.exceptions.ConnectionError]
        )
    retryable_conn_errors: tuple[type[BaseException], ...] = tuple(retryable_conn_list)
    ssl_error_cls = _req.exceptions.SSLError if _req is not None else None
    other_timeout_list: list[type[BaseException]] = [TimeoutError]
    if _req is not None:
        other_timeout_list.append(_req.exceptions.Timeout)
    other_timeout_errors: tuple[type[BaseException], ...] = tuple(other_timeout_list)

    for attempt in range(1, attempts_limit + 1):
        should_retry = False
        try:
            with _get_grobid_semaphore(), open(pdf_path, "rb") as f:
                files = {"input": (filename, f, "application/pdf")}
                response = http_post_fn(url, files=files, data=data, timeout=timeout)
                try:
                    status_code = response.status_code
                    if status_code == 200:
                        max_tei_bytes = 20 * 1024 * 1024
                        iter_content = getattr(response, "iter_content", None)
                        if is_default_http and callable(iter_content):
                            buf = bytearray()
                            for chunk in iter_content(chunk_size=65536):
                                if not chunk:
                                    continue
                                buf.extend(chunk)
                                if len(buf) > max_tei_bytes:
                                    logger.warning(
                                        "GROBID TEI response exceeded 20MB limit for %s",
                                        filename,
                                    )
                                    return ""
                            return buf.decode("utf-8", errors="replace")
                        tei_text = response.text
                        if len(tei_text.encode("utf-8", errors="ignore")) > max_tei_bytes:
                            logger.warning("GROBID TEI response exceeded 20MB limit for %s", filename)
                            return ""
                        return tei_text
                    if status_code in {502, 503, 504} and attempt < attempts_limit:
                        should_retry = True
                    else:
                        logger.warning("GROBID returned %d for %s", status_code, filename)
                        return ""
                finally:
                    close_fn = getattr(response, "close", None)
                    if callable(close_fn):
                        close_fn()
        except (FileNotFoundError, PermissionError, IsADirectoryError) as exc:
            logger.warning("GROBID call failed (unreadable PDF %s): %s", filename, exc)
            return ""
        except read_timeout_errors as exc:
            # Never retry full ReadTimeout — retrying a 120s timeout queues stacked copies
            # inside GROBID while attempt #1 may still be running Wapiti/pdfalto.
            logger.warning(
                "GROBID read timed out after %ss for %s (skipping retries, falling back to regex): %s",
                timeout,
                filename,
                exc,
            )
            return ""
        except retryable_conn_errors as exc:
            if ssl_error_cls is not None and isinstance(exc, ssl_error_cls):
                logger.warning("GROBID TLS/SSL error for %s: %s", filename, exc)
                return ""
            if attempt >= attempts_limit:
                logger.warning("GROBID connection failed after %d attempts for %s: %s", attempt, filename, exc)
                return ""
            logger.info(
                "GROBID transient connection error on attempt %d/%d (%s), retrying...",
                attempt,
                attempts_limit,
                exc,
            )
            should_retry = True
        except other_timeout_errors as exc:
            logger.warning(
                "GROBID timed out after %ss for %s (skipping retries, falling back to regex): %s",
                timeout,
                filename,
                exc,
            )
            return ""
        except OSError as exc:
            # Non-transient RequestException subclasses (InvalidURL, MissingSchema, HTTPError,
            # TooManyRedirects) inherit from OSError/IOError, as do local disk errors (ENOSPC/EIO).
            # Transient socket/connect failures were already handled above — fail fast here.
            logger.warning("GROBID I/O or HTTP client error for %s: %s", filename, exc)
            return ""
        except Exception as exc:
            logger.warning("GROBID call failed for %s: %s", filename, exc)
            return ""

        if should_retry:
            time.sleep(1.0 * attempt)
    return ""


def compute_sha256(pdf_path: str) -> str:
    """SHA256 hash của file PDF — dùng cho cache."""
    h = hashlib.sha256()
    try:
        with open(pdf_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
    except OSError as exc:
        logger.warning("Cannot hash %s: %s", pdf_path, exc)
    return h.hexdigest()


# --- TEI XML parser ---


def parse_tei(tei_xml: str) -> GrobidOutput:
    """Parse TEI XML string → GrobidOutput.

    Robust với malformed XML: nếu parse fail, trả GrobidOutput rỗng
    với error_message.
    """
    if not tei_xml:
        return GrobidOutput(is_available=False, error_message="empty TEI XML")
    if len(tei_xml) > 20 * 1024 * 1024:
        return GrobidOutput(is_available=False, error_message="TEI XML exceeds 20MB safety cap")

    try:
        root = fromstring(
            tei_xml,
            forbid_dtd=True,
            forbid_entities=True,
            forbid_external=True,
        )
    except ParseError as exc:
        return GrobidOutput(
            is_available=False, error_message=f"parse error: {type(exc).__name__}"
        )
    except Exception as exc:  # noqa: BLE001 — defusedxml raises EntitiesForbidden etc.
        # Chỉ log exception type, KHÔNG leak system_id / URL attack.
        logger.warning("TEI parse error: %s", type(exc).__name__)
        return GrobidOutput(
            is_available=False, error_message=f"parse error: {type(exc).__name__}"
        )

    out = GrobidOutput(raw_tei_xml=tei_xml, sha256=compute_sha256_hash(tei_xml))

    # Header → title + abstract + authors
    header = root.find(f".//{_TEI}teiHeader")
    if header is not None:
        out.header = _extract_header(header)
        out.authors = _extract_authors(header)
        out.abstract = _extract_abstract(header)

    # Body sections
    out.sections = _extract_sections(root)

    # In-text citations + bibliography
    out.citations = _extract_citations(root)
    out.bibliography = _extract_bibliography(root)

    return out


def compute_sha256_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_header(header: ET.Element) -> dict:
    """Trích title + DOI + journal từ teiHeader/fileDesc."""
    result: dict = {}
    title_el = header.find(f".//{_TEI}title[@level='a']")
    if title_el is None:
        title_el = header.find(f".//{_TEI}title")
    if title_el is not None:
        result["title"] = "".join(title_el.itertext()).strip()

    doi_el = header.find(f".//{_TEI}idno[@type='DOI']")
    if doi_el is not None and doi_el.text:
        result["doi"] = doi_el.text.strip()

    journal_el = header.find(f".//{_TEI}title[@level='j']")
    if journal_el is not None:
        result["journal"] = "".join(journal_el.itertext()).strip()

    return result


def _extract_authors(header: ET.Element) -> list[GrobidAuthor]:
    """Trích authors từ <teiHeader>/<fileDesc>/<sourceDesc>/<biblStruct>/.../<author>."""
    authors: list[GrobidAuthor] = []
    for author_el in header.findall(f".//{_TEI}author"):
        pers = author_el.find(f"{_TEI}persName")
        if pers is None:
            continue

        surname = pers.find(f"{_TEI}surname")
        forename = pers.find(f"{_TEI}forename")
        email_el = author_el.find(f"{_TEI}email")
        affil_el = author_el.find(f"{_TEI}affiliation")

        surname_t = surname.text.strip() if surname is not None and surname.text else ""
        forename_t = forename.text.strip() if forename is not None and forename.text else ""

        full_name = f"{surname_t}, {forename_t}".strip(", ")
        authors.append(
            GrobidAuthor(
                full_name=full_name,
                first_name=forename_t or None,
                last_name=surname_t or None,
                email=email_el.text.strip() if email_el is not None and email_el.text else None,
                affiliation="".join(affil_el.itertext()).strip() if affil_el is not None else None,
            )
        )
    return authors


def _extract_abstract(header: ET.Element) -> str | None:
    """Trích abstract từ <profileDesc>/<abstract>."""
    abstract_el = header.find(f".//{_TEI}abstract")
    if abstract_el is None:
        return None
    # Abstract có thể chứa nhiều <p> (paragraphs)
    parts = [
        "".join(p.itertext()).strip()
        for p in abstract_el.findall(f"{_TEI}p")
    ]
    if not parts:
        # Fallback: all text
        text = "".join(abstract_el.itertext()).strip()
        return text or None
    return "\n\n".join(parts)


def _extract_sections(root: ET.Element) -> list[GrobidSection]:
    """Trích body sections (consolidated <div> blocks)."""
    sections: list[GrobidSection] = []
    body = root.find(f".//{_TEI}body")
    if body is None:
        return sections

    # Top-level <div> of body
    for div in body.findall(f"{_TEI}div"):
        section_type = _detect_section_type(div)
        # Gộp text từ các <p>
        text = "\n".join(
            "".join(p.itertext()).strip()
            for p in div.findall(f"{_TEI}p")
        ).strip()
        if text:
            sections.append(GrobidSection(section_type=section_type, text=text))
    return sections


def _detect_section_type(div: ET.Element) -> str:
    """Heuristic: đoán section type từ <head> text."""
    head_el = div.find(f"{_TEI}head")
    if head_el is None:
        return "body"
    head_text = "".join(head_el.itertext()).strip().lower()
    if "abstract" in head_text:
        return "abstract"
    if any(kw in head_text for kw in ["appendix", "phụ lục"]):
        return "appendix"
    if any(kw in head_text for kw in ["footnote", "chú thích"]):
        return "footnote"
    return "body"


def _parse_tei_coords_page(el: ET.Element) -> int | None:
    """Extract 1-based PDF page number from a TEI element's ``coords`` attribute.

    GROBID emits ``coords="page,x,y,w,h[;page2,x2,y2,w2,h2...]"`` when
    ``teiCoordinates`` is enabled. Falls back to the first descendant carrying
    ``coords`` if the element itself omits it. Returns ``None`` when absent or
    malformed.
    """
    coords_raw = (el.get("coords") or "").strip()
    if not coords_raw:
        for child in el.iter():
            if child is el:
                continue
            child_coords = (child.get("coords") or "").strip()
            if child_coords:
                coords_raw = child_coords
                break
    if not coords_raw:
        return None
    first_box = coords_raw.split(";", 1)[0].strip()
    first_tok = first_box.split(",", 1)[0].strip()
    if first_tok.isdigit():
        page_num = int(first_tok)
        return page_num if page_num >= 1 else None
    return None


def _extract_citations(root: ET.Element) -> list[GrobidCitation]:
    """Trích in-text citations từ <body>/<p>/<ref type='bibr'>."""
    citations: list[GrobidCitation] = []
    for ref in root.findall(f".//{_TEI}ref[@type='bibr']"):
        raw_text = "".join(ref.itertext()).strip()
        target = ref.get("target", "")
        if target.startswith("#"):
            ref_id = target[1:]
        else:
            ref_id = None
        citations.append(
            GrobidCitation(
                raw_text=raw_text,
                ref_id=ref_id,
                page=_parse_tei_coords_page(ref),
            )
        )
    return citations


_LEGAL_STATUTE_CODE_RE = re.compile(
    r"(?:"
    r"(?:Law|Decree|Circular|Resolution|Decision|Ordinance|"
    r"Luật|Nghị\s+định|Thông\s+tư(?:\s+liên\s+tịch)?|Quyết\s+định|"
    r"Nghị\s+quyết(?:\s+liên\s+tịch)?|Chỉ\s+thị|Pháp\s+lệnh)"
    r"\s+(?:No\.?|số)\s*\d[\d/A-ZĐƯa-zđư\-]*"
    r"|(?<!\d)\d{1,4}/(?:19|20)\d{2}/"
    r"(?:QH\d+|N[ĐD]-CP|TT-[A-ZĐƯ0-9\-]+|Q[ĐD]-TTg|NQ-QH\d*|NQ-CP|CT-TTg|UBTVQH\d*)\b"
    r")",
    re.IGNORECASE,
)

_CORP_ORG_KEYWORD_RE = re.compile(
    r"\b(?:Foundation|Association|Institute|Organization|Organisation|"
    r"Ministry|Assembly|Government|Committee|Commission|Council|Society|"
    r"Directory|University|Archive|Group|Corporation|Inc|Ltd)\b\.?"
    r"|\b(?:Quốc\s+hội|Chính\s+phủ|Thủ\s+tướng|Bộ\s+(?!luật\b)[A-ZÀ-ÝĐ])",
    re.IGNORECASE,
)

_CORP_ORG_VENUE_OR_LABEL_DISQUALIFIER_RE = re.compile(
    r"\b(?:Proceedings\s+of|Journal\s+of|Transactions\s+on|International\s+Standard|et\s+al\.?)\b"
    r"|^(?:Table|Figure|Section|Chapter|Step|Algorithm)\s+\d",
    re.IGNORECASE,
)

_CORP_ORG_PERSONAL_OR_GENERIC_RE = re.compile(
    r"^(?:(?!U\.S\.|U\.K\.|E\.U\.|U\.N\.)(?:[A-ZÀ-Ý]\.\s*){1,3}[A-ZÀ-Ý][a-zà-ỹ'\u2019-]+$"
    r"|Group\s+[A-Z0-9](?:\b|$))"
)

_IEEE_UNQUOTED_CORP_RE = re.compile(
    r"^(?:\[\s*\d+\s*\]\s*)?"
    r"(?P<org>[A-ZÀ-Ý][A-Za-zÀ-ỹ0-9\s&'\u2019.\-/]{2,88}?),\s+"
    r"(?P<title>(?!(?:and|và|&)\s+[A-ZÀ-Ý]\.|[A-ZÀ-Ý]\.(?:\s|,)|[A-ZÀ-Ý][a-zà-ỹ'\u2019-]+,\s*[A-ZÀ-Ý]\.)"
    r"[^\"\u201c\u201d]{3,220}?),\s+"
    r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+|tháng\s+\d{1,2}\s*(?:/|năm\s+))?"
    r"(?P<year>(?:19|20)\d{2}[a-z]?)"
    r"(?:"
    r"\s*[.,;]\s*(?:doi\s*:?\s*10\.\d{4,9}/|https?://|"
    r"(?:\[?(?:Online|Internet|Trực\s+tuyến)\]?[.,:\s]*)?"
    r"(?:Accessed|Retrieved|Visited|Available|Truy\s+cập|Địa\s+chỉ)\b)"
    r"|\s*\.?\s*$"
    r")",
    re.IGNORECASE,
)


def _is_disqualified_corp_org(org_name: str) -> bool:
    """Return True if ``org_name`` looks like a scholarly venue, personal author, or generic label."""
    s = org_name.strip()
    if not s or len(s.split()) > 14:
        return True
    if _CORP_ORG_VENUE_OR_LABEL_DISQUALIFIER_RE.search(s):
        return True
    return bool(_CORP_ORG_PERSONAL_OR_GENERIC_RE.match(s))


_CONTINUATION_START_RE = re.compile(
    r"^(?:"
    r"EBSCOhost|JSTOR|ProQuest|PubMed|ScienceDirect|ResearchGate|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z.]*\s+(?:19|20)\d{2}\b|"
    r"(?:vol\.|no\.|pp?\.)\s*\d+|"
    r"[A-Za-zÀ-ÿ0-9\s&':-]+,\s*\d+(?:\(\d+\))?,\s*\d+(?:[-–]\d+)?\.\s*(?:https?://doi\.org/|doi:\s*10\.)|"
    r"https?://doi\.org/|doi:\s*10\."
    r")",
    re.IGNORECASE,
)

_BOOK_PUBLISHER_SUFFIX_RE = re.compile(
    r"(?:"
    r",\s*edited\s+by\s+[^,]+,\s*(?P<ed_pub>[A-Z][A-Za-z&\s]+)$|"
    r"\.\s+(?P<pub>"
    r"Zondervan(?:\s+Academic)?|Baker\s+Academic|Baker\s+Publishing(?:\s+Group)?|"
    r"Crossway|Brazos\s+Press|HarperOne(?:\s*,\s*an\s+imprint\s+of\s+Harper(?:\s*Collins)?)?|"
    r"Harper\s*Collins(?:\s+Publishers)?|InterVarsity\s+Press|IVP(?:\s+Academic|\s+Books)?|"
    r"Waterbrook(?:\s+Press)?|Convergent(?:\s+Books)?|B&H(?:\s+Publishing(?:\s+Group)?|\s+Academic)?|"
    r"Holman\s+Bible\s+Publishers|Farrar,\s*Straus\s+and\s+Giroux|Penguin(?:\s+Random\s+House)?|"
    r"Cambridge\s+University\s+Press|Oxford\s+University\s+Press|Routledge|Sage|Bloomsbury|"
    r"Eerdmans|Westminster\s+John\s+Knox(?:\s+Press)?|Thomas\s+Nelson|Moody\s+Publishers|"
    r"Project\s+Gutenberg"
    r")(?:\s*,\s*an\s+imprint\s+of\s+[^.]+)?$"
    r")",
    re.IGNORECASE,
)


_WRAPPED_RAW_DOI_SOFT_HYPHEN_RE = re.compile(
    r"(?<!\d)(10\.\d{4,9}/(?:[^\s\"<>]|<(?!/)(?:[^\s\"<>]{1,64})>?)*)\u00ad"
    r"([ \t]+)"
    r"([^\s\"<>]+)"
)
_WRAPPED_RAW_DOI_SEP_RE = re.compile(
    r"(?<!\d)(10\.\d{4,9}/(?:(?:[^\s\"<>]|<(?!/)(?:[^\s\"<>]{1,64})>?)*[-\u2010\u2011\u2012\u2013\u2212/])?)"
    r"([ \t]+)"
    r"([^\s\"<>]+)"
)
_DASH_TO_ASCII_TRANS = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2212": "-",
})


def _strip_hyphens_and_ws(val: str) -> str:
    return re.sub(r"[\s\-]+", "", val)


def _rejoin_raw_doi_soft_hyphens(text: str) -> str:
    """Rejoin DOIs split at U+00AD + horizontal whitespace under patterns/utils.py guards."""
    if "\u00ad" not in text:
        return text
    result = text
    for _ in range(3):
        joined = False

        def _replace(m: re.Match[str]) -> str:
            nonlocal joined
            left, sep, tail = m.group(1), m.group(2), m.group(3)
            doi_left = f"{left.translate(_DASH_TO_ASCII_TRANS)}-"
            if _is_valid_wrapped_doi_tail(doi_left, sep, tail, m.string[m.end() :]):
                joined = True
                return f"{left}{tail}"
            return m.group(0)

        result = _WRAPPED_RAW_DOI_SOFT_HYPHEN_RE.sub(_replace, result)
        if not joined:
            break
    return result


def _merge_wrap_candidate_lists(
    existing: list[str],
    new_items: list[str],
    *,
    exclude: str | None = None,
    is_url: bool = False,
) -> list[str]:
    """Merge wrap candidates preserving order, excluding the current primary value."""
    merged: list[str] = []
    seen: set[str] = set()
    if exclude:
        excl_key = exclude.strip() if is_url else (normalize_doi(exclude) or "")
        if excl_key:
            seen.add(excl_key)
    for item in (*existing, *new_items):
        if not item:
            continue
        cleaned = item.strip()
        if not cleaned:
            continue
        if is_url and "doi.org/" in cleaned.lower():
            continue
        key = cleaned if is_url else (normalize_doi(cleaned) or "")
        if key and key not in seen:
            seen.add(key)
            merged.append(cleaned)
    return merged


def _normalize_raw_ref_text(raw_ref_text: str) -> str:
    """Repair line-wrapped URLs and percent-encoded fragments in raw reference text."""
    if not raw_ref_text:
        return ""
    text = re.sub(r"\s+", " ", raw_ref_text).strip()
    # Join broken protocol spacing: "https: //" -> "https://"
    text = re.sub(r"\b(https?)\s*:\s*//\s*", r"\1://", text, flags=re.IGNORECASE)
    # Strip trailing Appendix CVE prompt descriptions glued onto the last bibliography entry (e.g. 82.pdf b89)
    text = re.sub(
        r"\s+CVE-\d{4}-\d+\.?\s+describes\s+a\s+vulnerability\b.*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    # Strip trailing author biography sentences glued onto the last bibliography entry (e.g. 74.pdf b68)
    text = re.sub(
        r"\s+[A-ZÀ-Ý][A-Za-zÀ-ỹ\-]+\s+[A-ZÀ-Ý][A-Za-zÀ-ỹ\-]+\s+was\s+born\s+in\b.*$",
        "",
        text,
    ).strip()
    # Strip inline institutional repository footer watermarks injected mid-reference (e.g. 105.pdf)
    text = re.sub(
        r"\s*https?://etd\.uwc\.ac\.za/\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    ).strip()
    # Join broken percent-encoding across line wraps: "% 20" or "%F0... %9F..."
    text = re.sub(r"%\s+([0-9A-Fa-f]{2})", r"%\1", text)
    text = re.sub(r"(%[0-9A-Fa-f]{2}[0-9A-Za-z_%~:-]{0,120})\s+(%[0-9A-Fa-f]{2})", r"\1\2", text)
    # Join domain broken across line wrap right after dot: "https://doi. org/..." -> "https://doi.org/..."
    text = re.sub(
        r"((?:https?://|www\.)[a-z0-9-]+)\.\s+((?:org|com|edu|gov|net|io|int)/)",
        r"\1.\2",
        text,
        flags=re.IGNORECASE,
    )
    # Join broken file extensions across line wraps: ".p df" -> ".pdf", ".ht ml" -> ".html"
    text = re.sub(r"\.(p)\s+(df)\b", r".\1\2", text, flags=re.IGNORECASE)
    text = re.sub(r"\.(ht)\s+(ml?)\b", r".\1\2", text, flags=re.IGNORECASE)
    # Join URL slug broken inside underscore-separated filename: "hundreds_o f_websites.html"
    text = re.sub(
        r"([a-z0-9_])_([a-z]{1,4})\s+([a-z0-9_]+\.html?)\b",
        r"\1_\2\3",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(#chp_\d+)\s+(sec_\d+)\s+(heading)\b",
        r"\1_\2_\3",
        text,
        flags=re.IGNORECASE,
    )
    # Normalize Unicode Greek question mark (U+037E ';') inside DOIs to ASCII ';'
    text = re.sub(r"(10\.\d{4,9}/\S*?)\u037e", r"\1;", text)
    # Strip page-number + lowercase YAML/compose listing bleed after '[Online]. Available: https://...'
    # (without erasing a merged capitalized bibliography entry)
    text = re.sub(
        r"(\b(?:Available|Địa\s+chỉ)\s*:\s*https?://[^\s]+)\s+\d{1,3}\s+[a-z_][a-z0-9_-]*\s*:\s+(?:\d+\s+)?-\s+[a-z0-9_-]+.*$",
        r"\1",
        text,
        flags=re.IGNORECASE,
    ).strip()

    def _join_wrapped_url_segment(m: re.Match[str]) -> str:
        left, right = m.group(1), m.group(2)
        # Allow Wayback Machine archived target URLs broken after '/web/<timestamp>/'
        if re.search(r"/web/\d+\*?/$", left, re.IGNORECASE) and re.match(r"^https?://", right, re.IGNORECASE):
            return f"{left}{right}"
        # Guard doi.org/ URL segments with the same prose/boilerplate DOI rules as patterns/utils.py
        # (allows uppercase DOI tails like 10.1109/AC- CESS.2021.3079639 while blocking Accessed/Retrieved/Proceedings)
        m_left_doi = re.search(r"10\.\d{4,9}/.*$", left)
        if m_left_doi:
            doi_left = m_left_doi.group(0).translate(_DASH_TO_ASCII_TRANS)
            if _is_valid_wrapped_doi_tail(doi_left, " ", right, m.string[m.end() :]):
                return f"{left}{right}"
            return m.group(0)
        # Never join bare page numbers ('85') onto a bare host-root URL ('https://host/')
        is_root_left = bool(re.fullmatch(r"(?:https?://|www\.)[^/\s]+/", left, re.IGNORECASE))
        if is_root_left and (re.match(r"^\d+$", right) or ":" in right):
            return m.group(0)
        # Never join prose labels ending in ':' ('Available:', 'networks:') or port-like 'word:digits' on non-wiki paths
        if right.endswith(":") or (
            ":" in right
            and not re.search(r"/(?:wiki|articles?|standards?)/$", left, re.IGNORECASE)
        ):
            return m.group(0)
        # If right starts with uppercase, only join when it clearly looks like a URL path/file/slug
        if right[0].isupper() and not re.search(r"[/_\-~%]|\.(?:html?|pdf|php|aspx?|jsp|xml|json)\b", right, re.IGNORECASE):
            return m.group(0)
        return f"{left}{right}"

    # Join URL paths broken after '/' or '-' or '=' before a slug/path or broken .pdf suffix (run up to 3 passes)
    for _ in range(3):
        text = re.sub(
            r"((?:https?://|www\.)[^\s]+[/\-=])\s+([A-Za-z0-9_~%#][^\s]*)",
            _join_wrapped_url_segment,
            text,
        )
        text = re.sub(
            r"((?:https?://|www\.)\S+)\s+(\d+\.pdf)\b",
            r"\1\2",
            text,
            flags=re.IGNORECASE,
        )
    # Join DOIs broken after U+00AD, '-', or '/' (digits and guarded non-digit DOI continuations
    # such as "10.7551/mit- press/1113.003.0008" or "10.1109/AC- CESS.2021.3079639") using patterns/utils.py guards
    for _ in range(3):
        prev_text = text
        text = _rejoin_raw_doi_soft_hyphens(text)

        def _join_wrapped_doi_segment(m: re.Match[str]) -> str:
            left, sep, tail = m.group(1), m.group(2), m.group(3)
            doi_left = left.translate(_DASH_TO_ASCII_TRANS)
            if _is_valid_wrapped_doi_tail(doi_left, sep, tail, m.string[m.end() :]):
                return f"{left}{tail}"
            return m.group(0)

        text = _WRAPPED_RAW_DOI_SEP_RE.sub(_join_wrapped_doi_segment, text)
        if text == prev_text:
            break
    return text


def _extract_url_and_doi_from_raw(
    raw_ref_text: str,
    bibl=None,
    *,
    pre_norm_raw_ref: str | None = None,
) -> tuple[str | None, str | None]:
    """Extract clean URL and DOI from TEI element or raw_reference text."""
    doi: str | None = None
    url: str | None = None
    raw_for_wrap = pre_norm_raw_ref if pre_norm_raw_ref is not None else raw_ref_text
    raw_idno_text = ""

    if bibl is not None:
        doi_el = bibl.find(f".//{_TEI}idno[@type='DOI']")
        if doi_el is not None and doi_el.text:
            raw_idno_text = doi_el.text.strip()
            idno_for_extract = _rejoin_raw_doi_soft_hyphens(raw_idno_text)
            doi = extract_doi(idno_for_extract) or raw_idno_text.replace("\u037e", ";").rstrip(".,;")
        for ptr_el in bibl.findall(f".//{_TEI}ptr"):
            target = (ptr_el.get("target") or "").strip()
            if target and not target.startswith("#"):
                if "doi.org/" in target.lower():
                    ptr_doi = extract_doi(unquote(target)) or extract_doi(target)
                    if ptr_doi:
                        if not doi:
                            doi = ptr_doi
                        else:
                            norm_doi = normalize_doi(doi)
                            norm_ptr = normalize_doi(ptr_doi)
                            if norm_doi and norm_ptr and norm_ptr != norm_doi:
                                doi_stripped = _strip_hyphens_and_ws(norm_doi)
                                ptr_stripped = _strip_hyphens_and_ws(norm_ptr)
                                if (
                                    doi.endswith("-")
                                    and len(norm_ptr) > len(norm_doi)
                                    and ptr_stripped.startswith(doi_stripped)
                                ):
                                    doi = ptr_doi
                                elif raw_for_wrap or raw_idno_text:
                                    wrap_variants: list[str] = []
                                    if raw_for_wrap:
                                        wrap_variants.extend(
                                            collect_line_wrap_doi_variants(
                                                raw_for_wrap,
                                                doi,
                                                allow_spaced_hyphen=True,
                                            )
                                        )
                                    if raw_idno_text:
                                        wrap_variants.extend(
                                            collect_line_wrap_doi_variants(
                                                raw_idno_text,
                                                doi,
                                                allow_spaced_hyphen=True,
                                            )
                                        )
                                    norm_variants = {
                                        v_norm
                                        for v in wrap_variants
                                        if (v_norm := normalize_doi(v))
                                    }
                                    # Only prefer <ptr> when it removes an artificial wrap hyphen from <idno>
                                    # (never downgrade a clean <idno> to a broken hyphenated <ptr>, and never
                                    # excuse an inline hyphen typo outside proven wrap positions).
                                    if (
                                        norm_ptr in norm_variants
                                        and norm_ptr.count("-") < norm_doi.count("-")
                                    ):
                                        doi = ptr_doi
                else:
                    url = target.rstrip(".,;")

    if raw_ref_text:
        raw_doi = extract_doi(raw_ref_text)
        if raw_doi:
            if not doi or doi.endswith("-") or (raw_doi.lower().startswith(doi.lower()) and len(raw_doi) > len(doi)):
                doi = raw_doi

        if not url:
            # Explicit http(s):// or www. URL
            for m_url in re.finditer(r"(?:https?://|www\.)[^\s\"<>]+", raw_ref_text):
                cand = m_url.group(0).rstrip(".,;)")
                if "doi.org/" in cand.lower():
                    continue
                if cand.lower().startswith("www."):
                    cand = "https://" + cand
                url = cand
                break
        else:
            # If GROBID truncated the URL at a line wrap, prefer the longer normalized URL from raw_ref_text
            # (unless url is a clean host-root URL and cand only adds bare page-number or colon prose bleed).
            is_root_ptr = bool(re.fullmatch(r"https?://[^/\s]+/", url, re.IGNORECASE))
            for m_url in re.finditer(r"(?:https?://|www\.)[^\s\"<>]+", raw_ref_text):
                cand = m_url.group(0).rstrip(".,;)")
                if "doi.org/" in cand.lower():
                    continue
                if cand.lower().startswith("www."):
                    cand = "https://" + cand
                if cand.startswith(url) and len(cand) > len(url):
                    extra_tail = cand[len(url):]
                    if (
                        is_root_ptr
                        and not extra_tail.lower().startswith(("http://", "https://"))
                        and (":" in extra_tail or re.fullmatch(r"\d+", extra_tail))
                    ):
                        continue
                    url = cand
                    break

        if not url:
            # Bare domain with path (common in MLA 9th ed.: e.g. fightthenewdrug.org/...)
            m_bare = re.search(
                r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                r"(?:com|org|edu|gov|net|io|co\.uk|ac\.uk)/[^\s\"<>]+)",
                raw_ref_text,
                re.IGNORECASE,
            )
            if m_bare:
                cand = m_bare.group(1).rstrip(".,;)")
                if "doi.org/" not in cand.lower():
                    url = "https://" + cand

    if url:
        url = re.sub(
            r"[\(\[](?:ac-?\s*cessed|re-?\s*trieved)\b.*$",
            "",
            url,
            flags=re.IGNORECASE,
        )
        # Strip any accidental trailing quote or punctuation
        url = url.rstrip(".,;)'\"\u2019\u201d")
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        host_m = re.match(r"^https?://([^/\s]+)", url, re.IGNORECASE)
        if not host_m or ("." not in host_m.group(1) and host_m.group(1).lower() != "localhost"):
            url = None

    return url, doi


_ACCESS_OR_ONLINE_TAIL_RE = re.compile(
    r"^(?:\[?(?:Online|Internet|Trực\s+tuyến)\]?[.,:\s]*)?(?:Accessed|Retrieved|Visited|Available|Truy\s+cập|Địa\s+chỉ|Nguồn|Xem\s+tại|URL)\b",
    re.IGNORECASE,
)


def _split_single_merged_raw_reference(text: str) -> list[str]:
    """Perform one pass of splitting on a normalized raw_reference string."""
    if len(text) > 2000:
        return [text]
    # Case 1: Entry 1 ends with "Accessed DD Mon. YYYY." followed by optional author + quoted title
    m1 = re.match(
        r"^(.+?\bAccessed\s+\d{1,2}\s+[A-Za-z.]+\s+(?:19|20)\d{2}\.)\s+((?:[A-Z][A-Za-z0-9.\s'\u2019-]{1,40}\.\s+)?[\"\u201c][A-Z].+)$",
        text,
    )
    if m1:
        return [m1.group(1).strip(), m1.group(2).strip()]

    # Case 2: Book entry ending with ", YYYY." (with a title before the imprint) or URL followed by a quoted web entry with URL
    m2 = re.match(
        r"^(.+?(?:\.\s+[^.]+?,\s*(?:19|20)\d{2}\.|https?://\S+\.))\s+((?:[A-Z][A-Za-z0-9.\s'\u2019-]{1,40}\.\s+)?[\"\u201c].+[\"\u201d]\s+[A-Z].*(?:https?://|www\.|\b[a-z0-9-]+\.(?:com|org|edu|gov|net)/).*)$",
        text,
    )
    if m2:
        return [m2.group(1).strip(), m2.group(2).strip()]

    # Case 3: Chicago/MLA entry followed by 3-em dash / underscore repeated-author entry
    m3 = re.search(
        r"(?<=\.)\s+(?=[\-\u2013\u2014_]{3,}\.?\s+[A-Z\"\u201c])",
        text,
    )
    if m3:
        left = text[:m3.start()].strip()
        right = text[m3.end():].strip()
        if len(left) >= 20 and len(right) >= 20:
            return [left, right]

    # Case 4: Entry ending with URL/DOI (https?://\S+) followed by another bibliography entry
    for url_m in re.finditer(r"https?://\S+", text):
        after_pos = url_m.end()
        rem = text[after_pos:].strip()
        if not rem or len(rem) < 20:
            continue
        # Do not split before trailing access date / '[Online]. Available:' or '[St.]' surname prefix
        if (
            _ACCESS_OR_ONLINE_TAIL_RE.match(rem)
            or re.match(
                r"^(?:[\(\[]?(?:Accessed|Retrieved)\b|\(\s*\d{1,2}\.?\s*[./-]\s*\d{1,2}\.?\s*[./-]\s*(?:19|20)\d{2}\s*\)|(?:St\.|De|Van|Von)\s*$)",
                rem,
                re.I,
            )
        ):
            continue
        # Subcase 4a: Remainder starts with a new entry containing an APA parenthetical year/(n.d.) or Chicago/Harvard author-year within 165 chars
        if (
            re.match(r"^[A-Z0-9\"\u201c]", rem)
            and re.search(
                r"(?:\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)\b|(?:[.,]\s*|\.\s+)(?:18|19|20)\d{2}[a-z]?(?:\s*,\s*\([a-z]\))?[.,]\s+[A-Z\"\u201c])",
                rem[:165],
                re.IGNORECASE,
            )
        ):
            left = text[:after_pos].strip()
            return [left, rem]
        # Subcase 4b: Remainder starts with a quoted title or Corporate Author + Title + URL
        if (
            re.match(r"^(?:[\"\u201c][A-Z]|[A-Z][A-Za-z0-9\s&.'\u2019-]{2,60}\.\s+[A-Z0-9\"\u201c])", rem)
            and re.search(r"https?://\S+", rem)
        ):
            left = text[:after_pos].strip()
            return [left, rem]

    # Case 5: APA/Chicago/Harvard book or article ending with Publisher/Venue followed by another Author (Year) / Author. Year. entry
    m5 = re.search(
        r"((?:\(\s*(?:19|20)\d{2}[^)]*\)\.\s+[^.]+?\.\s+[A-Z][A-Za-z&\s]+?(?:Publishers?|Press|Books|Inc\.|Ltd\.)\.)"
        r"|(?:\b[A-Z][A-Za-z.\s]+:\s+[A-Z][A-Za-z&\s.,]+?,\s*(?:19|20)\d{2}\.))\s+"
        r"(?=[A-Z\"\u201c][^\n]{5,}(?:\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?)|https?://\S+))",
        text,
    )
    if m5:
        split_at = m5.end(1)
        left = text[:split_at].strip()
        right = text[split_at:].strip()
        if len(left) >= 25 and len(right) >= 25 and not _ACCESS_OR_ONLINE_TAIL_RE.match(right):
            return [left, right]

    # Case 6: Glued APA / Harvard entries where a new Personal or Corporate Author + Year starts mid-string
    for m6 in re.finditer(
        r"(?<![,&])\s+"
        r"(?=(?:"
        r"[A-ZÀ-Ý][a-zA-ZÀ-ÿ'\u2019-]+(?:\s+[A-ZÀ-Ý][a-zA-ZÀ-ÿ'\u2019-]+)?,\s*(?:[A-ZÀ-Ý]\.\s*)+"
        r"(?:(?:,\s*|\s+(?:&|and)\s+)[A-ZÀ-Ý][a-zA-ZÀ-ÿ'\u2019-]+,\s*(?:[A-ZÀ-Ý]\.\s*)+)*"
        r"\s*(?:\(\s*(?:19|20)\d{2}[a-z]?\s*\)\.?|(?:19|20)\d{2}[a-z]?\.\s+[A-Z\"\u201c])"
        r"|(?:World\s+Bank|Department\s+of\s+[A-Z][A-Za-z\s]+(?:\([A-Z]+\))?|OECD|Ministry\s+of\s+[A-Z][A-Za-z\s]+)"
        r"[.,]\s*(?:19|20)\d{2}[a-z]?[.,]\s+[A-Z\"\u201c]"
        r"))",
        text,
    ):
        left = text[:m6.start()].strip()
        right = text[m6.end():].strip()
        if (
            len(left) >= 45
            and len(right) >= 35
            and re.search(r"\b(?:18|19|20)\d{2}\b", left)
            and not re.search(r"\b(?:In|in|by|and|ed\.|eds\.|edited\s+by)\s*$", left)
        ):
            return [left, right]

    return [text]


def _split_merged_raw_reference(raw_ref_text: str) -> list[str]:
    """Split a GROBID raw_reference when it accidentally glues 2 or more entries."""
    if not raw_ref_text:
        return []
    text = _normalize_raw_ref_text(raw_ref_text)
    segments = [text]
    changed = True
    while changed and len(segments) < 6:
        changed = False
        new_segments: list[str] = []
        for seg in segments:
            parts = _split_single_merged_raw_reference(seg)
            if len(parts) > 1:
                changed = True
                new_segments.extend(parts)
            else:
                new_segments.append(seg)
        segments = new_segments
    return segments


def _parse_raw_bib_segment(
    raw_seg: str,
    entry_id: str,
    *,
    page: int | None = None,
) -> GrobidBibEntry:
    """Parse a single raw bibliography segment that was split from a multi-entry biblStruct."""
    pre_norm_seg = raw_seg or ""
    seg = _normalize_raw_ref_text(pre_norm_seg)
    url, doi = _extract_url_and_doi_from_raw(seg, pre_norm_raw_ref=pre_norm_seg)
    doi_wrap_candidates = (
        collect_line_wrap_doi_variants(pre_norm_seg, doi, allow_spaced_hyphen=True)
        if pre_norm_seg and doi
        else []
    )
    url_wrap_candidates = (
        collect_line_wrap_url_variants(pre_norm_seg, url)
        if pre_norm_seg and url
        else []
    )

    authors: list[GrobidAuthor] = []
    title: str | None = None
    venue: str | None = None
    year: str | None = None

    # Strip URL/DOI from a working copy for cleaner text parsing
    seg_no_url = re.sub(r"\s*(?:https?://|www\.)\S+\s*", " ", seg).strip()
    seg_no_url = re.sub(
        r"\s*\bAccessed\s+\d{1,2}\s+[A-Za-z.]+\s+(?:19|20)\d{2}\.?\s*$",
        "",
        seg_no_url,
        flags=re.IGNORECASE,
    ).strip()

    # 1. Check for APA style with parenthetical year / (n.d.) in the first 70% of the entry
    # Exclude Chicago journal parenthetical years where head already contains a quoted title or volume/issue
    apa_yr_m = re.search(
        r"\(\s*(?P<yr>(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)(?:\s*,\s*[A-Za-z]+\.?(?:\s+\d{1,2})?)?\s*\)\.?",
        seg_no_url,
        re.IGNORECASE,
    )
    if (
        apa_yr_m
        and apa_yr_m.start() <= max(180, int(len(seg_no_url) * 0.75))
        and not re.search(r"[\"\u201c\u201d]|\b(?:vol\.|no\.)\s*\d", seg_no_url[:apa_yr_m.start()], re.I)
        and not seg_no_url[apa_yr_m.end():].lstrip().startswith(":")
    ):
        yr_token = apa_yr_m.group("yr").strip()
        if re.match(r"^(?:19|20)\d{2}", yr_token):
            year = yr_token[:4]
        head = seg_no_url[:apa_yr_m.start()].strip().rstrip(".")
        tail = seg_no_url[apa_yr_m.end():].strip()

        # Split tail into sentences avoiding abbreviations like vs., Dr., U.S.
        tail_parts = [
            p.strip().rstrip(".")
            for p in re.split(
                r"(?<!\bvs)(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bJr)(?<!\bSr)(?<!\bSt)(?<!\bNo)(?<!\bVol)(?<!\bEd)(?<!\bpp)(?<!\b[A-Z])\.\s+",
                tail,
            )
            if p.strip()
        ]

        # Detect Title-first anonymous APA entry:
        # e.g. "CAC payback period vs LTV: CAC ratio. (2022). MetricHQ."
        # or "What is IREC -Experimental Sounding Rocket Association. (n.d.). Experimental Sounding Rocket Association."
        is_title_first = False
        if len(tail_parts) <= 1 and head:
            if (
                any(ch in head for ch in (":", "?", "|"))
                or re.search(
                    r"\b(?:what\s+is|how\s+to|metrics\s+for|state\s+of|top\s+\d+|top\s+fitness|growth|statistics|payback\s+period)\b",
                    head,
                    re.I,
                )
            ):
                is_title_first = True

        if is_title_first:
            title = head
            if tail_parts:
                venue = tail_parts[0]
                authors.append(GrobidAuthor(full_name=venue, first_name=None, last_name=venue))
        else:
            # Parse personal authors ("Surname, I. I., & Surname2, I.") or corporate author
            pers_matches = list(
                re.finditer(
                    r"([A-ZÀ-Ý][A-Za-zÀ-ÿ'\u2019-]+),\s*((?:[A-ZÀ-Ý]\.\s*)+)",
                    head,
                )
            )
            if pers_matches:
                for pm in pers_matches:
                    sn = pm.group(1).strip()
                    fn = pm.group(2).strip().rstrip(".")
                    authors.append(
                        GrobidAuthor(full_name=f"{sn}, {fn}", first_name=fn, last_name=sn)
                    )
            elif head:
                authors.append(GrobidAuthor(full_name=head, first_name=None, last_name=head))

            if tail_parts:
                title = tail_parts[0]
                if len(tail_parts) >= 2:
                    venue = re.sub(r",\s*\d+.*$", "", tail_parts[1]).strip()

        return GrobidBibEntry(
            id=entry_id,
            authors=authors,
            title=title,
            year=year,
            venue=venue,
            doi=doi,
            url=url,
            raw_reference=seg,
            raw_xml="",
            doi_wrap_candidates=doi_wrap_candidates,
            url_wrap_candidates=url_wrap_candidates,
            page=page,
        )

    # 2. Non-APA (MLA / Chicago / Harvard): extract year
    non_accessed = re.sub(
        r"\bAccessed\s+\d{1,2}\s+[A-Za-z.]+\s+(?:19|20)\d{2}\.?",
        "",
        seg_no_url,
        flags=re.IGNORECASE,
    )
    non_accessed = re.sub(
        r"\b10\.\d{4,9}/\S+|\barxiv\s*:\s*\d{4}\.\d+(?:v\d+)?"
        r"|\b(?:pp?\.?|pages?|tr(?:ang|\.)?|vol(?:ume)?\.?|no\.?|iss(?:ue)?\.?|art(?:icle)?(?:\s+(?:no|id)\.?)?|lncs|lnai)\s*[A-Za-z]?\d+(?:\s*[-–—‑]\s*[A-Za-z]?\d+)?\b"
        r"|(?<=[\d\)])\s*:\s*\d+(?:\s*[-–—‑]\s*\d+)?\b"
        r"|\b\d{3,5}\s*[-–—‑]\s*\d{3,5}\b",
        " ",
        non_accessed,
        flags=re.IGNORECASE,
    )
    years = re.findall(r"\b((?:19|20)\d{2})\b", non_accessed)
    if years:
        year = years[-1] if re.search(r",\s*(?:19|20)\d{2}\.?$", non_accessed) else years[0]
    else:
        acc_years = re.findall(r"\b((?:19|20)\d{2})\b", seg)
        if acc_years:
            year = acc_years[-1]

    # Check if starts with 3-em dash / underscore repeated author: "________. Music Business..."
    dash_m = re.match(r"^[\-\u2013\u2014_]{3,}\.?\s+(.+)$", seg_no_url)
    work_seg = dash_m.group(1).strip() if dash_m else seg_no_url

    # Check if starts with Chicago Author-Date / Harvard author-year: "Author(s). YYYY. Title..." or "Author(s), YYYY. Title..."
    cad_seg_m = (
        re.match(
            r"^(?P<head>[A-ZÀ-Ý][^\"\u201c]{1,180}?)[.,]\s+(?P<yr>(?:18|19|20)\d{2}[a-z]?(?:\s*,\s*\([a-z]\))?)[.,:]\s+(?P<tail>.+)$",
            work_seg,
        )
        if not dash_m
        else None
    )
    if cad_seg_m and not re.search(
        r"\b(?:Press|Publishers?|Publishing|Books|Inc|Ltd|pp|vol|no|ed|Accessed|Retrieved)\s*$",
        cad_seg_m.group("head"),
        re.IGNORECASE,
    ):
        year = cad_seg_m.group("yr")[:4]
        head = cad_seg_m.group("head").strip().rstrip(".,")
        tail = cad_seg_m.group("tail").strip()
        pers_matches = list(
            re.finditer(
                r"([A-ZÀ-Ý][A-Za-zÀ-ÿ'\u2019-]+),\s*((?:[A-ZÀ-Ý]\.\s*)+|[A-ZÀ-Ý][a-zA-ZÀ-ÿ'\u2019.-]+)",
                head,
            )
        )
        if pers_matches:
            for pm in pers_matches:
                sn = pm.group(1).strip()
                fn = pm.group(2).strip().rstrip(".,")
                if sn.lower() not in {"ed", "eds"}:
                    authors.append(
                        GrobidAuthor(full_name=f"{sn}, {fn}", first_name=fn, last_name=sn)
                    )
        elif head:
            authors.append(GrobidAuthor(full_name=head, first_name=None, last_name=head))
        q_tail_m = re.match(r"^[\"\u201c]([^\"\u201d]+)[\"\u201d]\.?\s*(.*)$", tail)
        if q_tail_m:
            title = q_tail_m.group(1).strip().rstrip(".,")
            rem_v = q_tail_m.group(2).strip().rstrip(".")
            if rem_v:
                venue = re.sub(r",\s*\d+.*$", "", rem_v).strip()
        else:
            t_parts = [
                p.strip().rstrip(".")
                for p in re.split(r"(?<!\bvs)(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bJr)(?<!\bSr)(?<!\bSt)(?<!\b[A-Z])\.\s+", tail)
                if p.strip()
            ]
            if t_parts:
                title = t_parts[0]
                if len(t_parts) >= 2:
                    venue = t_parts[1]
        return GrobidBibEntry(
            id=entry_id,
            authors=authors,
            title=title,
            year=year,
            venue=venue,
            doi=doi,
            url=url,
            raw_reference=seg,
            raw_xml="",
            doi_wrap_candidates=doi_wrap_candidates,
            url_wrap_candidates=url_wrap_candidates,
            page=page,
        )

    # Check if has quoted title: [Author.] "Title." Venue...
    q_m = re.match(
        r"^(?:([A-Z][^\"\u201c]{1,80}?)\.\s+)?[\"\u201c](.+)[\"\u201d]\.?\s*([A-Za-z0-9][^,.:]+)?",
        work_seg,
    )
    if q_m:
        lead_author = (q_m.group(1) or "").strip().rstrip(".")
        title = q_m.group(2).strip().rstrip(".,")
        if q_m.group(3):
            venue = q_m.group(3).strip().rstrip(".")
        if not dash_m:
            if lead_author and "," in lead_author:
                sn, fn = [p.strip() for p in lead_author.split(",", 1)]
                authors.append(GrobidAuthor(full_name=f"{sn}, {fn}", first_name=fn, last_name=sn))
            else:
                auth_label = lead_author or venue
                if auth_label:
                    authors.append(
                        GrobidAuthor(full_name=auth_label, first_name=None, last_name=auth_label)
                    )
    elif dash_m:
        # Unquoted book with repeated author dash: "Music Business Essentials: A Guide... Foreword by..."
        t_m = re.match(r"^([^.]+)\.", work_seg)
        if t_m:
            title = t_m.group(1).strip()
    else:
        # MLA/Chicago Author: "Surname, Firstname. Title. [City: Publisher,] Year"
        mla_m = re.match(
            r"^([A-Z][A-Za-z'\u2019-]+),\s*([A-Z][A-Za-z.\s-]*?)\.\s+([^.]+)\.",
            work_seg,
        )
        if mla_m:
            sn = mla_m.group(1).strip()
            fn = mla_m.group(2).strip().rstrip(".")
            authors.append(
                GrobidAuthor(full_name=f"{sn}, {fn}", first_name=fn, last_name=sn)
            )
            title = mla_m.group(3).strip().rstrip(".")
        else:
            # Corporate or dictionary entry: "Amen Clinics. Brain SPECT." or "Natural Theology, Merriam-Webster,"
            corp_m = re.match(r"^([A-Z][A-Za-z0-9\s&'\u2019-]+?)\.\s+([^.]+)\.?", work_seg)
            if corp_m:
                org = corp_m.group(1).strip()
                authors.append(GrobidAuthor(full_name=org, first_name=None, last_name=org))
                title = corp_m.group(2).strip().rstrip(".")
            else:
                dict_m = re.match(r"^([A-Z][A-Za-z0-9\s&'\u2019-]+?),\s+([A-Z][A-Za-z0-9\s&'\u2019-]+?)[.,]?$", work_seg)
                if dict_m:
                    title = dict_m.group(1).strip()
                    venue = dict_m.group(2).strip()
                    authors.append(GrobidAuthor(full_name=venue, first_name=None, last_name=venue))

    return GrobidBibEntry(
        id=entry_id,
        authors=authors,
        title=title,
        year=year,
        venue=venue,
        doi=doi,
        url=url,
        raw_reference=seg,
        raw_xml="",
        doi_wrap_candidates=doi_wrap_candidates,
        url_wrap_candidates=url_wrap_candidates,
        page=page,
    )


_CLEAN_BIB_NOTE_DISQUALIFIER_RE = re.compile(
    r"(?:\b(?:ibid|op\.\s*cit|loc\.\s*cit)\b"
    r"|(?:\.\s*){4,}"
    rf"|^\s*\d+\.\s+(?:ibid\b|{_UPPER_LATIN_VN}{_LOWER_LATIN_VN}+\s+{_UPPER_LATIN_VN}{_LOWER_LATIN_VN}+,)"
    r"|^\s*(?:See\s+(?:also\b)?|Cf\.|Original\s+italic|For\s+an?\s+analysis\b))",
    re.IGNORECASE,
)
_CLEAN_BIB_HEAD_FORM_RE = re.compile(
    r"^\s*(?:"
    r"\[\d+\]"
    rf"|\d+\.\s+{_UPPER_LATIN_VN}(?:{_ALPHA_LATIN_VN}|['\u2019\-]){{1,25}},\s*{_UPPER_LATIN_VN}"
    rf"|{_UPPER_LATIN_VN}(?:{_ALPHA_LATIN_VN}|['\u2019\-]){{1,25}},\s+{_UPPER_LATIN_VN}"
    r"|[-–—]{2,}\."
    r")"
)


def _entries_look_like_clean_structured_bib(entries: list[GrobidBibEntry]) -> bool:
    """Return True only when preceding entries clearly form a structured bibliography
    rather than Chicago NB body footnotes, endnotes, TOC lines, or preliminary CV prose."""
    if not entries:
        return False
    bib_form_count = 0
    for e in entries:
        raw = (e.raw_reference or "").strip()
        if _CLEAN_BIB_NOTE_DISQUALIFIER_RE.search(raw):
            return False
        if len(raw) > 350 and not e.doi and "http" not in raw.lower():
            return False
        if _CLEAN_BIB_HEAD_FORM_RE.match(raw):
            bib_form_count += 1
    return (bib_form_count / len(entries)) >= 0.75


def _extract_bibliography(root: ET.Element) -> list[GrobidBibEntry]:
    """Trích <listBibl>/<biblStruct>. Skip entry ở <teiHeader> (chỉ là metadata).

    GROBID trả biblStruct ở 2 nơi:
        - <teiHeader>/<fileDesc>/<sourceDesc> → metadata bài báo
        - <back>/<listBibl> → danh sách references

    Mình chỉ lấy các entry trong <listBibl>.
    """
    entries: list[GrobidBibEntry] = []
    for bibl in root.findall(f".//{_TEI}biblStruct"):
        entry_id = (
            bibl.get("{http://www.w3.org/XML/1998/namespace}id")
            or bibl.get("id")
            or ""
        )
        # Skip entry không có id → likely là header metadata
        if not entry_id:
            continue

        bib_page = _parse_tei_coords_page(bibl)

        # Raw reference note (if provided by GROBID) — preserve pre-normalized text BEFORE
        # _normalize_raw_ref_text() destroys "- " / EOL line-wrap provenance.
        raw_ref_el = bibl.find(f".//{_TEI}note[@type='raw_reference']")
        pre_norm_raw_ref = (
            "".join(raw_ref_el.itertext()).strip()
            if raw_ref_el is not None
            else ""
        )
        raw_ref_text = _normalize_raw_ref_text(pre_norm_raw_ref) if pre_norm_raw_ref else ""

        if raw_ref_text:
            # 0. Merge broken decimal section-title continuation (e.g. 43.pdf b4 "Slovenia: 3." + b5 "9 Start-Up Funding...")
            # or broken signed S3/query-string URL continuation (e.g. 100.pdf b18 + b19) into the previous entry.
            if entries and (
                (
                    re.search(r":\s*\d+\.$", entries[-1].raw_reference or "")
                    and re.match(r"^\d+\s+[A-Z]", raw_ref_text)
                )
                or re.match(
                    r"^[A-Za-z0-9_%+=-]{12,}\s*&(?:X-Amz-|hash=|host=|pii=|tid=|sid=)",
                    raw_ref_text,
                )
            ):
                prev = entries[-1]
                glued_pre_norm = f"{prev.raw_reference} {pre_norm_raw_ref}".strip()
                if re.search(r":\s*\d+\.$", prev.raw_reference or "") and re.match(r"^\d+\s+[A-Z]", raw_ref_text):
                    glued_raw = _normalize_raw_ref_text(f"{prev.raw_reference}{raw_ref_text}")
                else:
                    glued_raw = _normalize_raw_ref_text(f"{prev.raw_reference}{raw_ref_text}")
                prev.raw_reference = glued_raw
                new_url, new_doi = _extract_url_and_doi_from_raw(
                    glued_raw, bibl, pre_norm_raw_ref=glued_pre_norm
                )
                if new_url and (not prev.url or len(new_url) > len(prev.url)):
                    prev.url = new_url
                if new_doi and not prev.doi:
                    prev.doi = new_doi
                if prev.doi and (pre_norm_raw_ref or bibl.find(f".//{_TEI}idno[@type='DOI']") is not None):
                    p0_doi_el = bibl.find(f".//{_TEI}idno[@type='DOI']")
                    p0_raw_idno = (p0_doi_el.text or "").strip() if p0_doi_el is not None else ""
                    p0_wraps: list[str] = []
                    if pre_norm_raw_ref:
                        p0_wraps.extend(
                            collect_line_wrap_doi_variants(
                                glued_pre_norm, prev.doi, allow_spaced_hyphen=True
                            )
                        )
                    if p0_raw_idno:
                        p0_wraps.extend(
                            collect_line_wrap_doi_variants(
                                p0_raw_idno, prev.doi, allow_spaced_hyphen=True
                            )
                        )
                    prev.doi_wrap_candidates = _merge_wrap_candidate_lists(
                        prev.doi_wrap_candidates,
                        p0_wraps,
                        exclude=prev.doi,
                        is_url=False,
                    )
                if prev.url and pre_norm_raw_ref:
                    prev.url_wrap_candidates = _merge_wrap_candidate_lists(
                        prev.url_wrap_candidates,
                        collect_line_wrap_url_variants(glued_pre_norm, prev.url),
                        exclude=prev.url,
                        is_url=True,
                    )
                if re.match(r"^\d+\s+[A-Z]", raw_ref_text):
                    m_rest_t = re.match(r"^(\d+\s+[^.]+?)\.(?:\s*https?://|\s|$)", raw_ref_text)
                    if m_rest_t and prev.title:
                        prev.title = f"{prev.title}.{m_rest_t.group(1).strip()}"
                continue

            xml_titles_low = " ".join(
                "".join(t_el.itertext()).strip().lower()
                for t_el in bibl.findall(f".//{_TEI}title")
                if "".join(t_el.itertext()).strip()
            )
            prev_looks_like_structured_bib = _entries_look_like_clean_structured_bib(entries)

            # 1. If GROBID started <listBibl> inside body footnotes, TOC, or preliminary CV lists
            # and this entry is a standalone heading or ends with a glued section heading
            # ("Bibliography", "References", "Works Cited", "List of references"),
            # discard preceding non-bibliography entries and skip this heading pseudo-entry.
            end_hdr_m = re.search(
                r"(?:^|\.\s+|(?:\.\s*){3,}|(?:https?://\S+|10\.\d{4,9}/\S+)\s+)"
                r"(?:List\s+of\s+(?:References|Bibliography)|Bibliography|References|Works\s+Cited)\s*$",
                raw_ref_text,
                re.IGNORECASE,
            )
            if end_hdr_m:
                prefix_before_end_hdr = raw_ref_text[: end_hdr_m.start()].strip()
                is_pure_heading = end_hdr_m.start() == 0
                is_list_of_hdr = bool(
                    re.search(r"list\s+of\s+(?:references|bibliography)\s*$", end_hdr_m.group(0), re.IGNORECASE)
                )
                is_after_author_year = bool(
                    re.search(
                        r"\(\s*(?:18|19|20)\d{2}[a-z]?\s*\)$|\b(?:18|19|20)\d{2}[a-z]?$",
                        prefix_before_end_hdr,
                    )
                )
                hdr_in_xml_title = any(
                    kw in xml_titles_low for kw in ("bibliography", "references", "works cited")
                )
                if is_pure_heading:
                    if not prev_looks_like_structured_bib or is_list_of_hdr:
                        entries.clear()
                    continue
                if is_list_of_hdr and not hdr_in_xml_title:
                    entries.clear()
                    continue
                if (
                    not prev_looks_like_structured_bib
                    and not is_after_author_year
                    and not hdr_in_xml_title
                ):
                    entries.clear()
                    continue

            # 2. If raw_ref_text contains a footnote followed by "Bibliography [Primary Sources] <Entry>",
            # discard preceding footnotes (only when prior entries are not structured bib entries)
            # and parse only the bibliography entry after the heading — never when the matched token
            # is actually the paper's title right after "Author (YYYY).".
            bib_hdr_m = re.search(
                r"(?:^|\.\s+|\d+\.\s+)(?:Bibliography|References|Works\s+Cited)(?:\s+(?:Primary|Secondary)\s+Sources)?\s+(?=[\"\u201cA-Z])",
                raw_ref_text,
            )
            if bib_hdr_m:
                prefix_before_hdr = raw_ref_text[: bib_hdr_m.start()].strip()
                after_author_year_hdr = bool(
                    re.search(
                        r"(?:\(\s*(?:18|19|20)\d{2}[^)]*\)|\b(?:18|19|20)\d{2}[a-z]?)$",
                        prefix_before_hdr,
                    )
                )
                matched_kw_low = re.sub(r"^[\d.\s]+", "", bib_hdr_m.group(0)).strip().lower()
                tail_preview_low = raw_ref_text[bib_hdr_m.end() : bib_hdr_m.end() + 24].strip().lower()
                is_part_of_xml_title = bool(
                    xml_titles_low
                    and tail_preview_low
                    and f"{matched_kw_low} {tail_preview_low[:12]}".strip() in xml_titles_low
                )
                if not after_author_year_hdr and not is_part_of_xml_title:
                    if not prev_looks_like_structured_bib:
                        entries.clear()
                    raw_ref_text = raw_ref_text[bib_hdr_m.end() :].strip()
                    pre_hdr_m = re.search(
                        r"(?:^|\.\s+|\d+\.\s+)(?:Bibliography|References|Works\s+Cited)(?:\s+(?:Primary|Secondary)\s+Sources)?\s+(?=[\"\u201cA-Z])",
                        pre_norm_raw_ref,
                    )
                    pre_norm_tail = (
                        pre_norm_raw_ref[pre_hdr_m.end() :].strip()
                        if pre_hdr_m
                        else pre_norm_raw_ref
                    )
                    seg_entries: list[GrobidBibEntry] = []
                    for seg_idx, seg_text in enumerate(_split_merged_raw_reference(raw_ref_text)):
                        seg_id = entry_id if seg_idx == 0 else f"{entry_id}_{seg_idx}"
                        seg_entries.append(_parse_raw_bib_segment(seg_text, seg_id, page=bib_page))
                    if pre_norm_tail and seg_entries:
                        attach_wrap_candidates_from_raw(
                            pre_norm_tail, seg_entries, allow_spaced_hyphen=True
                        )
                    entries.extend(seg_entries)
                    continue

            # 3. Strip inline section subheaders (e.g. "The Baltimore Sun. ... Secondary Sources \"Antisemitic Legislation...\"")
            # Must occur at start of raw_ref_text or right after sentence-ending ". " (never mid-title).
            sub_hdr_m = re.search(
                r"(?:^|\.\s+)(?:Primary|Secondary)\s+Sources\s+(?=[\"\u201cA-Z])",
                raw_ref_text,
            )
            if sub_hdr_m:
                prefix_sub = raw_ref_text[: sub_hdr_m.start()].strip()
                after_author_year_sub = bool(
                    re.search(
                        r"(?:\(\s*(?:18|19|20)\d{2}[^)]*\)|\b(?:18|19|20)\d{2}[a-z]?)$",
                        prefix_sub,
                    )
                )
                sub_in_xml_title = (
                    "primary sources" in xml_titles_low or "secondary sources" in xml_titles_low
                )
                if not after_author_year_sub and not sub_in_xml_title:
                    tail_sub = raw_ref_text[sub_hdr_m.end() :].strip()
                    combined_segs: list[str] = []
                    if len(prefix_sub) >= 15:
                        combined_segs.extend(_split_merged_raw_reference(f"{prefix_sub}."))
                    if tail_sub:
                        combined_segs.extend(_split_merged_raw_reference(tail_sub))
                    seg_entries = []
                    for seg_idx, seg_text in enumerate(combined_segs):
                        seg_id = entry_id if seg_idx == 0 else f"{entry_id}_{seg_idx}"
                        seg_entries.append(_parse_raw_bib_segment(seg_text, seg_id, page=bib_page))
                    if pre_norm_raw_ref and seg_entries:
                        attach_wrap_candidates_from_raw(
                            pre_norm_raw_ref, seg_entries, allow_spaced_hyphen=True
                        )
                    entries.extend(seg_entries)
                    continue

        # If GROBID glued multiple bibliography entries into a single <biblStruct>,
        # split and parse each segment separately.
        split_segments = _split_merged_raw_reference(raw_ref_text)
        if len(split_segments) > 1:
            seg_entries = []
            for seg_idx, seg_text in enumerate(split_segments):
                seg_id = entry_id if seg_idx == 0 else f"{entry_id}_{seg_idx}"
                seg_entries.append(_parse_raw_bib_segment(seg_text, seg_id, page=bib_page))
            if pre_norm_raw_ref and seg_entries:
                attach_wrap_candidates_from_raw(
                    pre_norm_raw_ref, seg_entries, allow_spaced_hyphen=True
                )
            entries.extend(seg_entries)
            continue

        # Authors
        raw_authors: list[tuple[str, str]] = []
        for author_el in bibl.findall(f".//{_TEI}author"):
            pers = author_el.find(f"{_TEI}persName")
            if pers is None:
                org = author_el.find(f"{_TEI}orgName")
                if org is not None and org.text and org.text.strip():
                    raw_authors.append((org.text.strip(), ""))
                continue
            surname = pers.find(f"{_TEI}surname")
            forenames = [
                f.text.strip()
                for f in pers.findall(f"{_TEI}forename")
                if f.text and f.text.strip()
            ]
            sn = surname.text.strip() if surname is not None and surname.text else ""
            fn = " ".join(forenames)

            # Skip or fix standalone generational suffixes parsed as separate authors (e.g. "III, Tremper Longman")
            if sn.lower().rstrip(".") in {"iii", "ii", "iv", "jr", "sr"}:
                if fn:
                    # Keep fn as a pending forename for the next author node
                    raw_authors.append(("", fn))
                continue
            if (
                sn
                and not fn
                and raw_authors
                and not raw_authors[-1][0]
                and raw_authors[-1][1]
            ):
                fn = raw_authors.pop()[1]

            # Fix GROBID splitting hyphenated Vietnamese initials into surname
            # e.g. forename="D H", surname=".-C. Nguyen" -> fn="D H.-C.", sn="Nguyen"
            if sn:
                hyph_m = re.match(r"^(\.?-[A-ZÀ-Ý]\.?)\s+(.+)$", sn)
                if hyph_m:
                    fn = f"{fn}{hyph_m.group(1)}".strip()
                    sn = hyph_m.group(2).strip()

            # Merge with previous author if GROBID split a hyphenated given name
            # across two <author> nodes: prev has sn="" & fn="L T", current has fn="-V" & sn="Pham"
            if (
                fn.startswith("-")
                and sn
                and raw_authors
                and not raw_authors[-1][0]
                and raw_authors[-1][1]
            ):
                prev_fn = raw_authors.pop()[1]
                fn = f"{prev_fn}{fn}"

            raw_authors.append((sn, fn))

        # Coalesce consecutive <author> nodes when GROBID split a compound surname or middle name
        # into a surname-less node (e.g. "Valentina Di Iasio" -> [("Di", "Valentina"), ("", "Iasio")],
        # "Huđek Kanižaj, Ivona" -> [("Kanižaj", "Huđek"), ("", "Ivona")],
        # "Tibor János Karlovitz" -> [("János", "Tibor"), ("", "Karlovitz")]).
        if raw_ref_text and len(raw_authors) >= 2:
            _PARTICLES = {
                "di", "de", "del", "della", "da", "dos", "das", "van", "von",
                "le", "la", "du", "st", "st.", "el", "al", "bin", "ibn",
            }
            coalesced_authors: list[tuple[str, str]] = []
            idx_a = 0
            while idx_a < len(raw_authors):
                sn1, fn1 = raw_authors[idx_a]
                if (
                    idx_a + 1 < len(raw_authors)
                    and sn1
                    and fn1
                    and not raw_authors[idx_a + 1][0]
                    and raw_authors[idx_a + 1][1]
                ):
                    fn2 = raw_authors[idx_a + 1][1].strip()
                    if f"{fn1} {sn1} {fn2}" in raw_ref_text:
                        if sn1.lower() in _PARTICLES:
                            coalesced_authors.append((f"{sn1} {fn2}", fn1))
                        else:
                            coalesced_authors.append((fn2, f"{fn1} {sn1}"))
                        idx_a += 2
                        continue
                    if f"{fn1} {sn1}, {fn2}" in raw_ref_text:
                        coalesced_authors.append((f"{fn1} {sn1}", fn2))
                        idx_a += 2
                        continue
                coalesced_authors.append((sn1, fn1))
                idx_a += 1
            raw_authors = coalesced_authors

        authors: list[GrobidAuthor] = []
        _DEGREE_TOKENS = {
            "phd", "md", "esq", "cscs", "rscc", "bs", "ms", "mph",
            "facsm", "fissn", "atc", "pt", "scs", "rn", "iii", "ii", "iv", "jr", "sr",
        }
        _DEGREE_PREFIX_RE = re.compile(
            r"^(?:phd|md|esq|cscs|rscc|bs|ms|mph|facsm|fissn|atc|pt|scs|rn)[.,;\s]+",
            re.IGNORECASE,
        )
        _DEGREE_SUFFIX_RE = re.compile(
            r"[\s,;]+(?:phd|md|esq|cscs|rscc|bs|ms|mph|facsm|fissn|atc|pt|scs|rn)[.,;]*$",
            re.IGNORECASE,
        )
        for sn, fn in raw_authors:
            sn = _DEGREE_SUFFIX_RE.sub("", _DEGREE_PREFIX_RE.sub("", sn.strip())).strip(" ,;")
            fn = _DEGREE_SUFFIX_RE.sub("", _DEGREE_PREFIX_RE.sub("", fn.strip())).strip(" ,;")
            if not sn and not fn:
                continue
            # Skip obvious non-author artifacts or standalone academic degree nodes from GROBID
            if f"{sn} {fn}".strip().lower() in ("cls token",):
                continue
            sn_tok = sn.lower().strip(".,; ")
            fn_tok = fn.lower().strip(".,; ")
            if (not sn_tok or sn_tok in _DEGREE_TOKENS) and (not fn_tok or fn_tok in _DEGREE_TOKENS):
                continue
            # Skip standard-body codes misparsed by GROBID as <persName><surname>Iso/Iec</surname></persName>
            # (preserve real mononym surnames like "Din" or "Cen" unless raw_ref_text cites a CEN/DIN/BS standard)
            if not fn_tok and (
                re.fullmatch(
                    r"(?:iso|iec|ieee|iso/iec(?:/ieee)?|itu(?:-t|-r)?|ansi|astm|nist|ietf|etsi|w3c|tcvn|qcvn)",
                    sn_tok,
                    re.IGNORECASE,
                )
                or (
                    sn_tok in {"cen", "din", "bs"}
                    and bool(re.search(r"\b(?:CEN|DIN|BS)\s*(?:EN\b|ISO\b|\d)", raw_ref_text or ""))
                )
            ):
                continue
            if sn_tok in ("iii", "ii", "iv", "jr", "sr") and " " in fn:
                parts_fn = fn.split()
                sn = parts_fn[-1]
                fn = " ".join(parts_fn[:-1])
            elif not fn and " " in sn and raw_ref_text and re.match(r"^(?:III|II|IV|Jr\.?|Sr\.?),\s+" + re.escape(sn), raw_ref_text):
                parts_sn = sn.split()
                sn = parts_sn[-1]
                fn = " ".join(parts_sn[:-1])
            authors.append(
                GrobidAuthor(
                    full_name=f"{sn}, {fn}".strip(", "),
                    first_name=fn or None,
                    last_name=sn or None,
                )
            )

        # Recover corporate/organization author from raw_reference when GROBID
        # omitted <author> or inverted/split a corporate name (e.g. "Security Risk Advisors. (n.d.-a)..." -> "Risk, Security")
        if raw_ref_text:
            org_m = re.match(
                r"^(?:\[\s*\d+\s*\]\s*)?([A-Z][A-Za-z0-9.\s&'\u2019-]{2,80}?)\.?\s*"
                r"(?:\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)\b|\.\s*[\"\u201c]|\.\s+(?:18|19|20)\d{2}[a-z]?[.:])",
                raw_ref_text,
                re.IGNORECASE,
            )
            if org_m:
                org_name = org_m.group(1).strip().rstrip(".")
                if not authors or (
                    "," not in org_name
                    and re.search(
                        r"\b(?:Advisors|Association|Organization|Institute|Society|Center|Centre|Project|Team|"
                        r"Developers|Clinics|Initiative|Foundation|Council|Commission|Committee|Agency|"
                        r"Administration|Academy|University|College|Press|Group|Corporation|Security|Goblin|Noble)\b",
                        org_name,
                        re.IGNORECASE,
                    )
                ):
                    authors = [
                        GrobidAuthor(full_name=org_name, first_name=None, last_name=org_name)
                    ]
            elif not authors:
                anon_m = re.match(
                    r"^[\"\u201c].+?[\"\u201d]\s*(?:(?:18|19|20)\d{2}[a-z]?\.\s*)?([A-Z][A-Za-z0-9\s&'\u2019-]{2,55}?)[,.]",
                    raw_ref_text,
                )
                if anon_m:
                    site_name = anon_m.group(1).strip().rstrip(".")
                    authors.append(
                        GrobidAuthor(full_name=site_name, first_name=None, last_name=site_name)
                    )

        # Clean any accidental URL or trailing quote glued into author names by GROBID
        for auth in authors:
            if auth.full_name and ("http://" in auth.full_name or "https://" in auth.full_name):
                cleaned_auth = re.sub(r"\.?\s*https?://\S+.*$", "", auth.full_name).strip().rstrip(".")
                auth.full_name = cleaned_auth
                if auth.last_name and ("http://" in auth.last_name or "https://" in auth.last_name):
                    auth.last_name = cleaned_auth

        # Title (article-level first, then monograph-level, skipping empty <title/> and access-date/URL boilerplate tags)
        _bogus_title_re = re.compile(
            r"^(?:#|https?://|www\.|%[0-9A-Fa-f]{2}|(?:\[?(?:Online|Internet|Trực\s+tuyến)\]?[.,:\s]*)?(?:Accessed|Retrieved|Visited|Available(?:\s+at)?|Truy\s+cập(?:\s+ngày|\s+tại)?|Địa\s+chỉ|Nguồn)\s*(?:[:\d]|http))",
            re.IGNORECASE,
        )
        title: str | None = None
        for xpath in (
            f".//{_TEI}title[@level='a']",
            f".//{_TEI}title[@level='m']",
            f".//{_TEI}title",
        ):
            for cand_el in bibl.findall(xpath):
                cand_text = "".join(cand_el.itertext()).strip()
                if cand_text and not _bogus_title_re.match(cand_text):
                    title = cand_text
                    break
            if title:
                break

        # Discard bogus URL fragment / anchor placed into <title> by GROBID
        if title and _bogus_title_re.match(title):
            title = None

        # Fallback: check <note> (excluding raw_reference) when <title/> is empty
        # (e.g. Flanagan [2020] where GROBID puts "JavaScript: The Definitive Guide, 7th Edition" in <note>)
        if not title:
            for note_el in bibl.findall(f"{_TEI}note"):
                if note_el.get("type") == "raw_reference":
                    continue
                note_text = "".join(note_el.itertext()).strip()
                if (
                    len(note_text) > 5
                    and not re.match(r"^(?:\d+(?:st|nd|rd|th)|th)\s+ed", note_text, re.I)
                    and not _bogus_title_re.match(note_text)
                ):
                    title = note_text
                    break

        # Fallback for authorless international standards (e.g. ISO/IEC/IEEE 29148:2018) where GROBID
        # leaves <title/> empty and puts the standard title inside <respStmt>/<orgName>
        if not title:
            for resp_org in bibl.findall(f".//{_TEI}respStmt/{_TEI}orgName"):
                resp_txt = "".join(resp_org.itertext()).strip()
                if len(resp_txt) >= 15 and not _bogus_title_re.match(resp_txt):
                    if raw_ref_text:
                        std_raw_m = re.match(
                            r"^(?:\[\s*\d+\s*\]\s*)?((?:ISO|IEC|IEEE|ITU|ANSI|ASTM|NIST|ETSI|W3C)[^,]{15,240})",
                            raw_ref_text,
                            re.IGNORECASE,
                        )
                        if std_raw_m:
                            title = std_raw_m.group(1).strip().rstrip(".,;")
                            break
                    title = resp_txt
                    break

        # Preserve non-DOI technical standard and legal statute <idno> codes
        # (e.g. <idno>ISO/IEC 25010:2023</idno>, <idno>Law No. 91/2025/QH15</idno>,
        # <idno>Luật số 91/2025/QH15 ngày 26/06/2025</idno>)
        for idno_el in bibl.findall(f".//{_TEI}idno"):
            if (idno_el.get("type") or "").strip().upper() == "DOI":
                continue
            idno_txt = "".join(idno_el.itertext()).strip().rstrip(".,;")
            if not idno_txt:
                continue
            is_std_idno = bool(
                re.match(
                    r"^(?:ISO|IEC|IEEE|ISO/IEC(?:/IEEE)?|ITU(?:-T|-R)?|ANSI|ASTM|NIST|IETF|RFC|ETSI|W3C|CEN|DIN|BS|TCVN|QCVN)\b.*\d",
                    idno_txt,
                    re.IGNORECASE,
                )
            )
            legal_idno_m = None if is_std_idno else _LEGAL_STATUTE_CODE_RE.search(idno_txt)
            if is_std_idno or legal_idno_m is not None:
                probe_txt = (
                    legal_idno_m.group(0) if legal_idno_m is not None else idno_txt
                ).lower()
                title_low = (title or "").lower()
                if title and idno_txt.lower() not in title_low and probe_txt not in title_low:
                    title_r = title.rstrip()
                    if (
                        title_r.endswith("(")
                        or re.search(r"(?:\bsố|\bNo\.?)$", title_r, re.IGNORECASE)
                        or title_r.count("(") > title_r.count(")")
                    ):
                        sep = "" if title_r.endswith("(") else " "
                        title = f"{title_r}{sep}{idno_txt}"
                    else:
                        title = f"{title}, {idno_txt}"
                elif not title:
                    title = idno_txt

        # Restore colon-prefixed package/dataset name dropped by GROBID before <title level="m">
        # (e.g. "J. Singer-Vine, pdfplumber: Plumb a PDF..." -> GROBID <title>="Plumb a PDF...")
        if title and ":" not in title and raw_ref_text and len(title) >= 12:
            colon_pref_m = re.search(
                rf"(?:^|,\s*)([A-Za-z0-9_.\-]+)\s*:\s*{re.escape(title[:28])}",
                raw_ref_text,
                re.IGNORECASE,
            )
            if colon_pref_m:
                pref_tok = colon_pref_m.group(1).strip()
                if (
                    len(pref_tok) >= 2
                    and not pref_tok[0].isdigit()
                    and not pref_tok.endswith(".")
                    and pref_tok.lower()
                    not in {
                        "in", "ed", "eds", "vol", "no", "pp", "ch", "chap", "part",
                        "see", "xem", "source", "nguon", "title", "note", "http",
                        "https", "doi", "url", "available", "accessed", "retrieved",
                    }
                ):
                    title = f"{pref_tok}: {title}"

        # Year
        year_el = bibl.find(f".//{_TEI}date[@type='published']")
        if year_el is None:
            year_el = bibl.find(f".//{_TEI}date")
        year: str | None = None
        if year_el is not None:
            when = year_el.get("when")
            if when and re.match(r"^(?:19|20)\d{2}", when):
                year = when[:4]

        # Some PDFs use author-year suffixes (``2018a. Title``).  GROBID can
        # occasionally attach that prefix to the analytic title and omit the
        # date element.  Recover the year/suffix and remove the artefact so
        # linking and metadata comparison see the actual title.
        if title:
            prefix = re.match(r"^(19|20)\d{2}([a-z])?\.\s+", title, re.I)
            if prefix:
                if year is None:
                    year = prefix.group(0)[:4]
                title = title[prefix.end():].strip()

        # Venue (journal-level title) — dùng .// để tìm trong <monogr>
        venue_el = bibl.find(f".//{_TEI}title[@level='j']")
        venue = "".join(venue_el.itertext()).strip() if venue_el is not None else None

        # Extract URL and DOI (including from raw_reference) and capture wrap provenance
        doi_el_raw = bibl.find(f".//{_TEI}idno[@type='DOI']")
        raw_idno_text = (doi_el_raw.text or "").strip() if doi_el_raw is not None else ""
        url, doi = _extract_url_and_doi_from_raw(
            raw_ref_text, bibl, pre_norm_raw_ref=pre_norm_raw_ref
        )
        doi_wrap_candidates: list[str] = []
        if doi:
            raw_doi_variants: list[str] = []
            if pre_norm_raw_ref:
                raw_doi_variants.extend(
                    collect_line_wrap_doi_variants(pre_norm_raw_ref, doi, allow_spaced_hyphen=True)
                )
            if raw_idno_text:
                raw_doi_variants.extend(
                    collect_line_wrap_doi_variants(raw_idno_text, doi, allow_spaced_hyphen=True)
                )
            doi_wrap_candidates = _merge_wrap_candidate_lists(
                [], raw_doi_variants, exclude=doi, is_url=False
            )
        url_wrap_candidates = (
            collect_line_wrap_url_variants(pre_norm_raw_ref, url)
            if pre_norm_raw_ref and url
            else []
        )

        # Merge continuation <biblStruct> fragments into the previous entry
        # (e.g. "EBSCOhost, https://doi.org/..." or "Industria Textila, 76(2), 249-256. https://doi.org/...")
        if (
            entries
            and title is None
            and raw_ref_text
            and _CONTINUATION_START_RE.match(raw_ref_text)
        ):
            prev = entries[-1]
            if doi and not prev.doi:
                prev.doi = doi
                prev.doi_wrap_candidates = _merge_wrap_candidate_lists(
                    prev.doi_wrap_candidates,
                    doi_wrap_candidates,
                    exclude=prev.doi,
                    is_url=False,
                )
            elif doi and prev.doi and normalize_doi(doi) == normalize_doi(prev.doi):
                prev.doi_wrap_candidates = _merge_wrap_candidate_lists(
                    prev.doi_wrap_candidates,
                    doi_wrap_candidates,
                    exclude=prev.doi,
                    is_url=False,
                )
            if year and not prev.year:
                prev.year = year
            if url and not prev.url:
                prev.url = url
                prev.url_wrap_candidates = _merge_wrap_candidate_lists(
                    prev.url_wrap_candidates,
                    url_wrap_candidates,
                    exclude=prev.url,
                    is_url=True,
                )
            elif url and prev.url and url.rstrip("/").lower() == prev.url.rstrip("/").lower():
                prev.url_wrap_candidates = _merge_wrap_candidate_lists(
                    prev.url_wrap_candidates,
                    url_wrap_candidates,
                    exclude=prev.url,
                    is_url=True,
                )
            if not prev.venue:
                j_m = re.match(r"^([A-Za-zÀ-ÿ0-9\s&':-]+?),\s*\d+", raw_ref_text)
                if j_m:
                    prev.venue = j_m.group(1).strip()
            prev.raw_reference = f"{prev.raw_reference} {raw_ref_text}".strip()
            continue

        # Discard bogus author-continuation fragment placed into <title> (e.g. ", Kandefelt, J" in 12.pdf)
        if title and re.match(r"^,\s*[A-Z][a-zA-Z'\u2019-]+,\s*[A-Z]\.?$", title.strip()):
            title = None

        # Recover quoted title from raw_reference when GROBID missed the title
        # or put the website/container name (e.g. "Project Gutenberg", "German History in Documents and Images") as the monograph title
        if raw_ref_text:
            q_match = re.search(r"[\"\u201c]([^\"\u201d]{3,220}?)[\"\u201d]", raw_ref_text)
            if q_match:
                q_title = q_match.group(1).strip().rstrip(".,")
                if not title or (
                    title.lower() != q_title.lower()
                    and f'"{title}' not in raw_ref_text
                    and f"\u201c{title}" not in raw_ref_text
                    and (
                        len(title.split()) <= 6
                        or (authors and title.lower() == (authors[0].full_name or "").lower())
                    )
                ):
                    if title and not venue:
                        venue = title
                    title = q_title

        # Fix Chicago/MLA entries where GROBID put co-author ("and Rudy Koshar") or middle name ("Gresham") as <title>
        if title and raw_ref_text:
            if re.match(r"^and\s+[A-Z][a-zA-Z.\s-]+$", title.strip()):
                co_m = re.search(rf"{re.escape(title.strip())}\.\s+([^.]+)\.", raw_ref_text)
                if co_m:
                    title = co_m.group(1).strip()
            elif len(title.split()) == 1 and authors:
                mid_m = re.match(
                    rf"^[A-Z][A-Za-z'\u2019-]+,\s*[A-Z]\.\s+{re.escape(title.strip())}\.\s+([^.]+)\.",
                    raw_ref_text,
                )
                if mid_m:
                    title = mid_m.group(1).strip()
            elif re.match(r"^(?:The\s+)?English\s+Standard(?:\s+Version)?\s+Bible\b", raw_ref_text, re.I):
                b_m = re.match(r"^((?:The\s+)?English\s+Standard(?:\s+Version)?\s+Bible)\b", raw_ref_text, re.I)
                if b_m:
                    b_name = b_m.group(1).strip()
                    authors = [GrobidAuthor(full_name=b_name, first_name=None, last_name=b_name)]
                    if title and title.lower() != b_name.lower() and not venue:
                        venue = title
                    title = b_name

        # Recover missing co-authors or compound surnames before (YYYY)/(n.d.) when GROBID
        # dropped co-authors or split multi-word surnames (e.g. "Santa Rosa Lana, G.", "dos Reis Alves, S. F.")
        if raw_ref_text:
            yr_parens_any = re.search(
                r"\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)\b",
                raw_ref_text,
                re.IGNORECASE,
            )
            if yr_parens_any and yr_parens_any.start() <= 320:
                auth_prefix_raw = raw_ref_text[:yr_parens_any.start()].strip()
                pers_list = list(
                    re.finditer(
                        r"([A-ZÀ-Ýa-zà-ÿ][A-Za-zÀ-ÿ'\u2019-]+(?:\s+[A-ZÀ-Ýa-zà-ÿ][A-Za-zÀ-ÿ'\u2019-]+){0,3}),\s*((?:[A-ZÀ-Ý]\.(?:\s*-\s*[A-ZÀ-Ý]\.)?\s*)+)",
                        auth_prefix_raw,
                    )
                )
                has_fragmented_author = any(
                    not a.first_name
                    or not a.last_name
                    or "." in (a.last_name or "").rstrip(".")
                    or "," in (a.last_name or "")
                    or (a.first_name or "").strip(". ") == ""
                    for a in authors
                )
                if pers_list and (
                    (len(authors) <= 1 and len(pers_list) > len(authors))
                    or (has_fragmented_author and len(pers_list) >= 2)
                ):
                    authors = [
                        GrobidAuthor(
                            full_name=f"{pm.group(1).strip()}, {pm.group(2).strip().rstrip('.')}",
                            first_name=pm.group(2).strip().rstrip("."),
                            last_name=pm.group(1).strip(),
                        )
                        for pm in pers_list
                    ]

        # Fix unquoted IEEE/APA/MLA book entries where GROBID places the book title
        # into <author> inside <monogr> and leaves title=None or sets title to the series/publisher
        if bibl.find(f"{_TEI}analytic") is None and raw_ref_text:
            # Determine where the author segment ends in raw_ref_text:
            # either at "(YYYY)" / "(n.d.)" or after the first author block in MLA ("Surname, Firstname.")
            auth_head_end = None
            yr_parens = re.search(
                r"\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)\b",
                raw_ref_text,
                re.IGNORECASE,
            )
            if yr_parens:
                auth_head_end = yr_parens.start()
            else:
                cad_yr_m = re.search(
                    r"(?<=[.,]\s)(?:18|19|20)\d{2}[a-z]?(?:/(?:18|19|20)\d{2})?\.\s+",
                    raw_ref_text[:220],
                )
                if cad_yr_m and not re.search(
                    r"\b(?:Press|Publishers?|Publishing|Books|Inc|Ltd|pp|vol|no|ed|Accessed|Retrieved)\s*[.,]\s*$",
                    raw_ref_text[:cad_yr_m.start()],
                    re.IGNORECASE,
                ):
                    auth_head_end = cad_yr_m.start()
                else:
                    mla_head = re.match(
                        r"^(?:III,\s*)?[A-Z][A-Za-z'\u2019-]+,\s*"
                        r"(?:"
                        r"[A-Z][a-zA-Z.\s-]+?,\s*and\s+(?:[A-Z]\.\s*|[A-Z][a-zA-Z-]+\s+)+[A-Z][a-zA-Z'\u2019-]+\."
                        r"|(?:[A-Z]\.\s*){1,3}"
                        r"|[A-Z][a-zA-Z-]+(?:\.|\s+(?:[A-Z]\.\s*){1,2})"
                        r")\s*",
                        raw_ref_text,
                    )
                    if mla_head:
                        auth_head_end = mla_head.end()

            had_removed_authors = False
            if auth_head_end is not None and len(authors) >= 2:
                auth_prefix = raw_ref_text[:auth_head_end].lower()
                kept_authors: list[GrobidAuthor] = []
                removed_authors: list[GrobidAuthor] = []
                for auth in authors:
                    ln = (auth.last_name or "").lower().strip()
                    if ln and ln in auth_prefix:
                        kept_authors.append(auth)
                    else:
                        removed_authors.append(auth)
                if kept_authors and removed_authors:
                    authors = kept_authors
                    had_removed_authors = True

            # Recover missing co-authors before (YYYY)/(n.d.) when GROBID only extracted the 1st author
            if yr_parens and len(authors) <= 1:
                auth_prefix_raw = raw_ref_text[:yr_parens.start()].strip()
                pers_list = list(
                    re.finditer(
                        r"([A-ZÀ-Ý][A-Za-zÀ-ÿ'\u2019-]+),\s*((?:[A-ZÀ-Ý]\.\s*)+)",
                        auth_prefix_raw,
                    )
                )
                if len(pers_list) > len(authors):
                    authors = [
                        GrobidAuthor(
                            full_name=f"{pm.group(1).strip()}, {pm.group(2).strip().rstrip('.')}",
                            first_name=pm.group(2).strip().rstrip("."),
                            last_name=pm.group(1).strip(),
                        )
                        for pm in pers_list
                    ]

            # If title is still None (or GROBID placed the book title into <author> or set title equal to author/publisher), recover from raw_ref_text
            if (
                not title
                or had_removed_authors
                or (authors and title.lower() == (authors[0].full_name or "").lower())
                or title.lower() in {"project gutenberg", "goodreads", "holman bible publishers"}
                or title.lower().startswith(("cambridge university press", "oxford university press", "holman bible"))
            ):
                old_title = title
                if yr_parens:
                    after_yr = re.sub(
                        r"^\(\s*(?:(?:19|20)\d{2}|n\.?\s*d\.?)[^)]*\)\.\s*",
                        "",
                        raw_ref_text[yr_parens.start():],
                        flags=re.IGNORECASE,
                    )
                    m_title = re.match(
                        r"^(.{3,200}?)(?<!\bvs)(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bSt)(?<!\bJr)(?<!\bSr)(?<!\bU\.S)(?<!\b[A-Z])\.(?:\s+|$)",
                        after_yr,
                    )
                    if m_title and not m_title.group(1).strip().lower().startswith(("http://", "https://")):
                        title = m_title.group(1).strip()
                elif auth_head_end is not None:
                    after_auth = raw_ref_text[auth_head_end:].strip()
                    after_auth = re.sub(
                        r"^(?:18|19|20)\d{2}[a-z]?(?:/(?:18|19|20)\d{2})?\.\s*",
                        "",
                        after_auth,
                    ).strip()
                    m_title = re.match(r"^([^.]{2,180})\.", after_auth)
                    if m_title and not re.match(r"^,\s*[A-Z]", m_title.group(1).strip()):
                        title = m_title.group(1).strip()
                if (
                    old_title
                    and title != old_title
                    and not venue
                    and not old_title.lower().startswith(("cambridge university press,", "https://", "http://", ","))
                ):
                    venue = old_title

            # Also support IEEE "B. Settles, Active Learning. Synthesis Lectures..."
            if len(authors) >= 2:
                last_auth = authors[-1]
                if (
                    last_auth.first_name
                    and last_auth.last_name
                    and len(last_auth.first_name) > 2
                    and len(last_auth.last_name) > 2
                ):
                    candidate_book_title = f"{last_auth.first_name} {last_auth.last_name}"
                    if re.search(
                        rf",\s*{re.escape(candidate_book_title)}\.\s+",
                        raw_ref_text,
                        re.IGNORECASE,
                    ):
                        authors.pop()
                        if title and not venue:
                            venue = title
                        title = candidate_book_title

        # Recover unquoted IEEE corporate-author entries when GROBID leaves <title> empty
        # (whether <analytic> is absent or carries only an empty <title/> / <idno type="DOI">,
        # e.g. "[32] International DOI Foundation, DOI Handbook, 2023, doi: 10.1000/182.")
        if not title and raw_ref_text:
            corp_ieee_m = _IEEE_UNQUOTED_CORP_RE.match(raw_ref_text.strip())
            if corp_ieee_m:
                org_cand = corp_ieee_m.group("org").strip().rstrip(".,;")
                title_cand = corp_ieee_m.group("title").strip().rstrip(".,;")
                yr_cand = corp_ieee_m.group("year").strip()[:4]
                if (
                    org_cand
                    and title_cand
                    and _CORP_ORG_KEYWORD_RE.search(org_cand)
                    and not _is_disqualified_corp_org(org_cand)
                    and not _bogus_title_re.match(title_cand)
                ):
                    title = title_cand
                    if not year and yr_cand:
                        year = yr_cand
                    if not authors or (
                        len(authors) == 1
                        and "," not in org_cand
                        and (authors[0].last_name or "").strip().lower()
                        in org_cand.lower().split()
                    ):
                        authors = [
                            GrobidAuthor(
                                full_name=org_cand,
                                first_name=None,
                                last_name=org_cand,
                            )
                        ]

        # Recover social media post title (e.g. "Daily Wire. X. @realDailyWire, October 5, 2024.")
        if not title and raw_ref_text:
            sm_m = re.search(r"\b(X\.\s+@[A-Za-z0-9_]+),\s+[A-Za-z]+\s+\d{1,2},\s+(?:19|20)\d{2}", raw_ref_text)
            if sm_m:
                title = sm_m.group(1).strip()
                if not venue:
                    venue = "X"
                if authors and authors[0].full_name.endswith(" X"):
                    cleaned = authors[0].full_name[:-2].strip().rstrip(",.")
                    authors = [GrobidAuthor(full_name=cleaned, first_name=None, last_name=cleaned.split(",")[0].strip())]

        # Recover OSCOLA book title & authors when GROBID placed the book title (or main title before ':') into <author>
        # e.g. "Butler J, Undoing Gender (Routledge 2004)" or "Adler L, Gay Priori: A Queer Critical Legal Studies Approach to Law Reform (1st ed, Duke University Press 2018)"
        if raw_ref_text and (not title or len(authors) >= 2):
            oscola_m = re.match(
                r"^(?P<authors>[A-ZÀ-Ý][A-Za-zÀ-ỹ'\u2019\-]+\s+[A-Z]{1,3}(?:\s*(?:,\s*|\s+and\s+|\s*&\s*)[A-ZÀ-Ý][A-Za-zÀ-ỹ'\u2019\-]+\s+[A-Z]{1,3})*),\s+"
                r"(?P<title>[^()]{2,160}?)\s*\((?P<imprint>[^()]*?\b(?P<yr>(?:18|19|20)\d{2})[a-z]?)\)\s*\.?$",
                raw_ref_text.strip(),
            )
            if oscola_m:
                oscola_authors: list[GrobidAuthor] = []
                for am in re.finditer(
                    r"([A-ZÀ-Ý][A-Za-zÀ-ỹ'\u2019\-]+)\s+([A-Z]{1,3})\b",
                    oscola_m.group("authors"),
                ):
                    sn_o, fn_o = am.group(1).strip(), am.group(2).strip()
                    oscola_authors.append(
                        GrobidAuthor(
                            full_name=f"{sn_o}, {fn_o}",
                            first_name=fn_o,
                            last_name=sn_o,
                        )
                    )
                if not title or (oscola_authors and len(oscola_authors) < len(authors)):
                    title = oscola_m.group("title").strip().rstrip(".,")
                    year = year or oscola_m.group("yr")
                    imprint_pub = re.sub(
                        r"\b(?:18|19|20)\d{2}[a-z]?\b", "", oscola_m.group("imprint")
                    ).strip(" ,;:")
                    if imprint_pub and not venue:
                        venue = imprint_pub
                    if oscola_authors:
                        authors = oscola_authors

        # Recover unquoted multi-author book entry when GROBID left both title and authors empty
        # e.g. "Ferguson, N., Schneier, B., Kohno, T. Cryptography Engineering: Design Principles and Practical Applications. Wiley, 2010."
        if not title and not authors and raw_ref_text:
            multi_book_m = re.match(
                r"^(?P<authors>(?:[A-ZÀ-Ý][A-Za-zÀ-ỹ'\u2019\-]+,\s*(?:[A-ZÀ-Ý]\.\s*)+(?:,\s*|\s+(?:and|&)\s+)?)+)\s+"
                r"(?P<title>[^.]{4,200}?)\.\s*(?:(?P<venue>[^.]+?),\s*)?(?P<yr>(?:18|19|20)\d{2})\b",
                raw_ref_text.strip(),
            )
            if multi_book_m:
                title = multi_book_m.group("title").strip()
                year = year or multi_book_m.group("yr")
                if multi_book_m.group("venue") and not venue:
                    venue = multi_book_m.group("venue").strip()
                for pm in re.finditer(
                    r"([A-ZÀ-Ý][A-Za-zÀ-ỹ'\u2019\-]+),\s*((?:[A-ZÀ-Ý]\.\s*)+)",
                    multi_book_m.group("authors"),
                ):
                    sn_b = pm.group(1).strip()
                    fn_b = pm.group(2).strip().rstrip(".")
                    authors.append(
                        GrobidAuthor(
                            full_name=f"{sn_b}, {fn_b}",
                            first_name=fn_b,
                            last_name=sn_b,
                        )
                    )

        # Recover truncated title when GROBID stopped at an abbreviation ("vs.", "Dr.") or line-wrap preposition
        if title and raw_ref_text and re.search(
            r"(?:\b(?:vs|Dr|Mr|Mrs|Ms|St|Jr|Sr|by|in\s+the|of\s+the|to\s+the)|:\s+A)$",
            title.strip(),
        ):
            idx_t = raw_ref_text.find(title)
            if idx_t >= 0:
                rest_t = raw_ref_text[idx_t:]
                full_t_m = re.match(
                    r"^(.{5,220}?)(?<!\bvs)(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bSt)(?<!\bJr)(?<!\bSr)(?<!\b[A-Z])\.\s+",
                    rest_t,
                )
                if full_t_m and len(full_t_m.group(1).strip()) > len(title):
                    title = full_t_m.group(1).strip()

        # Recover corporate author when authors is still empty and raw_ref_text starts with "OrgName. <title>"
        # or is a Title-first anonymous APA entry ("health & fitness apps... (2025). Z2A Digital.")
        if not authors and raw_ref_text:
            if title and not raw_ref_text.lower().startswith(title.lower()[:15]):
                lead_m = re.match(r"^([A-Z][A-Za-z0-9\s&'\u2019.-]{2,80}?)\.\s+", raw_ref_text)
                if lead_m:
                    org_name = lead_m.group(1).strip().rstrip(".")
                    authors.append(
                        GrobidAuthor(full_name=org_name, first_name=None, last_name=org_name)
                    )
                else:
                    corp_lead_m = re.match(
                        r"^(?:\[\s*\d+\s*\]\s*)?([A-ZÀ-Ý][A-Za-zÀ-ỹ0-9\s&'\u2019.\-/]{2,88}?),\s+",
                        raw_ref_text,
                    )
                    if corp_lead_m:
                        org_cand = corp_lead_m.group(1).strip().rstrip(".,;")
                        after_org = raw_ref_text[corp_lead_m.end():].lstrip(' "\'\u201c')
                        title_head = re.sub(r"\s+", " ", title.strip().lower())[:12]
                        if (
                            org_cand
                            and _CORP_ORG_KEYWORD_RE.search(org_cand)
                            and not _is_disqualified_corp_org(org_cand)
                            and title_head
                            and (
                                after_org.lower().startswith(title_head)
                                or (
                                    _LEGAL_STATUTE_CODE_RE.search(raw_ref_text) is not None
                                    and title_head in after_org.lower()
                                )
                            )
                        ):
                            authors.append(
                                GrobidAuthor(
                                    full_name=org_cand,
                                    first_name=None,
                                    last_name=org_cand,
                                )
                            )
            else:
                tf_m = re.search(
                    r"\(\s*(?:(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?)\s*\)\.\s*([A-Z][A-Za-z0-9\s&'\u2019-]{2,60}?)\.\s+(?:https?://|www\.)",
                    raw_ref_text,
                )
                if tf_m:
                    site_org = tf_m.group(1).strip()
                    authors.append(
                        GrobidAuthor(full_name=site_org, first_name=None, last_name=site_org)
                    )
                    if not venue:
                        venue = site_org

        # Strip book publisher or ", edited by ..., Publisher" glued to the end of title
        if title:
            pub_m = _BOOK_PUBLISHER_SUFFIX_RE.search(title)
            if pub_m:
                extracted_pub = (pub_m.group("ed_pub") or pub_m.group("pub") or "").strip()
                title = title[:pub_m.start()].strip().rstrip(".,")
                if extracted_pub and (not venue or venue.lower().startswith(title.lower())):
                    venue = extracted_pub

        # Recover numbered biblical book title (e.g. "1 Corinthians", "2 Corinthians") when GROBID dropped the leading number
        if title == "Corinthians" and raw_ref_text:
            m_cor = re.search(r"\b([12]\s+Corinthians)\b", raw_ref_text)
            if m_cor:
                title = m_cor.group(1)
                if venue and venue.startswith("Corinthians."):
                    venue = venue[len("Corinthians."):].strip()

        # Clean percent-encoded URL fragments and trailing blog/site names from title
        if title:
            title = re.sub(r"\.\s*[^\s.]*%[0-9A-Fa-f]{2}.*$", "", title).strip()
            if (
                ". " in title
                and raw_ref_text
                and re.search(r"\(\s*(?:19|20)\d{2},\s*[A-Za-z]+", raw_ref_text)
            ):
                t_parts = [p.strip() for p in title.split(". ") if p.strip()]
                if len(t_parts) >= 2:
                    title = t_parts[0]
                    if not venue:
                        venue = t_parts[1]

        # Recover book publisher into venue from raw_ref_text if venue is still None
        if not venue and raw_ref_text:
            pub_raw_m = re.search(
                r"\b(Zondervan(?:\s+Academic)?|Baker\s+Academic|Baker\s+Publishing(?:\s+Group)?|"
                r"Crossway(?:\s+Books)?|Brazos\s+Press|HarperOne|Harper\s*Collins(?:\s+Publishers)?|"
                r"InterVarsity\s+Press|IVP\s+Books|Waterbrook\s+Press|Convergent\s+Books|"
                r"B&H\s+Publishing|Holman\s+Bible\s+Publishers|Farrar,\s*Straus\s+and\s+Giroux|"
                r"Cambridge\s+University\s+Press|Oxford\s+University\s+Press|Project\s+Gutenberg)\b",
                raw_ref_text,
                re.IGNORECASE,
            )
            if pub_raw_m:
                venue = pub_raw_m.group(1).strip()

        # For malformed two-column references GROBID may put the continuation
        # of the author list in <analytic>/<title>, while the real title is in
        # the monograph title (e.g. Warstadt et al.).
        if title and re.search(r",\s*(?:and\s+)?[^.]+\b(?:Bowman|Manning)\b", title):
            monogr_title = bibl.find(f".//{_TEI}title[@level='m']")
            if monogr_title is not None and "".join(monogr_title.itertext()).strip():
                title = "".join(monogr_title.itertext()).strip()

        # Year accuracy overrides from raw_ref_text (BUG-04):
        if raw_ref_text:
            # 1. If raw_ref_text has an explicit APA parenthetical year/(n.d.) before the title,
            # it always takes precedence over years inside titles, URLs, or page/article numbers.
            apa_date_m = re.search(
                r"\(\s*(?P<yr>(?:19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)(?:\s*,\s*[A-Za-z]+\.?(?:\s+\d{1,2})?)?\s*\)\.?",
                raw_ref_text,
                re.IGNORECASE,
            )
            chicago_ad_m = re.search(
                r"(?:^|[.,]\s+)(?P<yr>(?:18|19|20)\d{2})[a-z]?(?:/(?:18|19|20)\d{2})?[.,:]\s+(?=[\"\u201cA-Z])",
                raw_ref_text[:220],
            )
            if apa_date_m and apa_date_m.start() <= max(180, int(len(raw_ref_text) * 0.68)):
                yr_tok = apa_date_m.group("yr").strip()
                if re.match(r"^(?:19|20)\d{2}", yr_tok):
                    year = yr_tok[:4]
                elif re.match(r"^n\.?\s*d\.?", yr_tok, re.I):
                    # Explicit (n.d.) entry: do not let GROBID use a year from the URL or title
                    year = None
            elif (
                chicago_ad_m
                and chicago_ad_m.end() < len(raw_ref_text) * 0.65
                and not re.search(
                    r"\b(?:Press|Publishers?|Publishing|Books|Inc|Ltd|pp|vol|no|ed|Accessed|Retrieved)\s*$",
                    raw_ref_text[:chicago_ad_m.start()],
                    re.IGNORECASE,
                )
            ):
                year = chicago_ad_m.group("yr")[:4]
            else:
                # 2. Ignore journal founding years like "(1974-)", page ranges, DOIs, and Accessed dates when a publication year exists
                cleaned_for_yr = re.sub(r"\(\s*(?:18|19|20)\d{2}-\s*\)", "", raw_ref_text)
                cleaned_for_yr = re.sub(r"https?://\S+|\b10\.\d{4,9}/\S+|\barxiv\s*:\s*\d{4}\.\d+(?:v\d+)?", " ", cleaned_for_yr, flags=re.IGNORECASE)
                cleaned_for_yr = re.sub(
                    r"\b(?:pp?\.?|pages?|tr(?:ang|\.)?|vol(?:ume)?\.?|no\.?|iss(?:ue)?\.?|art(?:icle)?(?:\s+(?:no|id)\.?)?|lncs|lnai)\s*[A-Za-z]?\d+(?:\s*[-–—‑]\s*[A-Za-z]?\d+)?\b"
                    r"|(?<=[\d\)])\s*:\s*\d+(?:\s*[-–—‑]\s*\d+)?\b"
                    r"|\b\d{3,5}\s*[-–—‑]\s*\d{3,5}\b",
                    " ",
                    cleaned_for_yr,
                    flags=re.IGNORECASE,
                )
                non_accessed = re.sub(
                    r"[\(\[]?\b(?:Accessed|Retrieved|Truy\s+cập)\b[^)\].;]*[\)\]]?",
                    "",
                    cleaned_for_yr,
                    flags=re.IGNORECASE,
                )
                yr_matches = re.findall(r"\b((?:17|18|19|20)\d{2})[a-z]?\b", non_accessed)
                if yr_matches:
                    if not year or year not in yr_matches:
                        year = yr_matches[-1]
                elif not year:
                    acc_matches = re.findall(r"\b((?:19|20)\d{2})[a-z]?\b", raw_ref_text)
                    if acc_matches:
                        year = acc_matches[-1]

        # Raw XML for debug
        raw = tostring(bibl, encoding="unicode")

        entries.append(GrobidBibEntry(
            id=entry_id,
            authors=authors,
            title=title,
            year=year,
            venue=venue,
            doi=doi,
            url=url,
            raw_reference=raw_ref_text,
            raw_xml=raw,
            doi_wrap_candidates=doi_wrap_candidates,
            url_wrap_candidates=url_wrap_candidates,
            page=bib_page,
        ))

    # Post-processing across adjacent bibliography entries:
    # 1. Repair surname particle ("St.") left at the end of the previous entry's URL (e.g. 1.pdf [24]->[25] "St. Aubin, C.")
    # 2. Inherit repeated author ("---.", "—————.", "________.") from the previous entry (BUG-13)
    for idx in range(1, len(entries)):
        prev_e = entries[idx - 1]
        curr_e = entries[idx]

        if prev_e.raw_reference:
            st_m = re.search(r"(https?://\S+)\s+(St\.|De|Van|Von)\s*$", prev_e.raw_reference)
            if st_m and curr_e.authors:
                particle = st_m.group(2).strip()
                prev_e.raw_reference = prev_e.raw_reference[:st_m.end(1)].strip()
                first_a = curr_e.authors[0]
                new_ln = f"{particle} {first_a.last_name}" if first_a.last_name else particle
                new_full = f"{new_ln}, {first_a.first_name}".strip(", ")
                curr_e.authors[0] = GrobidAuthor(
                    full_name=new_full,
                    first_name=first_a.first_name,
                    last_name=new_ln,
                )
                curr_e.raw_reference = f"{particle} {curr_e.raw_reference}".strip()

        raw_curr = (curr_e.raw_reference or "").strip()
        # Case A: Explicit leading 3-em dash / hyphens / underscores
        if re.match(r"^[\-\u2013\u2014_]{2,}\.?", raw_curr) and prev_e.authors:
            curr_e.authors = [
                GrobidAuthor(full_name=a.full_name, first_name=a.first_name, last_name=a.last_name)
                for a in prev_e.authors
            ]
        # Case B: GROBID stripped the leading 3-em dash from raw_reference and put book title words as authors (e.g. 10.pdf [06] "Community, Church, and State. Gloucester: Doubleday...")
        elif (
            curr_e.title is None
            and prev_e.authors
            and re.match(r"^([A-Z][^.:]+?)\.\s+([A-Z][A-Za-z\s]+):\s+(.+),\s*(?:19|20)\d{2}\.", raw_curr)
        ):
            bk_m = re.match(r"^([A-Z][^.:]+?)\.\s+([A-Z][A-Za-z\s]+):\s+(.+),\s*(?:19|20)\d{2}\.", raw_curr)
            if bk_m:
                curr_e.title = bk_m.group(1).strip()
                curr_e.venue = bk_m.group(3).strip()
                curr_e.authors = [
                    GrobidAuthor(full_name=a.full_name, first_name=a.first_name, last_name=a.last_name)
                    for a in prev_e.authors
                ]

    return entries


# --- Cache helpers ---


def cache_key(pdf_path: str) -> str:
    """Trả SHA256 của PDF để cache TEI XML theo file."""
    return compute_sha256(pdf_path)


def serialize_output(out: GrobidOutput) -> str:
    """Serialize GrobidOutput → JSON string để cache disk."""
    # Convert dataclasses nested → dicts
    def _to_dict(obj):
        if hasattr(obj, "__dataclass_fields__"):
            return {k: _to_dict(v) for k, v in obj.__dict__.items()}
        if isinstance(obj, list):
            return [_to_dict(v) for v in obj]
        return obj

    return json.dumps(_to_dict(out), ensure_ascii=False, indent=2)


def deserialize_output(text: str) -> GrobidOutput:
    """Deserialize JSON → GrobidOutput."""
    if not text:
        return GrobidOutput(is_available=False)
    data = json.loads(text)
    return GrobidOutput(
        header=data.get("header", {}),
        authors=[
            GrobidAuthor(**{k: v for k, v in a.items() if k in GrobidAuthor.__dataclass_fields__})
            for a in data.get("authors", [])
        ],
        abstract=data.get("abstract"),
        sections=[
            GrobidSection(**{k: v for k, v in s.items() if k in GrobidSection.__dataclass_fields__})
            for s in data.get("sections", [])
        ],
        citations=[
            GrobidCitation(**{k: v for k, v in c.items() if k in GrobidCitation.__dataclass_fields__})
            for c in data.get("citations", [])
        ],
        bibliography=[
            GrobidBibEntry(**{k: v for k, v in e.items() if k in GrobidBibEntry.__dataclass_fields__})
            for e in data.get("bibliography", [])
        ],
        is_available=data.get("is_available", True),
        error_message=data.get("error_message"),
        sha256=data.get("sha256"),
    )


# --- Sample TEI (cho test + fallback khi không có GROBID) ---


SAMPLE_TEI = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <title level="a">Deep Learning</title>
      </titleStmt>
      <sourceDesc>
        <biblStruct>
          <analytic>
            <author>
              <persName>
                <surname>LeCun</surname>
                <forename>Yann</forename>
              </persName>
            </author>
            <author>
              <persName>
                <surname>Bengio</surname>
                <forename>Yoshua</forename>
              </persName>
            </author>
            <idno type="DOI">10.1038/nature14539</idno>
          </analytic>
        </biblStruct>
      </sourceDesc>
    </fileDesc>
    <profileDesc>
      <abstract>
        <p>Deep learning allows computational models...</p>
      </abstract>
    </profileDesc>
  </teiHeader>
  <text>
    <body>
      <div>
        <head>1. Introduction</head>
        <p>Deep learning <ref type="bibr" target="#b0">(LeCun et al., 2015)</ref> is powerful.</p>
      </div>
      <div>
        <head>References</head>
        <listBibl>
          <biblStruct xml:id="b0">
            <analytic>
              <author><persName><surname>LeCun</surname><forename>Yann</forename></persName></author>
              <author><persName><surname>Bengio</surname><forename>Yoshua</forename></persName></author>
              <title level="a">Deep learning</title>
              <idno type="DOI">10.1038/nature14539</idno>
            </analytic>
            <monogr>
              <title level="j">Nature</title>
              <imprint>
                <date type="published" when="2015">2015</date>
              </imprint>
            </monogr>
          </biblStruct>
        </listBibl>
      </div>
    </body>
  </text>
</TEI>
"""
