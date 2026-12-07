"""FeatureCalculator -- gộp fuzzy + semantic + author/year/DOI thành MatchFeatures.

v1.3: Bổ sung content alignment features cho Neural layer.
"""

from __future__ import annotations

import re
from collections import Counter

from integrity_checker.matching.author_matcher import _has_et_al_indicator, author_match_score
from integrity_checker.matching.fuzzy import FuzzyMatcher, _fold_diacritics
from integrity_checker.matching.semantic import (
    _DIRECT_REFUTATION_RE,
    _EXPLICIT_CONTRADICTION_NEGATION_RE,
    SemanticMatcher,
)
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import MatchFeatures
from integrity_checker.retrieval.normalization import normalize_doi


class FeatureCalculator:
    """Tính vector features giữa Citation và SourceCandidate tốt nhất.

    v1.2 task #29: Author matching dùng ``author_matcher`` (diacritics-fold +
    particle strip + last-name canonical). Trước đó dùng naive lowercase
    (sẽ fail cho "Nguyễn" vs "Nguyen" / "van der Berg" / "Smith J. K.").

    2026-09-15: SemanticMatcher uses singleton pattern to avoid reloading
    the ML model on each instantiation (~5s speedup per pipeline run).

    v1.3: Bổ sung content alignment check -- so sánh citation context
    với source metadata bằng Neural embeddings.
    """

    def __init__(
        self,
        fuzzy: FuzzyMatcher | None = None,
        semantic: SemanticMatcher | None = None,
        enable_content_alignment: bool = True,
    ) -> None:
        self.fuzzy = fuzzy or FuzzyMatcher()
        self.semantic = semantic or SemanticMatcher.get_instance()
        self.enable_content_alignment = enable_content_alignment

    def prewarm_batch(
        self,
        items: list[tuple[Citation, SourceResult, str | None]],
    ) -> None:
        """Batch-encode all unique title, abstract, and context strings across all citations in one pass."""
        if not items or not hasattr(self.semantic, "prewarm_texts"):
            return
        texts_to_warm: list[str] = []
        collect_fn = getattr(self.semantic, "collect_alignment_texts", None)
        for citation, source, citation_context in items:
            c_primary, c_alts = self._strip_medium_tags_and_extract_alt_titles(
                citation.title or citation.raw_text or ""
            )
            if c_primary:
                texts_to_warm.append(c_primary)
            texts_to_warm.extend(c_alts)
            for cand in (source.candidates or []):
                if not cand.found:
                    continue
                cand_primary, cand_alts = self._strip_medium_tags_and_extract_alt_titles(
                    cand.title or ""
                )
                if cand_primary:
                    texts_to_warm.append(cand_primary)
                texts_to_warm.extend(cand_alts)
                if self.enable_content_alignment and callable(collect_fn) and citation_context:
                    texts_to_warm.extend(
                        collect_fn(
                            cited_context=citation_context,
                            source_title=cand.title or "",
                            source_abstract=getattr(cand, "abstract", None),
                            citation_marker=citation.raw_in_text_citation,
                        )
                    )
                    occ_contexts = getattr(citation, "_occurrence_contexts", None)
                    if isinstance(occ_contexts, list):
                        for occ in occ_contexts[:8]:
                            if not isinstance(occ, dict):
                                continue
                            occ_ctx = str(occ.get("context") or "").strip()
                            if occ_ctx:
                                texts_to_warm.extend(
                                    collect_fn(
                                        cited_context=occ_ctx,
                                        source_title=cand.title or "",
                                        source_abstract=getattr(cand, "abstract", None),
                                        citation_marker=str(occ.get("raw") or "").strip() or None,
                                    )
                                )
        if texts_to_warm:
            self.semantic.prewarm_texts(texts_to_warm)

    def compute(
        self,
        citation: Citation,
        source: SourceResult,
        citation_context: str | None = None,
    ) -> MatchFeatures:
        """Tính features dựa trên candidate tốt nhất (highest confidence).

        Args:
            citation: Citation từ PDF extraction
            source: SourceResult từ retrieval
            citation_context: Optional context xung quanh citation (cho content alignment)
        """
        # Author Jaccard -- upgraded to author_matcher (task #29)
        # Fallback: if citation.authors is empty, try to extract from raw_text
        cited_authors = list(citation.authors or [])
        if not cited_authors and citation.raw_text:
            # Try to extract first author from raw text like "(Peters et al., 2018)"
            # Skip when raw_text starts directly with citation.title (title-first / authorless entry)
            raw = citation.raw_text or ""
            raw = re.sub(r'[\r\n]+', ' ', raw)  # Handle line breaks
            raw_no_idx = re.sub(r"^\s*(?:\[\s*\d+\s*\]\.?|\d{1,3}\s*[\.\)])\s*", "", raw).strip()
            t_prefix = (citation.title or "").strip().lower()[:15]
            is_title_first = bool(t_prefix and len(t_prefix) >= 6 and raw_no_idx.lower().startswith(t_prefix))
            if not is_title_first:
                from integrity_checker.extraction.patterns.utils import (
                    _ALPHA_LATIN_VN,
                    _UPPER_LATIN_VN,
                )

                match = re.search(
                    rf"^[\(\s]*({_UPPER_LATIN_VN}(?:{_ALPHA_LATIN_VN}|['\u2019-])+)",
                    raw,
                )
                if match:
                    extracted_author = match.group(1)
                    cited_authors = [extracted_author]

        repaired_doi_raw = getattr(source, "repaired_doi", None)
        repaired_doi = (
            repaired_doi_raw.strip()
            if isinstance(repaired_doi_raw, str) and repaired_doi_raw.strip()
            else None
        )
        cit_lbr_raw = getattr(citation, "doi_linebreak_repaired", False)
        cit_lbr = bool(cit_lbr_raw) if isinstance(cit_lbr_raw, (bool, int)) else False
        doi_linebreak_repaired = bool(cit_lbr or repaired_doi)
        cit_raw_doi = getattr(citation, "raw_extracted_doi", None)
        src_raw_doi = getattr(source, "raw_extracted_doi", None)
        raw_extracted_doi = (
            cit_raw_doi.strip()
            if isinstance(cit_raw_doi, str) and cit_raw_doi.strip()
            else (
                src_raw_doi.strip()
                if isinstance(src_raw_doi, str) and src_raw_doi.strip()
                else None
            )
        )

        best = self._select_best_candidate(citation, source, cited_authors)
        if best is None:
            html_sem = 0.0
            html_meta = getattr(source, "html_meta", None)
            if html_meta is not None:
                from integrity_checker.logic.rules import SymbolicRules
                from integrity_checker.retrieval.html_meta_verifier import (
                    compute_html_meta_semantic_similarity,
                )

                eff_url_title = SymbolicRules._extract_cited_title_for_url_check(
                    citation.title,
                    citation.raw_text or getattr(source, "citation_raw", None),
                )
                html_sem = compute_html_meta_semantic_similarity(
                    eff_url_title,
                    html_meta,
                    self.semantic,
                )
            return MatchFeatures(
                source_consensus=source.consensus_count(),
                title_sim_semantic=html_sem,
                doi_linebreak_repaired=doi_linebreak_repaired,
                raw_extracted_doi=raw_extracted_doi,
            )

        # Cross-candidate metadata fusion: enrich missing fields on `best` from consensus candidates
        best = self._fuse_consensus_metadata(best, source, cited_authors=cited_authors)

        # Title sim
        c_title = (citation.title or citation.raw_text).lower().strip()
        cand_title = (best.title or "").lower().strip()

        # FIX v1.11: Improved title matching for partial matches
        fuzzy_sim = self._compute_title_similarity(
            c_title, cand_title, is_raw_fallback=not bool(citation.title)
        )
        c_primary, c_alts = self._strip_medium_tags_and_extract_alt_titles(citation.title or citation.raw_text)
        cand_primary, cand_alts = self._strip_medium_tags_and_extract_alt_titles(best.title or "")
        semantic_sim = self.semantic.similarity(c_primary, cand_primary)
        for alt_c in c_alts:
            semantic_sim = max(semantic_sim, self.semantic.similarity(alt_c, cand_primary))
        for alt_cand in cand_alts:
            semantic_sim = max(semantic_sim, self.semantic.similarity(c_primary, alt_cand))

        cross_lingual_title_detected = False
        cross_lingual_title_sim = 0.0
        title_bridged_concepts: list[str] = []
        if fuzzy_sim < 0.65 and self.semantic is not None and hasattr(self.semantic, "cross_lingual_title_similarity"):
            xl_t_raw = self.semantic.cross_lingual_title_similarity(
                c_primary, cand_primary
            )
            if isinstance(xl_t_raw, tuple):
                is_xl_t = bool(xl_t_raw[0]) if len(xl_t_raw) >= 1 else False
                xl_t_sim = float(xl_t_raw[1] or 0.0) if len(xl_t_raw) >= 2 else 0.0
                xl_t_concepts = list(xl_t_raw[2] or []) if len(xl_t_raw) >= 3 else []
            elif isinstance(xl_t_raw, (int, float)):
                from integrity_checker.matching.vn_en_academic_bridge import is_vietnamese_text

                is_xl_t = bool(
                    c_primary
                    and cand_primary
                    and is_vietnamese_text(c_primary) != is_vietnamese_text(cand_primary)
                )
                xl_t_sim = float(xl_t_raw)
                xl_t_concepts = []
            else:
                is_xl_t, xl_t_sim, xl_t_concepts = False, 0.0, []
            if is_xl_t and xl_t_sim >= 0.55:
                cross_lingual_title_detected = True
                cross_lingual_title_sim = xl_t_sim
                title_bridged_concepts = xl_t_concepts
                # Cap at 0.85 so translated-only titles fall into METADATA_ERROR band [0.60, 0.90)
                semantic_sim = max(semantic_sim, min(0.85, xl_t_sim))

        has_et_al = self._citation_has_et_al(citation, cited_authors)
        author_sim = author_match_score(
            cited_authors,
            list(best.authors or []),
            has_et_al=has_et_al,
        )

        # DOI exact match (normalized + known arXiv/ACL equivalent DOIs + explicit arXiv ID)
        from integrity_checker.retrieval.arxiv_client import ArxivClient

        cit_arxiv_id = ArxivClient.extract_arxiv_id(citation)
        cit_doi_effective = repaired_doi or citation.doi
        if not cit_doi_effective and cit_arxiv_id:
            cit_doi_effective = f"10.48550/arxiv.{cit_arxiv_id}"
        if not cit_doi_effective:
            html_meta_doi = getattr(getattr(source, "html_meta", None), "citation_doi", None)
            if html_meta_doi and fuzzy_sim >= 0.85 and self._doi_matches(html_meta_doi, best.doi):
                cit_doi_effective = str(html_meta_doi)
        doi_match = self._doi_matches(cit_doi_effective, best.doi)

        # Year distance
        year_dist = self._year_distance(citation.year, best.year)
        if year_dist > 1 and fuzzy_sim >= 0.95 and author_sim >= 0.80:
            same_work_dists = [
                self._year_distance(citation.year, c.year)
                for c in source.candidates
                if c.found
                and (not doi_match or self._doi_matches(cit_doi_effective, c.doi))
                and self._compute_title_similarity(
                    c_title,
                    (c.title or "").lower().strip(),
                    is_raw_fallback=not bool(citation.title),
                )
                >= 0.95
            ]
            if same_work_dists:
                year_dist = min(year_dist, min(same_work_dists))
            # Online-First / IEEE Early Access -> Final Print Volume/Issue 2-year gap:
            # When the DOI embeds the Online-First year (e.g. 10.1109/TKDE.2021.3078898 -> .2021.)
            # while the reference cites the final journal volume/issue year 2 years later (e.g. 2023;35(1):770-83).
            if (
                year_dist == 2
                and doi_match
                and best.doi
                and citation.year
                and best.year
                and str(citation.year)[:4].isdigit()
                and str(best.year)[:4].isdigit()
                and int(str(citation.year)[:4]) - int(str(best.year)[:4]) == 2
                and f".{str(best.year)[:4]}." in best.doi.lower()
                and (
                    bool(citation.volume and citation.pages)
                    or bool(
                        re.search(
                            r"\b(?:19|20)\d{2}\s*;\s*\d+\s*\([^)]+\)\s*:\s*\d+|\bvol\.?\s*\d+.*\bpp?\.?\s*\d+",
                            citation.raw_text or "",
                            re.IGNORECASE,
                        )
                    )
                )
            ):
                year_dist = 0

        # FIX Phase 3 (BUG-21): Recognize exact arXiv ID match when candidate returned its
        # published conference/journal DOI alongside external_ids["arxiv"] (or vice versa)
        if not doi_match and cit_arxiv_id:
            cand_arxiv_id = None
            if best.external_ids:
                cand_arxiv_id = best.external_ids.get("arxiv") or best.external_ids.get("ArXiv")
            if not cand_arxiv_id and (best.doi or best.url):
                cand_arxiv_id = ArxivClient.extract_arxiv_id(
                    Citation(raw_text="", doi=best.doi, url=best.url)
                )
            if cand_arxiv_id and cand_arxiv_id.lower() == cit_arxiv_id.lower():
                doi_match = True
        if (
            not doi_match
            and cit_doi_effective
            and best.doi
            and fuzzy_sim >= 0.90
            and author_sim >= 0.70
        ):
            d1_norm = self._normalize_doi_str(cit_doi_effective)
            d2_norm = self._normalize_doi_str(best.doi)
            if d1_norm.startswith("10.48550/arxiv") != d2_norm.startswith("10.48550/arxiv"):
                doi_match = True

        # Venue similarity
        venue_sim = 0.0
        if citation.venue and best.venue:
            from integrity_checker.matching.venue_normalizer import VenueNormalizer

            venue_sim = VenueNormalizer().similarity(citation.venue, best.venue)

        # Content alignment (NEW v1.3 / v2.1) - Deep Neural Layer
        content_alignment_score = 0.0
        content_alignment_confidence = ""
        content_is_aligned = False
        title_context_sim = 0.0
        abstract_context_sim = 0.0
        best_evidence_sentence = ""
        best_evidence_score = 0.0
        best_cited_sentence = ""
        citation_intent = ""
        stance_label = ""
        cross_lingual_detected = bool(cross_lingual_title_detected)
        bridged_concepts: list[str] = list(title_bridged_concepts)
        context_source = str(getattr(citation, "_context_source", "") or "")
        occurrence_alignments: list[dict] = []

        effective_ctx = (
            citation_context
            if citation_context is not None
            else getattr(citation, "context", None)
        )
        if self.enable_content_alignment and effective_ctx:
            citation_context = effective_ctx
            # Resolve abstract across all agreeing candidates if best.abstract is missing
            resolved_abstract = getattr(best, "abstract", None)
            if not resolved_abstract:
                for cand in source.candidates:
                    cand_abs = getattr(cand, "abstract", None)
                    if cand.found and cand_abs:
                        cand_t = (cand.title or "").lower().strip()
                        if (
                            self._doi_matches(best.doi, cand.doi)
                            or self._compute_title_similarity(cand_title, cand_t) >= 0.80
                        ):
                            resolved_abstract = cand_abs
                            best.abstract = cand_abs
                            break

            occ_contexts = getattr(citation, "_occurrence_contexts", None)
            inferred_marker = citation.raw_in_text_citation
            if (
                not inferred_marker
                and isinstance(occ_contexts, list)
                and len(occ_contexts) >= 1
                and isinstance(occ_contexts[0], dict)
            ):
                inferred_marker = str(occ_contexts[0].get("raw") or "").strip() or None
            if not inferred_marker and citation.authors and citation.year:
                a0 = citation.authors[0]
                first_surname = (
                    getattr(a0, "last_name", None)
                    or getattr(a0, "family", None)
                    or str(a0).split(",")[0].split()[0].strip()
                )
                if first_surname:
                    inferred_marker = f"({first_surname}, {citation.year})"
            alignment_result = self.semantic.check_content_alignment(
                cited_context=citation_context,
                source_title=best.title or "",
                source_abstract=resolved_abstract,
                citation_marker=inferred_marker,
            )
            content_alignment_score = alignment_result.similarity
            content_alignment_confidence = alignment_result.confidence
            content_is_aligned = alignment_result.is_aligned
            title_context_sim = getattr(alignment_result, "title_context_sim", 0.0)
            abstract_context_sim = getattr(alignment_result, "abstract_context_sim", 0.0)
            best_evidence_sentence = getattr(alignment_result, "best_evidence_sentence", "")
            best_evidence_score = getattr(alignment_result, "best_evidence_score", 0.0)
            best_cited_sentence = getattr(alignment_result, "best_cited_sentence", "")
            citation_intent = getattr(alignment_result, "citation_intent", "")
            stance_label = getattr(alignment_result, "stance_label", "")
            cross_lingual_detected = bool(
                cross_lingual_detected or getattr(alignment_result, "cross_lingual_detected", False)
            )
            for bc in getattr(alignment_result, "bridged_concepts", None) or []:
                if bc not in bridged_concepts:
                    bridged_concepts.append(bc)

            # Evaluate multi-occurrence neural alignment when reference is cited multiple times
            if (
                isinstance(occ_contexts, list)
                and len(occ_contexts) >= 1
                and hasattr(self.semantic, "check_multi_context_alignment")
            ):
                first_occ = occ_contexts[0] if isinstance(occ_contexts[0], dict) else {}
                first_ctx = str(first_occ.get("context") or "").strip()
                first_matches_primary = bool(first_ctx and first_ctx == (citation_context or "").strip())
                if len(occ_contexts) == 1 and first_matches_primary:
                    occurrence_alignments = [
                        {
                            "page": int(first_occ.get("page") or 0),
                            "marker": str(first_occ.get("raw") or inferred_marker or "").strip(),
                            "focal_sentence": best_cited_sentence or first_ctx,
                            "score": content_alignment_score,
                            "confidence": content_alignment_confidence,
                            "is_aligned": content_is_aligned,
                            "intent": citation_intent,
                            "stance": stance_label,
                            "best_evidence_sentence": best_evidence_sentence,
                            "cross_lingual_detected": bool(getattr(alignment_result, "cross_lingual_detected", False)),
                            "bridged_concepts": list(getattr(alignment_result, "bridged_concepts", None) or []),
                        }
                    ]
                else:
                    try:
                        occurrence_alignments = self.semantic.check_multi_context_alignment(
                            occ_contexts,
                            source_title=best.title or "",
                            source_abstract=resolved_abstract,
                            first_occurrence_result=alignment_result if first_matches_primary else None,
                        )
                    except TypeError:
                        occurrence_alignments = self.semantic.check_multi_context_alignment(
                            occ_contexts,
                            source_title=best.title or "",
                            source_abstract=resolved_abstract,
                        )
                if len(occurrence_alignments) >= 2:
                    if not context_source:
                        context_source = "multi_occurrence"
                    best_occ = max(occurrence_alignments, key=lambda o: float(o.get("score") or 0.0))
                    best_occ_score = float(best_occ.get("score") or 0.0)
                    if best_occ_score > content_alignment_score:
                        content_alignment_score = best_occ_score
                        content_alignment_confidence = str(best_occ.get("confidence") or content_alignment_confidence)
                        content_is_aligned = bool(best_occ.get("is_aligned"))
                        best_cited_sentence = str(best_occ.get("focal_sentence") or best_cited_sentence)
                        citation_intent = str(best_occ.get("intent") or citation_intent)
                        stance_label = str(best_occ.get("stance") or stance_label)
                        if best_occ.get("best_evidence_sentence"):
                            best_evidence_sentence = str(best_occ["best_evidence_sentence"])
                    for occ_item in occurrence_alignments:
                        if occ_item.get("cross_lingual_detected"):
                            cross_lingual_detected = True
                        for bc in occ_item.get("bridged_concepts") or []:
                            if bc not in bridged_concepts:
                                bridged_concepts.append(bc)
                    # Preserve polarity contradiction only if primary occurrence was not strongly supported
                    # or a secondary occurrence contains explicit negation/refutation cues; keep state synced.
                    def _occ_has_explicit_refutation(occ: dict) -> bool:
                        focal_txt = str(occ.get("focal_sentence") or "")
                        return bool(
                            _EXPLICIT_CONTRADICTION_NEGATION_RE.search(focal_txt)
                            or _DIRECT_REFUTATION_RE.search(focal_txt)
                        )

                    def _occ_year_conflicts_with_ref(occ: dict) -> bool:
                        if not citation.year:
                            return False
                        focal_txt = str(occ.get("focal_sentence") or "")
                        num_idx = getattr(citation, "numeric_index", None)
                        if num_idx is None:
                            m_num = re.match(r"^\s*\[(\d+)\]", str(getattr(citation, "raw_text", "") or ""))
                            if m_num:
                                num_idx = int(m_num.group(1))
                        if num_idx is not None and re.search(rf"\[\s*{int(num_idx)}\s*\]", focal_txt):
                            return False
                        callout_yrs = [
                            int(m.group(1) or m.group(2))
                            for m in re.finditer(
                                r"(?:\b[A-Z][A-Za-z'\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z'\-]+|\s+et\s+al\.)?\s*\(((?:19|20)\d{2})[a-z]?\)"
                                r"|\([A-Z][^()\n]{1,65}?,\s*((?:19|20)\d{2})[a-z]?\))",
                                focal_txt,
                            )
                        ]
                        return bool(callout_yrs) and all(abs(y - int(citation.year)) >= 3 for y in callout_yrs)

                    primary_strongly_supported = bool(
                        (best_occ_score >= 0.50 or best_occ.get("is_aligned"))
                        and best_occ.get("stance") == "supported"
                    )
                    if any(
                        o.get("stance") == "contradiction_risk"
                        and float(o.get("score") or 0.0) >= 0.30
                        and not _occ_year_conflicts_with_ref(o)
                        and (not primary_strongly_supported or _occ_has_explicit_refutation(o))
                        for o in occurrence_alignments
                    ):
                        stance_label = "contradiction_risk"
                        content_is_aligned = False
            if not context_source:
                context_source = "in_text_citation"

        cit_doi_for_conflict = repaired_doi or citation.doi
        is_arxiv_vs_pub_doi = bool(
            cit_doi_for_conflict
            and best.doi
            and (
                "10.48550/arxiv" in str(cit_doi_for_conflict).lower()
                or "10.48550/arxiv" in str(best.doi).lower()
            )
            and fuzzy_sim >= 0.85
            and author_sim >= 0.35
        )
        has_doi_conflict_flag = bool(
            cit_doi_for_conflict
            and str(cit_doi_for_conflict).strip()
            and best.doi
            and str(best.doi).strip()
            and not doi_match
            and not is_arxiv_vs_pub_doi
            and (fuzzy_sim >= 0.65 or (fuzzy_sim >= 0.55 and author_sim >= 0.50))
        )

        result_features = MatchFeatures(
            title_sim_fuzzy=fuzzy_sim,
            title_sim_semantic=semantic_sim,
            author_jaccard=author_sim,
            year_distance=year_dist,
            doi_exact_match=doi_match,
            venue_sim=venue_sim,
            source_consensus=source.consensus_count(),
            content_alignment_score=content_alignment_score,
            content_alignment_confidence=content_alignment_confidence,
            content_is_aligned=content_is_aligned,
            title_context_sim=title_context_sim,
            abstract_context_sim=abstract_context_sim,
            best_evidence_sentence=best_evidence_sentence,
            best_evidence_score=best_evidence_score,
            best_cited_sentence=best_cited_sentence,
            citation_intent=citation_intent,
            stance_label=stance_label,
            cross_lingual_detected=cross_lingual_detected,
            bridged_concepts=bridged_concepts,
            cross_lingual_title_detected=cross_lingual_title_detected,
            cross_lingual_title_sim=cross_lingual_title_sim,
            context_source=context_source,
            occurrence_alignments=occurrence_alignments,
            doi_linebreak_repaired=doi_linebreak_repaired,
            raw_extracted_doi=raw_extracted_doi,
        )
        result_features.has_doi_conflict = has_doi_conflict_flag  # type: ignore[attr-defined]
        return result_features

    @staticmethod
    def _year_distance(y1: str | int | None, y2: str | int | None) -> int:
        if not y1 or not y2:
            return 999
        m1 = re.search(r"\d{4}", str(y1))
        m2 = re.search(r"\d{4}", str(y2))
        if not m1 or not m2:
            return 999
        return abs(int(m1.group(0)) - int(m2.group(0)))

    @staticmethod
    def _normalize_doi_str(doi: str | None) -> str:
        return normalize_doi(doi) or ""

    @classmethod
    def _doi_matches(cls, doi1: str | None, doi2: str | None) -> bool:
        d1 = cls._normalize_doi_str(doi1)
        d2 = cls._normalize_doi_str(doi2)
        if not d1 or not d2:
            return False
        if d1 == d2:
            return True
        # Handle Elsevier/Lancet PII DOIs with parentheses (e.g. 10.1016/s0140-6736(20)31180-6)
        # where regex extraction stopped at the closing parenthesis
        shorter, longer = (d1, d2) if len(d1) <= len(d2) else (d2, d1)
        if "(" in shorter and ")" not in shorter and longer.startswith(shorter + ")"):
            return True
        # Known equivalent canonical DOIs (e.g., BERT NAACL vs arXiv)
        equiv_sets = (
            {"10.18653/v1/n19-1423", "10.48550/arxiv.1810.04805"},
        )
        return any(d1 in eq and d2 in eq for eq in equiv_sets)

    @staticmethod
    def _is_book_review_candidate(cand: SourceCandidate) -> bool:
        doi_l = (cand.doi or "").lower()
        venue_l = (cand.venue or "").lower()
        return (
            doi_l.startswith("10.5860/choice")
            or "choice reviews" in venue_l
            or "book review" in venue_l
        )

    @staticmethod
    def _citation_has_et_al(citation: Citation, cited_authors: list) -> bool:
        if getattr(citation, "_has_et_al_ellipsis", False):
            return True
        if _has_et_al_indicator(cited_authors):
            return True
        if citation.raw_in_text_citation and _has_et_al_indicator(citation.raw_in_text_citation):
            return True
        raw_text = citation.raw_text or ""
        if raw_text:
            author_segment = raw_text
            if citation.title and citation.title in raw_text:
                author_segment = raw_text.split(citation.title, 1)[0]
            else:
                author_segment = raw_text[:160]
            if _has_et_al_indicator(author_segment):
                return True
        return False

    def _select_best_candidate(
        self,
        citation: Citation,
        source: SourceResult,
        cited_authors: list,
    ) -> SourceCandidate | None:
        """Select the candidate from source.candidates that best matches citation metadata."""
        valid = [c for c in source.candidates if c.found]
        if not valid:
            return None
        if len(valid) == 1:
            return valid[0]

        from integrity_checker.matching.vn_en_academic_bridge import (
            compute_cross_lingual_concept_overlap,
            is_vietnamese_text,
        )

        c_title = (citation.title or citation.raw_text or "").lower().strip()
        c_primary, _ = self._strip_medium_tags_and_extract_alt_titles(
            citation.title or citation.raw_text or ""
        )
        is_raw = not bool(citation.title)
        repaired_doi_raw = getattr(source, "repaired_doi", None)
        effective_cit_doi = (
            repaired_doi_raw.strip()
            if isinstance(repaired_doi_raw, str) and repaired_doi_raw.strip()
            else citation.doi
        )
        cit_is_choice = (
            "10.5860/choice" in (effective_cit_doi or "").lower()
            or "choice reviews" in (citation.venue or "").lower()
        )
        has_et_al = self._citation_has_et_al(citation, cited_authors)

        cit_url_low = (citation.url or "").lower().strip()
        prelim: list[tuple[SourceCandidate, float, float, float, int, str]] = []
        for cand in valid:
            doi_bonus = 2.0 if self._doi_matches(effective_cit_doi, cand.doi) else 0.0
            # Grant canonical identifier bonus when citation explicitly cites a software/model registry URL
            # (PyPI, NPM, GitHub, Hugging Face) and the official registry verified that exact artifact.
            ext_ids = cand.external_ids or {}
            reg_url_bonus = 0.0
            if (
                cit_url_low
                and cand.source_name in {"tech_standard", "huggingface"}
                and str(ext_ids.get("github_subpath_verified") or "").strip().lower() != "false"
            ):
                pkg_slug = str(
                    ext_ids.get("pypi_package")
                    or ext_ids.get("npm_package")
                    or ext_ids.get("github_repo")
                    or ""
                ).strip().lower()
                if (
                    (pkg_slug and (
                        f"pypi.org/project/{pkg_slug}" in cit_url_low
                        or f"npmjs.com/package/{pkg_slug}" in cit_url_low
                        or f"github.com/{pkg_slug}" in cit_url_low
                    ))
                    or (cand.source_name == "huggingface" and "huggingface.co/" in cit_url_low)
                ):
                    reg_url_bonus = 2.0
            cand_title = (cand.title or "").lower().strip()
            cand_primary, _ = self._strip_medium_tags_and_extract_alt_titles(cand.title or "")
            t_sim = self._compute_title_similarity(c_title, cand_title, is_raw_fallback=is_raw)
            a_sim = author_match_score(cited_authors, list(cand.authors or []), has_et_al=has_et_al)
            y_dist = self._year_distance(citation.year, cand.year)
            prelim.append((cand, max(doi_bonus, reg_url_bonus), t_sim, a_sim, y_dist, cand_primary))

        # Colliding DOI-typo disambiguation: when a verified title+author match exists under a different
        # canonical DOI (from DOI-conflict title disambiguation), do not allow an unrelated paper resolved
        # by a typo'd colliding DOI to outrank the actual cited work via its raw DOI bonus.
        has_strong_title_author_alt = any(
            item[1] == 0.0
            and item[2] >= 0.85
            and (not cited_authors or item[3] >= 0.50)
            for item in prelim
        )
        if has_strong_title_author_alt:
            prelim = [
                (
                    cand,
                    0.0
                    if (
                        id_bonus > 0.0
                        and self._doi_matches(effective_cit_doi, cand.doi)
                        and t_sim < 0.45
                        and (bool(cited_authors) and a_sim < 0.25)
                    )
                    else id_bonus,
                    t_sim,
                    a_sim,
                    y_dist,
                    cand_primary,
                )
                for cand, id_bonus, t_sim, a_sim, y_dist, cand_primary in prelim
            ]

        has_strong_monolingual = any(item[2] >= 0.70 for item in prelim)
        has_any_author_match = bool(cited_authors) and any(item[3] >= 0.50 for item in prelim)

        if len(prelim) <= 6:
            onnx_xl_eligible_ids = {id(item[0]) for item in prelim}
        else:
            ranked_for_xl = sorted(
                prelim,
                key=lambda item: (
                    item[1],
                    item[3],
                    1 if item[4] <= 1 else 0,
                    -min(item[4], 999),
                    item[2],
                    item[0].confidence or 0.0,
                ),
                reverse=True,
            )
            onnx_xl_eligible_ids = {id(item[0]) for item in ranked_for_xl[:5]}

        best_cand = prelim[0][0]
        best_score = float("-inf")
        c_is_vn = is_vietnamese_text(c_primary) if c_primary else False

        for cand, doi_bonus, t_sim, a_sim, y_dist, cand_primary in prelim:
            if (
                t_sim < 0.70
                and c_primary
                and cand_primary
                and c_is_vn != is_vietnamese_text(cand_primary)
            ):
                xl_ov, _ = compute_cross_lingual_concept_overlap(c_primary, cand_primary)
                if (not has_strong_monolingual and (not has_any_author_match or a_sim >= 0.35)) and (
                    (a_sim >= 0.60 and y_dist <= 1)
                    or (len(c_primary) >= 12 and len(cand_primary) >= 12 and xl_ov >= 0.50)
                ):
                    t_sim = max(t_sim, xl_ov * 0.85)
                if (
                    xl_ov < 0.50
                    and self.semantic is not None
                    and hasattr(self.semantic, "cross_lingual_title_similarity")
                    and len(c_primary) >= 12
                    and len(cand_primary) >= 12
                    and id(cand) in onnx_xl_eligible_ids
                ):
                    xl_res = self.semantic.cross_lingual_title_similarity(
                        c_primary, cand_primary
                    )
                    if isinstance(xl_res, tuple):
                        onnx_xl_sim = (
                            float(xl_res[1]) if (len(xl_res) >= 2 and xl_res[0]) else 0.0
                        )
                    elif isinstance(xl_res, (int, float)):
                        onnx_xl_sim = float(xl_res)
                    else:
                        onnx_xl_sim = 0.0
                    t_sim = max(t_sim, onnx_xl_sim)

            y_bonus = 0.2 if y_dist <= 1 else 0.0
            review_penalty = (
                -0.5 if (not cit_is_choice and self._is_book_review_candidate(cand)) else 0.0
            )
            score = (
                doi_bonus
                + t_sim * 1.0
                + a_sim * 0.5
                + y_bonus
                + review_penalty
                + (cand.confidence or 0.0) * 0.05
            )
            if score > best_score:
                best_score = score
                best_cand = cand

        best = best_cand
        # Ensure source.best_candidate() and source.candidates[0] (serialized as matched_sources[0] for the UI)
        # point to this exact selected best candidate without mutating best.confidence
        source._selected_best = best  # type: ignore[attr-defined]
        if source.candidates and source.candidates[0] is not best and best in source.candidates:
            source.candidates.remove(best)
            source.candidates.insert(0, best)
        return best

    _MEDIUM_TAG_RE = re.compile(
        r"\s*\[(?:"
        r"online|internet|preprint|computer\s+software|software|data\s*set|dataset|"
        r"audio\s+podcast|podcast|video|film|white\s+paper|working\s+paper|"
        r"master'?s\s+thesis|doctoral\s+dissertation|dissertation|thesis|"
        r"tech\.?\s*rep\.?|technical\s+report|monograph|electronic\s+resource|"
        r"cd-rom|báo\s+cáo|luận\s+văn(?:\s+thạc\s+sĩ)?|luận\s+án(?:\s+tiến\s+sĩ)?|trực\s+tuyến|"
        r"in\s+(?:french|chinese|german|spanish|russian|japanese|korean|vietnamese|"
        r"italian|portuguese|arabic|dutch|polish|turkish|hindi|norwegian|swedish|"
        r"danish|finnish|czech|greek|hebrew|persian|thai|indonesian|malay|"
        r"ukrainian|romanian|hungarian|bulgarian|catalan|latin|english)|"
        r"translated\s+from[^\]]*"
        r")\]",
        re.IGNORECASE,
    )
    _TRANSLATED_BRACKET_RE = re.compile(r"^(?P<main>.+?)\s*\[(?P<alt>[^\]]{4,})\]\s*$")
    _TRANSLATED_PAREN_RE = re.compile(
        r"^(?P<main>.+?)\s*\(\s*(?:bản\s+dịch|dịch|tiếng\s+việt|translated|english\s+title)\s*[:\-–]\s*(?P<alt>[^)]{4,})\)\s*$",
        re.IGNORECASE,
    )
    _PARALLEL_TITLE_EQ_RE = re.compile(r"^(?P<main>[^=]{6,}?)\s+=\s+(?P<alt>[^=]{4,})$")

    @classmethod
    def _strip_medium_tags_and_extract_alt_titles(cls, title: str) -> tuple[str, list[str]]:
        """Strip bracketed medium tags (e.g. [Online], [Computer software]) and extract bracketed/parallel translated titles."""
        if not title:
            return "", []
        cleaned = cls._MEDIUM_TAG_RE.sub("", title).strip()
        alts: list[str] = []
        for pat in (cls._TRANSLATED_BRACKET_RE, cls._TRANSLATED_PAREN_RE, cls._PARALLEL_TITLE_EQ_RE):
            m = pat.match(cleaned)
            if m:
                main_part = m.group("main").strip().rstrip(".,;:")
                alt_part = m.group("alt").strip().rstrip(".,;:")
                if len(main_part) >= 5 and len(alt_part) >= 4:
                    return main_part, [alt_part]
        return cleaned, alts

    def _fuse_consensus_metadata(
        self,
        best: SourceCandidate,
        source: SourceResult,
        cited_authors: list | None = None,
    ) -> SourceCandidate:
        """Fuse missing metadata fields (authors, year, doi, venue, abstract) from agreeing candidates."""
        valid_others = [c for c in source.candidates if c.found and c is not best]
        if not valid_others:
            return best

        best_title = (best.title or "").lower().strip()
        best_is_review = self._is_book_review_candidate(best)
        for cand in valid_others:
            if not best_is_review and self._is_book_review_candidate(cand):
                continue
            same_doi = bool(best.doi and cand.doi and self._doi_matches(best.doi, cand.doi))
            cand_title = (cand.title or "").lower().strip()
            t_sim = self._compute_title_similarity(best_title, cand_title) if (best_title and cand_title) else 0.0
            y_dist = self._year_distance(best.year, cand.year)
            compatible_year = (best.year is None or cand.year is None or y_dist <= 1)
            if not (same_doi or (t_sim >= 0.92 and compatible_year)):
                continue

            authors_agree = (
                not best.authors
                or not cand.authors
                or author_match_score(list(best.authors), list(cand.authors)) >= 0.50
            )
            if not best.authors and cand.authors and compatible_year:
                best.authors = list(cand.authors)
            elif (
                best.authors
                and cand.authors
                and len(best.authors) < len(cand.authors)
                and compatible_year
                and authors_agree
            ):
                if not cited_authors or (
                    author_match_score(cited_authors, list(cand.authors))
                    >= author_match_score(cited_authors, list(best.authors))
                ):
                    best.authors = list(cand.authors)
            if not best.year and cand.year and same_doi:
                best.year = cand.year
            if not best.doi and cand.doi and compatible_year and authors_agree:
                best.doi = cand.doi
            if not best.venue and cand.venue and authors_agree:
                best.venue = cand.venue
            if not getattr(best, "abstract", None) and getattr(cand, "abstract", None):
                best.abstract = cand.abstract
        return best

    _CJK_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
    _TITLE_UNIT_RE = re.compile(r"[a-z0-9]+|[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
    _LATIN_WORD_RE = re.compile(r"[a-z]{2,}")
    _SERIES_PREFIX_RE = re.compile(
        r"^(?:proceedings\s+of|lecture\s+notes|chapter\s+\d+|part\s+[ivx\d]+|"
        r"volume\s+\d+|special\s+issue|findings\s+of|workshop\s+on|supplement\b|"
        r"(?:rfc|iso(?:/iec(?:/ieee)?)?|ieee\s+std|ietf|w3c|nist\s+sp|ansi|itu-[a-z]|etsi)\s+[a-z0-9./\-]+)\b",
        re.IGNORECASE,
    )
    _TECH_STANDARD_PREFIX_RE = re.compile(
        r"^(?:rfc|iso(?:/iec(?:/ieee)?)?|ieee\s+std|ietf|w3c|nist\s+sp|ansi|itu-[a-z]|etsi)\s+[a-z0-9./\-]+\s*[:\-—–]\s*",
        re.IGNORECASE,
    )
    _TITLE_FUNC_WORDS: frozenset[str] = frozenset(
        {"a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "with", "by", "at", "from"}
    )

    def _compute_title_similarity(
        self,
        citation_title: str,
        candidate_title: str,
        *,
        is_raw_fallback: bool = False,
    ) -> float:
        """Compute title similarity with safe asymmetric partial match and symmetric containment fidelity."""
        return self.compute_title_similarity(
            citation_title,
            candidate_title,
            fuzzy=self.fuzzy,
            is_raw_fallback=is_raw_fallback,
        )

    @classmethod
    def compute_title_similarity(
        cls,
        citation_title: str,
        candidate_title: str,
        *,
        fuzzy: FuzzyMatcher | None = None,
        is_raw_fallback: bool = False,
    ) -> float:
        """Stateless title similarity shared across live pipeline and offline evaluation.

        Strategy:
        1. Exact / dehyphenated / edition-stripped match → 1.0 / 0.98
        2. Strictly asymmetric subtitle or parenthesized translation/series omission
           (citation shorter than canonical candidate) → 0.95
        3. Safe substring match (raw_text fallback, or high-coverage contiguous substring
           inside canonical candidate) → 0.90
        4. Symmetric containment-aware fuzzy blend: 0.50 * token_set_ratio + 0.50 * max(lev, multiset_f1),
           with alien-Latin penalty when an ungrounded Latin suffix is appended to a CJK title.
        """
        if not citation_title or not candidate_title:
            return 0.0

        matcher = fuzzy or FuzzyMatcher()
        c_main, c_alts = cls._strip_medium_tags_and_extract_alt_titles(citation_title)
        cand_main, cand_alts = cls._strip_medium_tags_and_extract_alt_titles(candidate_title)
        if c_alts or cand_alts:
            best_alt_sim = cls._compute_single_title_similarity_with_matcher(
                matcher, c_main, cand_main, is_raw_fallback=is_raw_fallback
            )
            for ac in [c_main, *c_alts]:
                for acand in [cand_main, *cand_alts]:
                    best_alt_sim = max(
                        best_alt_sim,
                        cls._compute_single_title_similarity_with_matcher(
                            matcher, ac, acand, is_raw_fallback=is_raw_fallback
                        ),
                    )
            return best_alt_sim
        return cls._compute_single_title_similarity_with_matcher(
            matcher, c_main, cand_main, is_raw_fallback=is_raw_fallback
        )

    def _compute_single_title_similarity(
        self,
        citation_title: str,
        candidate_title: str,
        *,
        is_raw_fallback: bool = False,
    ) -> float:
        return self._compute_single_title_similarity_with_matcher(
            self.fuzzy,
            citation_title,
            candidate_title,
            is_raw_fallback=is_raw_fallback,
        )

    @classmethod
    def _compute_single_title_similarity_with_matcher(
        cls,
        fuzzy: FuzzyMatcher,
        citation_title: str,
        candidate_title: str,
        *,
        is_raw_fallback: bool = False,
    ) -> float:
        if not citation_title or not candidate_title:
            return 0.0

        # Normalize case, outer & internal double/typographic quotes (preserving apostrophes),
        # whitespace, ampersands, dashes, and trailing punctuation
        _quote_chars = "\"'“”‘’«»"

        def _norm_title_str(raw_t: str) -> str:
            t = raw_t.lower().strip().strip(_quote_chars).rstrip(".,;:?!").strip(_quote_chars)
            t = re.sub(r'(?<=\w)["\u201c\u201d\u00ab\u00bb](?=\w)', " ", t)
            t = re.sub(r'["\u201c\u201d\u00ab\u00bb]', "", t)
            t = re.sub(r"\s+", " ", t).strip()
            return re.sub(r"\s*&\s*", " and ", t).replace("\u2013", "-").replace("\u2014", "-")

        c_clean = _norm_title_str(citation_title)
        cand_clean = _norm_title_str(candidate_title)
        if not c_clean or not cand_clean:
            return 0.0

        # 1. Direct match (or match after removing hyphens/edition suffix, e.g. "Book Title, 5th Edition" vs "Book Title")
        if c_clean == cand_clean:
            return 1.0
        c_dehyph = re.sub(r"(?<=\w)-(?=\w)", "", c_clean)
        cand_dehyph = re.sub(r"(?<=\w)-(?=\w)", "", cand_clean)
        if c_dehyph == cand_dehyph:
            return 1.0
        from integrity_checker.retrieval.openlibrary_client import OpenLibraryClient
        c_no_ed = OpenLibraryClient.strip_edition_suffix(c_clean).lower().strip()
        cand_no_ed = OpenLibraryClient.strip_edition_suffix(cand_clean).lower().strip()
        if c_no_ed and cand_no_ed and c_no_ed == cand_no_ed:
            return 0.98

        # Technical standard code prefix on exactly ONE side (e.g. "RFC 9110: HTTP Semantics" vs "HTTP Semantics").
        # Never strip both sides when both carry standard codes (so "RFC 9110: ..." vs "RFC 8446: ..." still conflicts).
        c_has_std = bool(cls._TECH_STANDARD_PREFIX_RE.match(c_clean))
        cand_has_std = bool(cls._TECH_STANDARD_PREFIX_RE.match(cand_clean))
        if c_has_std != cand_has_std:
            c_no_std = cls._TECH_STANDARD_PREFIX_RE.sub("", c_clean).strip() if c_has_std else c_clean
            cand_no_std = (
                cls._TECH_STANDARD_PREFIX_RE.sub("", cand_clean).strip() if cand_has_std else cand_clean
            )
            if c_no_std and cand_no_std and c_no_std == cand_no_std:
                return 0.98

        c_base = c_no_ed or c_clean
        cand_base = cand_no_ed or cand_clean
        shorter_len = min(len(c_base), len(cand_base))
        longer_len = max(len(c_base), len(cand_base))
        len_ratio = shorter_len / longer_len if longer_len else 0.0

        # 2. Strictly ASYMMETRIC subtitle/prefix omission (citation shorter than canonical candidate).
        #    Require an explicit bibliographic delimiter (colon, dash, sentence/question punctuation,
        #    or parenthetical) so mid-phrase trailing truncations ("A Survey of Large Language" vs
        #    "... Models") or arbitrary subtitle-only citations never inflate to 0.95.
        if not is_raw_fallback:
            for c_sub, cand_sub in ((c_clean, cand_clean), (c_base, cand_base)):
                if len(c_sub) >= len(cand_sub):
                    continue
                c_cjk_cnt = len(cls._CJK_CHAR_RE.findall(c_sub))
                min_pref = 6 if c_cjk_cnt >= 4 else 12
                if len(c_sub) >= min_pref and cand_sub.startswith(c_sub):
                    remainder = cand_sub[len(c_sub):]
                    at_boundary = (not remainder) or (not remainder[0].isalnum()) or c_cjk_cnt >= 4
                    rem_l = remainder.lstrip(" \"'“”‘’«»")
                    has_delim = bool(
                        (
                            rem_l
                            and (
                                rem_l[0] in ":?!;."
                                or (rem_l[0] == "(" and ")" in cand_clean[len(c_sub):])
                                or remainder.startswith(" - ")
                                or remainder.startswith(" — ")
                                or remainder.startswith(" – ")
                            )
                        )
                        or (c_sub[-1] in "?!" and remainder.startswith(" "))
                    )
                    if at_boundary and has_delim:
                        return 0.95
                if len(c_sub) >= min_pref and any(sep in cand_sub for sep in (":", "?", "!")):
                    parts = [
                        p.strip().strip(_quote_chars)
                        for p in re.split(r"[:?!]", cand_sub)
                        if p.strip()
                    ]
                    if parts and c_sub == parts[0]:
                        return 0.95
                    if (
                        len(c_sub) >= 15
                        and len(parts) >= 2
                        and c_sub in parts[1:]
                        and (
                            bool(cls._SERIES_PREFIX_RE.match(parts[0]))
                            or (len(parts[0].split()) == 1 and len(parts[0]) <= 12)
                        )
                    ):
                        return 0.95

        # 3. Safe substring match ONLY for unparsed raw_text fallback blobs.
        #    Unanchored substring matches on parsed titles (e.g. dropping leading "Failures of" or
        #    "Multilingual") must fall through to symmetric fidelity scoring instead of inflating.
        if is_raw_fallback and len(cand_clean) >= 15 and cand_clean in c_clean:
            return 0.90

        # 4. Fallback to symmetric containment-aware fuzzy matching (prevents token_set_ratio
        #    subset-inflation on truncated/spliced/duplicated titles while preserving word-swap tolerance).
        raw_tset = max(
            fuzzy.token_set_ratio(c_clean, cand_clean),
            fuzzy.token_set_ratio(c_dehyph, cand_dehyph),
        )
        if is_raw_fallback:
            return raw_tset

        lev = max(
            fuzzy.levenshtein_ratio(c_clean, cand_clean),
            fuzzy.levenshtein_ratio(c_dehyph, cand_dehyph),
        )

        def _multiset_f1(s1: str, s2: str) -> float:
            u1 = cls._TITLE_UNIT_RE.findall(_fold_diacritics(s1))
            u2 = cls._TITLE_UNIT_RE.findall(_fold_diacritics(s2))
            if not u1 or not u2:
                return 0.0
            inter = sum((Counter(u1) & Counter(u2)).values())
            return (2.0 * inter) / (len(u1) + len(u2))

        tok_f1 = max(_multiset_f1(c_clean, cand_clean), _multiset_f1(c_dehyph, cand_dehyph))
        sym_fidelity = max(lev, tok_f1)

        # Penalize ungrounded Latin words appended to a predominantly CJK canonical title
        cand_cjk_cnt = len(cls._CJK_CHAR_RE.findall(cand_clean))
        if cand_cjk_cnt >= 4 and (cand_cjk_cnt / max(len(cand_clean.replace(" ", "")), 1)) >= 0.45:
            c_latin = set(cls._LATIN_WORD_RE.findall(c_clean))
            cand_latin = set(cls._LATIN_WORD_RE.findall(cand_clean))
            alien_latin = c_latin - cand_latin
            if alien_latin:
                sym_fidelity = max(0.0, sym_fidelity - min(0.35, 0.15 * len(alien_latin)))

        # When cited tokens form a strict proper subset of canonical tokens without qualifying
        # as a legitimate subtitle/series/edition omission above, raw_tset=1.0 is pure subset
        # inflation unless only a single short function word (e.g. leading "The") was omitted.
        u_c = cls._TITLE_UNIT_RE.findall(_fold_diacritics(c_base))
        u_cand = cls._TITLE_UNIT_RE.findall(_fold_diacritics(cand_base))
        missing_units = list((Counter(u_cand) - Counter(u_c)).elements())
        is_non_delim_substantive_subset = bool(
            u_c
            and u_cand
            and set(u_c) < set(u_cand)
            and (
                len(missing_units) >= 2
                or any(
                    len(tok) >= 4 and tok not in cls._TITLE_FUNC_WORDS
                    for tok in missing_units
                )
            )
        )
        if is_non_delim_substantive_subset:
            return sym_fidelity

        tset_w = 0.25 if len_ratio < 0.25 else 0.50
        return tset_w * raw_tset + (1.0 - tset_w) * sym_fidelity
