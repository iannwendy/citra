"""Utility patterns for citation extraction — SINGLE SOURCE OF TRUTH.

This module provides compiled regex patterns and extraction functions for:
- DOI: Digital Object Identifier
- URL: Uniform Resource Locator
- Year: Publication year (1900-2099)

All regex patterns in this module are compiled once at import time
for performance. Use these functions throughout the codebase instead
of duplicating regex patterns.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from integrity_checker.extraction.patterns.base import CompiledPattern, PatternType

if TYPE_CHECKING:
    from integrity_checker.models.citation import Citation
    from integrity_checker.models.source import SourceResult

# Canonical uppercase-only and full alphabetic character classes for Latin + Vietnamese
# (avoids `[A-ZÀ-Ỹ]`, whose Unicode range U+00C0..U+1EF8 accidentally includes lowercase
# Latin-1/Vietnamese letters as well as `×`/`÷`/Greek/Cyrillic, and avoids `[A-Za-zÀ-ÿ]`,
# which drops 60+ Vietnamese diacritics in U+0102..U+1EF9).
_UPPER_LATIN_VN = (
    r"[A-ZÀ-ÖØ-ÞĂÂĐÊÔƠƯĨŨẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ]"
)
_LOWER_LATIN_VN = (
    r"[a-zà-öø-ÿăâđêôơưĩũạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]"
)
_ALPHA_LATIN_VN = r"[A-Za-zÀ-ÖØ-öø-ÿĀ-žƠơƯưẠ-ỹ]"

# =============================================================================
# DOI Pattern
# =============================================================================
# DOI format: 10.prefix/suffix
# - Prefix: 4-9 digits (10.XXXX or 10.XXXXX)
# - Suffix: Any characters except whitespace, ], ), comma, semicolon
#
# Common DOI examples:
# - 10.1000/xyz123
# - 10.1038/nature12345
# - 10.1145/3442188.3445922

_SICI_DOI_REGEX_STR = (
    r"10\.\d{4,9}/"
    r"(?:"
    r"(?:[^\s\]\)\,;()<>]|\([^\s\]\)\,;()<>]*\))+<[^<>\"\s]{1,64}>[^\s\]\)\,;<>]*(?:[;\u037e][0-9A-Za-z\-]{1,6})?"
    r"|(?:[^\s\]\)\,;()<>]|\([^\s\]\)\,;()<>]*\))+(?:\.[Cc][Oo][;\u037e][0-9A-Za-z\-]{1,6})?"
    r")"
)

DOI_PATTERN = CompiledPattern.create(
    name="doi",
    pattern=_SICI_DOI_REGEX_STR,
    pattern_type=PatternType.UTILITY,
    description="DOI: Matches 10.xxxx/yyyy format (including SICI <...> and ;N suffixes)",
)

# Pre-compiled regex for direct use
_DOI_REGEX = re.compile(_SICI_DOI_REGEX_STR)
_ZERO_WIDTH_RE = re.compile(r"[\u00ad\u200b\u200c\u200d\ufeff]")
_ZERO_WIDTH_NO_SHY_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_DOI_DASH_CHARS = "-\u00ad\u2010\u2011\u2012\u2013\u2212"
_DOI_DASH_TRANSLATION = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2212": "-",
})
_DOI_COMPARE_DASH_TRANSLATION = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
})
_DOI_PREFIX_STRIP_RE = re.compile(
    r"^(?:doi\s*:\s*)?(?:(?:https?://)?(?:www\.)?(?:dx\.)?doi\.org/)?(?:doi\s*:\s*)?",
    re.IGNORECASE,
)
_DOI_URL_MATCH_RE = re.compile(
    r"^https?://(?:www\.)?(?:dx\.)?doi\.org/(.+)$",
    re.IGNORECASE,
)
_ANY_EOL_DASH_RE = re.compile(r"[-\u00ad\u2010\u2011\u2012\u2013\u2212][ \t]*\r?\n")

_DOI_WRAP_STOPWORDS: frozenset[str] = frozenset({
    "accessed",
    "retrieved",
    "available",
    "visited",
    "online",
    "truy",
    "in",
    "the",
    "of",
    "and",
    "for",
    "from",
    "at",
    "on",
    "to",
    "by",
    "with",
    "as",
    "proceedings",
    "journal",
    "transactions",
    "conference",
    "international",
    "vol",
    "volume",
    "no",
    "number",
    "issue",
    "pp",
    "p",
    "page",
    "pages",
    "ed",
    "eds",
    "isbn",
    "issn",
    "url",
    "doi",
    "http",
    "https",
    "www",
    "arxiv",
    "pmid",
    "pmcid",
    "proquest",
    "google",
    "scholar",
    "crossref",
    "pubmed",
    "scopus",
    "jstor",
    "cited",
    "published",
    "chapter",
    "see",
    "also",
    "et",
    "al",
})
_DOI_WRAP_PROSE_HYPHEN_PREFIXES: frozenset[str] = _DOI_WRAP_STOPWORDS | frozenset({
    "open",
    "peer",
    "full",
    "pre",
    "co",
    "re",
    "non",
    "self",
    "cross",
    "multi",
    "semi",
    "auto",
    "post",
    "sub",
})
_DOI_WRAP_BOILERPLATE_PREFIX_RE = re.compile(
    r"^(?:"
    r"https?://|www\."
    r"|(?:doi|url|arxiv|isbn|issn|pmid|pmcid)\s*:"
    r"|(?:vol|no|pp?|iss|art|ch|sec|fig|tab)\.\d"
    r")",
    re.IGNORECASE,
)
_DOI_WRAP_INITIALS_OR_DEGREE_RE = re.compile(
    r"^(?:"
    r"[A-Z](?:\.[A-Z])+\.?"
    r"|(?:Ph|Ed|M|B|D|Sc|Dr|Eng|Med|Phil|Lit|Th|LL|J)\.(?:[A-Za-z]{1,4}\.?)+"
    r"|(?:e\.g|i\.e)\.?$"
    r")$"
)
_DOI_TAIL_ASCII_SAFE_RE = re.compile(r"^[A-Za-z0-9._:/()\-~+;]+$")
_DOI_TAIL_STRUCTURE_RE = re.compile(r"[\d/_]|[.\-][A-Za-z0-9]")

_WRAPPED_DOI_HYPHEN_RE = re.compile(
    r"(10\.\d{4,9}/(?:[^\s\"<>]|<(?!/)(?:[^\s\"<>]{1,64})>?)*-)"
    r"([ \t]*(?:\r?\n[ \t]*)+|[ \t]+)"
    r"([^\s\"<>]+)"
)
_WRAPPED_DOI_SOFT_HYPHEN_RE = re.compile(
    r"(10\.\d{4,9}/(?:[^\s\"<>]|<(?!/)(?:[^\s\"<>]{1,64})>?)*)\u00ad"
    r"([ \t]*(?:\r?\n[ \t]*)+)"
    r"([^\s\"<>]+)"
)
_WRAPPED_DOI_NON_HYPHEN_RE = re.compile(
    r"(10\.\d{4,9}/(?:(?:[^\s\"<>]|<(?!/)(?:[^\s\"<>]{1,64})>?)*[/.])?)"
    r"([ \t]*(?:\r?\n[ \t]*)+)"
    r"([^\s\"<>]+)"
)


def _strip_tail_punctuation(tail: str) -> str:
    """Strip trailing punctuation and unbalanced closing brackets from a DOI tail token."""
    core = tail.rstrip(".,;:")
    while core and (
        (core.endswith(")") and core.count(")") > core.count("("))
        or (core.endswith("]") and core.count("]") > core.count("["))
        or (core.endswith("}") and core.count("}") > core.count("{"))
    ):
        core = core[:-1].rstrip(".,;:")
    return core


def _is_valid_wrapped_doi_tail(left: str, sep: str, tail: str, following: str) -> bool:
    """Guard wrapped DOI rejoining against swallowing prose/boilerplate words."""
    if not tail:
        return False
    if left.endswith(("]-", ",-", ";-")):
        return False
    if left.endswith(")-") and left.count(")") > left.count("("):
        return False

    tail_core = _strip_tail_punctuation(tail)
    if not tail_core or not tail_core[0].isascii() or not tail_core[0].isalnum():
        return False
    if _DOI_WRAP_BOILERPLATE_PREFIX_RE.match(tail_core):
        return False
    if tail_core.lower() in _DOI_WRAP_STOPWORDS:
        return False

    # Digit-leading tails (e.g. 978-0-\n387, 1520-\n0493(...), P18-\n1128)
    if tail_core[0].isdigit():
        return tail_core.isascii()

    # Alpha-leading tails must be ASCII DOI-safe characters (never Vietnamese/non-ASCII prose)
    if not _DOI_TAIL_ASCII_SAFE_RE.fullmatch(tail_core):
        return False

    has_newline = "\n" in sep or "\r" in sep
    if not has_newline and (
        _DOI_WRAP_INITIALS_OR_DEGREE_RE.match(tail)
        or _DOI_WRAP_INITIALS_OR_DEGREE_RE.match(tail_core)
    ):
        return False

    has_doi_structure = bool(_DOI_TAIL_STRUCTURE_RE.search(tail_core))

    # Reject same-line hyphenated English prose adjectives/boilerplate (e.g. "Peer-reviewed", "Accessed-on")
    if has_doi_structure and not re.search(r"[\d/_.]", tail_core) and "-" in tail_core:
        first_part = tail_core.split("-", 1)[0].lower()
        if first_part in _DOI_WRAP_PROSE_HYPHEN_PREFIXES and not has_newline:
            return False

    # Allow chained multi-break space-separated segments
    # (e.g. "10.1146/annurev- or- gpsych- 012119-044917") by peeking up to 3 hops ahead
    # for a terminating DOI-structured or digit-leading token.
    if (
        not has_doi_structure
        and tail_core.endswith("-")
        and len(tail_core) >= 2
        and tail_core[:-1].isalnum()
        and tail_core[:-1].lower() not in _DOI_WRAP_STOPWORDS
    ):
        rem = following
        for _ in range(3):
            m_next = re.match(r"[ \t]+([^\s\"<>]+)", rem)
            if not m_next:
                break
            next_core = _strip_tail_punctuation(m_next.group(1))
            if (
                not next_core
                or not next_core[0].isascii()
                or not next_core[0].isalnum()
                or next_core.lower() in _DOI_WRAP_STOPWORDS
                or _DOI_WRAP_BOILERPLATE_PREFIX_RE.match(next_core)
                or not _DOI_TAIL_ASCII_SAFE_RE.fullmatch(next_core)
            ):
                break
            if next_core[0].isdigit() or bool(_DOI_TAIL_STRUCTURE_RE.search(next_core)):
                has_doi_structure = True
                break
            if (
                next_core.endswith("-")
                and len(next_core) >= 2
                and next_core[:-1].isalnum()
                and next_core[:-1].lower() not in _DOI_WRAP_STOPWORDS
            ):
                rem = rem[m_next.end() :]
                continue
            break

    if has_doi_structure:
        return True

    # Without DOI structural characters, require an explicit newline break before an identifier slug
    # and reject author-like trailing commas (e.g. "10.1234/foo-\nSmith, J. (2020)")
    if has_newline and not tail.endswith(","):
        return True

    return False


def _rejoin_soft_hyphen_eol_dois(text: str, *, max_passes: int = 3) -> str:
    """Rejoin DOIs split at EOL with U+00AD soft hyphen before stripping U+00AD."""
    if "\u00ad" not in text:
        return text
    result = text
    for _ in range(max_passes):
        changed = False

        def _replace(m: re.Match[str]) -> str:
            nonlocal changed
            left, sep, tail = m.group(1), m.group(2), m.group(3)
            following = m.string[m.end() :]
            if _is_valid_wrapped_doi_tail(f"{left}-", sep, tail, following):
                changed = True
                return f"{left}{tail}"
            return m.group(0)

        result = _WRAPPED_DOI_SOFT_HYPHEN_RE.sub(_replace, result)
        if not changed:
            break
    return result


def _rejoin_wrapped_doi_hyphens(text: str, *, max_passes: int = 3) -> str:
    """Safely rejoin wrapped DOI segments after hyphens up to ``max_passes``."""
    result = text
    for _ in range(max_passes):
        changed = False

        def _replace(m: re.Match[str]) -> str:
            nonlocal changed
            left, sep, tail = m.group(1), m.group(2), m.group(3)
            following = m.string[m.end() :]
            if _is_valid_wrapped_doi_tail(left, sep, tail, following):
                changed = True
                return f"{left}{tail}"
            return m.group(0)

        result = _WRAPPED_DOI_HYPHEN_RE.sub(_replace, result)
        if not changed:
            break
    return result


def extract_doi(text: str) -> str | None:
    """Extract DOI from text.

    Args:
        text: Input text containing potential DOI

    Returns:
        DOI string if found, None otherwise

    Examples:
        >>> extract_doi("See https://doi.org/10.1000/xyz123")
        '10.1000/xyz123'
        >>> extract_doi("DOI: 10.1038/nature12345")
        '10.1038/nature12345'
        >>> extract_doi("No DOI here")
        None
    """
    if not text:
        return None
    cleaned = _rejoin_soft_hyphen_eol_dois(text)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned).replace("\u037e", ";")
    cleaned = cleaned.translate(_DOI_DASH_TRANSLATION)
    cleaned = _rejoin_wrapped_doi_hyphens(cleaned)
    match = _DOI_REGEX.search(cleaned)
    if match:
        doi = match.group(0)
        doi = re.sub(r"[?#].*$", "", doi)
        doi = re.sub(r"&[A-Za-z_][A-Za-z0-9_]*=.*$", "", doi)
        # Strip trailing punctuation while preserving balanced SICI '>' and ')'
        doi = doi.rstrip(".,;:")
        while doi and (
            (doi.endswith(">") and doi.count(">") > doi.count("<"))
            or (doi.endswith(")") and doi.count(")") > doi.count("("))
        ):
            doi = doi[:-1].rstrip(".,;:")
        return doi or None
    return None


# =============================================================================
# URL Pattern
# =============================================================================
# URL format: http(s)://host/path
# - Protocol: http:// or https://
# - Host: Non-whitespace characters
# - Path: Any characters except whitespace, ], ), comma, semicolon
#
# Common URL examples:
# - https://arxiv.org/abs/2103.00001
# - http://example.com/paper.pdf
# - https://github.com/user/repo

URL_PATTERN = CompiledPattern.create(
    name="url",
    pattern=r"https?://(?:[^\s\]\)\,;()<>]|\([^\s\]\)\,;()<>]*\))+",
    pattern_type=PatternType.UTILITY,
    description="URL: Matches http(s)://... format (Uniform Resource Locator)",
)

# Pre-compiled regex for direct use
_URL_REGEX = re.compile(r"https?://(?:[^\s\]\)\,;()<>]|\([^\s\]\)\,;()<>]*\))+")
_WWW_URL_REGEX = re.compile(
    r"\bwww\.[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+(?:/(?:[^\s\]\)\,;()<>]|\([^\s\]\)\,;()<>]*\))*)?",
    re.IGNORECASE,
)


def extract_url(text: str) -> str | None:
    """Extract URL from text.

    Args:
        text: Input text containing potential URL

    Returns:
        URL string if found, None otherwise

    Examples:
        >>> extract_url("Visit https://example.com for more")
        'https://example.com'
        >>> extract_url("See http://arxiv.org/abs/1234.5678")
        'http://arxiv.org/abs/1234.5678'
        >>> extract_url("No URL here")
        None
    """
    if not text:
        return None
    clean_input = _ZERO_WIDTH_RE.sub("", text)
    repaired_text = re.sub(
        r"\b(https?://)\s+(?=[A-Za-z0-9][^\s/]*\.[a-z]{2,})",
        r"\1",
        clean_input,
        flags=re.IGNORECASE,
    )
    match = _URL_REGEX.search(repaired_text)
    raw_url: str | None = match.group(0) if match else None
    if raw_url is None:
        www_match = _WWW_URL_REGEX.search(repaired_text)
        if www_match:
            raw_url = f"https://{www_match.group(0)}"
    if raw_url:
        url = raw_url
        # Split concatenated URLs (e.g. "https://github.com/a/b-https://github.com/c/d" or "...pdfhttps://...")
        scheme_end = url.find("://") + 3
        second_url_m = re.search(
            r"(?<!=[a-zA-Z0-9])(?<!\?url=)(?<!&url=)-?(?=https?://)",
            url[scheme_end:],
            flags=re.IGNORECASE,
        )
        if second_url_m:
            url = url[: scheme_end + second_url_m.start()]
        url = re.sub(
            r"[\(\[](?:ac-?\s*cessed|re-?\s*trieved|truy\s*cập)\b.*$",
            "",
            url,
            flags=re.IGNORECASE,
        )
        # Clean trailing punctuation while preserving balanced parentheses in URL path
        url = url.rstrip(".,;:'\"\u2019\u201d>")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1].rstrip(".,;:'\"\u2019\u201d>")
        host_m = re.match(r"^https?://([^/\s]+)", url, re.IGNORECASE)
        if not host_m or ("." not in host_m.group(1) and host_m.group(1).lower() != "localhost"):
            return None
        return url
    return None


# =============================================================================
# Year Pattern
# =============================================================================
# Year format: 4-digit number starting with 19 or 20
# - 1900-1999: 19XX
# - 2000-2099: 20XX
# - Optional lowercase suffix: 2020a, 2020b for multiple papers in same year
#
# Common year examples:
# - 2020, 2019, 1985
# - 2020a (multiple papers by same author in 2020)

YEAR_PATTERN = CompiledPattern.create(
    name="year",
    pattern=r"\b(19|20)\d{2}[a-z]?\b",
    pattern_type=PatternType.UTILITY,
    description="Year: Matches 1900-2099 with optional letter suffix (e.g., 2020a)",
)

# Pre-compiled regex for direct use
_YEAR_REGEX = re.compile(r"\b(19|20)\d{2}[a-z]?\b")
_YEAR_CAPTURE_REGEX = re.compile(r"\b((?:19|20)\d{2})([a-z]?)\b")
_YEAR_CAPTURE_1800_REGEX = re.compile(r"\b((?:18|19|20)\d{2})([a-z]?)\b")

# Numeric spans in bibliographic strings that contain 4-digit numbers (19xx/20xx)
# which are NOT publication years: URLs, DOIs, arXiv IDs, open-ended founding
# years "(1974-)", explicit page numbers/ranges ("pp. 1895–1923"), volume/issue/
# article/series numbers ("LNCS 1984", "art. no. 2021"), and colon page numbers
# ("10(7): 1895–1923").
_NON_YEAR_SPAN_REGEX = re.compile(
    r"(?:"
    r"https?://\S+|www\.\S+"
    r"|\b10\.\d{4,9}/\S+"
    r"|\barxiv\s*:\s*(?:[a-z\-]+/\d+|\d{4}\.\d+(?:v\d+)?)"
    r"|\(\s*(?:18|19|20)\d{2}\s*[-–—‑\u2212]\s*\)"
    r"|\b(?:pp?\.?|pages?|tr(?:ang|\.)?)\s*[A-Za-z]?\d+(?:\s*[-–—‑\u2212/]\s*[A-Za-z]?\d+)?\b"
    r"|\b(?:vol(?:ume)?|no|number|iss(?:ue)?|art(?:icle)?(?:\s+(?:no|id)\.?)?|lncs|lnai|lnbip|ccis|spie|isbn|issn|pmid|pmcid)\.?\s*[A-Za-z]?\d+(?:\s*[-–—‑\u2212/]\s*[A-Za-z]?\d+)?\b"
    r"|(?<=[\d\)])\s*:\s*\d+(?:\s*[-–—‑\u2212]\s*\d+)?\b"
    r")",
    re.IGNORECASE,
)

# Access / retrieval date clauses (used only as fallback when no publication year exists)
_ACCESS_DATE_SPAN_REGEX = re.compile(
    r"(?:"
    r"[\(\[]\s*(?:ac-?\s*cessed|re-?\s*trieved|truy\s+cập|ngày\s+truy\s+cập|last\s+accessed)\b[^)\]]*[\)\]]"
    r"|\b(?:ac-?\s*cessed|re-?\s*trieved(?:\s+on|\s+from)?|truy\s+cập(?:\s+ngày)?|last\s+accessed)\s*:?\s*(?:(?:\d{1,2}\s+[A-Za-zÀ-ỹ.]+\s+|[A-Za-zÀ-ỹ.]+\s+\d{1,2}\s*,?\s*|\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*)(?:19|20)\d{2}|(?:19|20)\d{2})\b"
    r")",
    re.IGNORECASE,
)

# Bare 3-to-5 digit hyphenated/en-dash ranges (e.g. "1895–1923", "1920-1935")
_BARE_PAGE_RANGE_REGEX = re.compile(r"\b[A-Za-z]?\d{3,5}\s*[-–—‑\u2212]\s*[A-Za-z]?\d{3,5}\b")


def extract_publication_year(
    text: str,
    *,
    prefer_last: bool = True,
    allow_1800s: bool = False,
) -> tuple[str | None, str | None]:
    """Extract (year, year_suffix) from reference/venue text while ignoring page numbers,
    volume/issue/article numbers, DOIs, URLs, arXiv IDs, and preferring publication
    dates over access/retrieval dates.
    """
    if not text:
        return None, None

    year_re = _YEAR_CAPTURE_1800_REGEX if allow_1800s else _YEAR_CAPTURE_REGEX

    # Step 1: Strip URLs, DOIs, arXiv IDs, explicit page/vol/issue/article numbers
    cleaned = _NON_YEAR_SPAN_REGEX.sub(" ", text)

    # Step 2: Strip access/retrieval date clauses for primary search
    non_accessed = _ACCESS_DATE_SPAN_REGEX.sub(" ", cleaned)

    # Step 3: Strip bare 3-5 digit ranges (e.g., "1895–1923") for primary search
    no_bare_ranges = _BARE_PAGE_RANGE_REGEX.sub(" ", non_accessed)

    for candidate_text in (no_bare_ranges, non_accessed, cleaned):
        matches = list(year_re.finditer(candidate_text))
        if not matches:
            continue
        if len(matches) == 1:
            m = matches[0]
            return m.group(1), (m.group(2) or None)

        # If multiple candidate years remain:
        # 1. Check for a standalone year near the end of the venue/entry (e.g., ", 1998.")
        trailing_m = re.search(
            r"(?:,\s*|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)"
            + (r"((?:18|19|20)\d{2})([a-z]?)" if allow_1800s else r"((?:19|20)\d{2})([a-z]?)")
            + r"\s*[.;)]*\s*(?:\[online\].*)?$",
            candidate_text.strip(),
            re.IGNORECASE,
        )
        if trailing_m:
            return trailing_m.group(1), (trailing_m.group(2) or None)

        # 2. Check for an explicit parenthetical/bracketed year "(2020)" / "[2020]"
        paren_m = re.search(
            r"[\(\[]\s*"
            + (r"((?:18|19|20)\d{2})([a-z]?)" if allow_1800s else r"((?:19|20)\d{2})([a-z]?)")
            + r"\s*[\)\]]",
            candidate_text,
        )
        if paren_m:
            return paren_m.group(1), (paren_m.group(2) or None)

        chosen = matches[-1] if prefer_last else matches[0]
        return chosen.group(1), (chosen.group(2) or None)

    return None, None


def extract_year(text: str) -> str | None:
    """Extract publication year from text.

    Args:
        text: Input text containing potential year

    Returns:
        Year string (e.g., "2020", "2019a") if found, None otherwise

    Examples:
        >>> extract_year("Published in 2020")
        '2020'
        >>> extract_year("Vaswani et al. (2017)")
        '2017'
        >>> extract_year("Smith (2020a) and Jones (2020b)")
        '2020a'
        >>> extract_year("No year here")
        None
    """
    if not text:
        return None
    cleaned = _NON_YEAR_SPAN_REGEX.sub(" ", text)
    non_accessed = _ACCESS_DATE_SPAN_REGEX.sub(" ", cleaned)
    no_bare_ranges = _BARE_PAGE_RANGE_REGEX.sub(" ", non_accessed)
    for candidate_text in (no_bare_ranges, non_accessed, cleaned):
        if ";" not in candidate_text:
            prog_yr_m = re.match(
                r"^[\(\[]\s*[^,;()\]]+\s+\d{4}\s*,\s*((?:19|20)\d{2}[a-z]?)\s*[\)\]]$",
                candidate_text.strip(),
            )
            if prog_yr_m:
                return prog_yr_m.group(1)
        match = _YEAR_REGEX.search(candidate_text)
        if match:
            return match.group(0)
    return None


# =============================================================================
# Provenance-Scoped Line-Break Hyphen Disambiguation Helpers (L2–L4)
# =============================================================================

_DOI_START_SCAN_RE = re.compile(r"(?<!\d)10\.(?:[ \t]*\r?\n[ \t]*)?\d{4,9}/")
_URL_START_SCAN_RE = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
_ANY_SPACED_OR_EOL_DASH_RE = re.compile(
    r"[-\u00ad\u2010\u2011\u2012\u2013\u2212][ \t]*(?:\r?\n|[ \t]+)"
)
_ENTRY_NUM_MARKER_RE = re.compile(
    r"(?:^|\n)[ \t]*(?:\[(\d{1,4})\]|\((\d{1,4})\)|(\d{1,4})\.\s+(?=[A-ZÀ-Ỹ]))"
)
_CIT_LEAD_NUM_RE = re.compile(r"^\s*(?:\[(\d{1,4})\]|\((\d{1,4})\)|(\d{1,4})\.\s+)")
_WORD_TOKEN_RE = re.compile(r"[a-z0-9à-öø-ÿăâđêôơưạ-ỹ]{2,}", re.IGNORECASE)
_FOUR_DIGIT_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_DOI_OR_URL_STRIP_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|(?<!\d)10\.\d{4,9}/\S+)",
    re.IGNORECASE,
)
_CONTEXT_GENERIC_STOPWORDS: frozenset[str] = frozenset({
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "into",
    "about",
    "over",
    "under",
    "between",
    "paper",
    "study",
    "article",
    "journal",
    "proceedings",
    "press",
    "book",
    "review",
    "conference",
    "international",
    "university",
    "research",
    "doi",
    "url",
    "http",
    "https",
    "www",
    "vol",
    "no",
    "pp",
    "ed",
    "eds",
    "et",
    "al",
    "in",
    "of",
    "on",
    "at",
    "to",
    "by",
    "as",
    "an",
})


def _clean_doi_preserving_case(value: str | None) -> str | None:
    """Clean a DOI string while preserving original character casing."""
    if not value:
        return None
    cleaned = _ZERO_WIDTH_RE.sub("", str(value)).replace("\u037e", ";")
    cleaned = cleaned.translate(_DOI_DASH_TRANSLATION).strip()
    cleaned = _DOI_PREFIX_STRIP_RE.sub("", cleaned)
    cleaned = cleaned.rstrip(" \t\r\n.,;:")
    while cleaned and (
        (cleaned.endswith(")") and cleaned.count(")") > cleaned.count("("))
        or (cleaned.endswith("]") and cleaned.count("]") > cleaned.count("["))
        or (cleaned.endswith("}") and cleaned.count("}") > cleaned.count("{"))
        or (cleaned.endswith(">") and cleaned.count(">") > cleaned.count("<"))
    ):
        cleaned = cleaned[:-1].rstrip(" \t\r\n.,;:")
    return cleaned or None


def _norm_doi_for_compare(value: str | None) -> str:
    """Case-insensitive canonical DOI comparison key (NFKC + Unicode dash normalization)."""
    if not value:
        return ""
    cleaned = _ZERO_WIDTH_RE.sub("", str(value)).replace("\u037e", ";")
    cleaned = unicodedata.normalize("NFKC", cleaned).translate(_DOI_COMPARE_DASH_TRANSLATION).strip()
    cleaned = _DOI_PREFIX_STRIP_RE.sub("", cleaned)
    cleaned = cleaned.rstrip(" \t\r\n.,;:")
    while cleaned and (
        (cleaned.endswith(")") and cleaned.count(")") > cleaned.count("("))
        or (cleaned.endswith("]") and cleaned.count("]") > cleaned.count("["))
        or (cleaned.endswith("}") and cleaned.count("}") > cleaned.count("{"))
        or (cleaned.endswith(">") and cleaned.count(">") > cleaned.count("<"))
    ):
        cleaned = cleaned[:-1].rstrip(" \t\r\n.,;:")
    return cleaned.casefold()


def _clean_url_for_wrap(value: str | None) -> str | None:
    """Normalize a non-DOI ``http(s)://`` URL for line-wrap variant detection."""
    if not value:
        return None
    cleaned = _ZERO_WIDTH_RE.sub("", str(value)).translate(_DOI_DASH_TRANSLATION).strip()
    if not cleaned or not re.match(r"^https?://", cleaned, re.IGNORECASE):
        return None
    if "doi.org/" in cleaned.lower():
        return None
    return cleaned


def _url_stripped_key(url: str | None) -> str:
    """Hyphen/scheme-insensitive URL key used strictly as a fast pre-scan filter."""
    if not url:
        return ""
    cleaned = _ZERO_WIDTH_RE.sub("", str(url)).translate(_DOI_DASH_TRANSLATION).strip().lower()
    cleaned = re.sub(r"^https?://", "", cleaned)
    cleaned = cleaned.rstrip(".,;:'\"\u2019\u201d>)]}")
    return cleaned.replace("-", "")


def _build_sequence_wrap_regex(
    base: str,
    *,
    allow_spaced_hyphen: bool,
    is_url: bool = False,
) -> re.Pattern[str]:
    """Build a non-capturing regex matching ``base`` across optional PDF line wraps."""
    dash_cls = r"[-\u00ad\u2010\u2011\u2012\u2013\u2212]"
    eol_ws = r"[ \t]*(?:\r?\n[ \t]*)+"
    break_ws = r"(?:[ \t]*(?:\r?\n[ \t]*)+|[ \t]+)" if allow_spaced_hyphen else eol_ws
    omitted_hyph_break = f"{dash_cls}{break_ws}"

    parts: list[str] = []
    start_idx = 0
    if is_url:
        low = base.lower()
        if low.startswith("https://www."):
            parts.append(rf"(?:https?://(?:{eol_ws})?)?")
            start_idx = 8
        elif low.startswith("http://www."):
            parts.append(rf"(?:https?://(?:{eol_ws})?)?")
            start_idx = 7
    else:
        parts.append(r"(?<!\d)")

    n = len(base)
    for i in range(start_idx, n):
        ch = base[i]
        is_last = i == n - 1
        if ch == "-":
            if is_last:
                parts.append(dash_cls)
            else:
                parts.append(f"{dash_cls}(?:{break_ws})?")
        else:
            ch_pat = r"[;\u037e]" if ch == ";" else re.escape(ch)
            if is_last:
                parts.append(ch_pat)
            else:
                next_ch = base[i + 1]
                if next_ch == "-" or (is_url and i < 8):
                    parts.append(f"{ch_pat}(?:{eol_ws})?")
                elif allow_spaced_hyphen and not is_url and ch == "/":
                    parts.append(f"{ch_pat}(?:{eol_ws}|[ \t]+|{omitted_hyph_break})?")
                else:
                    parts.append(f"{ch_pat}(?:{eol_ws}|{omitted_hyph_break})?")

    if is_url:
        parts.append(r"(?!(?:[A-Za-z0-9/_~%#?&=-]|\.[A-Za-z0-9]))")
    else:
        parts.append(r"(?!(?:[A-Za-z0-9/_-]|\.[A-Za-z0-9]))")

    return re.compile("".join(parts), re.IGNORECASE)


def _extract_breaks_from_match(
    base: str,
    raw_span: str,
    *,
    allow_spaced_hyphen: bool,
    is_url: bool = False,
) -> list[tuple[str, int]]:
    """Walk ``base`` and matched ``raw_span`` in lockstep to record exact EOL hyphen breaks.

    Returns list of ``("drop", idx)`` (internal hyphen at ``base[idx]`` broken across EOL)
    and ``("insert", idx)`` (EOL hyphen present in ``raw_span`` omitted before ``base[idx]``).
    """
    breaks: list[tuple[str, int]] = []
    bi = 0
    ri = 0
    n_base = len(base)
    n_raw = len(raw_span)

    if is_url and base.lower().startswith(("https://www.", "http://www.")):
        scheme_end_b = base.find("://") + 3
        if raw_span.lower().startswith(("http://", "https://")):
            scheme_end_r = raw_span.find("://") + 3
            bi = scheme_end_b
            ri = scheme_end_r
            while ri < n_raw and raw_span[ri] in " \t\r\n":
                ri += 1
        else:
            bi = scheme_end_b

    while bi < n_base and ri < n_raw:
        bch = base[bi]
        if bch == "-":
            if raw_span[ri] in _DOI_DASH_CHARS:
                ri += 1
            ws_start = ri
            while ri < n_raw and raw_span[ri] in " \t\r\n":
                ri += 1
            ws = raw_span[ws_start:ri]
            is_break = ("\n" in ws or "\r" in ws) or (allow_spaced_hyphen and bool(ws))
            # Strictly internal hyphen only (never drop leading or trailing hyphen)
            if is_break and 0 < bi < n_base - 1:
                breaks.append(("drop", bi))
            bi += 1
        else:
            ri += 1
            bi += 1
            if bi < n_base:
                if base[bi] != "-" and ri < n_raw and raw_span[ri] in _DOI_DASH_CHARS:
                    j = ri + 1
                    while j < n_raw and raw_span[j] in " \t\r\n":
                        j += 1
                    ws = raw_span[ri + 1 : j]
                    is_break = ("\n" in ws or "\r" in ws) or (
                        allow_spaced_hyphen and bool(ws)
                    )
                    if is_break:
                        if 0 < bi < n_base:
                            breaks.append(("insert", bi))
                        ri = j
                        continue
                while ri < n_raw and raw_span[ri] in " \t\r\n":
                    ri += 1

    return breaks


def _break_priority_key(base: str, brk: tuple[str, int]) -> tuple[int, int]:
    """Prioritize same-case alpha-`-`-alpha breaks first, then mixed-case alpha, then others."""
    op, idx = brk
    left_ch = base[idx - 1] if idx > 0 else ""
    right_ch = (
        base[idx + 1]
        if op == "drop" and idx + 1 < len(base)
        else (base[idx] if op == "insert" and idx < len(base) else "")
    )
    if left_ch.isalpha() and right_ch.isalpha():
        same_case = (left_ch.islower() and right_ch.islower()) or (
            left_ch.isupper() and right_ch.isupper()
        )
        return (0 if same_case else 1, idx)
    return (2, idx)


def _apply_break_subset(base: str, subset: tuple[tuple[str, int], ...]) -> str:
    """Apply a subset of ('drop', idx) / ('insert', idx) edits to ``base``."""
    chars = list(base)
    for op, idx in sorted(subset, key=lambda item: item[1], reverse=True):
        if op == "drop":
            if 0 < idx < len(chars) and chars[idx] == "-":
                del chars[idx]
        elif op == "insert":
            if 0 < idx <= len(chars):
                chars.insert(idx, "-")
    return "".join(chars)


def _generate_variants_from_breaks(
    base: str,
    breaks: list[tuple[str, int]],
    *,
    max_breaks: int,
    is_url: bool = False,
) -> list[str]:
    """Generate deduplicated non-empty subset variants (up to ``2^k - 1``) from ``breaks``."""
    if not breaks or max_breaks <= 0:
        return []
    unique_breaks = list(dict.fromkeys(breaks))
    prioritized = sorted(unique_breaks, key=lambda b: _break_priority_key(base, b))
    selected = prioritized[:max_breaks]

    variants: list[str] = []
    seen_keys: set[str] = {
        base if is_url else _norm_doi_for_compare(base),
    }
    for r in range(1, len(selected) + 1):
        for subset in itertools.combinations(selected, r):
            candidate = _apply_break_subset(base, subset)
            if not candidate:
                continue
            if is_url and "doi.org/" in candidate.lower():
                continue
            key = candidate if is_url else _norm_doi_for_compare(candidate)
            if key and key not in seen_keys:
                seen_keys.add(key)
                variants.append(candidate)
    return variants


def collect_line_wrap_doi_variants(
    raw_text: str,
    extracted_doi: str | None,
    *,
    allow_spaced_hyphen: bool = False,
    max_breaks: int = 3,
) -> list[str]:
    """Generate provenance-strict line-break hyphen variants for ``extracted_doi``.

    Only hyphens/dashes ``[-\\u00ad\\u2010\\u2011\\u2012\\u2013\\u2212]`` occurring directly at a
    line break (``[ \\t]*\\r?\\n[ \\t]*``) inside ``extracted_doi`` — or ``"- "`` when
    ``allow_spaced_hyphen=True`` (GROBID ``<note type="raw_reference">``) — are treated
    as disambiguation candidates. Inline hyphens never produce variants.
    """
    if not raw_text or not extracted_doi or max_breaks <= 0:
        return []
    base_doi = _clean_doi_preserving_case(extracted_doi)
    if not base_doi or not re.match(r"^10\.\d{4,9}/", base_doi):
        return []

    scan_text = _ZERO_WIDTH_NO_SHY_RE.sub("", raw_text)
    if not allow_spaced_hyphen and "\n" not in scan_text and "\r" not in scan_text:
        return []

    pattern = _build_sequence_wrap_regex(
        base_doi,
        allow_spaced_hyphen=allow_spaced_hyphen,
        is_url=False,
    )
    variants: list[str] = []
    seen_keys: set[str] = {_norm_doi_for_compare(base_doi)}
    for m in pattern.finditer(scan_text):
        breaks = _extract_breaks_from_match(
            base_doi,
            m.group(0),
            allow_spaced_hyphen=allow_spaced_hyphen,
            is_url=False,
        )
        for cand in _generate_variants_from_breaks(
            base_doi,
            breaks,
            max_breaks=max_breaks,
            is_url=False,
        ):
            key = _norm_doi_for_compare(cand)
            if key and key not in seen_keys:
                seen_keys.add(key)
                variants.append(cand)
    return variants


def collect_line_wrap_url_variants(
    raw_text: str,
    extracted_url: str | None,
    *,
    max_breaks: int = 2,
) -> list[str]:
    """Generate provenance-strict EOL-hyphen variants for non-DOI ``http(s)://`` URLs.

    Skips ``doi.org/`` URLs (handled exclusively via the DOI verification pipeline).
    Inline hyphens never produce variants.
    """
    if not raw_text or not extracted_url or max_breaks <= 0:
        return []
    base_url = _clean_url_for_wrap(extracted_url)
    if not base_url:
        return []

    scan_text = _ZERO_WIDTH_NO_SHY_RE.sub("", raw_text)
    if "\n" not in scan_text and "\r" not in scan_text:
        return []

    pattern = _build_sequence_wrap_regex(
        base_url,
        allow_spaced_hyphen=False,
        is_url=True,
    )
    variants: list[str] = []
    seen: set[str] = {base_url}
    for m in pattern.finditer(scan_text):
        breaks = _extract_breaks_from_match(
            base_url,
            m.group(0),
            allow_spaced_hyphen=False,
            is_url=True,
        )
        for cand in _generate_variants_from_breaks(
            base_url,
            breaks,
            max_breaks=max_breaks,
            is_url=True,
        ):
            if cand not in seen:
                seen.add(cand)
                variants.append(cand)
    return variants


def _rejoin_non_hyphen_eol_in_doi_window(window: str) -> str:
    """Rejoin non-hyphen EOL breaks right after ``10.``, ``/``, or ``.`` inside a raw DOI window."""
    # Prefix wrap right after "10."
    res = re.sub(r"^(10\.)[ \t]*\r?\n[ \t]*(\d{4,9}/)", r"\1\2", window)
    for _ in range(3):
        changed = False

        def _replace(m: re.Match[str]) -> str:
            nonlocal changed
            left, tail = m.group(1), m.group(3)
            # A wrapped DOI fragment never continues across a blank line; a
            # blank line here means an entry/page boundary, so the tail is
            # prose or the next page's running number (e.g. "...\n\n101\n[48]").
            if re.search(r"\r?\n[ \t]*\r?\n", m.group(2)):
                return m.group(0)
            following = m.string[m.end() :]
            tail_core = _strip_tail_punctuation(tail)
            if not tail_core or not tail_core[0].isascii() or not tail_core[0].isalnum():
                return m.group(0)
            if _DOI_WRAP_BOILERPLATE_PREFIX_RE.match(tail_core):
                return m.group(0)
            if tail_core.lower() in _DOI_WRAP_STOPWORDS:
                return m.group(0)
            if not _DOI_TAIL_ASCII_SAFE_RE.fullmatch(tail_core):
                return m.group(0)
            # Never swallow a new numbered list entry on the next line (e.g. "2. B. Jones", "12) Smith")
            if re.fullmatch(r"\d{1,3}[.)]", tail) and re.match(r"[^\S\r\n]+(?:\S|\Z)", following):
                return m.group(0)
            if left.endswith("/"):
                if not tail.endswith(","):
                    changed = True
                    return f"{left}{tail}"
                return m.group(0)
            # After '.', require structural DOI chars or trailing '-' continuing across EOL
            if (
                tail_core[0].isdigit()
                or bool(_DOI_TAIL_STRUCTURE_RE.search(tail_core))
                or (
                    tail_core.endswith("-")
                    and len(tail_core) >= 2
                    and bool(re.match(r"[ \t]*\r?\n[ \t]*[A-Za-z0-9]", following))
                )
            ):
                changed = True
                return f"{left}{tail}"
            return m.group(0)

        res = _WRAPPED_DOI_NON_HYPHEN_RE.sub(_replace, res)
        if not changed:
            break
    return res


def _scan_raw_wrapped_doi_occurrences(
    scan_text: str,
    *,
    allow_spaced_hyphen: bool = False,
    max_breaks: int = 3,
) -> list[tuple[int, int, str, list[tuple[str, str, str]]]]:
    """Scan ``scan_text`` for all EOL-hyphenated DOI occurrences.

    Returns a list of ``(occ_start, occ_end, with_hyphen, tuples)`` where each item in
    ``tuples`` is ``(with_hyphen, without_hyphen_variant, left_prefix)``.
    """
    if not allow_spaced_hyphen:
        if "\n" not in scan_text and "\r" not in scan_text:
            return []
        if not _ANY_EOL_DASH_RE.search(scan_text):
            return []

    starts = [m.start() for m in _DOI_START_SCAN_RE.finditer(scan_text)]
    if not starts:
        return []

    results: list[tuple[int, int, str, list[tuple[str, str, str]]]] = []
    for idx, start in enumerate(starts):
        next_start = starts[idx + 1] if idx + 1 < len(starts) else len(scan_text)
        raw_window = scan_text[start : min(next_start, start + 400)]
        if not allow_spaced_hyphen:
            if not _ANY_EOL_DASH_RE.search(raw_window):
                continue
            # Fast reject: DOI must reach a line break before hitting ordinary horizontal space
            if not re.match(r"^\S+[ \t]*\r?\n", raw_window):
                continue
        elif not _ANY_SPACED_OR_EOL_DASH_RE.search(raw_window):
            continue

        # Normalize dashes & soft-hyphen-at-EOL to '-' so we can extract the full with_hyphen DOI
        win_norm = raw_window.replace("\u037e", ";").translate(_DOI_DASH_TRANSLATION)
        if allow_spaced_hyphen:
            win_norm = re.sub(r"\u00ad(?=[ \t]*(?:\r?\n|[ \t]+))", "-", win_norm)
        else:
            win_norm = re.sub(r"\u00ad(?=[ \t]*\r?\n)", "-", win_norm)
        win_norm = win_norm.replace("\u00ad", "")
        # Alternate non-hyphen (/, .) and hyphen EOL rejoining until fixed point
        for _ in range(max_breaks + 2):
            prev_win = win_norm
            win_norm = _rejoin_non_hyphen_eol_in_doi_window(win_norm)
            win_norm = _rejoin_wrapped_doi_hyphens(win_norm, max_passes=1)
            if win_norm == prev_win:
                break

        m_doi = _DOI_REGEX.match(win_norm)
        if not m_doi:
            continue
        with_hyphen = m_doi.group(0)
        with_hyphen = re.sub(r"[?#].*$", "", with_hyphen)
        with_hyphen = re.sub(r"&[A-Za-z_][A-Za-z0-9_]*=.*$", "", with_hyphen)
        with_hyphen = with_hyphen.rstrip(".,;:")
        while with_hyphen and (
            (with_hyphen.endswith(">") and with_hyphen.count(">") > with_hyphen.count("<"))
            or (with_hyphen.endswith(")") and with_hyphen.count(")") > with_hyphen.count("("))
        ):
            with_hyphen = with_hyphen[:-1].rstrip(".,;:")
        if not with_hyphen:
            continue

        pattern = _build_sequence_wrap_regex(
            with_hyphen,
            allow_spaced_hyphen=allow_spaced_hyphen,
            is_url=False,
        )
        m_raw = pattern.match(raw_window)
        if not m_raw:
            continue

        breaks = _extract_breaks_from_match(
            with_hyphen,
            m_raw.group(0),
            allow_spaced_hyphen=allow_spaced_hyphen,
            is_url=False,
        )
        drop_breaks = [b for b in breaks if b[0] == "drop"]
        if not drop_breaks:
            continue

        prioritized = sorted(
            list(dict.fromkeys(drop_breaks)),
            key=lambda b: _break_priority_key(with_hyphen, b),
        )[:max_breaks]
        first_break_idx = min(b[1] for b in prioritized)
        default_prefix = with_hyphen[: first_break_idx + 1]

        occ_tuples: list[tuple[str, str, str]] = []
        seen_variants: set[str] = {_norm_doi_for_compare(with_hyphen)}
        for r in range(1, len(prioritized) + 1):
            for subset in itertools.combinations(prioritized, r):
                variant = _apply_break_subset(with_hyphen, subset)
                v_key = _norm_doi_for_compare(variant)
                if not v_key or v_key in seen_variants:
                    continue
                seen_variants.add(v_key)
                if len(subset) == 1:
                    left_prefix = with_hyphen[: subset[0][1] + 1]
                else:
                    left_prefix = default_prefix
                occ_tuples.append((with_hyphen, variant, left_prefix))

        if occ_tuples:
            results.append((start, start + m_raw.end(), with_hyphen, occ_tuples))

    return results


def extract_raw_wrapped_doi_pairs(raw_text: str) -> list[tuple[str, str, str]]:
    """Scan multi-line raw text for EOL-hyphenated DOIs.

    Returns deduplicated ``(with_hyphen, without_hyphen, left_prefix)`` tuples
    (handling multiple EOL breaks) for bidirectional post-merge reconciliation.
    """
    if not raw_text:
        return []
    scan_text = _ZERO_WIDTH_NO_SHY_RE.sub("", raw_text)
    occurrences = _scan_raw_wrapped_doi_occurrences(scan_text)
    pairs: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for _, _, _, occ_tuples in occurrences:
        for tup in occ_tuples:
            key = (
                _norm_doi_for_compare(tup[0]),
                _norm_doi_for_compare(tup[1]),
                _norm_doi_for_compare(tup[2]),
            )
            if key not in seen:
                seen.add(key)
                pairs.append(tup)
    return pairs


def _extract_entry_window(
    scan_text: str,
    occ_start: int,
    occ_end: int,
    prev_occ_end: int,
    next_occ_start: int,
) -> str:
    """Extract the entry-local text window surrounding a DOI/URL occurrence."""
    win_start = max(0, prev_occ_end, occ_start - 500)
    # Advance past trailing punctuation/newline immediately following prev_occ_end
    if win_start == prev_occ_end and prev_occ_end > 0:
        nl_pos = scan_text.find("\n", prev_occ_end, occ_start)
        if nl_pos != -1:
            win_start = nl_pos + 1

    prefix = scan_text[win_start:occ_start]
    # Bound at the last blank line before this occurrence
    blank_matches = list(re.finditer(r"\r?\n[ \t]*\r?\n", prefix))
    if blank_matches:
        win_start += blank_matches[-1].end()
        prefix = scan_text[win_start:occ_start]

    # Bound at the last numbered bibliography entry marker before this occurrence
    num_matches = list(_ENTRY_NUM_MARKER_RE.finditer(prefix))
    if num_matches:
        m_last = num_matches[-1]
        marker_offset = m_last.start()
        if prefix[marker_offset : marker_offset + 1] == "\n":
            marker_offset += 1
        win_start += marker_offset

    # End at end of the occurrence's line (without crossing the next occurrence)
    line_end = scan_text.find("\n", occ_end, next_occ_start)
    win_end = line_end if line_end != -1 else min(next_occ_start, occ_end + 80)
    return scan_text[win_start:win_end]


def _extract_leading_entry_number(text: str) -> int | None:
    """Extract leading bibliography index number (e.g. ``[47]`` or ``47. ``) if present."""
    if not text:
        return None
    m = _CIT_LEAD_NUM_RE.match(text)
    if not m:
        return None
    raw_num = m.group(1) or m.group(2) or m.group(3)
    return int(raw_num) if raw_num and raw_num.isdigit() else None


def _tokenize_context(text: str | None) -> set[str]:
    """Extract lowercase alphanumeric context tokens, stripping DOIs and URLs."""
    if not text:
        return set()
    stripped = _DOI_OR_URL_STRIP_RE.sub(" ", text)
    return {tok.lower() for tok in _WORD_TOKEN_RE.findall(stripped)}


def _author_surname_tokens(authors: Any) -> set[str]:
    """Extract lowercase surname tokens from a Citation's authors list."""
    if not authors:
        return set()
    if isinstance(authors, str):
        items = [authors]
    else:
        items = list(authors)
    surnames: set[str] = set()
    for author in items:
        if not author:
            continue
        last_name = getattr(author, "last_name", None)
        if last_name:
            for tok in _WORD_TOKEN_RE.findall(str(last_name)):
                if len(tok) >= 2:
                    surnames.add(tok.lower())
        else:
            raw = str(author).strip()
            head = raw.split(",", 1)[0] if "," in raw else raw
            toks = [t.lower() for t in _WORD_TOKEN_RE.findall(head) if len(t) >= 2]
            if toks:
                surnames.add(toks[0] if "," in raw else toks[-1])
    return surnames


def _score_citation_against_window(citation: Any, window_text: str) -> float:
    """Score how strongly ``citation`` matches an entry-local ``window_text``."""
    score = 0.0

    cit_num = getattr(citation, "numeric_index", None)
    if cit_num is None:
        cit_num = _extract_leading_entry_number(getattr(citation, "raw_text", "") or "")
    win_num = _extract_leading_entry_number(window_text)
    if cit_num is not None and win_num is not None:
        score += 10.0 if int(cit_num) == int(win_num) else -8.0

    win_tokens = _tokenize_context(window_text)
    if not win_tokens:
        return score

    cit_raw_tokens = _tokenize_context(getattr(citation, "raw_text", None))
    if cit_raw_tokens:
        overlap = len(cit_raw_tokens & win_tokens)
        union = len(cit_raw_tokens | win_tokens)
        jaccard = overlap / union if union else 0.0
        contain = overlap / len(cit_raw_tokens)
        score += 6.0 * (0.5 * jaccard + 0.5 * contain)

    title_tokens = {
        t for t in _tokenize_context(getattr(citation, "title", None)) if len(t) >= 3
    }
    if title_tokens:
        score += 4.0 * (len(title_tokens & win_tokens) / len(title_tokens))

    author_tokens = _author_surname_tokens(getattr(citation, "authors", None))
    if author_tokens:
        score += 3.0 * (len(author_tokens & win_tokens) / len(author_tokens))

    cit_year_raw = getattr(citation, "year", None)
    if cit_year_raw:
        ym = _FOUR_DIGIT_YEAR_RE.search(str(cit_year_raw))
        if ym:
            cit_year = ym.group(0)
            win_years = set(_FOUR_DIGIT_YEAR_RE.findall(window_text))
            if cit_year in win_years:
                score += 1.5
            elif win_years:
                score -= 1.0

    return score


def _scan_raw_wrapped_url_stripped_keys(scan_text: str) -> set[str]:
    """Single-pass pre-scan returning stripped keys of EOL-hyphenated non-DOI URLs in ``scan_text``."""
    if ("\n" not in scan_text and "\r" not in scan_text) or not _ANY_EOL_DASH_RE.search(scan_text):
        return set()

    starts = [m.start() for m in _URL_START_SCAN_RE.finditer(scan_text)]
    if not starts:
        return set()

    keys: set[str] = set()
    for idx, start in enumerate(starts):
        next_start = starts[idx + 1] if idx + 1 < len(starts) else len(scan_text)
        win_end = min(next_start, start + 400)
        raw_window = scan_text[start:win_end]
        if not _ANY_EOL_DASH_RE.search(raw_window):
            continue
        if not re.match(r"^\S+[ \t]*\r?\n", raw_window):
            continue

        win_norm = raw_window.translate(_DOI_DASH_TRANSLATION)
        win_norm = re.sub(r"\u00ad(?=[ \t]*\r?\n)", "-", win_norm).replace("\u00ad", "")

        lines = win_norm.splitlines()
        if len(lines) < 2:
            continue
        first_tok = lines[0].strip()
        if not first_tok or " " in first_tok or "doi.org/" in first_tok.lower():
            continue

        accum = first_tok
        saw_eol_hyphen = accum.endswith("-")
        for rel_idx, nxt_line in enumerate(lines[1:5], start=1):
            nxt_s = nxt_line.lstrip()
            if not nxt_s:
                break
            nxt_tok = nxt_s.split(None, 1)[0]
            if not re.match(r"^[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$", nxt_tok):
                break
            if nxt_tok.startswith(("[", "(")) and re.match(r"^[\[(]\d+[\])]$", nxt_tok):
                break
            if re.fullmatch(r"\d{1,3}[.)]", nxt_tok) and (
                nxt_tok != nxt_s.rstrip()
                or (nxt_s != nxt_tok and rel_idx == len(lines) - 1 and win_end < len(scan_text))
            ):
                break
            if accum.endswith("-"):
                saw_eol_hyphen = True
            accum += nxt_tok
            if saw_eol_hyphen:
                k = _url_stripped_key(accum)
                if k and "doi.org/" not in k:
                    keys.add(k)
            if nxt_tok != nxt_s.rstrip():
                break
            if not accum.endswith(("-", "/", ".", ":", "?", "&", "=", "_", "~", "%", "#")):
                # Could still be a mid-word wrap, allow continuing up to 4 lines
                pass

    return keys


def _citation_context_matches_window(citation: Any, window_text: str) -> tuple[bool, float]:
    """Return ``(matches, score)`` checking both numeric alignment and discriminating context.

    Bare-DOI / bare-URL citations (no discriminating metadata) and context-free raw text
    remain allowed, while citations with discriminating metadata that contradict or have
    zero overlap with ``window_text`` are rejected so unrelated entries never steal
    another entry's wrap candidates.
    """
    score = _score_citation_against_window(citation, window_text)

    cit_num = getattr(citation, "numeric_index", None)
    if cit_num is None:
        cit_num = _extract_leading_entry_number(getattr(citation, "raw_text", "") or "")
    win_num = _extract_leading_entry_number(window_text)
    if cit_num is not None and win_num is not None:
        if int(cit_num) != int(win_num):
            return False, score
        return True, score

    win_tokens = _tokenize_context(window_text)
    win_disc = {
        t for t in win_tokens if t not in _CONTEXT_GENERIC_STOPWORDS and not t.isdigit()
    }
    if not win_disc:
        # Raw text around occurrence has no discriminating words to contradict citation
        return True, score

    cit_raw_tokens = _tokenize_context(getattr(citation, "raw_text", None))
    cit_raw_disc = {
        t for t in cit_raw_tokens if t not in _CONTEXT_GENERIC_STOPWORDS and not t.isdigit()
    }
    title_tokens = {
        t
        for t in _tokenize_context(getattr(citation, "title", None))
        if len(t) >= 3 and t not in _CONTEXT_GENERIC_STOPWORDS
    }
    author_tokens = _author_surname_tokens(getattr(citation, "authors", None))
    cit_year_raw = getattr(citation, "year", None)
    ym = _FOUR_DIGIT_YEAR_RE.search(str(cit_year_raw)) if cit_year_raw else None
    cit_year = ym.group(0) if ym else None
    win_years = set(_FOUR_DIGIT_YEAR_RE.findall(window_text))

    has_disc_metadata = bool(author_tokens or title_tokens or cit_raw_disc)
    if not has_disc_metadata:
        # Bare DOI / bare URL citation with no discriminating metadata
        return True, score

    author_hit = bool(author_tokens & win_tokens) if author_tokens else False
    title_overlap = len(title_tokens & win_tokens) / len(title_tokens) if title_tokens else 0.0
    raw_disc_hit = bool(cit_raw_disc & win_disc) if cit_raw_disc else False
    year_conflict = bool(cit_year and win_years and cit_year not in win_years)

    if score <= 0.0:
        return False, score
    if author_tokens and not author_hit:
        # Different author: only permit if title strongly matches (e.g. garbled GROBID author)
        if not (title_tokens and title_overlap >= 0.6 and not year_conflict):
            return False, score
    if title_tokens and title_overlap == 0.0 and not author_hit:
        return False, score
    if not author_tokens and not title_tokens and cit_raw_disc and not raw_disc_hit:
        return False, score
    if year_conflict and not author_hit and title_overlap < 0.5:
        return False, score

    return True, score


def _assign_occurrences_to_citations(
    scan_text: str,
    cit_occs: dict[int, list[tuple[int, int, list[str]]]],
    citations: list[Any],
) -> dict[int, list[str]]:
    """Anchor each citation to its own entry-local occurrence and return assigned variants."""
    if not cit_occs:
        return {}

    # Build connected components of citations sharing any occurrence span
    span_to_cits: dict[tuple[int, int], list[int]] = {}
    for c_idx, occs in cit_occs.items():
        for start, end, _ in occs:
            span_to_cits.setdefault((start, end), []).append(c_idx)

    visited_cits: set[int] = set()
    assigned_variants: dict[int, list[str]] = {}

    for start_cit in sorted(cit_occs):
        if start_cit in visited_cits:
            continue
        # BFS to gather all citations and occurrences in this shared pool
        pool_cits_set: set[int] = set()
        pool_spans: dict[tuple[int, int], list[str]] = {}
        queue = [start_cit]
        while queue:
            cur = queue.pop()
            if cur in pool_cits_set:
                continue
            pool_cits_set.add(cur)
            for s, e, _ in cit_occs[cur]:
                span = (s, e)
                if span not in pool_spans:
                    pool_spans[span] = []
                for neighbor in span_to_cits.get(span, ()):
                    if neighbor not in pool_cits_set:
                        queue.append(neighbor)

        visited_cits.update(pool_cits_set)
        pool_cits = sorted(pool_cits_set)
        sorted_spans = sorted(pool_spans.keys())

        # Compute non-overlapping entry-local windows for every occurrence in the pool
        windows: dict[tuple[int, int], str] = {}
        for pos_idx, (s, e) in enumerate(sorted_spans):
            prev_end = sorted_spans[pos_idx - 1][1] if pos_idx > 0 else 0
            next_start = (
                sorted_spans[pos_idx + 1][0]
                if pos_idx + 1 < len(sorted_spans)
                else len(scan_text)
            )
            windows[(s, e)] = _extract_entry_window(scan_text, s, e, prev_end, next_start)

        span_rank = {span: idx for idx, span in enumerate(sorted_spans)}
        cit_rank = {c_idx: idx for idx, c_idx in enumerate(pool_cits)}

        # Single occurrence in raw_text: validate context match & prevent unrelated citations
        # from stealing the sole wrapped occurrence
        if len(sorted_spans) == 1:
            only_span = sorted_spans[0]
            only_win = windows[only_span]
            eligible: list[tuple[float, int]] = []
            for c_idx in pool_cits:
                ok, sc = _citation_context_matches_window(citations[c_idx], only_win)
                if ok:
                    eligible.append((round(sc, 4), c_idx))
            if not eligible:
                continue
            best_sc = max(sc for sc, _ in eligible)
            for sc, c_idx in eligible:
                if len(pool_cits) >= 2 and sc < best_sc - 1e-4:
                    continue
                for s, e, v in cit_occs[c_idx]:
                    if (s, e) == only_span:
                        assigned_variants[c_idx] = v
                        break
            continue

        # Multi-occurrence pool: greedy 1-to-1 best-context assignment with positional tie-breaker
        scored_pairs: list[tuple[float, int, int, int, int, tuple[int, int], list[str]]] = []
        for c_idx in pool_cits:
            cit = citations[c_idx]
            c_r = cit_rank[c_idx]
            for s, e, v in cit_occs[c_idx]:
                span = (s, e)
                o_r = span_rank[span]
                ok, raw_sc = _citation_context_matches_window(cit, windows[span])
                if not ok:
                    continue
                sc = round(raw_sc, 4)
                scored_pairs.append((sc, -abs(c_r - o_r), -c_r, -o_r, c_idx, span, v))

        scored_pairs.sort(reverse=True)
        used_cits: set[int] = set()
        used_spans: set[tuple[int, int]] = set()
        span_owner_score: dict[tuple[int, int], float] = {}
        for sc, _, _, _, c_idx, span, v in scored_pairs:
            if c_idx in used_cits or span in used_spans:
                continue
            used_cits.add(c_idx)
            used_spans.add(span)
            span_owner_score[span] = sc
            assigned_variants[c_idx] = v

        # Fallback if there are genuine duplicate citations exceeding occurrences in raw_text:
        # only allow positive/tied context matches, never unrelated lower-scoring entries.
        for sc, _, _, _, c_idx, span, v in scored_pairs:
            if c_idx in used_cits:
                continue
            owner_sc = span_owner_score.get(span)
            if owner_sc is not None and sc < owner_sc - 1e-4:
                continue
            used_cits.add(c_idx)
            assigned_variants[c_idx] = v

    return assigned_variants


def _merge_unique_candidates(
    existing: list[str],
    new_items: list[str],
    *,
    exclude_key: str,
    is_url: bool,
) -> list[str]:
    """Append unique wrap candidates while preserving order and excluding the primary value."""
    merged = list(existing)
    seen: set[str] = {exclude_key} if exclude_key else set()
    for item in merged:
        seen.add(item if is_url else _norm_doi_for_compare(item))
    for item in new_items:
        if not item:
            continue
        if is_url and "doi.org/" in item.lower():
            continue
        key = item if is_url else _norm_doi_for_compare(item)
        if key and key not in seen:
            seen.add(key)
            merged.append(item)
    return merged


def attach_wrap_candidates_from_raw(
    raw_text: str,
    citations: list[Any],
    *,
    allow_spaced_hyphen: bool = False,
) -> None:
    """Attach entry-local ``doi_wrap_candidates`` and ``url_wrap_candidates`` onto citations.

    Each citation is anchored to its own local context in ``raw_text`` so that when the
    same DOI or URL appears both wrapped in one entry and inline in another entry, the
    inline entry NEVER borrows wrap candidates from the wrapped entry.

    Also supports bidirectional reconciliation when a parser already stripped a legitimate
    EOL hyphen (``ref.doi == without_hyphen``) or truncated at a trailing ``"-"``
    (``ref.doi.endswith("-")``).
    """
    if not raw_text or not citations:
        return

    scan_text = _ZERO_WIDTH_NO_SHY_RE.sub("", raw_text)
    if not allow_spaced_hyphen and not _ANY_EOL_DASH_RE.search(scan_text):
        return

    # --- 1. DOI wrap candidates (single-pass pre-scan avoids O(N * doc_len) scans) ---
    wrapped_doi_occs = _scan_raw_wrapped_doi_occurrences(
        scan_text,
        allow_spaced_hyphen=allow_spaced_hyphen,
    )
    wrapped_doi_keys: set[str] = set()
    wrapped_doi_stripped_keys: set[str] = set()
    for _, _, with_h, occ_tuples in wrapped_doi_occs:
        nw = _norm_doi_for_compare(with_h)
        if nw:
            wrapped_doi_keys.add(nw)
            wrapped_doi_stripped_keys.add(nw.replace("-", ""))
        for _, without_h, left_pref in occ_tuples:
            nv = _norm_doi_for_compare(without_h)
            if nv:
                wrapped_doi_keys.add(nv)
                wrapped_doi_stripped_keys.add(nv.replace("-", ""))
            np = _norm_doi_for_compare(left_pref)
            if np:
                wrapped_doi_keys.add(np)

    doi_cit_occs: dict[int, list[tuple[int, int, list[str]]]] = {}
    if wrapped_doi_occs:
        doi_regex_cache: dict[str, re.Pattern[str]] = {}
        for c_idx, cit in enumerate(citations):
            raw_doi = getattr(cit, "doi", None)
            if not raw_doi:
                continue
            base_doi = _clean_doi_preserving_case(raw_doi)
            if not base_doi or not re.match(r"^10\.\d{4,9}/", base_doi):
                continue

            base_norm = _norm_doi_for_compare(base_doi)
            if (
                base_norm not in wrapped_doi_keys
                and base_norm.replace("-", "") not in wrapped_doi_stripped_keys
            ):
                continue

            occs: list[tuple[int, int, list[str]]] = []
            if base_doi.endswith("-"):
                # Truncated DOI (e.g. GROBID stopped at EOL hyphen "10.7551/mit-")
                wrapped_spans: list[tuple[int, int]] = []
                for occ_s, occ_e, with_h, occ_tuples in wrapped_doi_occs:
                    matching = [
                        tup for tup in occ_tuples if _norm_doi_for_compare(tup[2]) == base_norm
                    ]
                    if matching:
                        cand_list: list[str] = [with_h]
                        seen_v = {_norm_doi_for_compare(with_h)}
                        for _, without_h, _ in matching:
                            k = _norm_doi_for_compare(without_h)
                            if k and k not in seen_v:
                                seen_v.add(k)
                                cand_list.append(without_h)
                        occs.append((occ_s, occ_e, cand_list))
                        wrapped_spans.append((occ_s, occ_e))
                # Also include non-wrapped occurrences of base_doi so genuinely truncated inline DOIs
                # do not borrow wrapped entries' candidates
                if wrapped_spans:
                    inline_pat = doi_regex_cache.get(base_norm)
                    if inline_pat is None:
                        inline_pat = _build_sequence_wrap_regex(
                            base_doi,
                            allow_spaced_hyphen=allow_spaced_hyphen,
                            is_url=False,
                        )
                        doi_regex_cache[base_norm] = inline_pat
                    for m in inline_pat.finditer(scan_text):
                        if not any(ws <= m.start() < we for ws, we in wrapped_spans):
                            occs.append((m.start(), m.end(), []))
            else:
                pattern = doi_regex_cache.get(base_norm)
                if pattern is None:
                    pattern = _build_sequence_wrap_regex(
                        base_doi,
                        allow_spaced_hyphen=allow_spaced_hyphen,
                        is_url=False,
                    )
                    doi_regex_cache[base_norm] = pattern
                for m in pattern.finditer(scan_text):
                    breaks = _extract_breaks_from_match(
                        base_doi,
                        m.group(0),
                        allow_spaced_hyphen=allow_spaced_hyphen,
                        is_url=False,
                    )
                    variants = _generate_variants_from_breaks(
                        base_doi,
                        breaks,
                        max_breaks=3,
                        is_url=False,
                    )
                    occs.append((m.start(), m.end(), variants))

            if occs and any(v for _, _, v in occs):
                doi_cit_occs[c_idx] = occs

    if doi_cit_occs:
        assigned_doi = _assign_occurrences_to_citations(scan_text, doi_cit_occs, citations)
        for c_idx, variants in assigned_doi.items():
            if not variants:
                continue
            cit = citations[c_idx]
            existing = list(getattr(cit, "doi_wrap_candidates", None) or [])
            cit.doi_wrap_candidates = _merge_unique_candidates(
                existing,
                variants,
                exclude_key=_norm_doi_for_compare(getattr(cit, "doi", None)),
                is_url=False,
            )

    # --- 2. Non-DOI URL wrap candidates (single-pass pre-scan filter) ---
    if "\n" not in scan_text and "\r" not in scan_text:
        return

    wrapped_url_stripped_keys = _scan_raw_wrapped_url_stripped_keys(scan_text)
    if not wrapped_url_stripped_keys:
        return

    url_cit_occs: dict[int, list[tuple[int, int, list[str]]]] = {}
    url_regex_cache: dict[str, re.Pattern[str]] = {}
    for c_idx, cit in enumerate(citations):
        raw_url = getattr(cit, "url", None)
        if not raw_url:
            continue
        base_url = _clean_url_for_wrap(raw_url)
        if not base_url:
            continue
        if _url_stripped_key(base_url) not in wrapped_url_stripped_keys:
            continue

        pattern = url_regex_cache.get(base_url)
        if pattern is None:
            pattern = _build_sequence_wrap_regex(
                base_url,
                allow_spaced_hyphen=False,
                is_url=True,
            )
            url_regex_cache[base_url] = pattern
        occs_u: list[tuple[int, int, list[str]]] = []
        for m in pattern.finditer(scan_text):
            breaks = _extract_breaks_from_match(
                base_url,
                m.group(0),
                allow_spaced_hyphen=False,
                is_url=True,
            )
            variants = _generate_variants_from_breaks(
                base_url,
                breaks,
                max_breaks=2,
                is_url=True,
            )
            occs_u.append((m.start(), m.end(), variants))

        if occs_u and any(v for _, _, v in occs_u):
            url_cit_occs[c_idx] = occs_u

    if url_cit_occs:
        assigned_url = _assign_occurrences_to_citations(scan_text, url_cit_occs, citations)
        for c_idx, variants in assigned_url.items():
            if not variants:
                continue
            cit = citations[c_idx]
            existing = list(getattr(cit, "url_wrap_candidates", None) or [])
            cit.url_wrap_candidates = _merge_unique_candidates(
                existing,
                variants,
                exclude_key=_clean_url_for_wrap(getattr(cit, "url", None)) or "",
                is_url=True,
            )


def apply_resolved_citation_doi(
    citation: Citation,
    new_doi: str,
    *,
    result: SourceResult | None = None,
) -> bool:
    """Idempotently promote a resolved line-break-repaired DOI onto ``citation`` (and ``result``).

    Invariants:
    - Strictly idempotent: never overwrites ``citation.raw_extracted_doi`` once set.
    - NEVER mutates ``citation.raw_text``.
    - Rejects malformed/non-DOI strings (must match ``10.\\d{4,9}/\\S+``).
    - Syncs ``citation.url`` to ``https://doi.org/{new_doi}`` when ``citation.url`` is a
      ``doi.org/`` URL pointing to the old/raw DOI.
    - Stamps ``result.repaired_doi`` and ``result.raw_extracted_doi`` when ``result`` is given.
    """
    if citation is None:
        return False
    resolved = _clean_doi_preserving_case(new_doi)
    if not resolved or not re.fullmatch(r"10\.\d{4,9}/\S+", resolved):
        return False

    old_doi = getattr(citation, "doi", None)
    norm_old = _norm_doi_for_compare(old_doi)
    norm_new = _norm_doi_for_compare(resolved)
    already_repaired = bool(getattr(citation, "doi_linebreak_repaired", False))

    if norm_old == norm_new and not already_repaired:
        return False

    changed = False
    if not getattr(citation, "raw_extracted_doi", None):
        orig = old_doi or (
            getattr(result, "raw_extracted_doi", None) if result is not None else None
        )
        if orig:
            citation.raw_extracted_doi = orig
            changed = True

    if old_doi != resolved:
        citation.doi = resolved
        changed = True

    if not already_repaired:
        citation.doi_linebreak_repaired = True
        changed = True

    cur_url = getattr(citation, "url", None)
    if isinstance(cur_url, str) and cur_url.strip():
        m_url = _DOI_URL_MATCH_RE.match(cur_url.strip())
        if m_url:
            url_doi_norm = _norm_doi_for_compare(unquote(m_url.group(1)))
            raw_norm = _norm_doi_for_compare(getattr(citation, "raw_extracted_doi", None))
            if url_doi_norm and url_doi_norm in {norm_old, raw_norm}:
                target_url = f"https://doi.org/{resolved}"
                if cur_url != target_url:
                    citation.url = target_url
                    changed = True

    if result is not None:
        if getattr(result, "repaired_doi", None) != resolved:
            result.repaired_doi = resolved
            changed = True
        raw_orig = getattr(citation, "raw_extracted_doi", None)
        if raw_orig and getattr(result, "raw_extracted_doi", None) != raw_orig:
            result.raw_extracted_doi = raw_orig
            changed = True

    return changed


# =============================================================================
# All Utility Patterns (for registry)
# =============================================================================
UTILITY_PATTERNS: list[CompiledPattern] = [
    DOI_PATTERN,
    URL_PATTERN,
    YEAR_PATTERN,
]


# =============================================================================
# Re-export for convenience
# =============================================================================
__all__ = [
    "CompiledPattern",
    "PatternType",
    "_UPPER_LATIN_VN",
    "_LOWER_LATIN_VN",
    "_ALPHA_LATIN_VN",
    "DOI_PATTERN",
    "URL_PATTERN",
    "YEAR_PATTERN",
    "UTILITY_PATTERNS",
    "extract_doi",
    "extract_url",
    "extract_year",
    "extract_publication_year",
    "collect_line_wrap_doi_variants",
    "collect_line_wrap_url_variants",
    "extract_raw_wrapped_doi_pairs",
    "attach_wrap_candidates_from_raw",
    "apply_resolved_citation_doi",
]
