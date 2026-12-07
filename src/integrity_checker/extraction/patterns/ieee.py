"""IEEE citation format patterns and parser.

This module provides IEEE (Institute of Electrical and Electronics Engineers)
citation format implementation for the modular citation pattern system.

IEEE Style Citations:
    In-text:
        - Numeric bracketed: [1], [1,2], [1-5], [1, 2, 3]
        - Reference list markers: [N] format

    Reference list:
        Format: [N] Authors, "Title," Journal, vol. X, no. Y, pp. Z-Z, Mon. Year
        Handles: journal articles, conference papers, books, tech reports

Reference:
    https://ieee-dataport.org/sites/default/files/analysis/27/
    IEEE%20Reference%20Guide%20(updated)%20-%20Final.pdf
"""

from __future__ import annotations

import re

from integrity_checker.extraction.patterns.base import CompiledPattern, PatternType
from integrity_checker.extraction.patterns.registry import register_format
from integrity_checker.extraction.patterns.utils import extract_publication_year
from integrity_checker.matching.author_parser import Author, parse_authors
from integrity_checker.models.citation import Citation, CitationStyle, CitationType

# =============================================================================
# IEEE Pattern Definitions
# =============================================================================

# --- In-text IEEE patterns ---

# IEEE numeric: [1], [14b], [14a, 14c], [14a–c], [1,2], [1-5], [1]-[3], [1, 2, 3], [7, Tr. 124], [6, Tr. 113–115] (1-based positive integers only; excludes [0, 1] intervals)
_IEEE_NUMERIC = CompiledPattern.create(
    name="ieee_numeric",
    pattern=(
        r"\[("
        r"(?![^\]]*\b(?P<_rnum>[1-9]\d{0,2})[a-z]\s*[-–—−]\s*(?!(?P=_rnum)[a-z]\b)[1-9]\d{0,2}[a-z]?\b)"
        r"[1-9]\d{0,2}(?:[a-z](?:\s*[-–—−]\s*[a-z])?(?:\s*,\s*[a-z])*)?"
        r"(?:[,\s\-–—−]+[1-9]\d{0,2}(?:[a-z](?:\s*[-–—−]\s*[a-z])?(?:\s*,\s*[a-z])*)?)*"
        r"(?:\s*[,;:]\s*(?:[Tt]r\.?|[Tt]rang|[Pp]p?\.?)\s*\d+(?:\s*[,–\-—−]\s*\d+)*)?"
        r")\](?:\s*[-–—−]\s*\[\s*[1-9]\d{0,2}[a-z]?\s*\])?"
    ),
    pattern_type=PatternType.IN_TEXT,
    description="IEEE numeric in-text: [1] | [14b] | [14a, 14c] | [14a–c] | [1-5] | [1]-[3] | [7, Tr. 124]",
)

# --- Reference list IEEE patterns ---

# IEEE reference entry with full metadata extraction
# Format: [N] Authors, "Title," Venue details, Year.
# Using character class to match both straight and curly quotes
_IEEE_REFERENCE_ENTRY = CompiledPattern.create(
    name="ieee_reference_entry",
    pattern=(
        r'^\[\s*(?P<index>\d+)\s*\]\s*'  # [N]
        r'(?P<authors>.+?),?\s*'  # Authors
        r'[""](?P<title>[^""]+)[""],?\s*'  # "title,"
        r'(?P<venue>.+?)(?:,?\s*\d{4}[a-z]?\.)?$'  # venue and optional year
    ),
    pattern_type=PatternType.REFERENCE_ENTRY,
    description="IEEE reference entry: [N] Authors, \"Title,\" Venue...",
)

# IEEE entry with year at end: Authors, "Title," Venue, Year
_IEEE_REFERENCE_YEAR_END = CompiledPattern.create(
    name="ieee_reference_year_end",
    pattern=(
        r'^\[\s*(?P<index>\d+)\s*\]\s*'  # [N]
        r'(?P<authors>.+?),?\s*'  # Authors
        r'[""](?P<title>[^""]+)[""],?\s*'  # "title,"
        r'(?P<venue>.+?),?\s*'  # Venue
        r'(?P<year>\d{4}[a-z]?)\.?$'  # Year at end
    ),
    pattern_type=PatternType.REFERENCE_ENTRY,
    description="IEEE entry with year at end: Authors, \"Title,\" Venue, 2020.",
)

# IEEE book reference: Authors, "Chapter title," in Book Title, Publisher, Year.
_IEEE_BOOK_CHAPTER = CompiledPattern.create(
    name="ieee_book_chapter",
    pattern=(
        r'^\[\s*(?P<index>\d+)\s*\]\s*'  # [N]
        r'(?P<authors>.+?),?\s*'  # Authors
        r'[""](?P<title>[^""]+)[""],?\s*'  # "chapter title,"
        r'in\s+'  # "in"
        r'(?P<book_title>[^,]+)'  # Book title
        r'(?:,\s*(?P<publisher>[^,]+))?'  # Optional publisher
        r'(?:,\s*(?P<year>\d{4}[a-z]?))?'  # Optional year
        r'\.?$'
    ),
    pattern_type=PatternType.REFERENCE_ENTRY,
    description="IEEE book chapter: Authors, \"Title,\" in Book Title, Publisher.",
)

# IEEE technical report: Authors, "Title," Tech. Rep., Institution, Year.
_IEEE_TECH_REPORT = CompiledPattern.create(
    name="ieee_tech_report",
    pattern=(
        r'^\[\s*(?P<index>\d+)\s*\]\s*'  # [N]
        r'(?P<authors>.+?),?\s*'  # Authors
        r'[""](?P<title>[^""]+)[""],?\s*'  # "title,"
        r'(?P<type>Tech\.\s*Rep\.?|Technical\s+Report)'  # Type
        r'(?:,\s*(?P<institution>[^,]+))?'  # Optional institution
        r'(?:,\s*(?P<year>\d{4}[a-z]?))?'  # Optional year
        r'\.?$'
    ),
    pattern_type=PatternType.REFERENCE_ENTRY,
    description="IEEE tech report: Authors, \"Title,\" Tech. Rep., Institution.",
)

# IEEE conference paper: Authors, "Title," in Conf. Name, Location, Year.
_IEEE_CONFERENCE = CompiledPattern.create(
    name="ieee_conference",
    pattern=(
        r'^\[\s*(?P<index>\d+)\s*\]\s*'  # [N]
        r'(?P<authors>.+?),?\s*'  # Authors
        r'[""](?P<title>[^""]+)[""],?\s*'  # "title,"
        r'in\s+'  # "in"
        r'(?P<conference>[^,]+)'  # Conference name
        r'(?:,\s*(?P<location>[^,]+))?'  # Optional location
        r'(?:,\s*(?P<year>\d{4}[a-z]?))?'  # Optional year
        r'\.?$'
    ),
    pattern_type=PatternType.REFERENCE_ENTRY,
    description="IEEE conference: Authors, \"Title,\" in Conf. Name, Location.",
)

# --- Utility pattern for detecting reference list marker [N] ---

_IEEE_BRACKET_RE = CompiledPattern.create(
    name="ieee_bracket_marker",
    pattern=r'^\s*\[\d+\]\s*',
    pattern_type=PatternType.UTILITY,
    description="IEEE reference list marker: [N]",
)

_IEEE_CORP_ORG_KEYWORD_RE = re.compile(
    r'\b(?:Foundation|Association|Institute|Organization|Organisation|'
    r'Ministry|Assembly|Government|Committee|Commission|Council|Society|'
    r'Directory|University|Archive|Group|Corporation|Inc|Ltd)\b\.?',
    re.IGNORECASE,
)
_IEEE_CORP_ORG_DISQUALIFIER_RE = re.compile(
    r'\b(?:Proceedings\s+of|Journal\s+of|Transactions\s+on|International\s+Standard|et\s+al\.?)\b',
    re.IGNORECASE,
)
_IEEE_PERSONAL_INITIAL_NAME_RE = re.compile(
    r'^(?!U\.S\.|U\.K\.|E\.U\.|U\.N\.)(?:[A-ZÀ-Ý]\.\s*){1,3}[A-ZÀ-Ý][a-zà-ỹ\'-]+$'
)
_IEEE_NON_TITLE_SEG_RE = re.compile(
    r'^(?:\d+(?:st|nd|rd|th)\s+ed\.?$|pp?\.?\s*\d|vol\.?\s*\d|no\.?\s*\d|'
    r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?$|tháng\s+\d)',
    re.IGNORECASE,
)
_IEEE_BARE_MONTH_SEG_RE = re.compile(
    r'^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?$',
    re.IGNORECASE,
)


# =============================================================================
# IEEE Format Implementation
# =============================================================================


class IEEEFormat:
    """IEEE citation format implementation.

    IEEE style is commonly used in:
        - Engineering
        - Computer Science
        - Electronics
        - Physics

    This implementation handles:
        - In-text numeric citations: [1], [1,2], [1-5]
        - Reference list entries with full metadata extraction
        - Journal articles: [N] Authors, "Title," Journal, vol. X, pp. Z-Z, Year.
        - Conference papers: [N] Authors, "Title," in Conf. Name, Year.
        - Books: [N] Authors, Book Title. Publisher, Year.
        - Book chapters: [N] Authors, "Title," in Book Title, Publisher, Year.
        - Technical reports: [N] Authors, "Title," Tech. Rep., Institution, Year.
    """

    @property
    def name(self) -> str:
        """Format name."""
        return "IEEE"

    @property
    def priority(self) -> int:
        """Priority for format resolution (higher = try first).

        IEEE is common in CS/Engineering papers.
        Priority 90 (after APA at 100).
        """
        return 90

    @property
    def in_text_patterns(self) -> list[CompiledPattern]:
        """Patterns for extracting IEEE in-text citations."""
        return [
            _IEEE_NUMERIC,
        ]

    @property
    def reference_patterns(self) -> list[CompiledPattern]:
        """Patterns for extracting IEEE reference list entries."""
        return [
            _IEEE_REFERENCE_ENTRY,
            _IEEE_REFERENCE_YEAR_END,
            _IEEE_BOOK_CHAPTER,
            _IEEE_TECH_REPORT,
            _IEEE_CONFERENCE,
        ]

    def parse_reference_entry(self, text: str) -> Citation | None:
        """Parse IEEE reference entry into Citation object.

        Args:
            text: Raw reference entry text

        Returns:
            Citation object if successfully parsed, None otherwise

        Examples:
            >>> text = '[1] S. J. Pan and Q. Yang, "A Survey on Transfer Learning," IEEE Trans. Knowl. Data Eng., vol. 22, no. 10, pp. 1345-1359, 2010.'
            >>> citation = IEEEFormat().parse_reference_entry(text)
            >>> citation.authors
            ['S. J. Pan', 'Q. Yang']
            >>> citation.title
            'A Survey on Transfer Learning'
        """
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text.strip())
        # Some PDF extractors represent double curly quotes as two single
        # curly marks: ‘‘title,’’ → “title,”.
        text = text.replace('\u2018\u2018', '\u201c').replace('\u2019\u2019', '\u201d')

        # Extract numeric index first
        numeric_index = None
        idx_match = re.search(r'\[\s*(\d+)\s*\]', text)
        if idx_match:
            numeric_index = int(idx_match.group(1))

        # Try quote-based parsing first (most reliable for IEEE)
        citation = self._parse_ieee_quote_based(text)
        if citation:
            if numeric_index and citation.numeric_index is None:
                citation.numeric_index = numeric_index
            return citation

        # Try pattern-based parsing
        patterns_to_try = [
            (_IEEE_REFERENCE_ENTRY, self._parse_ieee_entry),
            (_IEEE_REFERENCE_YEAR_END, self._parse_ieee_year_end_entry),
            (_IEEE_BOOK_CHAPTER, self._parse_ieee_book_chapter_entry),
            (_IEEE_TECH_REPORT, self._parse_ieee_tech_report_entry),
            (_IEEE_CONFERENCE, self._parse_ieee_conference_entry),
        ]

        for pattern, parser_func in patterns_to_try:
            match = pattern.search(text)
            if match:
                citation = parser_func(match, text)
                if citation:
                    if numeric_index and citation.numeric_index is None:
                        citation.numeric_index = numeric_index
                    return citation

        # Fallback: try to extract whatever we can
        return self._parse_ieee_fallback(text)

    def _parse_ieee_quote_based(self, text: str) -> Citation | None:
        """Parse IEEE entry using quote-based heuristic.

        Strategy: Split on quote marks (regex title extraction may fail because
        commas can appear in titles). Uses split-based heuristic.

        This is the same approach used in reference_parser.py.
        """
        # Match [N] at start
        idx_m = re.match(r'\[\s*(\d+)\s*\]\s*', text)
        if not idx_m:
            return None
        numeric_index = int(idx_m.group(1))
        remainder = text[idx_m.end():]

        # Find first quote pair (supports " and unicode "")
        # PDF text extraction may turn paired curly quotes into apostrophes.
        quote_chars_open = ['"', '\u201c', '\u2018']

        first_q = None
        for i, c in enumerate(remainder):
            if c in quote_chars_open:
                first_q = i
                break

        if first_q is None:
            return None

        close_q = None
        # Match the paired quote type so an apostrophe inside a title
        # (e.g. "Don’t stop pretraining") is not read as the delimiter.
        if remainder[first_q] == '\u2018':
            quote_close_chars = ['\u2019']
        elif remainder[first_q] == '\u201c':
            quote_close_chars = ['\u201d']
        else:
            quote_close_chars = [remainder[first_q]]
        for j in range(first_q + 1, len(remainder)):
            if remainder[j] in quote_close_chars:
                close_q = j
                break

        if close_q is None:
            return None

        authors_part = remainder[:first_q].strip().rstrip(',').rstrip()
        title_raw = remainder[first_q + 1:close_q].strip().rstrip(',').rstrip().lstrip('\u2018\u2019"\'')
        # PDF extractors may emit paired curly single quotes (''Title'').
        if not title_raw and first_q + 1 < len(remainder):
            # The title follows the first quote; find the matching second quote.
            second_open = remainder.find(remainder[first_q], first_q + 1)
            if second_open != -1:
                second_close = remainder.find(
                    '\u2019' if remainder[first_q] == '\u2018' else remainder[first_q],
                    second_open + 1,
                )
                if second_close != -1:
                    title_raw = remainder[second_open + 1:second_close].strip().rstrip(',').rstrip()
        venue_year = remainder[close_q + 1:].strip().lstrip(',').strip()

        # Guard 1: Quoted journal name after unquoted title, e.g.
        # '[9] J. Ross Quinlan. Simplifying decision trees. "International journal of man-machine studies", 27(3):221–234, 1987.'
        m_quoted_journal = re.match(
            r'^(?P<real_auth>.+?(?<!\b[A-Z]))\.\s+(?P<real_title>[A-ZÀ-Ý][^.]{4,})\.$',
            authors_part,
        )
        if (
            m_quoted_journal
            and re.search(r'\b[a-z]{3,}\b', m_quoted_journal.group('real_title'))
            and not re.search(r',\s*[A-Z]\.|\band\s+[A-Z]', m_quoted_journal.group('real_title'))
            and re.match(
                r'^(?:vol\.?\s*\d+|no\.?\s*\d+|pp?\.?\s*\d+|\d+\s*\(\s*\d+\s*\)|\d+\s*:\s*\d+|(?:19|20)\d{2}\b)',
                venue_year,
                re.IGNORECASE,
            )
        ):
            authors_part = m_quoted_journal.group('real_auth').strip()
            venue_year = f'{title_raw}, {venue_year}'.strip(', ')
            title_raw = m_quoted_journal.group('real_title').strip()
        else:
            # Guard 2: Unquoted title prefix ending with colon before quoted subtitle, e.g.
            # '[2] Anees Kazi, ... and Nassir Navab. Inceptiongcn: "receptive field aware ...". In IPMI, 2019.'
            m_colon_sub = re.match(
                r'^(?P<real_auth>.+?(?<!\b[A-Z]))\.\s+(?P<t_prefix>[A-Za-z0-9À-ỹ][A-Za-z0-9À-ỹ\-_/\s]{1,50}):$',
                authors_part,
            )
            if m_colon_sub:
                authors_part = m_colon_sub.group('real_auth').strip()
                title_raw = f"{m_colon_sub.group('t_prefix').strip()}: {title_raw}"

        # Extract year: ignore page numbers/ranges (e.g., pp. 1895–1923), volume/issue
        # numbers, DOIs, URLs, and arXiv IDs, while preferring publication year over
        # access year (Accessed: ... YYYY).
        year, year_suffix = extract_publication_year(venue_year, prefer_last=True)

        citation = Citation(
            raw_text=text.strip(),
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_quote_based',
            numeric_index=numeric_index,
            title=title_raw,
            title_normalized=self._normalize_title(title_raw),
            year=year,
            year_suffix=year_suffix,
            venue=venue_year,
            authors=self._parse_authors(authors_part),
        )

        # Extract DOI if present
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        # Parse venue components
        self._parse_venue(citation, venue_year)

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_entry(
        self, match: re.Match, text: str
    ) -> Citation | None:
        """Parse standard IEEE reference entry."""
        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_reference_entry',
        )

        # Extract numeric index
        index = match.group('index')
        if index:
            citation.numeric_index = int(index)

        # Extract authors
        authors_str = match.group('authors')
        if authors_str:
            citation.authors = self._parse_authors(authors_str)

        # Extract title
        title = match.group('title').strip()
        citation.title = title
        citation.title_normalized = self._normalize_title(title)

        # Extract venue
        venue = match.group('venue').strip()
        self._parse_venue(citation, venue)

        # Extract year from the full venue+year tail (since the regex may strip trailing year from group('venue'))
        venue_tail = text[match.start('venue'):].strip()
        citation.year, citation.year_suffix = extract_publication_year(venue_tail, prefer_last=True)

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_year_end_entry(
        self, match: re.Match, text: str
    ) -> Citation | None:
        """Parse IEEE entry with year at end."""
        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_reference_year_end',
        )

        # Extract numeric index
        index = match.group('index')
        if index:
            citation.numeric_index = int(index)

        # Extract authors
        authors_str = match.group('authors')
        if authors_str:
            citation.authors = self._parse_authors(authors_str)

        # Extract title
        title = match.group('title').strip()
        citation.title = title
        citation.title_normalized = self._normalize_title(title)

        # Extract venue
        venue = match.group('venue').strip()
        self._parse_venue(citation, venue)

        # Extract year
        year_str = match.group('year')
        if year_str:
            year_m = re.search(r'(\d{4})([a-z]?)', year_str)
            if year_m:
                citation.year = year_m.group(1)
                citation.year_suffix = year_m.group(2) if year_m.group(2) else None

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_book_chapter_entry(
        self, match: re.Match, text: str
    ) -> Citation | None:
        """Parse IEEE book chapter entry."""
        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_book_chapter',
        )

        # Extract numeric index
        index = match.group('index')
        if index:
            citation.numeric_index = int(index)

        # Extract authors
        authors_str = match.group('authors')
        if authors_str:
            citation.authors = self._parse_authors(authors_str)

        # Extract chapter title
        chapter_title = match.group('title').strip()
        citation.title = chapter_title
        citation.title_normalized = self._normalize_title(chapter_title)

        # Extract book title (stored in venue as "In Book Title")
        book_title = match.group('book_title').strip()
        publisher = match.group('publisher')
        citation.venue = f'In {book_title}' + (f'. {publisher.strip()}' if publisher else '')

        # Extract year
        year_str = match.group('year')
        if year_str:
            year_m = re.search(r'(\d{4})([a-z]?)', year_str)
            if year_m:
                citation.year = year_m.group(1)
                citation.year_suffix = year_m.group(2) if year_m.group(2) else None

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_tech_report_entry(
        self, match: re.Match, text: str
    ) -> Citation | None:
        """Parse IEEE technical report entry."""
        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_tech_report',
        )

        # Extract numeric index
        index = match.group('index')
        if index:
            citation.numeric_index = int(index)

        # Extract authors
        authors_str = match.group('authors')
        if authors_str:
            citation.authors = self._parse_authors(authors_str)

        # Extract title
        title = match.group('title').strip()
        citation.title = title
        citation.title_normalized = self._normalize_title(title)

        # Build venue from type and institution
        report_type = match.group('type').strip()
        institution = match.group('institution')
        citation.venue = report_type
        if institution:
            citation.venue += f', {institution.strip()}'

        # Extract year
        year_str = match.group('year')
        if year_str:
            year_m = re.search(r'(\d{4})([a-z]?)', year_str)
            if year_m:
                citation.year = year_m.group(1)
                citation.year_suffix = year_m.group(2) if year_m.group(2) else None

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_conference_entry(
        self, match: re.Match, text: str
    ) -> Citation | None:
        """Parse IEEE conference paper entry."""
        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='ieee_conference',
        )

        # Extract numeric index
        index = match.group('index')
        if index:
            citation.numeric_index = int(index)

        # Extract authors
        authors_str = match.group('authors')
        if authors_str:
            citation.authors = self._parse_authors(authors_str)

        # Extract title
        title = match.group('title').strip()
        citation.title = title
        citation.title_normalized = self._normalize_title(title)

        # Build venue from conference and location
        conference = match.group('conference').strip()
        location = match.group('location')
        citation.venue = conference
        if location:
            citation.venue += f', {location.strip()}'

        # Extract year
        year_str = match.group('year')
        if year_str:
            year_m = re.search(r'(\d{4})([a-z]?)', year_str)
            if year_m:
                citation.year = year_m.group(1)
                citation.year_suffix = year_m.group(2) if year_m.group(2) else None

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        return citation

    def _parse_ieee_fallback(self, text: str) -> Citation | None:
        """Fallback parser: extract whatever metadata possible from unstructured text."""
        # IEEE entries in fallback must start with [N] marker; otherwise quoted non-IEEE
        # entries (Chicago, MLA) would be hijacked by IEEE fallback.
        idx_match = re.match(r'^\[\s*(\d+)\s*\]', text)
        if not idx_match:
            return None

        # Do not claim Nature-style [N] entries ending with "Volume, Pages (Year)."
        if re.search(r'\b\d+\s*,\s*[\d–-]+\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)\.?$', text):
            return None

        citation = Citation(
            raw_text=text,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            matched_pattern='fallback_ieee_entry',
            numeric_index=int(idx_match.group(1)),
        )

        # Try to extract year
        citation.year, citation.year_suffix = extract_publication_year(text, prefer_last=True)

        # Try to extract title from quoted text
        quote_m = re.search(r'["""\u201c]([^""""\u201d]+)["""\u201d]', text)
        if quote_m:
            title = quote_m.group(1).strip().rstrip(',.')
            citation.title = title
            citation.title_normalized = self._normalize_title(title)
            before_quote = re.sub(r'^\[\s*\d+\s*\]\s*', '', text[:quote_m.start()]).strip().rstrip(',')
            if before_quote:
                citation.authors = self._parse_authors(before_quote)
            after_quote = text[quote_m.end():].strip().lstrip(',.').strip()
            if after_quote:
                self._parse_venue(citation, after_quote)
        else:
            # Bracketed-year book references: [N] Flanagan, D., [2020], JavaScript: The Definitive Guide, 7th Edition, O'Reilly Media, USA.
            bracket_yr_m = re.match(
                r'^\[\s*\d+\s*\]\s*(?P<authors>.+?),\s*\[\s*(?P<year>(?:19|20)\d{2}[a-z]?)\s*\],\s*(?P<rest>.+)$',
                text,
            )
            if bracket_yr_m:
                authors_str = bracket_yr_m.group('authors').strip()
                if authors_str:
                    citation.authors = self._parse_authors(authors_str)
                rest_str = bracket_yr_m.group('rest').strip().rstrip('.')
                parts = [p.strip() for p in rest_str.split(',') if p.strip()]
                if parts:
                    citation.title = parts[0]
                    citation.title_normalized = self._normalize_title(citation.title)
                    if len(parts) > 1:
                        citation.venue = ', '.join(parts[1:])
            else:
                # IEEE unquoted online manual / API / software repository entries:
                # e.g. "[20] OpenAlex, OpenAlex: An Open Catalogue..., 2024. Accessed: Nov. 1, 2026. [Online]. Available: https://..."
                # or "[8] J. Singer-Vine, pdfplumber: Plumb a PDF..., 2024. Accessed: ..."
                # Uses Python 3.11+ atomic groups (?>...) so long co-author lists run in O(n) without ReDoS.
                _pers_init_tok = r"(?>(?:[A-ZÀ-Ý]\.?(?:-[A-ZÀ-Ý])?\.)(?:\s+[A-ZÀ-Ý]\.?(?:-[A-ZÀ-Ý])?\.)*)"
                _pers_surname_tok = r"(?>[A-ZÀ-Ýa-zà-ỹ][^\s,.]*(?:\s+(?!(?i:et\s+al|and|và)\b)[A-ZÀ-Ýa-zà-ỹ][^\s,.]*){0,2})"
                _pers_author_unit = (
                    rf"(?>{_pers_init_tok}\s+{_pers_surname_tok}"
                    rf"|{_pers_surname_tok},\s*{_pers_init_tok})"
                )
                _pers_author_list = (
                    rf"(?>{_pers_author_unit}"
                    rf"(?>(?:\s*,\s*(?:(?i:and|và)\s+|&\s*)?|\s+(?:(?i:and|và)|&)\s+){_pers_author_unit})*"
                    rf"(?:\s*,?\s*(?i:et\s+al\.))?)"
                )
                web_manual_m = re.match(
                    r'^\[\s*\d+\s*\]\s*'
                    rf'(?P<authors>(?:{_pers_author_list}|[^\s,][^,]{{1,84}}?)),\s+'
                    r'(?P<title>(?!(?:(?i:and|và)|&)\s+[A-ZÀ-Ý]\.?(?:-[A-ZÀ-Ý])?\.|[A-ZÀ-Ý]\.?(?:-[A-ZÀ-Ý])?\.(?:\s|,)|[A-ZÀ-Ý][a-zà-ỹ\'-]+,\s*[A-ZÀ-Ý]\.)(?:[A-ZÀ-Ý]|[a-z][a-z0-9_-]{2,}:)[^"\u201c\u201d]{5,260}?),\s*'
                    r'(?:(?i:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+)?'
                    r'(?P<year>(?:19|20)\d{2}[a-z]?)\.\s*'
                    r'(?P<tail>(?i:(?:\[?(?:Online|Internet|Trực\s+tuyến)\]?[.,:\s]*)?(?:Accessed|Retrieved|Visited|Available|Truy\s+cập|Địa\s+chỉ|https?://)\b).*)$',
                    text,
                )
                # Unquoted book/article references: [N] B. Settles, Active Learning. Synthesis...
                # or [N] J. Han, M. Kamber, and J. Pei, Data Mining: Concepts and Techniques, 3rd ed., Morgan Kaufmann, 2012.
                book_m = (
                    None
                    if web_manual_m
                    else re.match(
                        rf'^\[\s*\d+\s*\]\s*(?P<authors>{_pers_author_list}),\s+(?P<title>(?!(?i:and|và)\b|&\b)[A-ZÀ-Ý][^.,]{{5,}})(?:[.,]\s+)(?P<venue>.*)$',
                        text,
                    )
                )
                if web_manual_m:
                    citation.title = web_manual_m.group('title').strip().rstrip('.,;')
                    citation.title_normalized = self._normalize_title(citation.title)
                    yr_raw = web_manual_m.group('year').strip()
                    citation.year = yr_raw[:4]
                    citation.year_suffix = yr_raw[4:] if len(yr_raw) > 4 else None
                    authors_str = web_manual_m.group('authors').strip()
                    if authors_str:
                        parsed_a = self._parse_authors(authors_str)
                        citation.authors = parsed_a if parsed_a else [authors_str]
                elif book_m:
                    citation.title = book_m.group('title').strip()
                    citation.title_normalized = self._normalize_title(citation.title)
                    authors_str = book_m.group('authors').strip()
                    if authors_str:
                        citation.authors = self._parse_authors(authors_str)
                    venue_str = book_m.group('venue').strip()
                    if venue_str:
                        self._parse_venue(citation, venue_str)
                else:
                    body_no_idx = re.sub(r'^\[\s*\d+\s*\]\s*', '', text).strip()
                    body_no_url = re.sub(r'https?://\S+|\bwww\.\S+', '', body_no_idx).strip().rstrip('.,; ')
                    body_no_url = re.sub(
                        r'\b(?:retaken|retrieved|accessed|downloaded|available)\s+from\s*:?\s*$',
                        '',
                        body_no_url,
                        flags=re.IGNORECASE,
                    ).strip().rstrip('.,; ')
                    if re.match(
                        r'^(?:EN|ISO|IEC|ASTM|DIN|UNE|BS|IEEE|ANSI)\s+[A-Z0-9\-:]+$',
                        body_no_url,
                    ):
                        citation.title = body_no_url
                        citation.title_normalized = self._normalize_title(body_no_url)
                        before_yr = ''
                        after_yr = ''
                    elif citation.year:
                        yr_split = re.split(
                            rf'(?:[.,]\s*|\s*\(\s*(?:\d{{1,2}}[/.-]\d{{1,2}}[/.-])?)\b{re.escape(citation.year)}{re.escape(citation.year_suffix or "")}\b\s*\)?',
                            body_no_url,
                            maxsplit=1,
                        )
                        before_yr = yr_split[0].strip().rstrip('.,; ')
                        after_yr = yr_split[1].strip().lstrip('.,;: ').rstrip('.,; ') if len(yr_split) > 1 else ''
                    else:
                        before_yr = body_no_url
                        after_yr = ''
                    _is_bib_tail = bool(
                        re.match(
                            r'^(?:pp?\.?\s*\d|vol\.?\s*\d|no\.?\s*\d|iss(?:ue)?\.?\s*\d|doi\s*:|10\.\d{4,9}/|isbn\b|issn\b|art(?:icle)?\.?\s*(?:no\.?|id)?\s*\d|(?:\[?(?:online|internet|trực\s+tuyến)\]?[.,:\s]*)?(?:accessed|retrieved|visited|available|truy\s+cập|địa\s+chỉ)\b)',
                            after_yr,
                            re.IGNORECASE,
                        )
                    )
                    if after_yr and len(after_yr) >= 5 and not _is_bib_tail:
                        if before_yr and not citation.authors:
                            citation.authors = self._parse_authors(before_yr)
                        title_cand = after_yr.split('. ')[0].strip().rstrip('.,;')
                        if len(title_cand) >= 4:
                            citation.title = title_cand
                            citation.title_normalized = self._normalize_title(title_cand)
                    elif before_yr and len(before_yr) >= 5:
                        # Strip trailing volume/issue markers from before_yr
                        clean_before_yr = re.sub(
                            r'[.,;]?\s*\b(?:vol(?:ume)?\.?\s*\d+[^,;.]*(?:,\s*no\.?\s*\d+[^,;.]*)?|no\.?\s*\d+[^,;.]*)\s*$',
                            '',
                            before_yr,
                            flags=re.IGNORECASE,
                        ).strip().rstrip('.,; ')
                        comma_segs = [s.strip() for s in clean_before_yr.split(',') if s.strip()]
                        author_segs: list[str] = []
                        _non_name_word = re.compile(
                            r'\b(?:using|the|in|on|of|for|to|with|from|by|toward|towards|via|under|between|through|into|study|analysis|model|predict|prediction|design|system|method|approach|survey|review|journal|proceedings|international|conference|american|european|transactions)\b',
                            re.IGNORECASE,
                        )
                        for seg in comma_segs:
                            seg_clean = re.sub(r'^(?:and|&|và)\s+', '', seg, flags=re.IGNORECASE).strip()
                            words = seg_clean.split()
                            if (
                                1 <= len(words) <= 4
                                and not _non_name_word.search(seg_clean)
                                and all(
                                    re.match(r'^[A-ZÀ-Ý][a-zà-ỹ\'-]*\.?$|^(?:[A-Z]\.)+$', w)
                                    for w in words
                                )
                            ):
                                author_segs.append(seg)
                            else:
                                break
                        if author_segs and len(author_segs) < len(comma_segs):
                            citation.authors = self._parse_authors(', '.join(author_segs))
                            rem_segs = comma_segs[len(author_segs):]
                            citation.title = rem_segs[0].strip().rstrip('.,;')
                            citation.title_normalized = self._normalize_title(citation.title)
                            if len(rem_segs) > 1:
                                self._parse_venue(citation, ', '.join(rem_segs[1:]))
                        elif (
                            len(comma_segs) >= 2
                            and len(comma_segs[0]) <= 90
                            and len(comma_segs[0].split()) <= 12
                            and _IEEE_CORP_ORG_KEYWORD_RE.search(comma_segs[0])
                            and not _IEEE_CORP_ORG_DISQUALIFIER_RE.search(comma_segs[0])
                            and not _IEEE_PERSONAL_INITIAL_NAME_RE.match(comma_segs[0])
                            and len(comma_segs[1].strip().rstrip('.,;')) >= 3
                            and not _IEEE_NON_TITLE_SEG_RE.match(comma_segs[1].strip())
                        ):
                            corp_org = comma_segs[0].strip().rstrip('.,;')
                            parsed_corp = self._parse_authors(corp_org)
                            citation.authors = parsed_corp if parsed_corp else [corp_org]
                            rem_segs = comma_segs[1:]
                            citation.title = rem_segs[0].strip().rstrip('.,;')
                            citation.title_normalized = self._normalize_title(citation.title)
                            venue_segs = [
                                s for s in rem_segs[1:]
                                if not _IEEE_BARE_MONTH_SEG_RE.fullmatch(s.strip())
                            ]
                            if venue_segs:
                                self._parse_venue(citation, ', '.join(venue_segs))
                        else:
                            citation.title = clean_before_yr
                            citation.title_normalized = self._normalize_title(clean_before_yr)

        # Extract URL if present
        url_m = re.search(r'https?://[^\s\]\)\,;]+|\bwww\.[a-zA-Z0-9.-]+\.[a-z]{2,}(?:/[^\s\]\)\,;]*)?', text, re.IGNORECASE)
        if url_m:
            citation.url = url_m.group(0).rstrip('.,;)')

        # Extract DOI
        from integrity_checker.extraction.patterns.utils import extract_doi

        extracted_doi = extract_doi(text)
        if extracted_doi:
            citation.doi = extracted_doi

        citation.confidence = self._estimate_confidence(citation)
        # Only return if we have meaningful data
        return citation if citation.title or citation.year else None

    def _parse_authors(self, authors_str: str) -> list[Author | str]:
        """Parse author string into list of authors."""
        return list(parse_authors(authors_str))

    def _parse_venue(self, citation: Citation, venue_text: str) -> None:
        """Parse venue information from remaining text.

        Handles:
        - Journal with volume and issue: "IEEE Trans. Knowl. Data Eng., vol. 22, no. 10, pp. 1345-1359"
        - Conference: "Proc. IEEE Int. Conf. Data Mining"
        - With pages: "pp. 1345-1359"
        """
        if not venue_text:
            return

        venue_text = venue_text.strip()

        # Extract volume: "vol. 22" or "vol. 22, no. 10"
        vol_match = re.search(
            r'(?:^|,?\s*)vol\.\s*(?P<vol>\d+[A-Z]?)', venue_text, re.IGNORECASE
        )
        if vol_match:
            citation.volume = vol_match.group('vol')

        # Extract issue: "no. 10"
        issue_match = re.search(
            r'(?:^|,?\s*)no\.\s*(?P<issue>\d+)', venue_text, re.IGNORECASE
        )
        if issue_match:
            citation.issue = issue_match.group('issue')

        # Extract pages: "pp. 1345-1359" or "p. 42" or range "1345-1359" (not bare vol/no numbers)
        pages_match = re.search(
            r'(?:^|,?\s*)(?:pp?\.\s*(?P<pages>[\d–-]+)|(?<!vol\.\s)(?<!no\.\s)(?P<range>\d+\s*[-–]\s*\d+))',
            venue_text,
            re.IGNORECASE,
        )
        if pages_match:
            citation.pages = (pages_match.group('pages') or pages_match.group('range')).strip()

        # Extract venue name (before volume/issue/pages)
        # Pattern: everything before ", vol." or ", no." or ", pp."
        venue_name_match = re.search(
            r'^(?P<venue>[^,]+?)(?:,\s*(?:vol\.|no\.|pp\.))', venue_text, re.IGNORECASE
        )
        if venue_name_match:
            citation.venue = venue_name_match.group('venue').strip()
        else:
            # No volume - try to extract just the journal/conference name
            # Remove year and DOI from venue
            clean_venue = re.sub(r'\d{4}[a-z]?\s*$', '', venue_text).strip()
            doi_match = re.search(
                r'(?:[,.;]?\s*(?:(?:doi\s*:?\s*)?(?:https?://)?(?:www\.)?(?:dx\.)?doi\.org/|doi\s*:?\s*))?10\.\d{4,9}/[^\s\]\)\,;]+',
                clean_venue,
                re.IGNORECASE,
            )
            if doi_match:
                clean_venue = clean_venue[:doi_match.start()].strip()
            clean_venue = re.sub(
                r'(?:,\s*|\s+)doi\s*:?\s*$',
                '',
                clean_venue,
                flags=re.IGNORECASE,
            ).strip()
            clean_venue = re.sub(r'^doi\s*:?\s*$', '', clean_venue, flags=re.IGNORECASE).strip()
            clean_venue = clean_venue.rstrip('.,;:')
            if clean_venue:
                citation.venue = clean_venue
            elif doi_match:
                citation.venue = None

    def _normalize_title(self, title: str) -> str:
        """Normalize title for comparison: lowercase, remove punctuation."""
        if not title:
            return ''
        t = title.lower()
        t = re.sub(r'[^\w\s]', ' ', t)
        t = re.sub(r'\s+', ' ', t)
        return t.strip()

    def _estimate_confidence(self, citation: Citation) -> float:
        """Estimate parse confidence based on extracted fields."""
        score = 0.0
        if citation.title:
            score += 0.4
        if citation.year:
            score += 0.3
        if citation.authors:
            score += 0.2
        if citation.doi:
            score += 0.1
        return min(round(score, 2), 1.0)

    def is_valid_citation(self, text: str) -> bool:
        """Check if text is a valid IEEE citation.

        Args:
            text: Text to validate

        Returns:
            True if text matches IEEE citation pattern, False otherwise
        """
        # Check for bracketed number pattern
        bracket_pattern = r'\[\d+(?:[,\s\-]+\d+)*\]'
        if re.match(bracket_pattern, text.strip()):
            return True

        # Check for reference entry pattern
        if re.match(r'^\s*\[\d+\]\s*', text):
            # Should have quoted title
            if re.search(r'["""].+["""]', text):
                return True

        return False

    def is_reference_list_marker(self, text: str) -> bool:
        """Check if text is a reference list marker [N].

        This is used for filtering out markers during citation extraction.

        Args:
            text: Text to check

        Returns:
            True if text is a reference list marker, False otherwise
        """
        # Match standalone [N] at start of text
        if re.match(r'^\s*\[\d+\]\s*$', text):
            return True

        # Match [N] followed by space and lowercase (not a new entry)
        if re.match(r'^\s*\[\d+\]\s+[a-z]', text):
            return True

        return False


# =============================================================================
# Auto-registration
# =============================================================================

# Register IEEE format when this module is imported
register_format(IEEEFormat())


# =============================================================================
# Module-level pattern lists for convenience
# =============================================================================

IEEE_IN_TEXT_PATTERNS = [
    _IEEE_NUMERIC,
]

IEEE_REFERENCE_PATTERNS = [
    _IEEE_REFERENCE_ENTRY,
    _IEEE_REFERENCE_YEAR_END,
    _IEEE_BOOK_CHAPTER,
    _IEEE_TECH_REPORT,
    _IEEE_CONFERENCE,
]

IEEE_UTILITY_PATTERNS = [
    _IEEE_BRACKET_RE,
]
