"""CitationLinker — bidirectional linker in-text ↔ reference entry (v1.2 §3.5).

Mục tiêu:
    Với danh sách body citations (in-text occurrences) và bibliography entries,
    tạo citation graph bằng cách match mỗi in-text occurrence với ≥0 reference
    entry, và mỗi reference entry với ≥0 in-text occurrence.

Match logic (theo priority):
    1. **DOI exact** — cả 2 đều có DOI trích dẫn trong raw_text → chắc chắn nhất.
    2. **NUMERIC_INDEX** (IEEE) — in-text `[N]` ↔ bib `numeric_index == N`.
    3. **AUTHOR_YEAR** (APA) — `(Author, Year)` ↔ bib `author.last_name` + `year`.
    4. **FUZZY** — normalized title similarity fallback.

Outputs:
    - list[CitationLink] (1 per in-text occurrence)
    - list of unmatched in-text (→ MISSING_REFERENCE)
    - list of unmatched reference entries (→ UNCITED_REFERENCE)
    - duplicate groups (→ DUPLICATE_REFERENCE)

References:
    v1.2 §3.5 (bidirectional linking)
    v1.2 §3.7 (linking styles — style consistency)
"""

from __future__ import annotations

import difflib
import logging
import re
import unicodedata

from integrity_checker.extraction.patterns.utils import extract_doi
from integrity_checker.linking.duplicate_detector import DuplicateDetector
from integrity_checker.linking.statuses import (
    CitationMappingStatus,
    LinkingResult,
    StyleProfile,
)
from integrity_checker.models.citation import Citation, CitationType
from integrity_checker.models.validation import CitationLink, MappingMethod
from integrity_checker.retrieval.normalization import normalize_doi

logger = logging.getLogger(__name__)

# Regex cho in-text APA / Harvard / Chicago / CSE pattern:
# (Author, Year) / (Author Year) / [Author, Year] / [Author Year] / (Author, Year, tr. 15) / (Author 2020, 25) / (Author, 2020: 25) / (Author, n.d.)
_APA_YEAR_RE = re.compile(
    r"[\(\[]\s*[\"\u201c\u201d'\u2018\u2019]?([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9/'\u2019\u2018.\s,&\-\u2013\u2014\[\]:]*?)(?:,[\"\u201d\u2019']?\s*|\s+(?!\d{4}\s*,\s*(?:18|19|20)\d{2}\b))((?:18|19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)"
    r"(?:\s*[,:]\s*(?:pp?\.?|tr\.?|trang|с\.?|p\.?)?\s*(?:\d+|[ivxlcdm]+)(?:\s*[,–\-]\s*(?:\d+|[ivxlcdm]+))*)?\s*[\)\]]",
    re.IGNORECASE,
)
# Regex cho MLA / Chicago in-text author-page: (Smith 25), [Cole, p. 247], (Smith and Doe 42), (Smith et al. 105),
# (L'Engle 72-73), (Longman III 57), (Lewis XXII), (Mulvey et al. 17, 19), (Smith et al.)
_MLA_AUTHOR_PAGE_RE = re.compile(
    r"^[\(\[]([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ'\u2019.\s,&\-]*?)(?:,\s*(?:pp?\.?|tr\.?|с\.?)\s*|\s+)(?!(?:18|19|20)\d{2}\b)(?:\d{1,4}(?:[-–]\d{1,4})?(?:,\s*\d{1,4}(?:[-–]\d{1,4})?)*|[IVXLCDMivxlcdm]{1,7})[\)\]]$"
    r"|^[\(\[]([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ'\u2019.\s,&\-]*?\s+et\s+a?l\.)[\)\]]$"
    r"|^([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ'\u2019.\s,&\-]*?)\s+[\(\[](?:pp?\.?|tr\.?|с\.?)\s*\d{1,4}(?:[-–]\d{1,4})?[\)\]]$"
)
# Regex cho Author et al. / và cộng sự (Year) or Author et al. Year format
_APA_ETAL_YEAR_RE = re.compile(
    r"([A-Za-zÀ-ỹ'\u2019.\s,&\-]+?)\s+(?:et\s+a?l\.?|và\s+cộng\s+sự|và\s+cs\.?|và\s+ctv\.?|và\s+cộng\s+tác\s+viên)\s*"
    r"(?:[\(\[]\s*((?:18|19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)(?:\s*[,:]\s*[^)\]]*)?\s*[\)\]]|((?:18|19|20)\d{2}[a-z]?)\b)",
    re.IGNORECASE,
)
# Narrative citation: ``Author et al. (2018)`` or ``Author (2018)`` or ``Author [2018]`` or ``Author A và Author B (2018)``.
_NARRATIVE_YEAR_RE = re.compile(
    r"([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9/'\u2019.\s,&\-\[\]]*?)\s*[\(\[]\s*((?:18|19|20)\d{2}[a-z]?|n\.?\s*d\.?(?:-[a-z])?)(?:\s*[,:]\s*[^)\]]*)?\s*[\)\]]",
    re.IGNORECASE,
)
# Secondary citation (trích dẫn gián tiếp): "(Smith, 2005, dẫn theo Tran, 2016)" / "Smith (2005, as cited in Tran, 2016)" / "(all cited by Fox et al., 2023)"
_SECONDARY_CITATION_RE = re.compile(
    r"(?:dẫn\s+(?:lại\s+)?(?:theo|từ)|trích\s+(?:dẫn\s+)?(?:trong|từ|theo)|(?:all\s+)?(?:as\s+)?(?:cited|quoted)\s+(?:in|by))\s+([^)]+)\)?",
    re.IGNORECASE,
)
# Same-author multi-year citation component: "Beck et al., 1979 & 2005" or "Smith, 2019, 2021"
_SAME_AUTHOR_MULTI_YEAR_RE = re.compile(
    r"^(?P<author>[A-Za-zÀ-ỹ][^,()\[\]]*?),\s*"
    r"(?P<first_yr>(?:18|19|20)\d{2}[a-z]?)"
    r"(?P<rest_yrs>(?:\s*(?:,|&|\band\b|\bvà\b)\s*(?:18|19|20)\d{2}[a-z]?)+)\s*$",
    re.IGNORECASE,
)
# Institutional / Corporate / Legal author indicator
_INSTITUTIONAL_AUTHOR_RE = re.compile(
    r"^(?:Bộ|Tổng\s+cục|Ủy\s+ban|Uỷ\s+ban|Chính\s+phủ|Quốc\s+hội|Thủ\s+tướng|Ban\s+|Đảng\s+|Tòa\s+án|Toà\s+án|Văn\s+phòng|Thanh\s+tra|Kiểm\s+toán|Ngân\s+hàng|Tổ\s+chức|Hiệp\s+hội"
    r"|Hiến\s+pháp|Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Thông\s+tư|Quyết\s+định|Nghị\s+quyết|Chỉ\s+thị|Bản\s+án|Án\s+lệ|Công\s+ước"
    r"|Viện|Trường|Cục|Vụ|Sở|Department|Ministry|Association|Organization|Organisation"
    r"|Institute|Council|World\s+Health|United\s+Nations|Reserve\s+Bank|National\s+Institute"
    r"|National\s+Academ(?:ies|ics)|American\s+Psychiatric|American\s+Library|American\s+College"
    r"|Substance\s+Abuse|Centers?\s+for\s+Disease|Pew\s+Research|Media\s+Helping|Local\s+News"
    r"|News\s+Literacy|Security\s+Risk|Microsoft|OpenRocket|RocketPy|RocketSerializer|Wikipedia\s+Contributors)\b"
    r"|\b(?:of|for|Association|Organization|Institute|Initiative|Project|Advisors|Clinics|Contributors|Developers)\b",
    re.IGNORECASE,
)
# Regex cho in-text IEEE/ACS numeric: [N], [14b], [14a, 14c], [14a–c], [N-M], [N, Tr. 124]
_IEEE_NUM_RE = re.compile(
    r"\[\s*([1-9]\d{0,3}(?:[a-z](?:\s*[-–—−]\s*[a-z])?(?:\s*,\s*[a-z])*)?"
    r"(?:\s*[-–—−,]\s*[1-9]\d{0,3}(?:[a-z](?:\s*[-–—−]\s*[a-z])?(?:\s*,\s*[a-z])*)?)*)"
    r"(?:\s*[,;:]\s*(?:[Tt]r\.?|[Tt]rang|[Pp]p?\.?)\s*\d+(?:\s*[,–\-—−]\s*\d+)*)?\s*\]"
)
# Regex cho parenthetical composite sub-reference callouts: (14b), (14a, 14c), (14a–c)
_PAREN_COMPOSITE_NUM_RE = re.compile(
    r"\(\s*([1-9]\d{0,3}[a-z](?:\s*[-–—−]\s*(?:[1-9]\d{0,3})?[a-z])?"
    r"(?:\s*,\s*(?:[1-9]\d{0,3}[a-z]?|[a-z])(?:\s*[-–—−]\s*(?:[1-9]\d{0,3})?[a-z])?)*)\s*\)"
)
# Regex cho year extraction từ bib entry
_BIB_YEAR_RE = re.compile(r"\((?:19|20)\d{2}[a-z]?\)|(?:19|20)\d{2}[a-z]?")
# Valid normalized DOI key: registrant prefix + non-empty suffix (excludes "N/A", "arXiv:...", bare "10.1234/")
_DOI_KEY_RE = re.compile(r"^10\.\d+/\S")


class CitationLinker:
    """Bidirectional linker in-text ↔ reference entry."""

    def __init__(
        self,
        fuzzy_threshold: float = 0.80,
        author_year_confidence: float = 0.90,
        numeric_confidence: float = 0.90,
        doi_confidence: float = 0.95,
        fuzzy_confidence: float = 0.65,
        duplicate_detector: DuplicateDetector | None = None,
        detect_duplicates: bool = True,
    ) -> None:
        """
        Args:
            fuzzy_threshold: ngưỡng similarity cho fuzzy match.
            author_year_confidence: confidence khi match by author+year.
            numeric_confidence: confidence khi match by numeric index.
            doi_confidence: confidence khi match by DOI.
            fuzzy_confidence: confidence khi fuzzy fallback.
            duplicate_detector: detector dùng để gắn DUPLICATE_REFERENCE cho
                bibliography entries trùng lặp. ``None`` → build từ
                ``settings.linking.duplicate_detection``.
            detect_duplicates: tắt hẳn duplicate detection khi False.
        """
        self.fuzzy_threshold = fuzzy_threshold
        self.author_year_confidence = author_year_confidence
        self.numeric_confidence = numeric_confidence
        self.doi_confidence = doi_confidence
        self.fuzzy_confidence = fuzzy_confidence
        if not detect_duplicates:
            self.duplicate_detector: DuplicateDetector | None = None
        elif duplicate_detector is not None:
            self.duplicate_detector = duplicate_detector
        else:
            self.duplicate_detector = self._build_default_duplicate_detector()

    @staticmethod
    def _build_default_duplicate_detector() -> DuplicateDetector:
        """DuplicateDetector configured from ``linking.duplicate_detection``."""
        try:
            from integrity_checker.config import get_settings

            cfg = get_settings().linking.duplicate_detection
            return DuplicateDetector(
                exact_identifier_match=cfg.exact_identifier_match,
                title_year_author_similarity=cfg.title_year_author_similarity,
            )
        except Exception as exc:  # pragma: no cover — settings always load in practice
            logger.debug("DuplicateDetector settings unavailable (%s); using defaults", exc)
            return DuplicateDetector()

    def link(
        self,
        body_citations: list[Citation],
        bib_citations: list[Citation],
        style_profile: StyleProfile | None = None,
        dominant_style: str | None = None,
    ) -> LinkingResult:
        """Link in-text occurrences ↔ reference entries.

        Args:
            body_citations: Citation[] từ body (IN_TEXT / NUMERIC type).
            bib_citations: Citation[] từ bibliography (REFERENCE_LIST type).
            style_profile: Optional pre-computed document StyleProfile.
            dominant_style: Optional explicit dominant style override
                (e.g. ``"IEEE-like"``, ``"APA-like"``).

        Returns:
            LinkingResult với:
            - links: list[CitationLink] (1 per body_citations)
            - unmatched_in_text: IDs của in-text không match bib nào
            - unmatched_reference_ids: IDs của bib không match in-text nào
            - status_counts: summary
        """
        result = LinkingResult(
            total_citations=len(body_citations),
            total_references=len(bib_citations),
        )
        effective_dominant = self._resolve_effective_dominant_style(
            body_citations,
            bib_citations,
            style_profile=style_profile,
            dominant_style=dominant_style,
        )

        # Index bib citations by different keys
        bib_by_doi = self._index_by_doi(bib_citations)
        bib_by_arxiv = self._index_by_arxiv(bib_citations)
        bib_by_index = self._index_by_numeric_multi(bib_citations)
        bib_by_composite_label = self._index_by_composite_label(bib_citations)
        bib_by_author_year = self._index_by_author_year(bib_citations)
        bib_by_author_year_suffix = self._index_by_author_year_suffix(bib_citations)

        # Learn corporate acronym definitions introduced in body citations
        # e.g. "(National Institute of Mental Health [NIMH], 2022)" -> map ("nimh", "2022") to same bib
        for cit in body_citations:
            acr_m = re.search(
                r"([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ\s,&\-]{5,80}?)\s*\[([A-ZĐ]{2,12})\]",
                cit.raw_text or "",
            )
            if acr_m:
                full_org = self._fold_author_key(acr_m.group(1).strip(" ()[].,"))
                acr_key = acr_m.group(2).strip().lower()
                if full_org and acr_key:
                    for (k_auth, k_yr), k_bibs in list(bib_by_author_year.items()):
                        if k_auth == full_org or full_org in k_auth:
                            for kb in k_bibs:
                                if kb not in bib_by_author_year.setdefault((acr_key, k_yr), []):
                                    bib_by_author_year[(acr_key, k_yr)].append(kb)

        # Track which bib entries are matched (by index) — each entry is
        # matched when at least one occurrence resolves to it; multiple
        # occurrences (and multiple indices inside one "[9, 10]") may point
        # at the same entry, which is valid.
        bib_matched: set[int] = set()
        prev_matched_links: list[CitationLink] | None = None

        for i, cit in enumerate(body_citations):
            occ_id = cit.reference_id or f"occ-{i:04d}"

            # Support sequential Ibid. / Id. footnote inheritance
            if (
                prev_matched_links
                and re.match(r"^[\(\[]?\s*(?:ibid\.?|id\.?)\b", (cit.raw_text or "").strip(), re.IGNORECASE)
            ):
                links = [
                    CitationLink(
                        occurrence_id=occ_id,
                        reference_id=prev_matched_links[0].reference_id,
                        status=CitationMappingStatus.MATCHED,
                        confidence=prev_matched_links[0].confidence,
                        method=prev_matched_links[0].method,
                    )
                ]
            else:
                # Try match methods in priority order.  One occurrence may resolve
                # to several references at once ("[9, 10]" cites both 9 and 10), so
                # this returns a list.
                links = (
                    self._try_match(
                        cit,
                        occ_id,
                        bib_by_doi,
                        bib_by_index,
                        bib_by_composite_label,
                        bib_by_author_year,
                        bib_by_author_year_suffix,
                        bib_citations,
                        bib_by_arxiv=bib_by_arxiv,
                    )
                    or []
                )

            if effective_dominant:
                links = (
                    self._apply_style_consistency_to_occurrence(
                        cit=cit,
                        occ_id=occ_id,
                        links=links,
                        bib_citations=bib_citations,
                        effective_dominant=effective_dominant,
                    )
                    or []
                )

            if links:
                if any(
                    lnk.status in (CitationMappingStatus.MATCHED, CitationMappingStatus.STYLE_INCONSISTENT)
                    for lnk in links
                ):
                    prev_matched_links = [
                        lnk
                        for lnk in links
                        if lnk.status
                        in (CitationMappingStatus.MATCHED, CitationMappingStatus.STYLE_INCONSISTENT)
                    ]
                for link in links:
                    # Populate evidence['raw'] so downstream lookups can find
                    # this link by the in-text citation's raw_text (the pipeline
                    # indexes links by lowercased raw_text).
                    link.evidence["raw"] = cit.raw_text
                    result.add_link(link)
                    # Track matched bibs (without blocking reuse)
                    if link.reference_id:
                        for idx, bib in enumerate(bib_citations):
                            if (bib.reference_id or f"ref-{idx:04d}") == link.reference_id:
                                bib_matched.add(idx)
                                break
                status_priority = {
                    "missing_reference": 5,
                    "in_text_mismatch": 4,
                    "ambiguous_mapping": 3,
                    "style_inconsistent": 2,
                    "unresolved": 1,
                    "matched": 0,
                }
                priority_link = max(
                    links,
                    key=lambda lnk: status_priority.get(
                        lnk.status.value if hasattr(lnk.status, "value") else str(lnk.status),
                        0,
                    ),
                )
                cit.mapping_status = (
                    priority_link.status.value
                    if hasattr(priority_link.status, "value")
                    else str(priority_link.status)
                )
                cit.mapping_confidence = priority_link.confidence
                cit.citation_link = links[0]
                cit.citation_links = list(links)
            else:
                # No match → MISSING_REFERENCE. Also set raw so lookups succeed.
                missing_link = CitationLink(
                    occurrence_id=occ_id,
                    reference_id=None,
                    status=CitationMappingStatus.MISSING_REFERENCE,
                    confidence=0.0,
                    method=MappingMethod.NO_KEYS,
                    evidence={"raw": cit.raw_text},
                )
                result.add_link(missing_link)
                cit.mapping_status = CitationMappingStatus.MISSING_REFERENCE.value
                cit.mapping_confidence = 0.0
                cit.citation_link = missing_link
                cit.citation_links = [missing_link]

        # Find unmatched bib entries → UNCITED_REFERENCE, and populate mapping
        # metadata on matched/unmatched bib entries.
        for i, bib in enumerate(bib_citations):
            ref_id = bib.reference_id or f"ref-{i:04d}"
            matched_links = [
                lnk
                for lnk in result.links
                if lnk.reference_id == ref_id
                and getattr(lnk.status, "value", lnk.status)
                in ("matched", "in_text_mismatch", "ambiguous_mapping", "style_inconsistent")
            ]
            if i in bib_matched and matched_links:
                _bib_status_prio = {
                    "matched": 4,
                    "in_text_mismatch": 3,
                    "ambiguous_mapping": 2,
                    "style_inconsistent": 1,
                }
                best_bib_link = max(
                    matched_links,
                    key=lambda lnk: (
                        _bib_status_prio.get(
                            str(getattr(lnk.status, "value", lnk.status)),
                            0,
                        ),
                        float(lnk.confidence),
                    ),
                )
                best_status_str = str(
                    getattr(best_bib_link.status, "value", best_bib_link.status)
                )
                same_status_links = [
                    lnk
                    for lnk in matched_links
                    if str(getattr(lnk.status, "value", lnk.status)) == best_status_str
                ]
                bib.mapping_status = best_status_str
                bib.mapping_confidence = max(lnk.confidence for lnk in same_status_links)
                bib.citation_link = best_bib_link
                bib.citation_links = list(matched_links)
            else:
                result.unmatched_reference_ids.append(ref_id)
                bib.mapping_status = CitationMappingStatus.UNCITED_REFERENCE.value
                bib.mapping_confidence = 1.0
                bib.citation_link = None
                bib.citation_links = []

        # Duplicate bibliography entries → DUPLICATE_REFERENCE (v1.2 §3.5).
        self._apply_duplicate_detection(bib_citations, result)

        return result

    def _apply_duplicate_detection(
        self, bib_citations: list[Citation], result: LinkingResult
    ) -> None:
        """Flag every non-canonical member of a duplicate group.

        The canonical entry of a group is the first member that is cited in the
        text (MATCHED); if none is cited, the first member. Every other member
        gets ``DUPLICATE_REFERENCE`` — this replaces UNCITED_REFERENCE for that
        entry (the redundancy is the real issue, so it is penalised once).
        In-text links pointing at a duplicate entry stay MATCHED.
        """
        if self.duplicate_detector is None or len(bib_citations) < 2:
            return
        try:
            groups = self.duplicate_detector.detect(bib_citations)
        except Exception as exc:  # never break linking because of the detector
            logger.warning("Duplicate detection failed: %s", exc)
            return
        if not groups:
            return

        def _ref_id(bib: Citation) -> str:
            return bib.reference_id or f"ref-{self._find_bib_index(bib, bib_citations):04d}"

        unmatched = set(result.unmatched_reference_ids)
        for group in groups:
            members = list(group.citations)
            canonical = next(
                (
                    m for m in members
                    if m.mapping_status == CitationMappingStatus.MATCHED.value
                ),
                members[0],
            )
            canonical_id = _ref_id(canonical)
            member_ids = [_ref_id(m) for m in members]
            for member, member_id in zip(members, member_ids, strict=True):
                if member is canonical:
                    continue
                member.mapping_status = CitationMappingStatus.DUPLICATE_REFERENCE.value
                member.mapping_confidence = float(group.score)
                member.duplicate_of = canonical_id  # type: ignore[attr-defined]
                if member_id in unmatched:
                    unmatched.discard(member_id)
                if member_id not in result.duplicate_reference_ids:
                    result.duplicate_reference_ids.append(member_id)
                status = CitationMappingStatus.DUPLICATE_REFERENCE
                result.status_counts[status] = result.status_counts.get(status, 0) + 1
            result.duplicate_groups.append(
                {
                    "reference_ids": member_ids,
                    "canonical_reference_id": canonical_id,
                    "reason": group.reason,
                    "score": round(float(group.score), 4),
                }
            )
        result.unmatched_reference_ids = [
            rid for rid in result.unmatched_reference_ids if rid in unmatched
        ]

    # -- internal helpers --

    def _resolve_effective_dominant_style(
        self,
        body_citations: list[Citation],
        bib_citations: list[Citation],
        *,
        style_profile: StyleProfile | None = None,
        dominant_style: str | None = None,
    ) -> str | None:
        """Resolve document dominant style family ('IEEE' or 'APA') when clear."""
        if dominant_style:
            ds = str(dominant_style).strip().lower()
            if any(tok in ds for tok in ("ieee", "numeric", "vancouver", "acm", "nature", "acs", "ama")):
                return "IEEE"
            if any(tok in ds for tok in ("apa", "author", "harvard", "mla", "chicago")):
                return "APA"
            return None

        sp = style_profile
        if sp is None and (len(body_citations) + len(bib_citations)) >= 5:
            try:
                from integrity_checker.config import get_settings
                from integrity_checker.extraction.style_detector import StyleDetector

                sp = StyleDetector(get_settings().style_detection).detect(
                    body_citations, bib_citations
                )
            except Exception as exc:  # pragma: no cover
                logger.debug("StyleDetector unavailable in CitationLinker (%s)", exc)
                sp = None

        if sp is None:
            return None

        lbl = (getattr(sp, "label", "") or getattr(sp, "style", "") or "").strip().lower()
        conf = float(getattr(sp, "confidence", 0.0) or 0.0)
        ratios = (
            getattr(sp, "ratios", None)
            or (getattr(sp, "evidence", None) or {}).get("ratios")
            or {}
        )
        if conf < 0.75:
            return None
        if "ieee" in lbl or "numeric" in lbl:
            if not ratios or (
                ratios.get("body_ieee", 0.0) >= 0.60 and ratios.get("bib_ieee", 0.0) >= 0.60
            ):
                return "IEEE"
        if "apa" in lbl:
            if not ratios or (
                ratios.get("body_apa", 0.0) >= 0.60 and ratios.get("bib_apa", 0.0) >= 0.60
            ):
                return "APA"
        return None

    def _apply_style_consistency_to_occurrence(
        self,
        *,
        cit: Citation,
        occ_id: str,
        links: list[CitationLink] | None,
        bib_citations: list[Citation],
        effective_dominant: str,
    ) -> list[CitationLink] | None:
        """Convert stray style mismatches to STYLE_INCONSISTENT when dominant style is clear."""
        raw_stripped = (cit.raw_text or "").strip()
        if not raw_stripped:
            return links

        is_ibid = bool(
            re.match(r"^[\(\[]?\s*(?:ibid\.?|id\.?)\b", raw_stripped, re.IGNORECASE)
        )
        has_doi_or_url = bool(
            self._extract_doi(raw_stripped)
            or re.search(r"https?://", raw_stripped, re.IGNORECASE)
        )
        if is_ibid or has_doi_or_url:
            return links

        pre_targets = self._extract_numeric_targets(
            raw_stripped,
            allow_parenthetical=(cit.citation_type == CitationType.NUMERIC),
        )
        # Do not treat a standalone bracketed 4-digit year like "[2020]" as numeric index
        if (
            len(pre_targets) == 1
            and pre_targets[0][1] is None
            and 1800 <= pre_targets[0][0] <= 2099
            and len(bib_citations) < 1800
        ):
            pre_targets = []

        is_numeric_surface = (
            cit.citation_type == CitationType.NUMERIC
            or bool(pre_targets)
            or bool(_IEEE_NUM_RE.search(raw_stripped))
            or bool(re.search(r"\^\d", raw_stripped))
        )
        auth_chk, yr_chk, _ = self._extract_author_year(raw_stripped)
        is_author_year_surface = (
            not is_numeric_surface
            and (bool(auth_chk and yr_chk) or bool(_MLA_AUTHOR_PAGE_RE.match(raw_stripped)))
        )

        if effective_dominant == "IEEE" and is_author_year_surface and links:
            converted: list[CitationLink] = []
            for lnk in links:
                if lnk.status == CitationMappingStatus.MATCHED:
                    converted.append(
                        CitationLink(
                            occurrence_id=lnk.occurrence_id,
                            reference_id=lnk.reference_id,
                            status=CitationMappingStatus.STYLE_INCONSISTENT,
                            confidence=lnk.confidence,
                            method=lnk.method,
                            evidence=dict(lnk.evidence or {}),
                        )
                    )
                else:
                    converted.append(lnk)
            return converted

        is_pure_numeric_surface = is_numeric_surface and not (auth_chk and yr_chk)
        if effective_dominant == "APA" and is_pure_numeric_surface:
            if links:
                converted_apa: list[CitationLink] = []
                for lnk in links:
                    if lnk.status == CitationMappingStatus.MATCHED:
                        converted_apa.append(
                            CitationLink(
                                occurrence_id=lnk.occurrence_id,
                                reference_id=lnk.reference_id,
                                status=CitationMappingStatus.STYLE_INCONSISTENT,
                                confidence=lnk.confidence,
                                method=lnk.method,
                                evidence=dict(lnk.evidence or {}),
                            )
                        )
                    else:
                        converted_apa.append(lnk)
                return converted_apa
            if pre_targets:
                positional_links: list[CitationLink] = []
                for num_idx, sub_lbl in pre_targets:
                    if sub_lbl is None and 1 <= num_idx <= len(bib_citations):
                        bib_ref = bib_citations[num_idx - 1]
                        positional_links.append(
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=bib_ref.reference_id or f"ref-{num_idx - 1:04d}",
                                status=CitationMappingStatus.STYLE_INCONSISTENT,
                                confidence=0.60,
                                method=MappingMethod.NUMERIC_INDEX,
                            )
                        )
                    else:
                        positional_links.append(
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=None,
                                status=CitationMappingStatus.MISSING_REFERENCE,
                                confidence=0.0,
                                method=MappingMethod.NO_KEYS,
                                evidence={"missing_index": num_idx},
                            )
                        )
                return positional_links

        return links

    def _collapse_duplicate_candidates(
        self, candidates: list[Citation]
    ) -> tuple[list[Citation], bool]:
        """Group same-work duplicate candidates and return ``(distinct_works, all_same_work)``."""
        if len(candidates) <= 1:
            return candidates, False
        detector = self.duplicate_detector or self._build_default_duplicate_detector()
        try:
            groups = detector.detect(candidates)
        except Exception:
            return candidates, False
        if not groups:
            return candidates, False
        non_canonical_ids: set[int] = set()
        for grp in groups:
            for dup_member in list(grp.citations)[1:]:
                non_canonical_ids.add(id(dup_member))
        if not non_canonical_ids:
            return candidates, False
        collapsed = [c for c in candidates if id(c) not in non_canonical_ids]
        distinct = collapsed or [candidates[0]]
        if len(distinct) == 1:
            if self.duplicate_detector is None:
                return candidates, True
            return distinct, True
        return distinct, False

    @staticmethod
    def _is_composite_sub_group(candidates: list[Citation]) -> bool:
        """True if all candidates are composite sub-references of one numbered parent entry."""
        if len(candidates) <= 1:
            return False
        if not all(
            c.numeric_index is not None and getattr(c, "sub_index", None) is not None
            for c in candidates
        ):
            return False
        return len({c.numeric_index for c in candidates}) == 1

    def _try_match(
        self,
        cit: Citation,
        occ_id: str,
        bib_by_doi: dict[str, Citation],
        bib_by_index: dict[int, list[Citation]],
        bib_by_composite_label: dict[str, Citation],
        bib_by_author_year: dict[tuple[str, str], list[Citation]],
        bib_by_author_year_suffix: dict[tuple[str, str, str], list[Citation]],
        bib_citations: list[Citation],
        *,
        bib_by_arxiv: dict[str, Citation] | None = None,
    ) -> list[CitationLink] | None:
        """Try matching in priority: TEI_LINK → DOI → ARXIV → NUMERIC → AUTHOR_YEAR → FUZZY.

        TEI_LINK (v1.10 GROBID adapter): Sử dụng grobid_ref_id từ TEI XML
        để map trực tiếp in-text → reference. Đây là authoritative link
        từ GROBID's structured extraction.

        Returns a LIST of links: ``None`` when nothing matched, otherwise one
        link per reference the occurrence cites (a single numeric occurrence
        such as ``[9, 10]`` cites two, and a parent composite callout ``[14]``
        fans out to ``14a, 14b, ...``).

        NOTE: No blocking — same reference entry can match multiple in-text
        occurrences. This is valid: the same source may be cited multiple times.
        Unmatched references (uncited entries) are detected after all linking.
        """

        def _one(link: CitationLink) -> list[CitationLink]:
            """Wrap a single-link decision in the list contract."""
            return [link]

        def _bib_link(bib_match: Citation, confidence: float, method) -> list[CitationLink]:
            """Build a MATCHED link pointing at ``bib_match``."""
            bib_idx = self._find_bib_index(bib_match, bib_citations)
            return _one(
                CitationLink(
                    occurrence_id=occ_id,
                    reference_id=bib_match.reference_id or f"ref-{bib_idx:04d}",
                    status=CitationMappingStatus.MATCHED,
                    confidence=confidence,
                    method=method,
                )
            )

        raw_stripped = (cit.raw_text or "").strip()
        is_paren_composite = bool(
            bib_by_composite_label and _PAREN_COMPOSITE_NUM_RE.fullmatch(raw_stripped)
        )
        pre_targets = self._extract_numeric_targets(
            cit.raw_text or "",
            allow_parenthetical=(cit.citation_type == CitationType.NUMERIC or is_paren_composite),
        )
        has_explicit_sub_target = any(sub is not None for _, sub in pre_targets)

        # 0. TEI_LINK (GROBID adapter v1.10) — highest priority
        # GROBID provides authoritative xml:id links between in-text and bib
        # e.g. in-text cites "b0" and bib has id="b0" → direct match.
        # When "b13" was expanded into composite sub-references (14a, 14b, ...):
        #   - specific sub-callout "[14b]" delegates to Stage 2 composite label lookup;
        #   - parent callout "[14]" fans out to all sub-references sharing "b13".
        if hasattr(cit, "grobid_ref_id") and cit.grobid_ref_id and not has_explicit_sub_target:
            cit_grobid_id = str(cit.grobid_ref_id).strip().lstrip("#")
            cit_yr_m = re.search(r"\b((?:19|20)\d{2})\b", str(cit.year or cit.raw_text or ""))
            cit_yr_int = int(cit_yr_m.group(1)) if cit_yr_m else None
            matching_tei_bibs: list[Citation] = []
            year_mismatch = False
            for bib in bib_citations:
                bib_grobid_id = getattr(bib, "grobid_ref_id", None)
                if bib_grobid_id and str(bib_grobid_id).strip().lstrip("#") == cit_grobid_id:
                    bib_yr_m = re.search(r"\b((?:19|20)\d{2})\b", str(bib.year or ""))
                    bib_yr_int = int(bib_yr_m.group(1)) if bib_yr_m else None
                    if cit_yr_int and bib_yr_int and abs(cit_yr_int - bib_yr_int) > 9:
                        year_mismatch = True
                        break
                    matching_tei_bibs.append(bib)
            if not year_mismatch and matching_tei_bibs:
                composite_tei = [
                    b for b in matching_tei_bibs if getattr(b, "sub_index", None) is not None
                ]
                if len(composite_tei) >= 2:
                    return [
                        CitationLink(
                            occurrence_id=occ_id,
                            reference_id=b.reference_id
                            or f"ref-{self._find_bib_index(b, bib_citations):04d}",
                            status=CitationMappingStatus.MATCHED,
                            confidence=0.98,
                            method=MappingMethod.TEI_LINK,  # type: ignore[arg-type]
                        )
                        for b in composite_tei
                    ]
                return _bib_link(
                    matching_tei_bibs[0], 0.98, MappingMethod.TEI_LINK  # type: ignore[arg-type]
                )

        # 1. DOI exact
        for doi_cand in (normalize_doi(cit.doi), self._extract_doi(cit.raw_text)):
            if doi_cand and doi_cand in bib_by_doi:
                return _bib_link(
                    bib_by_doi[doi_cand], self.doi_confidence, MappingMethod.DOI_EXACT
                )

        # 2. arXiv exact (version-normalized e.g. 1706.03762v7 -> 1706.03762)
        if bib_by_arxiv:
            arxiv_id = self._extract_arxiv_id(cit.raw_text or "") or self._extract_arxiv_id(
                cit.url or ""
            )
            if arxiv_id and arxiv_id in bib_by_arxiv:
                return _bib_link(
                    bib_by_arxiv[arxiv_id], self.doi_confidence, MappingMethod.ARXIV_EXACT
                )

        # 3. NUMERIC_INDEX (IEEE / ACS / RSC / APS, including composite 14a/14b/14c)
        if (
            cit.citation_type == CitationType.NUMERIC
            or is_paren_composite
            or (
                cit.citation_type == CitationType.IN_TEXT
                and (
                    (getattr(cit, "style", None) and getattr(cit.style, "value", "") == "ieee")
                    or _IEEE_NUM_RE.fullmatch(raw_stripped)
                    or re.search(r"\^\d", raw_stripped)
                    or re.search(
                        r"\[\s*\d+[a-z]?\s*\]\s*[-–—−]\s*\[\s*\d+[a-z]?\s*\]",
                        cit.raw_text or "",
                    )
                )
            )
        ):
            links: list[CitationLink] = []
            seen_ref_ids: set[str] = set()
            for num_idx, sub_lbl in pre_targets:
                if sub_lbl is not None:
                    comp_key = f"{num_idx}{sub_lbl.lower()}"
                    bib_ref = bib_by_composite_label.get(comp_key)
                    if bib_ref is None:
                        links.append(
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=None,
                                status=CitationMappingStatus.MISSING_REFERENCE,
                                confidence=0.0,
                                method=MappingMethod.NO_KEYS,
                                evidence={"sub_citation": f"[{comp_key}]", "missing_index": comp_key},
                            )
                        )
                        continue
                    bib_idx = self._find_bib_index(bib_ref, bib_citations)
                    ref_id = bib_ref.reference_id or f"ref-{bib_idx:04d}"
                    if ref_id not in seen_ref_ids:
                        seen_ref_ids.add(ref_id)
                        links.append(
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=ref_id,
                                status=CitationMappingStatus.MATCHED,
                                confidence=self.numeric_confidence,
                                method=MappingMethod.NUMERIC_INDEX,
                            )
                        )
                else:
                    bibs_at_idx = bib_by_index.get(num_idx) or []
                    if not bibs_at_idx:
                        links.append(
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=None,
                                status=CitationMappingStatus.MISSING_REFERENCE,
                                confidence=0.0,
                                method=MappingMethod.NO_KEYS,
                                evidence={"sub_citation": f"[{num_idx}]", "missing_index": num_idx},
                            )
                        )
                        continue
                    comp_bibs = [
                        b for b in bibs_at_idx if getattr(b, "sub_index", None) is not None
                    ]
                    if comp_bibs:
                        target_bibs = comp_bibs
                    elif len(bibs_at_idx) == 1:
                        target_bibs = [bibs_at_idx[0]]
                    else:
                        target_bibs = [self._select_preferred_numeric_bib(bibs_at_idx)]
                    for bib_ref in target_bibs:
                        bib_idx = self._find_bib_index(bib_ref, bib_citations)
                        ref_id = bib_ref.reference_id or f"ref-{bib_idx:04d}"
                        if ref_id not in seen_ref_ids:
                            seen_ref_ids.add(ref_id)
                            links.append(
                                CitationLink(
                                    occurrence_id=occ_id,
                                    reference_id=ref_id,
                                    status=CitationMappingStatus.MATCHED,
                                    confidence=self.numeric_confidence,
                                    method=MappingMethod.NUMERIC_INDEX,
                                )
                            )
            if any(lnk.status == CitationMappingStatus.MATCHED for lnk in links):
                return links
            if has_explicit_sub_target:
                return None

        # 3. AUTHOR_YEAR (APA-like)
        # A single parenthetical citation often contains several independent
        # author-year keys separated by semicolons.  The extractor keeps this
        # as one occurrence (important for audit/UI), but the occurrence must
        # still link to every cited bibliography entry.
        stripped_intext = re.sub(r"(?<=\w)-\s+(?=\w)", "", (cit.raw_text or "")).strip().strip("()[]")
        if cit.citation_type == CitationType.IN_TEXT and (
            ";" in cit.raw_text or bool(_SAME_AUTHOR_MULTI_YEAR_RE.match(stripped_intext))
        ):
            multi_links: list[CitationLink] = []
            has_trailing_secondary = bool(_SECONDARY_CITATION_RE.search(cit.raw_text))
            raw_semi_parts = cit.raw_text.split(";") if ";" in cit.raw_text else [cit.raw_text]
            merged_semi_parts: list[str] = []
            buf_semi = ""
            for idx_rp, rp in enumerate(raw_semi_parts):
                rp_clean = rp.strip().strip("()[]")
                has_year_tok = bool(
                    re.search(r"\b(?:18|19|20)\d{2}\b|\bn\.?\s*d\.?\b|\b\d{1,4}\b", rp, re.I)
                )
                if (
                    not buf_semi
                    and not has_year_tok
                    and re.fullmatch(r"[A-Z0-9/\-]{2,15}", rp_clean)
                    and idx_rp + 1 < len(raw_semi_parts)
                    and re.search(
                        r"[A-Za-zÀ-ỹ]{2,}.*\b(?:(?:18|19|20)\d{2}|n\.?\s*d\.?)\b",
                        raw_semi_parts[idx_rp + 1],
                        re.I,
                    )
                ):
                    # Drop parenthetical acronym definition before semicolon, e.g. "(SEIS; Schutte et al., 2009)"
                    continue
                buf_semi = f"{buf_semi}, {rp.strip()}" if buf_semi else rp.strip()
                if has_year_tok or not rp_clean.isupper():
                    merged_semi_parts.append(buf_semi)
                    buf_semi = ""
            if buf_semi:
                if merged_semi_parts:
                    merged_semi_parts[-1] = f"{merged_semi_parts[-1]}, {buf_semi}"
                else:
                    merged_semi_parts.append(buf_semi)
            expanded_semi_parts: list[str] = []
            for raw_part in merged_semi_parts:
                clean_p = re.sub(r"(?<=\w)-\s+(?=\w)", "", raw_part).strip().strip("()[]")
                my_m = _SAME_AUTHOR_MULTI_YEAR_RE.match(clean_p)
                if my_m:
                    auth_prefix = my_m.group("author").strip()
                    yrs = [my_m.group("first_yr")] + re.findall(
                        r"(?:18|19|20)\d{2}[a-z]?", my_m.group("rest_yrs")
                    )
                    for yr_item in yrs:
                        expanded_semi_parts.append(f"{auth_prefix}, {yr_item}")
                else:
                    expanded_semi_parts.append(raw_part)
            for part in expanded_semi_parts:
                # Splitting removes the outer closing parenthesis from every
                # component except the last one.  Parse each component as a
                # standalone APA key and repair PDF line-break hyphenation.
                part = re.sub(r"(?<=\w)-\s+(?=\w)", "", part).strip().strip("()[]")
                if not part:
                    continue
                sec_part_m = _SECONDARY_CITATION_RE.search(part)
                if sec_part_m:
                    part = sec_part_m.group(1).strip().strip("()[]")
                part = f"({part})"
                author_part, year_part, suffix_part = self._extract_author_year(part)
                if not author_part or not year_part:
                    mla_part_links = self._match_mla_author_page(part, occ_id, bib_citations)
                    if mla_part_links:
                        multi_links.extend(mla_part_links)
                    continue
                folded_part = self._fold_author_key(author_part)
                candidates = (
                    (
                        bib_by_author_year_suffix.get((author_part.lower(), year_part, suffix_part), [])
                        or bib_by_author_year_suffix.get((folded_part, year_part, suffix_part), [])
                    )
                    if suffix_part
                    else []
                )
                if not candidates:
                    candidates = (
                        bib_by_author_year.get((author_part.lower(), year_part), [])
                        or bib_by_author_year.get((folded_part, year_part), [])
                    )
                if candidates:
                    candidates = self._disambiguate_candidates(
                        candidates, part, year_suffix=suffix_part
                    )
                    distinct_cands, all_same_work = self._collapse_duplicate_candidates(candidates)
                    if (
                        not suffix_part
                        and len(distinct_cands) > 1
                        and not all_same_work
                        and not self._is_composite_sub_group(distinct_cands)
                    ):
                        for c in distinct_cands:
                            bib_idx = self._find_bib_index(c, bib_citations)
                            multi_links.append(
                                CitationLink(
                                    occurrence_id=occ_id,
                                    reference_id=c.reference_id or f"ref-{bib_idx:04d}",
                                    status=CitationMappingStatus.AMBIGUOUS_MAPPING,
                                    confidence=0.50,
                                    method=MappingMethod.AUTHOR_YEAR,
                                )
                            )
                    else:
                        target_cands = (
                            distinct_cands
                            if (all_same_work or self._is_composite_sub_group(distinct_cands))
                            else [distinct_cands[0]]
                        )
                        for c in target_cands:
                            bib_idx = self._find_bib_index(c, bib_citations)
                            multi_links.append(
                                CitationLink(
                                    occurrence_id=occ_id,
                                    reference_id=c.reference_id or f"ref-{bib_idx:04d}",
                                    status=CitationMappingStatus.MATCHED,
                                    confidence=self.author_year_confidence,
                                    method=MappingMethod.AUTHOR_YEAR,
                                )
                            )
                else:
                    fuzzy_semi = self._try_fuzzy_author_year(occ_id, author_part, year_part, bib_citations)
                    if fuzzy_semi is None:
                        fuzzy_semi = self._try_org_author(cit, occ_id, author_part, year_part, bib_citations)
                    if fuzzy_semi is not None:
                        multi_links.append(fuzzy_semi)
                    elif not has_trailing_secondary:
                        multi_links.append(CitationLink(
                            occurrence_id=occ_id,
                            reference_id=None,
                            status=CitationMappingStatus.MISSING_REFERENCE,
                            confidence=0.0,
                            method=MappingMethod.NO_KEYS,
                            evidence={"sub_citation": part.strip("()")},
                        ))
            if any(
                lnk.status in (CitationMappingStatus.MATCHED, CitationMappingStatus.AMBIGUOUS_MAPPING)
                for lnk in multi_links
            ):
                return multi_links

        # 3a. Secondary citation (trích dẫn gián tiếp): "(Smith, 2005, dẫn theo Tran, 2016)"
        # hoặc "Smith (2005, as cited in Tran, 2016)". Ưu tiên link tới nguồn thứ cấp
        # (tài liệu thực sự được liệt kê trong Danh mục TLTK theo chuẩn TDTU/APA).
        sec_m = _SECONDARY_CITATION_RE.search(cit.raw_text)
        if sec_m:
            sec_raw = sec_m.group(1).strip().strip("()")
            sec_probe = sec_raw if "(" in sec_raw else f"({sec_raw})"
            sec_author, sec_year, sec_suffix = self._extract_author_year(sec_probe)
            if sec_author and sec_year:
                sec_folded = self._fold_author_key(sec_author)
                if sec_suffix:
                    sec_cands = (
                        bib_by_author_year_suffix.get((sec_author.lower().strip(), sec_year, sec_suffix), [])
                        or bib_by_author_year_suffix.get((sec_folded, sec_year, sec_suffix), [])
                    )
                    if sec_cands:
                        return _bib_link(
                            sec_cands[0],
                            self.author_year_confidence,
                            MappingMethod.AUTHOR_YEAR,
                        )
                sec_cands = (
                    bib_by_author_year.get((sec_author.lower().strip(), sec_year), [])
                    or bib_by_author_year.get((sec_folded, sec_year), [])
                )
                if sec_cands:
                    return _bib_link(
                        sec_cands[0],
                        self.author_year_confidence,
                        MappingMethod.AUTHOR_YEAR,
                    )
                fuzzy_sec = self._try_fuzzy_author_year(occ_id, sec_author, sec_year, bib_citations)
                if fuzzy_sec is not None:
                    return _one(fuzzy_sec)

        author, year, year_suffix = self._extract_author_year(cit.raw_text)
        if not author and cit.authors:
            author = self._normalize_last_name(cit.authors[0])
            if not year and cit.year:
                year = str(cit.year)
        if author and year:
            folded_auth = self._fold_author_key(author)
            # Try exact match first (author + year + suffix)
            if year_suffix:
                candidates_suffix = (
                    bib_by_author_year_suffix.get((author.lower().strip(), year, year_suffix), [])
                    or bib_by_author_year_suffix.get((folded_auth, year, year_suffix), [])
                )
                if candidates_suffix:
                    return _bib_link(
                        candidates_suffix[0],
                        self.author_year_confidence,
                        MappingMethod.AUTHOR_YEAR,
                    )
            # Fallback: author + year only
            candidates = (
                bib_by_author_year.get((author.lower().strip(), year), [])
                or bib_by_author_year.get((folded_auth, year), [])
            )
            if not candidates:
                for alt_yr in re.findall(r"\b((?:19|20)\d{2})\b", cit.raw_text or ""):
                    if alt_yr != year:
                        candidates = (
                            bib_by_author_year.get((author.lower().strip(), alt_yr), [])
                            or bib_by_author_year.get((folded_auth, alt_yr), [])
                        )
                        if candidates:
                            break
            if candidates:
                candidates = self._disambiguate_candidates(
                    candidates,
                    cit.raw_text or "",
                    cit_title=cit.title,
                    year_suffix=year_suffix,
                )
                distinct_cands, all_same_work = self._collapse_duplicate_candidates(candidates)
                if not year_suffix and len(distinct_cands) > 1:
                    if all_same_work or self._is_composite_sub_group(distinct_cands):
                        return [
                            CitationLink(
                                occurrence_id=occ_id,
                                reference_id=c.reference_id
                                or f"ref-{self._find_bib_index(c, bib_citations):04d}",
                                status=CitationMappingStatus.MATCHED,
                                confidence=self.author_year_confidence,
                                method=MappingMethod.AUTHOR_YEAR,
                            )
                            for c in distinct_cands
                        ]
                    return [
                        CitationLink(
                            occurrence_id=occ_id,
                            reference_id=c.reference_id
                            or f"ref-{self._find_bib_index(c, bib_citations):04d}",
                            status=CitationMappingStatus.AMBIGUOUS_MAPPING,
                            confidence=0.50,
                            method=MappingMethod.AUTHOR_YEAR,
                        )
                        for c in distinct_cands
                    ]
                return _bib_link(
                    distinct_cands[0],
                    self.author_year_confidence,
                    MappingMethod.AUTHOR_YEAR,
                )

        # 3b. Fuzzy author-year & ORGANIZATION_AS_AUTHOR — handles 1-edit/transposition
        # surname typos, (n.d.) references, ±year slips on personal authors, and
        # publisher/institution or article title citations.
        if author and year:
            fuzzy_ay = self._try_fuzzy_author_year(occ_id, author, year, bib_citations)
            if fuzzy_ay is not None:
                return _one(fuzzy_ay)
            org = self._try_org_author(cit, occ_id, author, year, bib_citations)
            if org is not None:
                return _one(org)

        # 3c. MLA Author-Page linking: "(Smith 25)", "(Smith and Doe 42)", "(Smith et al. 105)"
        if cit.citation_type == CitationType.IN_TEXT and not year:
            mla_links = self._match_mla_author_page(
                cit.raw_text, occ_id, bib_citations, cit_authors=cit.authors
            )
            if mla_links:
                return mla_links

        # 4. FUZZY — title similarity (if bib entries have title_normalized)
        best = self._try_fuzzy(cit, occ_id, bib_by_doi, bib_citations)
        if best is not None:
            return _one(best)

        # No match
        return None

    @staticmethod
    def _fold_author_key(text: str) -> str:
        """Fold ligatures, diacritics, curly apostrophes, hyphens, and generational suffixes for author matching."""
        if not text:
            return ""
        pre = (
            text.replace("\u2019", "'")
            .replace("\u2018", "'")
            .replace("`", "'")
            .replace("æ", "ae")
            .replace("Æ", "ae")
            .replace("œ", "oe")
            .replace("Œ", "oe")
            .replace("ø", "o")
            .replace("Ø", "o")
            .replace("ł", "l")
            .replace("Ł", "l")
            .replace("ß", "ss")
            .replace("đ", "d")
            .replace("Đ", "d")
        )
        folded = unicodedata.normalize("NFKD", pre).encode("ascii", "ignore").decode("ascii")
        folded = folded.lower().strip()
        folded = re.sub(r"\s*[-–]\s*", "-", folded)
        folded = re.sub(r"\s+\b(?:iii|ii|iv|jr|sr)\.?$", "", folded)
        folded = re.sub(r"\s+", " ", folded)
        return folded.strip()

    def _try_fuzzy_author_year(
        self,
        occ_id: str,
        author: str,
        year: str,
        bib_citations: list[Citation],
    ) -> CitationLink | None:
        """Fallback for 1-edit/transposition surname typos on same year, (n.d.) bibs, or year slip on unique personal author."""
        author_folded = self._fold_author_key(author)
        if not author_folded or len(author_folded) < 3:
            return None

        # Pass 1: Exact surname match against an (n.d.) entry (bib.year is None)
        for bib_idx, bib in enumerate(bib_citations):
            if not bib.authors or bib.year is not None:
                continue
            bib_first = self._fold_author_key(self._normalize_last_name(bib.authors[0]))
            if author_folded == bib_first or (
                len(author_folded) >= 5 and author_folded in bib_first
            ):
                return CitationLink(
                    occurrence_id=occ_id,
                    reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                    status=CitationMappingStatus.MATCHED,
                    confidence=self.author_year_confidence,
                    method=MappingMethod.AUTHOR_YEAR,
                )

        # Pass 2: Minor spelling/transposition typo on surname when year agrees (e.g. Beauvias/Beauvais, Adizogel/Adigozel, Kato-Katoaka/Kato-Kataoka, Shet/Shen, Zade/Zadeh)
        is_vn_legal_query = bool(
            re.match(
                r"^(?:bo\s+luat|luat|phap\s+lenh|nghi\s+dinh|thong\s+tu|quyet\s+dinh|nghi\s+quyet|hien\s+phap)\b",
                author_folded,
            )
        )
        if len(author_folded) >= 3 and not is_vn_legal_query:
            from integrity_checker.matching.author_matcher import author_match_score
            for bib_idx, bib in enumerate(bib_citations):
                if getattr(bib, "matched_pattern", None) == "vn_legal_document":
                    continue
                bib_norm_yr, _ = self._resolve_bib_year_and_suffix(bib)
                if not bib.authors or (bib_norm_yr != year and (bib.year or "") != year):
                    continue
                if " " in author_folded and author_match_score([author], [bib.authors[0]]) >= 0.90:
                    return CitationLink(
                        occurrence_id=occ_id,
                        reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                        status=CitationMappingStatus.MATCHED,
                        confidence=self.author_year_confidence,
                        method=MappingMethod.AUTHOR_YEAR,
                    )
                bib_first = self._fold_author_key(self._normalize_last_name(bib.authors[0]))
                cand_firsts = [bib_first] + [p for p in bib_first.split("-") if len(p) >= 4]
                if len(author_folded) >= 4:
                    for bf in cand_firsts:
                        if not bf or len(bf) < 4 or author_folded[0] != bf[0]:
                            continue
                        ratio = difflib.SequenceMatcher(None, author_folded, bf).ratio()
                        one_char_diff = (
                            len(author_folded) == len(bf)
                            and sum(a != b for a, b in zip(author_folded, bf, strict=False)) == 1
                        ) or (
                            abs(len(author_folded) - len(bf)) == 1
                            and (bf.startswith(author_folded) or author_folded.startswith(bf))
                        ) or (
                            len(author_folded) >= 5
                            and sorted(author_folded) == sorted(bf)
                            and sum(a != b for a, b in zip(author_folded, bf, strict=False)) <= 3
                        )
                        if ratio >= 0.84 or one_char_diff:
                            return CitationLink(
                                occurrence_id=occ_id,
                                reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                                status=CitationMappingStatus.MATCHED,
                                confidence=self.fuzzy_confidence,
                                method=MappingMethod.FUZZY,
                            )
                # Co-author surname fallback when year agrees and student cited a co-author with et al.
                for co_auth in bib.authors[1:]:
                    co_last = self._fold_author_key(self._normalize_last_name(co_auth))
                    if co_last and co_last == author_folded:
                        return CitationLink(
                            occurrence_id=occ_id,
                            reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                            status=CitationMappingStatus.MATCHED,
                            confidence=self.fuzzy_confidence,
                            method=MappingMethod.FUZZY,
                        )

        # Pass 3: Personal author with year difference when author surname matches in bib.authors
        if year.isdigit() and len(author_folded) >= 4 and not _INSTITUTIONAL_AUTHOR_RE.search(author):
            yr_int = int(year)
            year_diff_cands: list[tuple[int, int, Citation, bool]] = []
            for bib_idx, bib in enumerate(bib_citations):
                if not bib.authors or not bib.year or not str(bib.year).isdigit():
                    continue
                bib_first = self._fold_author_key(self._normalize_last_name(bib.authors[0]))
                bib_raw_folded = self._fold_author_key(getattr(bib.authors[0], "raw", "") or "")
                short_first = bib_first.split()[-1] if " " in bib_first else bib_first
                is_vn_fullname_access = len(author_folded.split()) >= 3 and len(bib.authors) >= 2
                max_yr_diff = 15 if is_vn_fullname_access else 9
                yr_diff = abs(int(bib.year) - yr_int)
                if author_folded in (bib_first, short_first, bib_raw_folded) and yr_diff <= max_yr_diff:
                    year_diff_cands.append((yr_diff, bib_idx, bib, is_vn_fullname_access))

            if year_diff_cands:
                year_diff_cands.sort(key=lambda item: (item[0], item[1]))
                min_diff = year_diff_cands[0][0]
                tied = [item for item in year_diff_cands if item[0] == min_diff]
                _, best_idx, best_bib, is_vn_access = tied[0]
                if len(tied) >= 2:
                    link_status = CitationMappingStatus.AMBIGUOUS_MAPPING
                elif min_diff >= 1 and not is_vn_access:
                    link_status = CitationMappingStatus.IN_TEXT_MISMATCH
                else:
                    link_status = CitationMappingStatus.MATCHED
                return CitationLink(
                    occurrence_id=occ_id,
                    reference_id=best_bib.reference_id or f"ref-{best_idx:04d}",
                    status=link_status,
                    confidence=self.fuzzy_confidence,
                    method=MappingMethod.AUTHOR_YEAR,
                )

        return None

    def _match_mla_author_page(
        self,
        raw_text: str,
        occ_id: str,
        bib_citations: list[Citation],
        cit_authors: list | None = None,
    ) -> list[CitationLink]:
        """Match an MLA author-page citation against bibliography entries."""
        mla_m = _MLA_AUTHOR_PAGE_RE.match(raw_text.strip())
        if mla_m:
            raw_mla_author = (mla_m.group(1) or mla_m.group(2) or mla_m.group(3) or "").strip()
            norm_mla_author = self._fold_author_key(self._clean_intext_author(raw_mla_author))
        elif cit_authors:
            raw_mla_author = self._normalize_last_name(cit_authors[0])
            norm_mla_author = self._fold_author_key(raw_mla_author)
        else:
            return []
        if not norm_mla_author:
            return []

        matched_bibs: list[Citation] = []
        for bib in bib_citations:
            if not bib.authors:
                continue
            first_last = self._fold_author_key(self._normalize_last_name(bib.authors[0]))
            short_last = first_last.split()[-1] if " " in first_last else first_last
            if norm_mla_author in (first_last, short_last) or (
                len(norm_mla_author) >= 5
                and len(first_last) >= 5
                and norm_mla_author[0] == first_last[0]
                and difflib.SequenceMatcher(None, norm_mla_author, first_last).ratio() >= 0.85
            ) or bib.title_normalized and norm_mla_author == bib.title_normalized.strip() or (
                bib.title
                and len(norm_mla_author) >= 4
                and re.search(rf"\b{re.escape(norm_mla_author)}\b", bib.title.lower())
                and any("euripides" in str(a).lower() or "sophocles" in str(a).lower() or "shakespeare" in str(a).lower() for a in bib.authors)
            ):
                matched_bibs.append(bib)

        if not matched_bibs:
            return []

        if len(matched_bibs) > 1:
            disambiguated = self._disambiguate_candidates(
                matched_bibs,
                raw_text or "",
                None,
            )
            if len(disambiguated) == 1:
                matched_bibs = disambiguated
            else:
                return [
                    CitationLink(
                        occurrence_id=occ_id,
                        reference_id=bib.reference_id
                        or f"ref-{self._find_bib_index(bib, bib_citations):04d}",
                        status=CitationMappingStatus.AMBIGUOUS_MAPPING,
                        confidence=0.5,
                        method=MappingMethod.AUTHOR_YEAR,
                    )
                    for bib in matched_bibs
                ]

        return [
            CitationLink(
                occurrence_id=occ_id,
                reference_id=bib.reference_id or f"ref-{self._find_bib_index(bib, bib_citations):04d}",
                status=CitationMappingStatus.MATCHED,
                confidence=self.author_year_confidence,
                method=MappingMethod.AUTHOR_YEAR,
            )
            for bib in matched_bibs
        ]

    def _try_org_author(
        self,
        cit: Citation,
        occ_id: str,
        author: str,
        year: str,
        bib_citations: list[Citation],
    ) -> CitationLink | None:
        """Match an organization or title-first in-text name against entry title/venue/authors/raw_text."""
        token = re.sub(r"^the\s+", "", author.strip(), flags=re.IGNORECASE).lower().strip()
        if not token or len(token) < 2:
            return None
        is_multi_word = " " in token
        compact_token = re.sub(r"[^a-z0-9]", "", token)

        for bib_idx, bib in enumerate(bib_citations):
            bib_yr = bib.year or "n.d."
            if bib_yr != year and not (bib.year is None and year in (bib.raw_text or "")):
                continue
            haystack = " ".join(
                str(part or "")
                for part in (bib.title, bib.venue, " ".join(str(a) for a in (bib.authors or [])), bib.raw_text)
            ).lower()

            # Check corporate acronym (e.g. "spj", "spj national president...", "nimh", "cisa")
            org_acronyms: set[str] = set()
            for auth in bib.authors or []:
                auth_str = auth if isinstance(auth, str) else getattr(auth, "last_name", "") or ""
                words = [w for w in re.split(r"\W+", auth_str) if w and len(w) > 2 and w.lower() not in ("and", "the", "for", "of")]
                if len(words) >= 2:
                    org_acronyms.add("".join(w[0].lower() for w in words))

            first_tok = token.split()[0]
            if first_tok in org_acronyms and (not is_multi_word or "president" in token):
                return CitationLink(
                    occurrence_id=occ_id,
                    reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                    status=CitationMappingStatus.MATCHED,
                    confidence=self.fuzzy_confidence,
                    method=MappingMethod.FUZZY,
                )

            if is_multi_word:
                if re.match(r"^t[oò]a\s+án\b", token) and re.match(
                    r"^bản\s+án\b", (bib.raw_text or "").strip(), re.IGNORECASE
                ):
                    return CitationLink(
                        occurrence_id=occ_id,
                        reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                        status=CitationMappingStatus.MATCHED,
                        confidence=self.author_year_confidence,
                        method=MappingMethod.AUTHOR_YEAR,
                    )
                if token in haystack or self._org_token_in_haystack(token, haystack):
                    return CitationLink(
                        occurrence_id=occ_id,
                        reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                        status=CitationMappingStatus.MATCHED,
                        confidence=self.author_year_confidence,
                        method=MappingMethod.AUTHOR_YEAR,
                    )
                if bib.title:
                    compact_title = re.sub(r"[^a-z0-9]", "", bib.title.lower())
                    if compact_token and compact_title and (
                        compact_token in compact_title
                        or compact_title in compact_token
                        or difflib.SequenceMatcher(None, compact_token, compact_title).ratio() >= 0.85
                    ):
                        return CitationLink(
                            occurrence_id=occ_id,
                            reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                            status=CitationMappingStatus.MATCHED,
                            confidence=self.author_year_confidence,
                            method=MappingMethod.AUTHOR_YEAR,
                        )
                if bib.authors:
                    compact_auth = re.sub(r"[^a-z0-9]", "", str(bib.authors[0]).lower())
                    if len(compact_token) >= 8 and len(compact_auth) >= 8 and difflib.SequenceMatcher(None, compact_token, compact_auth).ratio() >= 0.85:
                        return CitationLink(
                            occurrence_id=occ_id,
                            reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                            status=CitationMappingStatus.MATCHED,
                            confidence=self.author_year_confidence,
                            method=MappingMethod.AUTHOR_YEAR,
                        )
                continue

            if token in org_acronyms or self._org_token_in_haystack(token, haystack):
                return CitationLink(
                    occurrence_id=occ_id,
                    reference_id=bib.reference_id or f"ref-{bib_idx:04d}",
                    status=CitationMappingStatus.MATCHED,
                    confidence=self.fuzzy_confidence,
                    method=MappingMethod.FUZZY,
                )
        return None

    @staticmethod
    def _org_token_in_haystack(token: str, haystack: str) -> bool:
        """True if an organization name appears in an entry.

        Handles exact words ("revenuecat") and slightly mangled concatenations
        ("sportsfitnessapps" vs "sport fitness apps"). Each alphanumeric run of
        the haystack is compared with a high similarity threshold so ordinary
        surnames appearing in a title do not match.
        """
        if re.search(rf"\b{re.escape(token)}\b", haystack):
            return True
        compact_token = re.sub(r"[^a-z0-9]", "", token)
        for word in re.split(r"[^a-z0-9]+", haystack):
            if not word:
                continue
            if len(word) >= 4 and difflib.SequenceMatcher(
                None, compact_token, word
            ).ratio() >= 0.9:
                return True
        return False

    def _try_fuzzy(
        self,
        cit: Citation,
        occ_id: str,
        bib_by_doi: dict[str, Citation],
        bib_citations: list[Citation],
    ) -> CitationLink | None:
        """Fuzzy match: normalized title similarity."""
        if not cit.title_normalized:
            return None

        best_bib_idx = None
        best_score = 0.0

        for bib_idx, bib in enumerate(bib_citations):
            if bib.title_normalized:
                score = self._title_similarity(cit.title_normalized, bib.title_normalized)
                if score > best_score:
                    best_score = score
                    best_bib_idx = bib_idx

        if best_bib_idx is not None and best_score >= self.fuzzy_threshold:
            bib = bib_citations[best_bib_idx]
            return CitationLink(
                occurrence_id=occ_id,
                reference_id=bib.reference_id or f"ref-{best_bib_idx:04d}",
                status=CitationMappingStatus.MATCHED,
                confidence=best_score * self.fuzzy_confidence,
                method=MappingMethod.FUZZY,
            )
        return None

    def _find_bib_index(self, bib: Citation, bib_citations: list[Citation]) -> int:
        """Tìm index của bib trong bib_citations."""
        for i, b in enumerate(bib_citations):
            if b is bib:
                return i
        return 0

    # -- index builders --

    def _index_by_doi(self, bibs: list[Citation]) -> dict[str, Citation]:
        out: dict[str, Citation] = {}
        for bib in bibs:
            doi = normalize_doi(bib.doi)
            if doi and _DOI_KEY_RE.match(doi) and doi not in out:
                out[doi] = bib
        return out

    @staticmethod
    def _extract_arxiv_id(text: str) -> str | None:
        """Extract version-normalized arXiv identifier (e.g. '1706.03762' or 'hep-th/9901001')."""
        if not text:
            return None
        m = re.search(
            r"(?:arXiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?",
            text,
            re.IGNORECASE,
        )
        if not m:
            return None
        return m.group(1).lower().rstrip(".")

    def _index_by_arxiv(self, bibs: list[Citation]) -> dict[str, Citation]:
        out: dict[str, Citation] = {}
        for bib in bibs:
            aid = (
                self._extract_arxiv_id(bib.url or "")
                or self._extract_arxiv_id(bib.raw_text or "")
            )
            if aid and aid not in out:
                out[aid] = bib
        return out

    @staticmethod
    def _select_preferred_numeric_bib(bibs: list[Citation]) -> Citation:
        """Select the best non-composite entry when multiple references share numeric_index.

        Prefers confirmed / explicitly ``[N]``-prefixed entries carrying structured metadata
        over unconfirmed authorless/yearless/DOI-less/URL-less GROBID ghosts, preserving
        original order on exact ties.
        """

        def _rank(item: tuple[int, Citation]) -> tuple[int, int, int, int, int]:
            pos, b = item
            has_identity = 1 if (b.authors or b.year or b.doi or b.url) else 0
            confirmed = 1 if getattr(b, "_num_idx_confirmed", False) else 0
            has_bracket_prefix = (
                1 if re.match(r"^\s*\[\s*\d+\s*\]", b.raw_text or "") else 0
            )
            richness = (
                (2 if b.authors else 0)
                + (2 if b.year else 0)
                + (2 if b.doi else 0)
                + (1 if b.url else 0)
                + (1 if (b.title or "").strip() else 0)
                + (1 if (b.venue or "").strip() else 0)
            )
            return (has_identity, confirmed, has_bracket_prefix, richness, -pos)

        return max(enumerate(bibs), key=_rank)[1]

    def _index_by_numeric(self, bibs: list[Citation]) -> dict[int, Citation]:
        grouped = self._index_by_numeric_multi(bibs)
        return {
            num_idx: (
                entries[0]
                if len(entries) == 1
                else self._select_preferred_numeric_bib(entries)
            )
            for num_idx, entries in grouped.items()
        }

    def _index_by_numeric_multi(self, bibs: list[Citation]) -> dict[int, list[Citation]]:
        out: dict[int, list[Citation]] = {}
        for bib in bibs:
            if bib.numeric_index is not None:
                out.setdefault(bib.numeric_index, []).append(bib)
        return out

    def _index_by_composite_label(self, bibs: list[Citation]) -> dict[str, Citation]:
        out: dict[str, Citation] = {}
        for bib in bibs:
            comp_lbl = (getattr(bib, "composite_label", None) or "").strip().lower()
            if not comp_lbl and bib.numeric_index is not None and getattr(bib, "sub_index", None):
                comp_lbl = f"{bib.numeric_index}{str(bib.sub_index).strip().lower()}"
            if comp_lbl and comp_lbl not in out:
                out[comp_lbl] = bib
        return out

    def _resolve_bib_year_and_suffix(self, bib: Citation) -> tuple[str, str]:
        """Extract canonical 4-digit/n.d. year and lowercase year_suffix ('a'-'z') from a bib Citation."""
        raw_yr = str(bib.year or "n.d.").strip()
        norm_yr, parsed_suf = self._parse_year_token(raw_yr)
        suffix = (bib.year_suffix or parsed_suf or "").strip().lower()
        if not suffix and bib.raw_text:
            m_suf = re.search(
                r"\(\s*(?:(?:18|19|20)\d{2}|n\.?\s*d\.?)-?([a-z])\s*\)",
                bib.raw_text,
                re.IGNORECASE,
            )
            if not m_suf and norm_yr != "n.d.":
                m_suf = re.search(
                    rf"\b{re.escape(norm_yr)}([a-z])\b",
                    bib.raw_text,
                    re.IGNORECASE,
                )
            if m_suf:
                suffix = m_suf.group(1).lower()
        return norm_yr, suffix

    def _disambiguate_candidates(
        self,
        candidates: list[Citation],
        cit_raw: str,
        cit_title: str | None = None,
        year_suffix: str | None = None,
    ) -> list[Citation]:
        """Disambiguate multiple same-author same-year bibliography candidates using title, co-authors, or year suffix."""
        if len(candidates) <= 1:
            return candidates
        if cit_title:
            cit_t_low = cit_title.strip().lower()
            t_matched = [c for c in candidates if (c.title or "").strip().lower() == cit_t_low]
            if t_matched:
                candidates = t_matched
        if len(candidates) > 1 and cit_raw:
            cit_raw_folded = self._fold_author_key(cit_raw)
            scored_cands: list[tuple[int, Citation]] = []
            for c in candidates:
                score = 0
                if c.authors and len(c.authors) >= 2:
                    for co_auth in c.authors[1:]:
                        co_last = self._fold_author_key(self._normalize_last_name(co_auth))
                        co_raw = self._fold_author_key(
                            getattr(co_auth, "raw", None) or self._normalize_last_name(co_auth)
                        )
                        if co_last and len(co_last) >= 2 and re.search(rf"\b{re.escape(co_last)}\b", cit_raw_folded):
                            score += 2
                        elif co_raw and len(co_raw) >= 3 and co_raw in cit_raw_folded:
                            score += 1
                if score > 0:
                    scored_cands.append((score, c))
            if scored_cands:
                max_score = max(s for s, _ in scored_cands)
                best_co = [c for s, c in scored_cands if s == max_score]
                if len(best_co) < len(candidates):
                    candidates = best_co
        if len(candidates) > 1 and year_suffix and len(year_suffix) == 1 and "a" <= year_suffix.lower() <= "z":
            ord_idx = ord(year_suffix.lower()) - ord("a")
            if 0 <= ord_idx < len(candidates) and not any(
                self._resolve_bib_year_and_suffix(c)[1] for c in candidates
            ):
                candidates = [candidates[ord_idx]]
        return candidates

    def _index_by_author_year(
        self, bibs: list[Citation]
    ) -> dict[tuple[str, str], list[Citation]]:
        out: dict[tuple[str, str], list[Citation]] = {}
        for bib in bibs:
            bib_yr, _ = self._resolve_bib_year_and_suffix(bib)
            years_to_index = [bib_yr]
            if bib.year and str(bib.year) not in years_to_index:
                years_to_index.append(str(bib.year))
            for y1, y2 in re.findall(r"\b((?:18|19|20)\d{2})/((?:18|19|20)\d{2})\b", bib.raw_text or ""):
                if y1 in years_to_index or y2 in years_to_index:
                    for y_alt in (y1, y2):
                        if y_alt not in years_to_index:
                            years_to_index.append(y_alt)
            if bib.year is None or bib.matched_pattern == "vn_legal_document":
                for yr_m in re.findall(r"\b((?:18|19|20)\d{2})\b", bib.raw_text or ""):
                    if yr_m not in years_to_index:
                        years_to_index.append(yr_m)
            for yr in years_to_index:
                if bib.authors:
                    for auth_idx, auth_obj in enumerate(bib.authors):
                        if auth_idx > 0 and bib.matched_pattern != "vn_legal_document":
                            raw_co = (getattr(auth_obj, "raw", None) or (auth_obj if isinstance(auth_obj, str) else "")).strip()
                            if "," in raw_co or len(raw_co.split()) < 2:
                                continue
                        last_name = self._normalize_last_name(auth_obj)
                        raw_auth = (getattr(auth_obj, "raw", None) or (auth_obj if isinstance(auth_obj, str) else "")).strip()
                        candidate_names = [last_name]
                        if raw_auth and "," not in raw_auth and raw_auth.lower() != (last_name or "").lower():
                            candidate_names.append(raw_auth)
                        elif raw_auth and "," in raw_auth and auth_idx == 0:
                            fam_p, giv_p = [x.strip() for x in raw_auth.split(",", 1)]
                            if fam_p and giv_p and re.search(r"[A-Za-zÀ-ỹ]{2,}", giv_p):
                                candidate_names.append(f"{fam_p} {giv_p}")
                                candidate_names.append(f"{giv_p} {fam_p}")
                        # Extract explicit parenthesized/bracketed acronym in corporate author name (e.g. "World Health Organization (WHO)")
                        for acr_m in re.findall(r"[\(\[]([A-ZĐ0-9&/\-]{2,12})[\)\]]", raw_auth):
                            candidate_names.append(acr_m)
                        base_org = re.sub(r"\s*[\(\[][A-ZĐ0-9&/\-]{2,12}[\)\]]\s*", " ", raw_auth).strip()
                        if base_org and base_org != raw_auth:
                            candidate_names.append(base_org)
                        if _INSTITUTIONAL_AUTHOR_RE.search(raw_auth):
                            org_words = [
                                w for w in re.split(r"\W+", raw_auth)
                                if len(w) >= 2 and w.lower() not in {"of", "for", "the", "and", "in", "on", "to", "va", "và", "của", "về", "các"}
                            ]
                            if 3 <= len(org_words) <= 8:
                                candidate_names.append("".join(w[0] for w in org_words))
                        for cname in candidate_names:
                            if not cname:
                                continue
                            folded = self._fold_author_key(cname)
                            for ln_variant in {cname.lower(), folded, folded.replace("-", " "), folded.replace(" ", "-")}:
                                if not ln_variant:
                                    continue
                                key = (ln_variant, yr)
                                if bib not in out.setdefault(key, []):
                                    out[key].append(bib)
                            if " " in folded and bib.matched_pattern != "vn_legal_document" and auth_idx == 0:
                                for short_tok in (folded.split()[-1], folded.removeprefix("national ")):
                                    short_key = (short_tok.lower(), yr)
                                    if bib not in out.setdefault(short_key, []):
                                        out[short_key].append(bib)
                # Also index raw institutional author head before (Year)/(n.d.) if present
                raw_head_m = re.match(
                    r"^([^\(]+?)\s*\(\s*(?:(?:18|19|20)\d{2}|n\.?\s*d\.?)",
                    bib.raw_text or "",
                    re.IGNORECASE,
                )
                if raw_head_m:
                    raw_head = raw_head_m.group(1).strip().rstrip(".,").strip()
                    if _INSTITUTIONAL_AUTHOR_RE.search(raw_head):
                        for h_var in {raw_head.lower(), self._fold_author_key(raw_head)}:
                            inst_key = (h_var, yr)
                            if bib not in out.setdefault(inst_key, []):
                                out[inst_key].append(bib)
                # Also index main work title (before colon/parenthesis) for title-date citations like "Capitalism and Slavery (1944)"
                if bib.title and len(bib.title.strip()) >= 4:
                    main_title = re.split(r"[:(\[]", bib.title.strip())[0].strip().rstrip(".,")
                    for t_cand in {main_title, re.sub(r"^(?:the|a|an)\s+", "", main_title, flags=re.I).strip()}:
                        if 4 <= len(t_cand) <= 65:
                            for t_var in {t_cand.lower(), self._fold_author_key(t_cand)}:
                                if t_var:
                                    t_key = (t_var, yr)
                                    if bib not in out.setdefault(t_key, []):
                                        out[t_key].append(bib)
        return out

    def _index_by_author_year_suffix(
        self, bibs: list[Citation]
    ) -> dict[tuple[str, str, str], list[Citation]]:
        """Index bibs by (last_name, year, year_suffix) for 2020a/2020b/n.d.-a matching."""
        out: dict[tuple[str, str, str], list[Citation]] = {}
        for bib in bibs:
            bib_yr, year_suffix = self._resolve_bib_year_and_suffix(bib)
            if bib.authors:
                for auth_idx, auth_obj in enumerate(bib.authors):
                    if auth_idx > 0 and bib.matched_pattern != "vn_legal_document":
                        raw_co = (getattr(auth_obj, "raw", None) or (auth_obj if isinstance(auth_obj, str) else "")).strip()
                        if "," in raw_co or len(raw_co.split()) < 2:
                            continue
                    last_name = self._normalize_last_name(auth_obj)
                    raw_auth = (getattr(auth_obj, "raw", None) or (auth_obj if isinstance(auth_obj, str) else "")).strip()
                    candidate_names = [last_name]
                    if raw_auth and "," not in raw_auth and raw_auth.lower() != (last_name or "").lower():
                        candidate_names.append(raw_auth)
                    elif raw_auth and "," in raw_auth and auth_idx == 0:
                        fam_p, giv_p = [x.strip() for x in raw_auth.split(",", 1)]
                        if fam_p and giv_p and re.search(r"[A-Za-zÀ-ỹ]{2,}", giv_p):
                            candidate_names.append(f"{fam_p} {giv_p}")
                            candidate_names.append(f"{giv_p} {fam_p}")
                    for acr_m in re.findall(r"[\(\[]([A-ZĐ0-9&/\-]{2,12})[\)\]]", raw_auth):
                        candidate_names.append(acr_m)
                    base_org = re.sub(r"\s*[\(\[][A-ZĐ0-9&/\-]{2,12}[\)\]]\s*", " ", raw_auth).strip()
                    if base_org and base_org != raw_auth:
                        candidate_names.append(base_org)
                    for cname in candidate_names:
                        if not cname:
                            continue
                        folded = self._fold_author_key(cname)
                        for ln_variant in {cname.lower(), folded, folded.replace("-", " "), folded.replace(" ", "-")}:
                            if not ln_variant:
                                continue
                            key = (ln_variant, bib_yr, year_suffix)
                            if bib not in out.setdefault(key, []):
                                out[key].append(bib)
                        if " " in folded and bib.matched_pattern != "vn_legal_document" and auth_idx == 0:
                            short_key = (folded.split()[-1].lower(), bib_yr, year_suffix)
                            if bib not in out.setdefault(short_key, []):
                                out[short_key].append(bib)
            raw_head_m = re.match(
                r"^([^\(]+?)\s*\(\s*(?:(?:19|20)\d{2}|n\.?\s*d\.?)",
                bib.raw_text or "",
                re.IGNORECASE,
            )
            if raw_head_m:
                raw_head = raw_head_m.group(1).strip().rstrip(".,").strip()
                if _INSTITUTIONAL_AUTHOR_RE.search(raw_head):
                    for h_var in {raw_head.lower(), self._fold_author_key(raw_head)}:
                        inst_key = (h_var, bib_yr, year_suffix)
                        if bib not in out.setdefault(inst_key, []):
                            out[inst_key].append(bib)
        return out

    def _normalize_last_name(self, raw: str | object) -> str:
        """Extract last name from author data.

        Handles:
            - str "Smith, J." → "Smith"
            - str "De Choudhury, M." → "De Choudhury"
            - str "Smith J." / "Ashwini L. H." → "Smith" / "Ashwini"
            - str "De Choudhury" → "De Choudhury"
            - Author object → .last_name attribute
        """
        # Handle Author object from author_parser.py
        if not isinstance(raw, str):
            return getattr(raw, "last_name", "") or ""

        # String: "Smith, J." → "Smith"
        if "," in raw:
            last = raw.split(",")[0].strip()
        else:
            tokens = raw.split()
            if not tokens:
                return ""
            # Strip trailing single-letter initials ("Smith J.", "Ashwini L. H.")
            while len(tokens) >= 2 and len(tokens[-1].rstrip(".")) == 1 and tokens[-1][0].isupper():
                tokens = tokens[:-1]
            if len(tokens) >= 2 and len(tokens[0].rstrip(".")) == 1 and tokens[0][0].isupper():
                # "J. Smith" → "Smith"
                non_init = [t for t in tokens if len(t.rstrip(".")) > 1]
                last = " ".join(non_init) if non_init else tokens[-1]
            else:
                last = " ".join(tokens)
        return last.strip()

    # -- extractors --

    def _extract_doi(self, text: str | None) -> str | None:
        """Trích và chuẩn hóa DOI từ raw text."""
        if not text:
            return None
        raw_doi = extract_doi(unicodedata.normalize("NFKC", str(text)))
        if not raw_doi:
            return None
        raw_doi = re.split(r'["\u201d]', raw_doi, maxsplit=1)[0].rstrip("' \u2019")
        norm = normalize_doi(raw_doi)
        if norm and _DOI_KEY_RE.match(norm):
            return norm
        return None

    def _extract_numeric_targets(
        self,
        text: str,
        *,
        allow_parenthetical: bool = False,
    ) -> list[tuple[int, str | None]]:
        """Extract ``(numeric_index, sub_index)`` targets from bracketed, superscript, or parenthetical callouts."""
        if not text:
            return []

        bracket_range_m = re.search(
            r"\[\s*(\d+)([a-z]?)\s*\]\s*[-–—−]\s*\[\s*(\d+)([a-z]?)\s*\]",
            text,
        )
        if bracket_range_m:
            n1, s1 = int(bracket_range_m.group(1)), bracket_range_m.group(2).lower()
            n2, s2 = int(bracket_range_m.group(3)), bracket_range_m.group(4).lower()
            if s1 and s2 and n1 == n2 and ord(s1) <= ord(s2) and (ord(s2) - ord(s1)) <= 25:
                return [(n1, chr(c)) for c in range(ord(s1), ord(s2) + 1)]
            if not s1 and not s2:
                if n1 <= n2 and (n2 - n1) <= 50:
                    return [(n, None) for n in range(n1, n2 + 1)]
                return [(n1, None), (n2, None)]
            return [(n1, s1 or None), (n2, s2 or None)]

        m = _IEEE_NUM_RE.search(text)
        raw_spec = m.group(1) if m else None
        if raw_spec is None:
            sup_m = re.search(
                r"\^(\d+[a-z]?(?:\s*[-–—−,]\s*(?:\d+[a-z]?|[a-z]))*)",
                text,
            )
            if sup_m:
                raw_spec = sup_m.group(1)
        if raw_spec is None and allow_parenthetical:
            paren_comp_m = _PAREN_COMPOSITE_NUM_RE.search(text)
            if paren_comp_m:
                raw_spec = paren_comp_m.group(1)
            else:
                paren_int_m = re.fullmatch(
                    r"\(\s*(\d+(?:\s*[-–—−,]\s*\d+)*)\s*\)",
                    text.strip(),
                )
                if paren_int_m:
                    raw_spec = paren_int_m.group(1)
                elif re.fullmatch(r"\d+[a-z]?", text.strip()):
                    raw_spec = text.strip()

        if not raw_spec:
            return []

        targets: list[tuple[int, str | None]] = []
        last_num: int | None = None
        for raw_tok in re.split(r"\s*,\s*", raw_spec.strip()):
            tok = raw_tok.strip()
            if not tok:
                continue

            sub_rng_m = re.match(r"^(\d+)([a-z])\s*[-–—−]\s*(?:(\d+))?([a-z])$", tok)
            if sub_rng_m:
                n1 = int(sub_rng_m.group(1))
                n2 = int(sub_rng_m.group(3)) if sub_rng_m.group(3) else n1
                s1, s2 = sub_rng_m.group(2).lower(), sub_rng_m.group(4).lower()
                last_num = n2
                if n1 == n2 and ord(s1) <= ord(s2) and (ord(s2) - ord(s1)) <= 25:
                    for ch_ord in range(ord(s1), ord(s2) + 1):
                        targets.append((n1, chr(ch_ord)))
                else:
                    targets.append((n1, s1))
                    targets.append((n2, s2))
                continue

            bare_rng_m = re.match(r"^([a-z])\s*[-–—−]\s*([a-z])$", tok)
            if bare_rng_m and last_num is not None:
                s1, s2 = bare_rng_m.group(1).lower(), bare_rng_m.group(2).lower()
                if ord(s1) <= ord(s2) and (ord(s2) - ord(s1)) <= 25:
                    for ch_ord in range(ord(s1), ord(s2) + 1):
                        targets.append((last_num, chr(ch_ord)))
                continue

            int_rng_m = re.match(r"^(\d+)\s*[-–—−]\s*(\d+)$", tok)
            if int_rng_m:
                start, end = int(int_rng_m.group(1)), int(int_rng_m.group(2))
                last_num = end
                if start <= end and (end - start) <= 50:
                    for num in range(start, end + 1):
                        targets.append((num, None))
                else:
                    targets.append((start, None))
                    targets.append((end, None))
                continue

            single_m = re.match(r"^(\d+)([a-z]?)$", tok)
            if single_m:
                num = int(single_m.group(1))
                sub = single_m.group(2).lower() or None
                last_num = num
                targets.append((num, sub))
                continue

            bare_sub_m = re.match(r"^([a-z])$", tok)
            if bare_sub_m and last_num is not None:
                targets.append((last_num, bare_sub_m.group(1).lower()))

        return targets

    def _extract_numeric_indices(self, text: str) -> list[int]:
        """Trích numeric indices từ [N], [N, M], [N-M], [N]-[M], hoặc superscript ^N, ^N-M."""
        return [num for num, _ in self._extract_numeric_targets(text)]

    def _clean_intext_author(self, raw_author: str) -> str:
        """Strip et al. / caption prefixes / bracketed acronyms / 2nd+ authors."""
        # Strip bracketed acronym definitions like "[NIMH]", "[SAMHSA]" and surrounding quotes/parens
        cleaned = re.sub(r"\s*\[[^\]]+\]", "", raw_author).strip(" \t()[]\"'\u201c\u201d\u2018\u2019,")
        # Strip leading figure/table caption or discourse prefixes ("Adapted from ", "for example in ", "see ", "Only ", "Both ")
        cleaned = re.sub(
            r"^(?:.*?\b(?:for\s+example\s+in|such\s+as\s+in|adapted\s+from|reprinted\s+from|modified\s+from|data\s+from|derived\s+from|based\s+on|source\s*:|see\s+also|see|e\.g\.,?|i\.e\.,?|cf\.?|(?:as\s+)?(?:cited|quoted)\s+in|dẫn\s+(?:lại\s+)?(?:theo|từ)|trích\s+(?:dẫn\s+)?(?:trong|từ|theo))\s+|(?:only|both|either|neither)\s+)",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip(" \t()[]\"'\u201c\u201d\u2018\u2019,")
        author_stripped = re.sub(
            r",?\s*(?:et\s+a?l\.?|and\s+others?|và\s+cộng\s+sự|và\s+cs\.?|và\s+ctv\.?|và\s+cộng\s+tác\s+viên)\s*$",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip().rstrip(",").strip(" \t\"'\u201c\u201d\u2018\u2019")
        author_stripped = re.sub(r"(?:'s|\u2019s)\b", "", author_stripped).strip()

        if _INSTITUTIONAL_AUTHOR_RE.search(author_stripped) or ":" in author_stripped:
            return author_stripped.strip(" .,")

        # Multi-author in-text: "Zhang và Hanks", "Carr & Kemmis", "Simon, Smith & West", "Al-Maroof& Al-Emran", "Godes&Mayzlin"
        # Split on " và ", " and ", " & ", "&" before Capital+lower surname, or comma followed by another surname (2+ letters)
        multi_parts = re.split(
            r"\s*,\s*(?:và|and|&)\s*|\s+(?:và|and|&)\s+|\s*&\s*(?=[A-ZÀ-Ý][a-zà-ÿ])|,\s*(?=[A-Za-zÀ-ỹ]{2,})",
            author_stripped,
            flags=re.IGNORECASE,
        )
        if multi_parts and multi_parts[0].strip():
            author_stripped = multi_parts[0].strip()

        return self._normalize_last_name(author_stripped)

    @staticmethod
    def _parse_year_token(year_raw: str) -> tuple[str, str | None]:
        """Normalize year token ('2020a' -> ('2020', 'a'), 'n.d.-a' -> ('n.d.', 'a'))."""
        yr = re.sub(r"\s+", "", year_raw.strip().lower())
        nd_m = re.match(r"^n\.?d\.?(?:-([a-z]))?$", yr)
        if nd_m:
            return "n.d.", nd_m.group(1)
        if len(yr) == 5 and yr[:4].isdigit() and "a" <= yr[4] <= "z":
            return yr[:4], yr[4]
        return yr[:4] if len(yr) >= 4 and yr[:4].isdigit() else yr, None

    def _extract_author_year(self, text: str) -> tuple[str | None, str | None, str | None]:
        """Trích (author, year, year_suffix) từ APA-style (Author, Year) hoặc (Author, n.d.)."""
        # Normalize newlines to spaces and strip LaTeX spacing accents to handle PDF extraction artifacts
        text_normalized = re.sub(
            r"[\u00b4\u00a8\u02c6\u02dc\u02c7\u02d8\u02d9\u02dd](?=[A-Za-z])",
            "",
            text.replace("\n", " ").replace("\r", " "),
        )

        # Try standard APA format: (Author, Year) or (Author et al., Year)
        m = _APA_YEAR_RE.search(text_normalized)
        if m:
            raw_author = m.group(1).strip()
            year_raw = m.group(2).strip()
            # If raw_author contains a secondary citation ("Smith, 2005, dẫn theo Tran"),
            # strip everything up to the secondary citation keyword or take primary author.
            if re.search(r"\b(?:19|20)\d{2}\b", raw_author):
                raw_author = re.split(r",\s*(?:19|20)\d{2}", raw_author)[0].strip()
            year, year_suffix = self._parse_year_token(year_raw)
            normalized = self._clean_intext_author(raw_author)
            return normalized, year, year_suffix

        # Try "Author et al. / và cộng sự (Year)" format (no parens around author)
        m2 = _APA_ETAL_YEAR_RE.search(text_normalized)
        if m2:
            raw_author = m2.group(1).strip()
            year_raw = (m2.group(2) or m2.group(3) or "").strip()
            year, year_suffix = self._parse_year_token(year_raw)
            normalized = self._clean_intext_author(raw_author)
            return normalized, year, year_suffix

        m3 = _NARRATIVE_YEAR_RE.search(text_normalized)
        if m3:
            raw_author = m3.group(1).strip()
            year, year_suffix = self._parse_year_token(m3.group(2))
            return self._clean_intext_author(raw_author), year, year_suffix

        return None, None, None

    def _title_similarity(self, a: str, b: str) -> float:
        """Normalized title similarity (0.0–1.0) dùng character overlap."""
        if not a or not b:
            return 0.0
        a_words = set(a.split())
        b_words = set(b.split())
        if not a_words or not b_words:
            return 0.0
        # Jaccard similarity
        intersection = len(a_words & b_words)
        union = len(a_words | b_words)
        return intersection / union if union > 0 else 0.0
