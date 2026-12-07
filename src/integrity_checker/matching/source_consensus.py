"""Source consensus analysis — v1.2 §2.5 (task #31).

Mục đích: Đếm số nguồn độc lập trả về cùng DOI/title-author-year, để rule
`R-CONSENSUS-FULL` (v1.2 §2.6) có input đáng tin.

Hiện trạng (task #31 trước):
    - ``SourceResult.consensus_count()`` chỉ count unique fingerprints
      (group by DOI/title) — không tách riêng số nguồn độc lập.

Cải tiến:
    - Tính 3 metrics:
        - ``independent_source_count``: số nguồn distinct (crossref, openalex, s2, arxiv)
          trả về candidate cùng DOI/title.
        - ``fingerprint_groups``: dict[fingerprint → list[source_name]].
        - ``strongest_consensus``: (source_count, fingerprint) lớn nhất.
    - Dùng để rule: VERIFIED khi ≥2 nguồn distinct đồng thuận cùng DOI.

v1.2 §2.5 — Sprint 2.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.retrieval.normalization import (
    author_match_score,
    title_similarity,
    title_tokens,
)

_SAME_DOI_TITLE_MIN_SIMILARITY = 0.35
_MAIN_TITLE_SPLIT_RE = re.compile(r"\s*(?::|\s+[-–—]\s+)\s*")
_BILINGUAL_TITLE_SPLIT_RE = re.compile(r"\s+(?:/|\||=)\s+")
_BRACKETED_TRANSLATION_RE = re.compile(r"\[([^\[\]]{6,})\]")
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0370-\u03ff\u0400-\u052f\u0590-\u06ff\u0900-\u097f\u0e00-\u0e7f"
    r"\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]"
)
_LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
_VN_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
    re.IGNORECASE,
)


def _fold_ascii(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _sym_title_similarity(a: str, b: str) -> float:
    base = max(title_similarity(a, b), title_similarity(b, a))
    if base >= _SAME_DOI_TITLE_MIN_SIMILARITY:
        return base
    folded_a = _fold_ascii(a)
    folded_b = _fold_ascii(b)
    if folded_a != a or folded_b != b:
        base = max(
            base,
            title_similarity(folded_a, folded_b),
            title_similarity(folded_b, folded_a),
        )
    return base


def _extract_main_title(title: str) -> str | None:
    parts = _MAIN_TITLE_SPLIT_RE.split(title.strip(), maxsplit=1)
    if len(parts) < 2:
        return None
    head = parts[0].strip()
    return head or None


def _extract_bilingual_segments(title: str) -> list[str]:
    segments: list[str] = []
    if _BILINGUAL_TITLE_SPLIT_RE.search(title):
        for seg in _BILINGUAL_TITLE_SPLIT_RE.split(title):
            cleaned = seg.strip()
            if len(title_tokens(cleaned)) >= 2:
                segments.append(cleaned)
    for m in _BRACKETED_TRANSLATION_RE.finditer(title):
        inner = m.group(1).strip()
        if len(title_tokens(inner)) >= 2:
            segments.append(inner)
        outer = _BRACKETED_TRANSLATION_RE.sub(" ", title).strip()
        if len(title_tokens(outer)) >= 2:
            segments.append(outer)
    return segments


def _is_cross_script_pair(t1: str, t2: str) -> bool:
    def _is_predominantly_non_latin(text: str) -> bool:
        non_latin = len(_NON_LATIN_SCRIPT_RE.findall(text))
        latin = len(_LATIN_LETTER_RE.findall(text))
        return non_latin >= 3 and non_latin > latin

    def _is_predominantly_latin(text: str) -> bool:
        non_latin = len(_NON_LATIN_SCRIPT_RE.findall(text))
        latin = len(_LATIN_LETTER_RE.findall(text))
        return latin >= 4 and non_latin == 0

    return (
        (_is_predominantly_non_latin(t1) and _is_predominantly_latin(t2))
        or (_is_predominantly_latin(t1) and _is_predominantly_non_latin(t2))
    )


def _titles_agree_for_same_doi(c1: SourceCandidate, c2: SourceCandidate) -> bool:
    """Return True unless both same-DOI candidates carry contradicting titles."""
    t1 = (c1.title or "").strip()
    t2 = (c2.title or "").strip()
    if not t1 or not t2:
        return True

    if _sym_title_similarity(t1, t2) >= _SAME_DOI_TITLE_MIN_SIMILARITY:
        return True

    # Subtitle variation: compare full shorter title against the main title before ':' / ' - '
    t1_toks = title_tokens(t1)
    t2_toks = title_tokens(t2)
    min_tok_count = min(len(t1_toks), len(t2_toks))
    main1 = _extract_main_title(t1)
    main2 = _extract_main_title(t2)
    for full_t, main_t in ((t1, main2), (t2, main1)):
        if not main_t:
            continue
        m_toks = title_tokens(main_t)
        if len(m_toks) >= 2 or (min_tok_count == 1 and len(m_toks) == 1 and len(m_toks[0]) >= 3):
            if _sym_title_similarity(full_t, main_t) >= 0.50:
                return True

    # Bilingual dual-title records (e.g. "Original Title / English Translation" or "... [English]")
    for full_t, other_t in ((t1, t2), (t2, t1)):
        for seg in _extract_bilingual_segments(other_t):
            if _sym_title_similarity(full_t, seg) >= _SAME_DOI_TITLE_MIN_SIMILARITY:
                return True

    # Cross-lingual Vietnamese <-> English concept bridge for same-DOI translations
    if bool(_VN_DIACRITIC_RE.search(t1)) != bool(_VN_DIACRITIC_RE.search(t2)):
        try:
            from integrity_checker.matching.vn_en_academic_bridge import (
                compute_cross_lingual_concept_overlap,
            )

            xl_score = max(
                compute_cross_lingual_concept_overlap(t1, t2)[0],
                compute_cross_lingual_concept_overlap(t2, t1)[0],
            )
            if xl_score >= 0.50:
                return True
        except Exception:  # noqa: BLE001
            pass

    # Cross-script translated title for the same DOI with corroborated authors
    if (
        _is_cross_script_pair(t1, t2)
        and c1.authors
        and c2.authors
        and author_match_score(c1.authors, c2.authors) >= 0.50
    ):
        return True

    return False


@dataclass
class ConsensusBreakdown:
    """Output chi tiết của analyze_consensus()."""

    independent_source_count: int = 0
    unique_fingerprints: int = 0
    fingerprint_groups: dict[str, list[str]] = field(default_factory=dict)
    strongest_consensus: tuple[int, str] = (0, "")
    total_candidates: int = 0
    found_candidates: int = 0

    @property
    def has_strong_consensus(self) -> bool:
        """True nếu có ≥2 nguồn độc lập đồng thuận."""
        return self.independent_source_count >= 2


def analyze_consensus(source: SourceResult) -> ConsensusBreakdown:
    """Phân tích consensus từ SourceResult.

    Args:
        source: SourceResult từ RetrievalOrchestrator.

    Returns:
        ConsensusBreakdown với independent_source_count, fingerprint_groups,
        strongest_consensus.

    Example:
        >>> candidates = [
        ...     SourceCandidate(source_name='crossref', doi='10.x/abc', found=True),
        ...     SourceCandidate(source_name='openalex', doi='10.x/abc', found=True),
        ... ]
        >>> breakdown = analyze_consensus(SourceResult('raw', candidates=candidates))
        >>> breakdown.independent_source_count
        2
    """
    fingerprint_groups: dict[str, list[str]] = {}
    group_members: dict[str, list[SourceCandidate]] = {}
    doi_fp_buckets: dict[str, list[str]] = {}
    total = len(source.candidates)
    found = 0

    for c in source.candidates:
        if not c.found:
            continue
        if not (c.doi or c.title):
            continue  # nothing to fingerprint
        found += 1
        base_fp = c.fingerprint()
        target_fp = base_fp

        if base_fp.startswith("doi:"):
            existing_keys = doi_fp_buckets.get(base_fp, [])
            matched_key: str | None = None
            for bucket_key in existing_keys:
                titled_members = [
                    m for m in group_members[bucket_key] if m.title and m.title.strip()
                ]
                if not titled_members or all(
                    _titles_agree_for_same_doi(c, member) for member in titled_members
                ):
                    matched_key = bucket_key
                    break

            if matched_key is not None:
                target_fp = matched_key
            elif not existing_keys:
                target_fp = base_fp
                doi_fp_buckets[base_fp] = [target_fp]
            else:
                t_fp = SourceResult._normalize_title_key(c.title) or f"cand{found}"
                target_fp = f"{base_fp}#{t_fp}"
                suffix = 2
                while target_fp in fingerprint_groups:
                    target_fp = f"{base_fp}#{t_fp}_{suffix}"
                    suffix += 1
                doi_fp_buckets[base_fp].append(target_fp)

        if target_fp not in fingerprint_groups:
            fingerprint_groups[target_fp] = []
            group_members[target_fp] = []
        group_members[target_fp].append(c)

        if c.source_name and c.source_name not in fingerprint_groups[target_fp]:
            fingerprint_groups[target_fp].append(c.source_name)
        agreed_sources = getattr(c, "_agreed_sources", None)
        if isinstance(agreed_sources, list):
            for agreed_src in agreed_sources:
                src_str = str(agreed_src or "").strip()
                if src_str and src_str not in fingerprint_groups[target_fp]:
                    fingerprint_groups[target_fp].append(src_str)

    # When RetrievalOrchestrator deduplicated agreeing candidates into a single
    # fingerprint while recording multiple sources_succeeded, preserve those sources
    # unless the surviving candidate explicitly tracks its verified _agreed_sources.
    if len(fingerprint_groups) == 1 and source.sources_succeeded:
        only_fp = next(iter(fingerprint_groups))
        only_members = group_members[only_fp]
        has_explicit_agreed = any(
            isinstance(getattr(m, "_agreed_sources", None), list)
            and bool(getattr(m, "_agreed_sources", None))
            for m in only_members
        )
        if not has_explicit_agreed:
            for src_name in source.sources_succeeded:
                if src_name not in fingerprint_groups[only_fp]:
                    fingerprint_groups[only_fp].append(src_name)

    # Strongest consensus: fingerprint with most distinct sources
    strongest: tuple[int, str] = (0, "")
    for fp, sources in fingerprint_groups.items():
        if len(sources) > strongest[0]:
            strongest = (len(sources), fp)

    # Independent source count: distinct sources in the strongest consensus group
    independent_count = strongest[0]

    return ConsensusBreakdown(
        independent_source_count=independent_count,
        unique_fingerprints=len(fingerprint_groups),
        fingerprint_groups=fingerprint_groups,
        strongest_consensus=strongest,
        total_candidates=total,
        found_candidates=found,
    )


def best_consensus_score(source: SourceResult) -> int:
    """Trả về ``independent_source_count`` cho fingerprint mạnh nhất.

    Shortcut để tích hợp vào rules không cần full breakdown.
    """
    return analyze_consensus(source).independent_source_count


def get_all_unique_sources(source: SourceResult) -> set[str]:
    """Trả về set tất cả source names có found candidate."""
    return {
        c.source_name
        for c in source.candidates
        if c.found and c.source_name
    }
