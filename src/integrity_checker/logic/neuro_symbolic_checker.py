"""NeuroSymbolicChecker -- orchestrate neural features + symbolic rules.

v1.3: Bổ sung content alignment check (Neural layer) để kiểm tra semantic
alignment giữa đoạn văn được trích dẫn và paper nguồn.

Đây là component chính thể hiện tính "Neuro-Symbolic":
    - Neural: Sentence-BERT embeddings cho content-context alignment
    - Symbolic: Bộ quy tắc regex, logic validation cho decision making
"""

from __future__ import annotations

import copy
import re
import threading
from typing import TYPE_CHECKING

from integrity_checker.extraction.patterns.apa import is_vn_legal_reference
from integrity_checker.logging import get_logger
from integrity_checker.logic.calibration import HybridMLScorer
from integrity_checker.logic.rules import (
    SymbolicRules,
    _has_contradictory_title_tokens,
    _has_explicit_title_year_conflict,
    _is_fake_url,
    detect_claim_abstract_contradiction,
    has_polarity_or_catastrophic_content_conflict,
    is_explicit_or_named_refutation_context,
)
from integrity_checker.logic.vn_legal_verifier import verify_vn_legal_citation
from integrity_checker.matching.author_matcher import author_match_details, author_match_score
from integrity_checker.matching.features import FeatureCalculator
from integrity_checker.matching.semantic import SemanticMatcher
from integrity_checker.matching.vn_en_academic_bridge import (
    compute_cross_lingual_context_overlap,
    detect_cross_lingual_direction,
    is_vietnamese_text,
)
from integrity_checker.models.citation import Citation, CitationType
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import CitationVerdict, MatchFeatures, ValidationLabel
from integrity_checker.retrieval.normalization import title_similarity
from integrity_checker.retrieval.retrieval_orchestrator import RetrievalOrchestrator

if TYPE_CHECKING:
    from integrity_checker.linking.statuses import CitationMappingStatus, StyleProfile

logger = get_logger(__name__)

_BIB_ONLY_SOURCES = frozenset({"bibtex", "ris"})
_BIB_ONLY_PATTERNS = frozenset({"bibtex_entry", "bibtex_in_text", "ris_entry", "ris_in_text"})


def _is_bibliography_only_citation(
    citation: Citation,
    features: MatchFeatures | None = None,
) -> bool:
    """Return True when a citation originated from a standalone .bib/.ris upload (no prose essay body)."""
    if getattr(citation, "_context_source", "") == "bibliography_only":
        return True
    if features is not None and getattr(features, "context_source", "") == "bibliography_only":
        return True
    if (getattr(citation, "source", "") or "").strip().lower() in _BIB_ONLY_SOURCES:
        return True
    if (getattr(citation, "matched_pattern", "") or "").strip().lower() in _BIB_ONLY_PATTERNS:
        return True
    return False


def _is_uncited_reference(mapping_status: CitationMappingStatus | None) -> bool:
    """Return True when a bibliography reference was never cited in the document body."""
    return bool(
        mapping_status is not None
        and getattr(mapping_status, "value", str(mapping_status)) == "uncited_reference"
    )


def _clear_non_prose_alignment_features(
    features: MatchFeatures,
    *,
    context_source: str | None = None,
) -> None:
    """Reset prose claim/stance alignment fields when no genuine in-text prose context applies."""
    features.content_alignment_score = 0.0
    features.content_alignment_confidence = ""
    features.content_is_aligned = False
    features.title_context_sim = 0.0
    features.abstract_context_sim = 0.0
    features.best_evidence_sentence = ""
    features.best_evidence_score = 0.0
    features.best_cited_sentence = ""
    features.citation_intent = ""
    features.stance_label = ""
    features.occurrence_alignments = []
    features.cross_lingual_detected = bool(getattr(features, "cross_lingual_title_detected", False))
    if context_source is not None:
        features.context_source = context_source

# Precompiled module-level web/non-scholarly resource patterns (avoid re-compiling per citation)
_WEB_RESOURCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Company, "Product/Service Name," Company
    re.compile(
        r'^(Google|Microsoft|Amazon|Apple|Facebook|Meta|Twitter|GitHub|IBM|Intel|'
        r'Nvidia|Adobe|Atlassian|Oracle|Salesforce|'
        r'OpenAI|Anthropic|Hugging\s*Face|Replicate|Cohere),?\s*["“]',
        re.IGNORECASE,
    ),
    # "Product/Service Name," Organization (title-first pattern)
    re.compile(
        r'^["“](YouTube\s*Data\s*API|Google\s*API|AWS\s*SDK|'
        r'Rest\s*API|GraphQL|Webhook|Twilio|Stripe|OpenAI|Anthropic)\b',
        re.IGNORECASE,
    ),
    # Developer/Documentation keyword sau citation
    re.compile(
        r'(Google\s+for\s+Developers|Developer\s+Documentation|'
        r'API\s+Reference|API\s+Documentation|REST\s+API\s+Documentation|'
        r'Academic\s+Graph\s+API|Getting\s+Started|REST\s+API|'
        r'The\s+DOI\s+Handbook)\s*[.,]',
        re.IGNORECASE,
    ),
    # Web portal / online documentation / archive with explicit URL and no DOI
    re.compile(
        r'\b(ACL\s+Anthology|Crossref\s+REST\s+API|Semantic\s+Scholar\s+(?:Academic\s+Graph\s+API|Open\s+Research\s+Corpus)|'
        r'OpenAlex\s*:\s*An\s+open\s+catalogue|Handbook\s+of\s+the\s+DOI\s+Resolution\s+System|'
        r'The\s+DOI\s+Handbook)\b.*?(?:\bRe-?\s*trieved\s+from\s+)?https?://',
        re.IGNORECASE,
    ),
    re.compile(
        r'https?://(?:www\.)?who\.int/(?:news-room|fact-sheets)/',
        re.IGNORECASE,
    ),
    # Company name + API/SDK/Tool keyword (short form từ GROBID)
    re.compile(
        r'^(Google|Amazon|Microsoft|GitHub|IBM|Intel|Nvidia)\s+'
        r'(YouTube|Maps|AWS|Vertex|TensorFlow|BERT|Cloud|Compute|S3|'
        r'Data\s*API|API|SDK|Tool)\b',
        re.IGNORECASE,
    ),
    # Common API/SDK patterns: "X API v3" hoặc "X Data API"
    re.compile(
        r'^(Google\s+YouTube\s+Data\s*API|YouTube\s+Data\s*API|'
        r'Google\s+API|Vertex\s+AI|Google\s+Cloud)',
        re.IGNORECASE,
    ),
    # Product/API documentation anywhere in citation
    re.compile(
        r'\b(YouTube\s+Data\s*API\s+v\d+|Google\s+for\s+Developers)\b',
        re.IGNORECASE,
    ),
    # Computer software / GitHub repository without academic venue
    re.compile(
        r'(\[Computer\s+software\]|\bGitHub\.\s*Retrieved\b)',
        re.IGNORECASE,
    ),
    # Classical / scriptural / public-domain / dictionary reference works
    re.compile(
        r'\b(The\s+Bible|ESV\s+ed\.|Project\s+Gutenberg|gutenberg\.org|'
        r'Dictionary\.com|Merriam-Webster|Encyclop(?:ae|e)dia\s+Britannica)\b',
        re.IGNORECASE,
    ),
    # Non-scholarly consumer / book-review / blog / magazine / media web domains & paths
    re.compile(
        r'(?:goodreads\.com|barnesandnoble\.com|blogspot\.com|wordpress\.com|substack\.com|'
        r'pbs\.org|popsugar\.com|publishersweekly\.com|eviemagazine\.com|swooon\.com|'
        r'fightthenewdrug\.org|publicsquaremag\.org|wheatley\.byu\.edu|'
        r'clarendonhousebooks\.com|shamelessbookdeals\.com|sexandpsychology\.com|'
        r'libbylife\.com|beforewegoblog\.com|thebooknookchronicles\.com|'
        r'peanutblossombookclub\.com|prettylittlememoirs\.com|beachreadsandbubbly\.com|'
        r'bookishgoblin\.com|estapinto\.com|amysuto\.com|penguinrandomhouse\.com/the-read-down|'
        r'/book-blog/|/book-review|spicy-chapters|#BookTok)',
        re.IGNORECASE,
    ),
    # Vietnamese web portals, access dates, microcontroller vendor notes, and developer tutorial sites
    re.compile(
        r'(?:\((?:[a-z0-9-]+\.)+(?:gov\.vn|org\.vn|edu\.vn|vn)\)\s*\.?\s*$|'
        r'\bTruy\s+cập\s+ngày\s+\d{1,2}\s*(?:[/-]|tháng)\s*\d{1,2}\s*(?:[/-]|năm)\s*(?:19|20)\d{2}\b|'
        r'\bCổng\s+thông\s+tin\s+điện\s+tử|'
        r'\bSTMicroelectronics\b.*\b(?:STM32|CMSIS)\b|'
        r'^\s*(?:\[\s*\d+\s*\]\s*|\d{1,3}[\.\)]\s*)?(?:Baeldung|DataCamp|GeeksforGeeks|W3Schools|TutorialsPoint|Viblo|TopDev)\s*,)',
        re.IGNORECASE,
    ),
)


class NeuroSymbolicChecker:
    """Kết hợp:
        - Neural: feature vector từ FeatureCalculator (bao gồm semantic content alignment)
        - Symbolic: SymbolicRules decision table

    v1.3: Bổ sung citation context để compute content alignment.
    Citation context = đoạn văn xung quanh citation trong essay,
    dùng để kiểm tra semantic alignment với paper nguồn.

    v1.2 §3.2.2 (task #33): check() giờ nhận thêm ``mapping_status`` +
    ``style_profile`` để SymbolicRules có đủ input cho rules mở rộng.

    2026-09-15: Uses SemanticMatcher singleton for ~5s performance improvement
    by avoiding model reload on each instantiation.

    FIX Bug 5: Now checks for known seminal papers and returns VERIFIED
    with high confidence even when APIs fail.

    # TODO(user): tuần 12–13 -- bổ sung:
        - Thêm classifier ML (LogisticRegression / XGBoost) như baseline B4
        - Calibration layer (Platt scaling) cho confidence
    """

    _feature_calculator: FeatureCalculator | None = None
    _hybrid_scorer: HybridMLScorer | None = None
    _init_lock = threading.Lock()

    def __init__(
        self,
        feature_calculator: FeatureCalculator | None = None,
        rules: SymbolicRules | None = None,
        enable_content_alignment: bool = True,
        hybrid_scorer: HybridMLScorer | None = None,
        enable_calibration: bool = True,
    ) -> None:
        # Reuse shared FeatureCalculator instance to benefit from SemanticMatcher singleton
        if feature_calculator is not None:
            self.feature_calculator = feature_calculator
        elif enable_content_alignment:
            if NeuroSymbolicChecker._feature_calculator is None:
                with NeuroSymbolicChecker._init_lock:
                    if NeuroSymbolicChecker._feature_calculator is None:
                        NeuroSymbolicChecker._feature_calculator = FeatureCalculator(
                            enable_content_alignment=True
                        )
            self.feature_calculator = NeuroSymbolicChecker._feature_calculator
        else:
            self.feature_calculator = FeatureCalculator(
                enable_content_alignment=False
            )
        self.rules = rules or SymbolicRules()
        self.enable_content_alignment = enable_content_alignment
        self.enable_calibration = enable_calibration
        self._semantic_override: object | None = None
        if hybrid_scorer is not None:
            self.hybrid_scorer = hybrid_scorer
        else:
            if NeuroSymbolicChecker._hybrid_scorer is None:
                with NeuroSymbolicChecker._init_lock:
                    if NeuroSymbolicChecker._hybrid_scorer is None:
                        NeuroSymbolicChecker._hybrid_scorer = HybridMLScorer.load_default()
            self.hybrid_scorer = NeuroSymbolicChecker._hybrid_scorer

    @property
    def semantic(self):
        if self._semantic_override is not None:
            return self._semantic_override
        return getattr(self.feature_calculator, "semantic", None)

    @semantic.setter
    def semantic(self, value: object | None) -> None:
        self._semantic_override = value

    def _evaluate_cross_lingual_context_alignment(
        self,
        citation: Citation,
        source: SourceResult | None,
        features: MatchFeatures,
        citation_context: str | None = None,
    ) -> str:
        """Evaluate bidirectional VI <-> EN cross-lingual alignment (both lexicon bridge and
        multilingual ONNX cosine similarity) across explicit citation.context, citation_context,
        and implicit_body_discovery contexts, returning direction ('VI->EN', 'EN->VI', or '').
        """
        context_text = (
            citation_context
            or getattr(citation, "context", None)
            or getattr(features, "best_cited_sentence", None)
            or ""
        ).strip()
        best_cand = source.best_candidate() if source and source.candidates else None
        cand_title = (best_cand.title if best_cand and best_cand.title else "") or ""
        cand_abstract = (getattr(best_cand, "abstract", None) if best_cand else None) or ""
        source_text = (
            f"{cand_title}. {cand_abstract}".strip(". ")
            if (cand_title or cand_abstract)
            else (getattr(features, "best_evidence_sentence", "") or "").strip()
        )

        direction = ""
        if context_text and source_text:
            ctx_is_vn = is_vietnamese_text(context_text)
            src_is_vn = is_vietnamese_text(source_text)
            if ctx_is_vn != src_is_vn:
                direction = "VI->EN" if ctx_is_vn else "EN->VI"
            else:
                direction = detect_cross_lingual_direction(
                    context_text, source_text, min_diacritics=1
                )

        if not self.enable_content_alignment or not direction or not context_text or not source_text:
            features._cross_lingual_direction = direction  # type: ignore[attr-defined]
            return direction

        if not getattr(features, "context_source", ""):
            features.context_source = str(
                getattr(citation, "_context_source", "") or "in_text_citation"
            )

        lex_ov, lex_pairs = compute_cross_lingual_context_overlap(context_text, source_text)
        onnx_xl_sim = 0.0
        onnx_concepts: list[str] = []
        if self.semantic is not None and hasattr(self.semantic, "cross_lingual_title_similarity"):
            xl_res = self.semantic.cross_lingual_title_similarity(context_text, source_text)
            if isinstance(xl_res, tuple):
                onnx_xl_sim = float(xl_res[1] or 0.0) if len(xl_res) >= 2 else 0.0
                onnx_concepts = list(xl_res[2] or []) if len(xl_res) >= 3 else []
            elif isinstance(xl_res, (int, float)):
                onnx_xl_sim = float(xl_res)

        features.cross_lingual_detected = True
        merged_concepts = list(getattr(features, "bridged_concepts", None) or [])
        for pair in list(lex_pairs) + onnx_concepts:
            if pair and pair not in merged_concepts:
                merged_concepts.append(pair)
        features.bridged_concepts = merged_concepts

        existing_stance = getattr(features, "stance_label", "") or ""
        current_score = float(getattr(features, "content_alignment_score", 0.0) or 0.0)
        probe_sim = max(current_score, onnx_xl_sim, lex_ov * 0.85)
        computed_stance = SemanticMatcher.check_claim_stance(
            context_text,
            getattr(features, "best_evidence_sentence", "") or cand_title,
            probe_sim,
            has_abstract=bool(cand_abstract),
            is_cross_lingual=True,
            source_abstract=cand_abstract or None,
        )
        is_contradiction = (
            existing_stance == "contradiction_risk"
            or computed_stance == "contradiction_risk"
        )
        if is_contradiction:
            features.stance_label = "contradiction_risk"
            features.content_is_aligned = False
            if float(getattr(features, "content_alignment_score", 0.0) or 0.0) <= 0.0:
                features.content_alignment_score = round(max(0.35, min(1.0, probe_sim)), 4)
        elif (
            getattr(features, "content_is_aligned", False)
            or onnx_xl_sim >= 0.50
            or lex_ov >= 0.50
        ):
            rescued_score = max(
                current_score,
                onnx_xl_sim,
                min(0.92, max(0.55, lex_ov * 0.85)) if lex_ov >= 0.50 else 0.0,
            )
            features.content_alignment_score = round(min(1.0, rescued_score), 4)
            features.content_is_aligned = True
            features.content_alignment_confidence = (
                "high" if features.content_alignment_score >= 0.70 else "medium"
            )
            if not getattr(features, "best_cited_sentence", ""):
                features.best_cited_sentence = context_text[:384]
            if not getattr(features, "best_evidence_sentence", "") and cand_title:
                features.best_evidence_sentence = cand_title
            if not existing_stance or existing_stance == "neutral":
                features.stance_label = computed_stance or "supported"

        features._cross_lingual_direction = direction  # type: ignore[attr-defined]
        return direction

    def prewarm_comparison_batch(
        self,
        items: list[tuple[Citation, SourceResult, str | None]],
    ) -> None:
        """Batch pre-encode all unique texts across the citation batch in a single forward pass."""
        if hasattr(self.feature_calculator, "prewarm_batch"):
            self.feature_calculator.prewarm_batch(items)

    def compare_evidence(
        self,
        citation: Citation,
        source: SourceResult,
        citation_context: str | None = None,
    ) -> MatchFeatures | None:
        """Step 06/08 (comparing): Precompute candidate comparison & neural evidence alignment features."""
        raw_text = (citation.raw_text or "").strip()
        if citation.matched_pattern == "vn_legal_document" or is_vn_legal_reference(raw_text):
            return None
        is_known, paper_info = RetrievalOrchestrator.is_known_paper(citation)
        if is_known and paper_info:
            return None
        is_bib_only = _is_bibliography_only_citation(citation)
        if is_bib_only:
            citation._context_source = "bibliography_only"  # type: ignore[attr-defined]
            effective_context = None
        else:
            effective_context = (
                citation_context
                if citation_context is not None
                else getattr(citation, "context", None)
            )
        computed = self.feature_calculator.compute(citation, source, effective_context)
        if computed is not None:
            if is_bib_only:
                _clear_non_prose_alignment_features(computed, context_source="bibliography_only")
            else:
                self._evaluate_cross_lingual_context_alignment(
                    citation, source, computed, effective_context
                )
        return computed

    def _build_html_meta_dict(
        self,
        source: SourceResult | None,
        cited_url: str | None = None,
        *,
        citation: Citation | None = None,
        semantic_sim: float = 0.0,
    ) -> tuple[dict | None, float | None]:
        """Serialize non-soft-404 ``html_meta`` and compute title similarity against ``citation.title``."""
        hm = getattr(source, "html_meta", None) if source is not None else None
        if hm is None or getattr(hm, "is_soft_404", False):
            return None, None
        hm_dict = hm.to_dict() if hasattr(hm, "to_dict") else dict(hm)
        if not any(
            hm_dict.get(k)
            for k in (
                "page_title",
                "citation_title",
                "citation_authors",
                "citation_doi",
                "published_year",
                "site_name",
                "canonical_url",
            )
        ):
            return None, None
        if cited_url and not hm_dict.get("canonical_url"):
            pass

        title_sim: float | None = None
        html_title = getattr(hm, "citation_title", None) or getattr(hm, "page_title", None)
        if citation is not None and citation.title and html_title:
            from integrity_checker.retrieval.html_meta_verifier import (
                _citation_plausibly_targets_api_shell,
                _single_title_pair_similarity,
                compute_url_title_match_score,
                is_api_viewer_shell_title,
                is_gatekeeper_or_generic_html_title,
            )

            lex_sim = compute_url_title_match_score(
                citation.title,
                hm,
                citation_url=cited_url or getattr(citation, "url", None),
                citation_raw=getattr(citation, "raw_text", None),
            )
            if lex_sim is None:
                cit_t_clean = str(citation.title).strip()
                is_shell_abstain = is_gatekeeper_or_generic_html_title(str(html_title)) or (
                    getattr(hm, "citation_title", None) is None
                    and is_api_viewer_shell_title(str(html_title))
                    and _citation_plausibly_targets_api_shell(
                        cit_t_clean,
                        citation_url=cited_url or getattr(citation, "url", None),
                        citation_raw=getattr(citation, "raw_text", None),
                    )
                )
                if (
                    not is_shell_abstain
                    and len(cit_t_clean) >= 4
                    and "http://" not in cit_t_clean.lower()
                    and "https://" not in cit_t_clean.lower()
                ):
                    lex_sim = _single_title_pair_similarity(cit_t_clean, str(html_title))
            if lex_sim is not None:
                title_sim = round(max(float(lex_sim), float(semantic_sim or 0.0)), 4)
        return hm_dict, title_sim

    def check(
        self,
        citation: Citation,
        source: SourceResult,
        mapping_status: CitationMappingStatus | None = None,
        style_profile: StyleProfile | None = None,
        citation_context: str | None = None,
        # NEW v1.3: Provenance tracking
        api_exhausted: bool = False,
        used_local_db: bool = False,
        precomputed_features: MatchFeatures | None = None,
    ) -> CitationVerdict:
        """Trả CitationVerdict đầy đủ (label + confidence + reasoning + features).

        Args:
            citation: Citation từ PDF extraction
            source: SourceResult từ retrieval (API calls)
            mapping_status: CitationMappingStatus từ CitationLinker
            style_profile: StyleProfile từ StyleDetector
            citation_context: Đoạn văn xung quanh citation (cho Neural content alignment)

        FIX Bug 5: If citation matches a known seminal paper, return VERIFIED
        with high confidence even when all APIs fail.
        """
        # FIX v1.4 + v1.5: Check for URL/resource citations - classify as RESOURCE.
        # Robust against trailing punctuation (e.g. URL at end of sentence
        # like "see https://github.com/foo/bar.") by stripping trailing
        # `.,;:)]"'` before matching the URL prefix.
        import re
        is_bib_only = _is_bibliography_only_citation(citation, precomputed_features)
        is_uncited_ref = _is_uncited_reference(mapping_status)
        if is_bib_only:
            citation._context_source = "bibliography_only"  # type: ignore[attr-defined]
            effective_context = None
            if precomputed_features is not None:
                _clear_non_prose_alignment_features(
                    precomputed_features, context_source="bibliography_only"
                )
        elif is_uncited_ref:
            effective_context = None
            if precomputed_features is not None:
                _clear_non_prose_alignment_features(precomputed_features)
        else:
            effective_context = (
                citation_context
                if citation_context is not None
                else getattr(citation, "context", None)
            )
        raw_text = citation.raw_text or ""
        stripped_text = raw_text.strip()
        stripped_no_idx = re.sub(
            r"^\s*(?:\[\s*\d+\s*\]|\(\s*\d+\s*\)|\d{1,3}[\.\)])\s*",
            "",
            stripped_text,
        )
        stripped_no_access = re.sub(
            r"\s*(?:\[\s*(?:accessed|truy\s+cập|retrieved)[^\]]*\]|\(\s*(?:accessed|truy\s+cập|retrieved)[^)]*\))\.?\s*$",
            "",
            stripped_no_idx,
            flags=re.IGNORECASE,
        )
        # Strip trailing punctuation that commonly follows a URL in running text.
        url_candidate = stripped_no_access.rstrip(".,;:)\"']>")
        compact_url_candidate = re.sub(r"\s+", "", url_candidate)

        # Evaluate fake / dead / Wayback status BEFORE Check 1 & Check 2 so broken or fake URLs
        # never get whitelisted as RESOURCE (BUG-03).
        inline_url_m = re.search(r"https?://\S+", raw_text, re.IGNORECASE)
        effective_url_check = (
            (citation.url or "").strip()
            or (inline_url_m.group(0).rstrip(".,;:)\"']>") if inline_url_m else "")
        )
        has_fake_url_early, _ = _is_fake_url(effective_url_check)
        if not has_fake_url_early and url_candidate.lower().startswith(("http://", "https://", "www.")):
            has_fake_url_early, _ = _is_fake_url(compact_url_candidate)
        url_stat_early = getattr(source, "url_status", None)
        is_dead_url_early = url_stat_early in ("dead_link", "fake_domain")
        archive_url_early = getattr(source, "archive_url", None)

        _src_repaired_doi_raw = getattr(source, "repaired_doi", None)
        _src_repaired_doi = (
            _src_repaired_doi_raw.strip()
            if isinstance(_src_repaired_doi_raw, str) and _src_repaired_doi_raw.strip()
            else None
        )
        _src_raw_extracted_doi_raw = getattr(source, "raw_extracted_doi", None)
        _src_raw_extracted_doi = (
            _src_raw_extracted_doi_raw.strip()
            if isinstance(_src_raw_extracted_doi_raw, str) and _src_raw_extracted_doi_raw.strip()
            else None
        )
        effective_input_doi = _src_repaired_doi or citation.doi

        scholarly_paper_url_re = (
            r"(?:doi\.org/10\.|(?:^|[./])arxiv\.org/(?:abs|pdf|html)/|"
            r"aclanthology\.org/[A-Za-z0-9.\-]+/?$|"
            r"ieeexplore\.ieee\.org/document/|dl\.acm\.org/doi/|"
            r"link\.springer\.com/(?:article|chapter)/|"
            r"sciencedirect\.com/science/article/|"
            r"nature\.com/articles/|onlinelibrary\.wiley\.com/doi/|"
            r"ncbi\.nlm\.nih\.gov/pmc/articles/|pubmed\.ncbi\.nlm\.nih\.gov/\d)"
        )
        is_scholarly_paper_url = bool(
            effective_input_doi
            or re.search(scholarly_paper_url_re, compact_url_candidate, re.IGNORECASE)
        )

        from integrity_checker.retrieval.html_meta_verifier import (
            compute_html_meta_semantic_similarity,
        )

        eff_url_title_early = self.rules._extract_cited_title_for_url_check(
            citation.title,
            raw_text or getattr(source, "citation_raw", None),
        )
        url_semantic_sim = compute_html_meta_semantic_similarity(
            eff_url_title_early,
            getattr(source, "html_meta", None),
            getattr(self.feature_calculator, "semantic", None),
        )
        hm_dict_early, hm_title_sim_early = self._build_html_meta_dict(
            source,
            effective_url_check or citation.url,
            citation=citation,
            semantic_sim=url_semantic_sim,
        )
        has_url_mismatch_early, _, _ = self.rules.check_url_content_mismatch(
            citation_title=citation.title,
            citation_raw=raw_text,
            citation_url=effective_url_check or citation.url,
            source=source,
            semantic_sim=url_semantic_sim,
        )
        has_substantive_non_url_title = bool(
            eff_url_title_early
            and not re.match(r"^(?:https?://|www\.)\S+$", eff_url_title_early, re.IGNORECASE)
        )
        has_html_doi_candidate = bool(
            not effective_input_doi
            and (has_substantive_non_url_title or bool(citation.authors))
            and getattr(getattr(source, "html_meta", None), "citation_doi", None)
            and any(
                getattr(c, "found", False) and getattr(c, "doi", None)
                for c in (source.candidates or [])
            )
        )
        specialist_sources = {"huggingface", "tech_standard"}
        has_specialist_candidate = any(
            getattr(c, "found", False)
            and getattr(c, "source_name", "") in specialist_sources
            for c in (source.candidates or [])
        )
        queried_specialists = [
            s
            for s in (getattr(source, "sources_queried", None) or [])
            if s in specialist_sources
        ]
        failed_map_early = getattr(source, "sources_failed", None) or {}
        specialist_cands = [
            c
            for c in (source.candidates or [])
            if getattr(c, "source_name", "") in specialist_sources
        ]
        for sp_cand in specialist_cands:
            sp_cand_name = str(getattr(sp_cand, "source_name", "") or "")
            if sp_cand_name and sp_cand_name not in queried_specialists:
                queried_specialists.append(sp_cand_name)
        for sp_name in sorted(specialist_sources):
            if sp_name not in queried_specialists and failed_map_early.get(sp_name):
                queried_specialists.append(sp_name)
        specialist_err_texts = [
            str(failed_map_early.get(s) or "").lower()
            for s in queried_specialists
            if failed_map_early.get(s)
        ] + [
            str(getattr(c, "error", "") or "").lower()
            for c in specialist_cands
            if getattr(c, "error", None)
        ]
        specialist_transient_markers = (
            "429",
            "403",
            "forbidden",
            "rate limit",
            "rate-limit",
            "backoff",
            "circuit_open",
            "timeout",
            "timed out",
            "network error",
            "connection",
            "500",
            "502",
            "503",
            "504",
        )
        specialist_has_transient_err = any(
            any(marker in err for marker in specialist_transient_markers)
            for err in specialist_err_texts
        )
        specialist_has_nonexistent_ext_id = any(
            not getattr(c, "found", False)
            and any(
                str((getattr(c, "external_ids", None) or {}).get(k, "")).strip().lower()
                == "nonexistent"
                for k in ("github_status", "pypi_status", "npm_status", "hf_status")
            )
            for c in specialist_cands
        )
        specialist_has_explicit_not_found_err = any(
            (not any(marker in err for marker in specialist_transient_markers))
            and any(marker in err for marker in ("404", "not found", "does not exist"))
            for err in specialist_err_texts
        )
        specialist_confirmed_not_found = (not has_specialist_candidate) and (
            specialist_has_nonexistent_ext_id or specialist_has_explicit_not_found_err
        )
        specialist_explicitly_not_found = bool(
            queried_specialists
            and not any(getattr(c, "found", False) for c in (source.candidates or []))
        )
        rejected_github_subpath_cand = next(
            (
                c
                for c in (source.candidates or [])
                if getattr(c, "source_name", None) == "tech_standard"
                and str(
                    (getattr(c, "external_ids", None) or {}).get("github_subpath_verified", "")
                )
                .strip()
                .lower()
                == "false"
            ),
            None,
        )
        has_rejected_github_subpath = rejected_github_subpath_cand is not None

        # Match if the candidate starts with a URL scheme (including PDF-wrapped fragment URLs).
        prefix_match = re.match(r"^(https?://|www\.)", url_candidate, re.IGNORECASE)
        url_body_match = re.match(
            r"^(?:https?://|www\.)(\S{10,})$", url_candidate, re.IGNORECASE
        ) or (
            prefix_match is not None
            and len(compact_url_candidate) >= 18
            and (
                "#:~:text=" in url_candidate
                or re.search(r"%[0-9A-Fa-f]{0,2}\s+[0-9A-Fa-f]", url_candidate)
                or (not citation.authors and not citation.title)
            )
        )
        if (
            prefix_match
            and url_body_match
            and not is_scholarly_paper_url
            and not has_fake_url_early
            and not is_dead_url_early
            and not has_url_mismatch_early
            and not has_html_doi_candidate
            and not has_rejected_github_subpath
            and not specialist_explicitly_not_found
            and not specialist_confirmed_not_found
            and not (
                has_specialist_candidate
                and (has_substantive_non_url_title or bool(citation.authors))
            )
            and not url_candidate[len(prefix_match.group(0)) :].startswith((" ", "\n", "\t"))
        ):
            logger.debug(
                f"URL/RESOURCE detected: raw='{raw_text[:80]}' "
                f"-> url_candidate='{url_candidate[:80]}'"
            )
            if url_stat_early == "archived_alive":
                res_rules = ["R-WAYBACK-ARCHIVED", "R-URL-RESOURCE"]
                conf = 0.90
                note = f" (Wayback Machine snapshot: {archive_url_early or 'archive.org'})"
            else:
                res_rules = ["R-URL-RESOURCE"]
                conf = 0.95
                note = ""
            return CitationVerdict(
                citation=citation,
                label=ValidationLabel.RESOURCE,
                confidence=conf,
                matched_source=source,
                features=MatchFeatures(
                    has_scholarly_candidate=False,
                    html_meta=hm_dict_early,
                    html_meta_title_sim=hm_title_sim_early,
                ),
                reasoning=f"URL/Reference link detected{note}: {raw_text[:60]}... (not an academic citation)",
                triggered_rules=res_rules,
                mismatched_fields=[],
                archive_url=archive_url_early,
            )

        # --- Check 2: Web resource/API citations (không bắt đầu bằng URL) ---
        check_resource_str = " ".join(
            part
            for part in (raw_text, citation.title or "", citation.url or "", citation.venue or "")
            if part
        )
        if (
            not has_fake_url_early
            and not is_dead_url_early
            and not has_url_mismatch_early
            and not has_html_doi_candidate
            and not has_specialist_candidate
            and not specialist_explicitly_not_found
            and not specialist_confirmed_not_found
            and not has_rejected_github_subpath
        ):
            for pattern in _WEB_RESOURCE_PATTERNS:
                if not effective_input_doi and pattern.search(check_resource_str):
                    logger.debug(
                        f"Web resource/API detected: raw='{raw_text[:80]}' "
                        f"matched pattern: {pattern.pattern[:50]}"
                    )
                    if url_stat_early == "archived_alive":
                        res_rules = ["R-WAYBACK-ARCHIVED", "R-WEB-RESOURCE"]
                        conf = 0.90
                        note = f" (Wayback Machine snapshot: {archive_url_early or 'archive.org'})"
                    else:
                        res_rules = ["R-WEB-RESOURCE"]
                        conf = 0.95
                        note = ""
                    return CitationVerdict(
                        citation=citation,
                        label=ValidationLabel.RESOURCE,
                        confidence=conf,
                        matched_source=source,
                        features=MatchFeatures(
                            has_scholarly_candidate=False,
                            html_meta=hm_dict_early,
                            html_meta_title_sim=hm_title_sim_early,
                        ),
                        reasoning=f"Web resource/API citation detected{note}: {raw_text[:60]}... (not an academic paper)",
                        triggered_rules=res_rules,
                        mismatched_fields=[],
                        archive_url=archive_url_early,
                    )

        # --- Check 3: Vietnamese legal documents (TDTU §2.6.1 & Sprint 3.2 Legal Verifier) ---
        if citation.matched_pattern == "vn_legal_document" or is_vn_legal_reference(raw_text):
            logger.debug(f"Vietnamese legal document detected: raw='{raw_text[:80]}'")
            inline_url_m = re.search(r"https?://[^\s\])\"'>]+", raw_text, re.IGNORECASE)
            legal_url_probe = citation.url or (
                inline_url_m.group(0).rstrip(".,;:") if inline_url_m else None
            )
            is_fake_legal_url, fake_legal_domain = _is_fake_url(legal_url_probe)
            if is_fake_legal_url:
                return CitationVerdict(
                    citation=citation,
                    label=ValidationLabel.SUSPECTED_HALLUCINATION,
                    confidence=0.95,
                    matched_source=source,
                    features=MatchFeatures(
                        has_scholarly_candidate=False,
                        html_meta=hm_dict_early,
                        html_meta_title_sim=hm_title_sim_early,
                    ),
                    reasoning=(
                        f"Placeholder or reserved fake URL domain ('{fake_legal_domain}') detected "
                        f"in Vietnamese legal citation: {legal_url_probe}"
                    ),
                    triggered_rules=["R-LEGAL-DOCUMENT", "R-FAKE-URL"],
                    mismatched_fields=["url"],
                )
            legal_res = verify_vn_legal_citation(
                raw_text=raw_text,
                extracted_year=str(citation.year) if citation.year else None,
                extracted_venue=citation.venue,
            )
            is_fabricated_legal = "R-VN-LEGAL-FABRICATED" in (legal_res.triggered_rules or [])
            has_statute_entry = bool(
                (legal_res.is_verified_statute or not legal_res.is_valid)
                and (legal_res.canonical_name or legal_res.canonical_code)
            )
            if has_statute_entry and not is_fabricated_legal:
                canon_year = None
                if legal_res.canonical_code:
                    ym = re.search(r"\b(19\d{2}|20\d{2})\b", legal_res.canonical_code)
                    if ym:
                        canon_year = ym.group(1)
                if not canon_year and legal_res.is_valid and citation.year:
                    canon_year = str(citation.year)
                canon_title = (
                    f"{legal_res.canonical_name} ({legal_res.canonical_code})"
                    if legal_res.canonical_name
                    and legal_res.canonical_code
                    and legal_res.canonical_code not in legal_res.canonical_name
                    else (legal_res.canonical_name or citation.title or raw_text)
                )
                legal_cand = SourceCandidate(
                    source_name="vn_legal_registry",
                    found=True,
                    title=canon_title,
                    authors=(
                        [legal_res.canonical_authority]
                        if legal_res.canonical_authority
                        else [str(a) for a in (citation.authors or [])]
                    ),
                    year=canon_year,
                    venue=legal_res.canonical_authority or "Hệ thống Pháp luật Việt Nam (VBQPPL)",
                    score=0.95,
                    confidence=0.95,
                    cached=True,
                )
                source = copy.deepcopy(source)
                source.candidates.insert(0, legal_cand)
                if "vn_legal_registry" not in source.sources_queried:
                    source.sources_queried.insert(0, "vn_legal_registry")
                if "vn_legal_registry" not in source.sources_succeeded:
                    source.sources_succeeded.insert(0, "vn_legal_registry")
            elif legal_res.is_valid and not any(
                getattr(c, "found", False) for c in (source.candidates or [])
            ):
                generic_legal_cand = SourceCandidate(
                    source_name="vn_legal_registry",
                    found=True,
                    title=citation.title or raw_text[:180],
                    authors=(
                        [legal_res.canonical_authority]
                        if legal_res.canonical_authority
                        else [str(a) for a in (citation.authors or [])]
                    ),
                    year=str(citation.year) if citation.year else None,
                    venue=citation.venue or "Văn bản quy phạm pháp luật Việt Nam",
                    score=0.85,
                    confidence=0.85,
                    cached=True,
                )
                source = copy.deepcopy(source)
                source.candidates.insert(0, generic_legal_cand)
                if "vn_legal_registry" not in source.sources_queried:
                    source.sources_queried.insert(0, "vn_legal_registry")
                if "vn_legal_registry" not in source.sources_succeeded:
                    source.sources_succeeded.insert(0, "vn_legal_registry")

            has_legal_cand = any(getattr(c, "found", False) for c in (source.candidates or []))
            if is_fabricated_legal:
                legal_features = MatchFeatures(
                    title_sim_fuzzy=0.10,
                    author_jaccard=0.0,
                    year_distance=999,
                    source_consensus=0,
                    has_scholarly_candidate=False,
                    html_meta=hm_dict_early,
                    html_meta_title_sim=hm_title_sim_early,
                )
            elif legal_res.is_valid:
                legal_features = MatchFeatures(
                    title_sim_fuzzy=1.0,
                    author_jaccard=1.0,
                    year_distance=0,
                    source_consensus=1,
                    has_scholarly_candidate=True,
                    html_meta=hm_dict_early,
                    html_meta_title_sim=hm_title_sim_early,
                )
            else:
                legal_features = MatchFeatures(
                    title_sim_fuzzy=(
                        1.0 if "title" not in legal_res.mismatched_fields else 0.50
                    ),
                    author_jaccard=(
                        1.0 if "authors" not in legal_res.mismatched_fields else 0.40
                    ),
                    year_distance=0 if "year" not in legal_res.mismatched_fields else 1,
                    source_consensus=1 if has_legal_cand else 0,
                    has_scholarly_candidate=has_legal_cand,
                    html_meta=hm_dict_early,
                    html_meta_title_sim=hm_title_sim_early,
                )
            legal_rules = list(legal_res.triggered_rules)
            legal_reasoning = legal_res.reasoning
            if self.enable_content_alignment and not is_fabricated_legal:
                if precomputed_features is not None and precomputed_features.context_source:
                    legal_features.context_source = precomputed_features.context_source
                legal_ctx = effective_context or (
                    getattr(precomputed_features, "best_cited_sentence", None)
                    if precomputed_features is not None
                    else None
                )
                if legal_ctx:
                    self._evaluate_cross_lingual_context_alignment(
                        citation, source, legal_features, legal_ctx
                    )
                    if (
                        getattr(legal_features, "cross_lingual_detected", False)
                        and getattr(legal_features, "content_is_aligned", False)
                    ):
                        if "R-CROSS-LINGUAL-ALIGNMENT" not in legal_rules:
                            legal_rules.append("R-CROSS-LINGUAL-ALIGNMENT")
                        legal_reasoning = self._enhance_reasoning_with_neural(
                            legal_res.reasoning,
                            legal_features,
                            legal_rules,
                            source=source,
                            citation_context=legal_ctx,
                        )
            if not legal_res.is_valid:
                return CitationVerdict(
                    citation=citation,
                    label=(
                        ValidationLabel.SUSPECTED_HALLUCINATION
                        if is_fabricated_legal
                        else ValidationLabel.METADATA_ERROR
                    ),
                    confidence=0.92 if is_fabricated_legal else 0.90,
                    matched_source=source,
                    features=legal_features,
                    reasoning=legal_reasoning,
                    triggered_rules=legal_rules,
                    mismatched_fields=legal_res.mismatched_fields,
                )
            return self._apply_dead_link_exception(
                CitationVerdict(
                    citation=citation,
                    label=ValidationLabel.RESOURCE,
                    confidence=0.95 if legal_res.is_verified_statute else 0.85,
                    matched_source=source,
                    features=legal_features,
                    reasoning=legal_reasoning,
                    triggered_rules=legal_rules,
                    mismatched_fields=[],
                ),
                source,
            )

        # --- Check 4: Unified RetrievalOrchestrator web/documentation resource check ---
        if (
            not has_fake_url_early
            and not is_dead_url_early
            and not has_url_mismatch_early
            and not has_html_doi_candidate
            and not has_specialist_candidate
            and not specialist_explicitly_not_found
            and not specialist_confirmed_not_found
            and not has_rejected_github_subpath
            and RetrievalOrchestrator.is_web_or_legal_resource(citation)
        ):
            url_stat = getattr(source, "url_status", None)
            archive_url = getattr(source, "archive_url", None)
            if url_stat == "archived_alive":
                http_note = f" (Wayback Machine snapshot: {archive_url or 'archive.org'})"
                res_rules = ["R-WAYBACK-ARCHIVED", "R-WEB-RESOURCE"]
            elif url_stat in ("alive", "restricted_alive"):
                http_note = f" (HTTP {getattr(source, 'url_status_code', None) or 200} OK)"
                res_rules = ["R-WEB-RESOURCE"]
            else:
                http_note = ""
                res_rules = ["R-WEB-RESOURCE"]
            return CitationVerdict(
                citation=citation,
                label=ValidationLabel.RESOURCE,
                confidence=0.95 if url_stat != "archived_alive" else 0.90,
                matched_source=source,
                features=MatchFeatures(
                    has_scholarly_candidate=any(
                        bool(getattr(c, "found", False)) for c in (source.candidates or [])
                    ),
                    html_meta=hm_dict_early,
                    html_meta_title_sim=hm_title_sim_early,
                ),
                reasoning=f"Web/documentation resource detected{http_note}: {raw_text[:70]}... (non-scholarly URL resource)",
                triggered_rules=res_rules,
                mismatched_fields=[],
                archive_url=archive_url,
            )

        # Debug aid: if raw_text starts with URL scheme but didn't match, log it.
        if re.match(r'^(https?://|www\.)', stripped_text, re.IGNORECASE):
            logger.debug(
                f"URL-like raw_text but no RESOURCE match: raw='{raw_text[:80]}' "
                f"url_candidate='{url_candidate[:80]}'"
            )

        # FIX Bug 5: Check for known seminal papers first (skip if fake URL or fabricated DOI)
        # FIX v1.5: Now checks title similarity to detect METADATA_ERROR
        has_fake_url, _ = _is_fake_url(citation.url)
        has_fabricated_doi = self.rules._is_fabricated_doi(effective_input_doi)
        _norm_cit_t = (citation.title or "").strip().rstrip(".,;").lower()
        _norm_cit_v = (citation.venue or "").strip().rstrip(".,;").lower()
        _is_titleless_ref_entry = (
            citation.citation_type == CitationType.REFERENCE_LIST
            and (not _norm_cit_t or (bool(_norm_cit_v) and _norm_cit_t == _norm_cit_v))
        )
        is_known, paper_info = RetrievalOrchestrator.is_known_paper(citation)
        if (
            is_known
            and paper_info
            and not has_fake_url
            and not has_fake_url_early
            and url_stat_early != "fake_domain"
            and not has_fabricated_doi
            and not _is_titleless_ref_entry
        ):
            known_year = paper_info.get("year") or (
                str(citation.year)[:4] if citation.year else None
            )
            # Create a synthetic SourceCandidate from known paper info (preserving abstract)
            known_authors = paper_info.get("authors", [])
            known_doi = paper_info.get("doi")
            existing_abs = paper_info.get("abstract") or next(
                (
                    c.abstract
                    for c in source.candidates
                    if getattr(c, "abstract", None)
                    and (
                        c.source_name == "known_papers"
                        or (known_doi and c.doi and str(c.doi).lower() == str(known_doi).lower())
                        or (known_authors and author_match_score(known_authors, list(c.authors or [])) >= 0.50)
                    )
                ),
                None,
            )
            known_candidate = SourceCandidate(
                source_name="known_papers",
                found=True,
                title=paper_info.get("title"),
                doi=paper_info.get("doi"),
                authors=known_authors,
                year=known_year,
                venue=paper_info.get("venue"),
                abstract=existing_abs,
                confidence=0.95,
                score=1.0,
            )

            # Avoid duplicating known_papers if RetrievalOrchestrator already injected it
            other_cands = [
                c for c in source.candidates if c.source_name != "known_papers"
            ]
            other_queried = [
                s for s in source.sources_queried if s != "known_papers"
            ]
            other_succeeded = [
                s for s in source.sources_succeeded if s != "known_papers"
            ]

            # FIX v1.5: Check title similarity to detect METADATA_ERROR
            # If citation has a title and it doesn't match the known paper's title:
            # First check if a live/local_db source already found a real paper matching citation.title
            # (e.g., another paper by the same first author in the same year, like Kaiser & Bengio 2016).
            citation_title = citation.title
            known_title = paper_info.get("title", "")

            if citation_title and known_title:
                # Calculate title similarity using unified symmetric containment-aware title matcher
                title_sim = self.feature_calculator._compute_title_similarity(
                    citation_title, known_title, is_raw_fallback=False
                )
                title_sim_threshold = 0.5  # Below this = likely wrong title

                known_t_low = known_title.lower().strip()
                is_chapter_in_known_book = len(known_t_low) >= 6 and (
                    known_t_low in (citation.venue or "").lower()
                    or bool(
                        re.search(
                            rf"\bin\s+{re.escape(known_t_low)}\b",
                            (citation.raw_text or "").lower(),
                        )
                    )
                )

                if title_sim < title_sim_threshold and not is_chapter_in_known_book:
                    # Check if a live/local_db source already found a real paper matching citation.title
                    # (e.g., another paper by the same first author in the same year, like Kaiser & Bengio 2016)
                    has_real_matching_candidate = any(
                        cand.found
                        and cand.title
                        and self.feature_calculator._compute_title_similarity(
                            citation_title, cand.title, is_raw_fallback=False
                        )
                        >= 0.70
                        and (
                            not citation.authors
                            or author_match_score(citation.authors, list(cand.authors or [])) >= 0.50
                        )
                        for cand in other_cands
                    )
                    if not has_real_matching_candidate:
                        # Title doesn't match and no other real paper matched → check whether
                        # this is a spliced/chimeric DOI hallucination before returning METADATA_ERROR.
                        agreeing_other_cands = [
                            c
                            for c in other_cands
                            if (known_doi and c.doi and str(c.doi).lower() == str(known_doi).lower())
                            or (known_authors and author_match_score(known_authors, list(c.authors or [])) >= 0.50)
                        ]
                        enhanced_source = SourceResult(
                            citation_raw=source.citation_raw,
                            candidates=[known_candidate] + agreeing_other_cands,
                            sources_queried=["known_papers"] + other_queried,
                            sources_succeeded=["known_papers"] + other_succeeded,
                            sources_failed=source.sources_failed,
                            api_exhausted=source.api_exhausted,
                            url_status=source.url_status,
                            url_status_code=source.url_status_code,
                            archive_url=getattr(source, "archive_url", None),
                            is_retracted=getattr(source, "is_retracted", False),
                            html_meta=getattr(source, "html_meta", None),
                            repaired_doi=_src_repaired_doi,
                            raw_extracted_doi=_src_raw_extracted_doi,
                        )
                        features = self.feature_calculator.compute(citation, enhanced_source, effective_context)
                        if is_bib_only:
                            _clear_non_prose_alignment_features(features, context_source="bibliography_only")
                        elif is_uncited_ref:
                            _clear_non_prose_alignment_features(features)
                        else:
                            self._evaluate_cross_lingual_context_alignment(
                                citation, enhanced_source, features, effective_context
                            )
                        features.html_meta = hm_dict_early
                        features.html_meta_title_sim = hm_title_sim_early
                        features.has_scholarly_candidate = True
                        is_cross_lingual_kp = (
                            bool(getattr(features, "cross_lingual_title_detected", False))
                            and float(getattr(features, "cross_lingual_title_sim", 0.0) or 0.0) >= 0.58
                        )
                        has_doi_matched_other_cand = bool(
                            effective_input_doi
                            and any(
                                c.found and c.doi and FeatureCalculator._doi_matches(effective_input_doi, c.doi)
                                for c in other_cands
                            )
                        )
                        has_known_doi_conflict = bool(
                            effective_input_doi
                            and known_doi
                            and not FeatureCalculator._doi_matches(effective_input_doi, known_doi)
                            and "10.48550/arxiv" not in str(effective_input_doi).lower()
                            and "10.48550/arxiv" not in str(known_doi).lower()
                        )
                        norm_kp_title_sim = title_similarity(citation_title, known_title)
                        is_chimeric_known_bypass = bool(
                            not is_cross_lingual_kp
                            and effective_input_doi
                            and norm_kp_title_sim < 0.30
                            and (has_doi_matched_other_cand or has_known_doi_conflict)
                        )
                        if not is_chimeric_known_bypass:
                            kp_rules = ["R-KNOWN-PAPER", "R-TITLE-MISMATCH"]
                            kp_reason = (
                                f"Known author '{citation.authors[0] if citation.authors else 'unknown'}' found, "
                                f"but title '{citation_title}' does not match known paper '{known_title}' "
                                f"(similarity: {title_sim:.2f}). This appears to be a wrong title attribution."
                            )
                            if is_cross_lingual_kp:
                                kp_rules.append("R-CROSS-LINGUAL-TITLE-MATCH")
                                xl_sim = float(getattr(features, "cross_lingual_title_sim", 0.0) or 0.0)
                                kp_reason = (
                                    f"Cross-lingual translated title detected (VI ↔ EN semantic alignment={xl_sim:.2f}). "
                                    f"Matched known publication, but foreign-language titles must be preserved in their "
                                    f"original language without translation."
                                )
                            if (
                                self.enable_content_alignment
                                and effective_context
                                and not is_bib_only
                                and not is_uncited_ref
                                and getattr(features, "cross_lingual_detected", False)
                                and getattr(features, "content_is_aligned", False)
                                and "R-CROSS-LINGUAL-ALIGNMENT" not in kp_rules
                            ):
                                kp_rules.append("R-CROSS-LINGUAL-ALIGNMENT")
                                kp_reason = self._enhance_reasoning_with_neural(
                                    kp_reason,
                                    features,
                                    kp_rules,
                                    source=enhanced_source,
                                    citation_context=effective_context,
                                )

                            return self._apply_dead_link_exception(
                                CitationVerdict(
                                    citation=citation,
                                    label=ValidationLabel.METADATA_ERROR,
                                    confidence=0.75,
                                    matched_source=enhanced_source,
                                    features=features,
                                    reasoning=kp_reason,
                                    triggered_rules=kp_rules,
                                    mismatched_fields=["title"],
                                ),
                                enhanced_source,
                            )
                    # Otherwise fall through to normal verification of the real matching / chimeric candidate
                else:
                    # Before locking onto `_KNOWN_PAPERS`, verify `other_cands` does not already
                    # match a DIFFERENT real paper by the same (author, year) (e.g., two seminal
                    # works by the same lead author in one year with distinct DOIs/arXiv IDs).
                    _kp_t_sim_pre = (
                        self.feature_calculator._compute_title_similarity(
                            citation_title, known_title, is_raw_fallback=False
                        )
                        if (citation_title and known_title)
                        else 1.0
                    )
                    _has_distinct_real_sibling = bool(
                        citation_title
                        and _kp_t_sim_pre < 0.85
                        and any(
                            cand.found
                            and cand.title
                            and self.feature_calculator._compute_title_similarity(
                                citation_title, cand.title, is_raw_fallback=False
                            )
                            >= 0.85
                            and (
                                not citation.authors
                                or author_match_score(citation.authors, list(cand.authors or [])) >= 0.50
                            )
                            and (
                                (
                                    effective_input_doi
                                    and cand.doi
                                    and FeatureCalculator._doi_matches(str(effective_input_doi), str(cand.doi))
                                    and (not known_doi or not FeatureCalculator._doi_matches(str(effective_input_doi), str(known_doi)))
                                )
                                or (
                                    self.feature_calculator._compute_title_similarity(
                                        citation_title, cand.title, is_raw_fallback=False
                                    )
                                    >= _kp_t_sim_pre + 0.15
                                )
                            )
                            for cand in other_cands
                        )
                    )
                    if not _has_distinct_real_sibling:
                        # Title matches known paper → check DOI/year/venue consistency before VERIFIED
                        agreeing_other_cands = [
                            c
                            for c in other_cands
                            if (
                                known_doi
                                and c.doi
                                and FeatureCalculator._doi_matches(str(c.doi), str(known_doi))
                            )
                            or (
                                c.title
                                and title_similarity(c.title, known_title) >= 0.80
                                and (
                                    not known_authors
                                    or author_match_score(known_authors, list(c.authors or [])) >= 0.50
                                )
                            )
                        ]
                        if not known_candidate.venue:
                            for ag_c in agreeing_other_cands:
                                if ag_c.venue and "arxiv" not in ag_c.venue.lower():
                                    known_candidate.venue = ag_c.venue
                                    break
                            if not known_candidate.venue:
                                for ag_c in agreeing_other_cands:
                                    if ag_c.venue:
                                        known_candidate.venue = ag_c.venue
                                        break
                        if not known_candidate.abstract or len(str(known_candidate.abstract).strip()) < 40:
                            for ag_c in agreeing_other_cands:
                                if ag_c.abstract and len(str(ag_c.abstract).strip()) >= 40:
                                    known_candidate.abstract = ag_c.abstract
                                    break
                        inherited_full_authors = False
                        for ag_c in agreeing_other_cands:
                            if not ag_c.authors:
                                continue
                            is_strictly_fuller = len(ag_c.authors) > len(known_candidate.authors or [])
                            is_live_complete = (
                                ag_c.source_name not in ("local_db", "known_papers", "serpapi")
                                and len(ag_c.authors) >= len(known_candidate.authors or [])
                            )
                            if (is_strictly_fuller or is_live_complete) and not (
                                known_candidate.authors
                                and author_match_details(known_candidate.authors, ag_c.authors).only_cited
                            ):
                                known_candidate.authors = list(ag_c.authors)
                                inherited_full_authors = True
                                break

                        enhanced_source = SourceResult(
                            citation_raw=source.citation_raw,
                            candidates=[known_candidate] + agreeing_other_cands,
                            sources_queried=["known_papers"] + other_queried,
                            sources_succeeded=["known_papers"] + other_succeeded,
                            sources_failed=source.sources_failed,
                            api_exhausted=source.api_exhausted,
                            url_status=source.url_status,
                            url_status_code=source.url_status_code,
                            archive_url=getattr(source, "archive_url", None),
                            is_retracted=getattr(source, "is_retracted", False),
                            html_meta=getattr(source, "html_meta", None),
                            repaired_doi=_src_repaired_doi,
                            raw_extracted_doi=_src_raw_extracted_doi,
                        )
                        features = self.feature_calculator.compute(citation, enhanced_source, effective_context)
                        if is_bib_only:
                            _clear_non_prose_alignment_features(features, context_source="bibliography_only")
                        elif is_uncited_ref:
                            _clear_non_prose_alignment_features(features)
                        else:
                            self._evaluate_cross_lingual_context_alignment(
                                citation, enhanced_source, features, effective_context
                            )
                        features.html_meta = hm_dict_early
                        features.html_meta_title_sim = hm_title_sim_early
                        features.has_scholarly_candidate = True
                        known_rules = ["R-KNOWN-PAPER"]
                        kp_mismatched: list[str] = []
                        kp_has_substantive_abs = bool(
                            known_candidate.abstract and len(str(known_candidate.abstract).strip()) >= 40
                        )
                        kp_explicit_ctx = is_explicit_or_named_refutation_context(
                            features,
                            citation_authors=citation.authors,
                            candidate_authors=known_candidate.authors,
                            mapping_status=mapping_status,
                        )
                        kp_verified_exact_doi = bool(
                            effective_input_doi
                            and str(effective_input_doi).strip()
                            and (
                                (known_doi and FeatureCalculator._doi_matches(str(effective_input_doi).strip(), str(known_doi).strip()))
                                or any(
                                    c.doi and FeatureCalculator._doi_matches(str(effective_input_doi).strip(), str(c.doi))
                                    for c in agreeing_other_cands
                                )
                            )
                        )
                        kp_claim_contradicts = False
                        if (
                            self.enable_content_alignment
                            and effective_context
                            and not is_bib_only
                            and not is_uncited_ref
                            and kp_has_substantive_abs
                            and kp_explicit_ctx
                        ):
                            kp_claim_text = (
                                getattr(features, "best_cited_sentence", "") or effective_context
                            )
                            kp_claim_contradicts = detect_claim_abstract_contradiction(
                                kp_claim_text,
                                known_candidate.abstract,
                                known_candidate.title,
                            )
                            if kp_claim_contradicts:
                                features.stance_label = "contradiction_risk"
                                features.content_is_aligned = False
                            if getattr(features, "stance_label", "") == "contradiction_risk" and (
                                kp_claim_contradicts
                                or not kp_verified_exact_doi
                                or has_polarity_or_catastrophic_content_conflict(features)
                            ):
                                known_rules.append("R-CONTENT-MISMATCH")
                                kp_mismatched.append("content")
                        if (
                            self.enable_content_alignment
                            and effective_context
                            and not is_bib_only
                            and not is_uncited_ref
                            and getattr(features, "cross_lingual_detected", False)
                            and getattr(features, "content_is_aligned", False)
                        ):
                            known_rules.append("R-CROSS-LINGUAL-ALIGNMENT")

                        if effective_input_doi and str(effective_input_doi).strip():
                            cit_doi_str = str(effective_input_doi).strip()
                            kp_doi_str = str(known_doi).strip() if known_doi else ""
                            is_fab_kp_doi = self.rules._is_fabricated_doi(cit_doi_str)
                            matches_kp_doi = bool(
                                kp_doi_str and FeatureCalculator._doi_matches(cit_doi_str, kp_doi_str)
                            )
                            matches_agreeing_doi = any(
                                c.doi and FeatureCalculator._doi_matches(cit_doi_str, str(c.doi))
                                for c in agreeing_other_cands
                            )
                            has_doi_lookup_failure = any(
                                "no results" in str(err).lower() or "does not exist" in str(err).lower()
                                for err in (source.sources_failed or {}).values()
                            )
                            is_valid_arxiv_pub_pair = bool(
                                kp_doi_str
                                and ("10.48550/arxiv" in cit_doi_str.lower())
                                != ("10.48550/arxiv" in kp_doi_str.lower())
                                and not is_fab_kp_doi
                                and not has_doi_lookup_failure
                            )
                            if is_fab_kp_doi or (
                                kp_doi_str
                                and not matches_kp_doi
                                and not matches_agreeing_doi
                                and not is_valid_arxiv_pub_pair
                            ):
                                kp_mismatched.append("doi")
                                features.doi_exact_match = False
                                features.has_doi_conflict = True  # type: ignore[attr-defined]
                                if "R-DOI-CONFLICT" not in known_rules:
                                    known_rules.append("R-DOI-CONFLICT")

                        if (
                            citation_title
                            and known_title
                            and not is_chapter_in_known_book
                            and not getattr(features, "cross_lingual_title_detected", False)
                        ):
                            kp_title_sim = self.feature_calculator._compute_title_similarity(
                                citation_title, known_title, is_raw_fallback=False
                            )
                            kp_contra_title = _has_contradictory_title_tokens(
                                citation_title,
                                citation.raw_text,
                                known_title,
                                citation_venue=citation.venue,
                            )
                            kp_year_conflict = _has_explicit_title_year_conflict(
                                citation_title, known_title
                            )
                            cit_url_low = (citation.url or "").lower()
                            is_official_repo_tagline = bool(
                                cit_url_low
                                and any(
                                    host in cit_url_low
                                    for host in (
                                        "github.com/",
                                        "gitlab.com/",
                                        "bitbucket.org/",
                                        "huggingface.co/",
                                        "pypi.org/",
                                    )
                                )
                                and source.url_status != "dead_link"
                                and not _is_fake_url(citation.url or "")[0]
                                and ":" in citation_title
                                and ":" in known_title
                                and citation_title.split(":", 1)[0].strip().lower()
                                == known_title.split(":", 1)[0].strip().lower()
                                and bool(citation.authors)
                                and bool(known_candidate.authors)
                                and not author_match_details(
                                    citation.authors, known_candidate.authors
                                ).only_cited
                                and (features.year_distance <= self.rules.year_tolerance or features.year_distance >= 900)
                            )
                            if (
                                not is_official_repo_tagline
                                and (
                                    kp_year_conflict
                                    or kp_title_sim < 0.85
                                    or (kp_contra_title and kp_title_sim < 0.92)
                                )
                            ):
                                kp_mismatched.append("title")
                                if "R-TITLE-MISMATCH" not in known_rules:
                                    known_rules.append("R-TITLE-MISMATCH")

                        if (
                            0 < features.year_distance < 900
                            and features.year_distance > self.rules.year_tolerance
                        ):
                            kp_mismatched.append("year")

                        if citation.venue and known_candidate.venue:
                            if self.rules.check_explicit_venue_conflict(
                                citation.venue,
                                known_candidate.venue,
                                citation_doi=effective_input_doi,
                                candidate_doi=known_candidate.doi,
                                candidate_external_ids=known_candidate.external_ids,
                                doi_exact_match=bool(features.doi_exact_match),
                                is_known_paper=True,
                            ):
                                kp_mismatched.append("venue")
                                if "R-VENUE-MISMATCH" not in known_rules:
                                    known_rules.append("R-VENUE-MISMATCH")

                        if citation.authors and known_candidate.authors:
                            if inherited_full_authors:
                                if (
                                    bool(
                                        author_match_details(
                                            citation.authors, known_candidate.authors
                                        ).only_cited
                                    )
                                    and features.author_jaccard < self.rules.author_jaccard_verified
                                ):
                                    kp_mismatched.append("author")
                            elif len(known_candidate.authors) >= 2 and len(citation.authors) >= 2:
                                prefix_cited = citation.authors[: len(known_candidate.authors)]
                                if bool(
                                    author_match_details(prefix_cited, known_candidate.authors).only_cited
                                ):
                                    kp_mismatched.append("author")

                        if kp_mismatched:
                            err_reason = (
                                f"Matched known seminal paper '{paper_info.get('title')}', "
                                f"but cited metadata conflicts on {', '.join(kp_mismatched)}."
                            )
                            return self._apply_dead_link_exception(
                                CitationVerdict(
                                    citation=citation,
                                    label=ValidationLabel.METADATA_ERROR,
                                    confidence=0.78,
                                    matched_source=enhanced_source,
                                    features=features,
                                    reasoning=self._enhance_reasoning_with_neural(
                                        err_reason,
                                        features,
                                        known_rules,
                                        source=enhanced_source,
                                        citation_context=effective_context,
                                    ),
                                    triggered_rules=known_rules,
                                    mismatched_fields=kp_mismatched,
                                ),
                                enhanced_source,
                            )

                        known_note = (
                            "APIs failed but paper is well-documented."
                            if (source.sources_failed or source.api_exhausted)
                            else "Verified against curated canonical scholarly registry."
                        )
                        base_reason = (
                            f"Known seminal paper verified via known papers database: '{paper_info.get('title')}'. "
                            f"{known_note}"
                        )

                        return self._apply_dead_link_exception(
                            CitationVerdict(
                                citation=citation,
                                label=ValidationLabel.VERIFIED,
                                confidence=0.90,
                                matched_source=enhanced_source,
                                features=features,
                                reasoning=self._enhance_reasoning_with_neural(
                                    base_reason,
                                    features,
                                    known_rules,
                                    source=enhanced_source,
                                    citation_context=effective_context,
                                ),
                                triggered_rules=known_rules,
                                mismatched_fields=[],
                            ),
                            enhanced_source,
                        )
            elif citation.citation_type != CitationType.REFERENCE_LIST and not effective_input_doi:
                # Citation has no title (bare in-text callout) → VERIFIED via known paper
                if not known_candidate.abstract or len(str(known_candidate.abstract).strip()) < 40:
                    for oc in other_cands:
                        if oc.abstract and len(str(oc.abstract).strip()) >= 40:
                            known_candidate.abstract = oc.abstract
                            break
                enhanced_source = SourceResult(
                    citation_raw=source.citation_raw,
                    candidates=[known_candidate] + other_cands,
                    sources_queried=["known_papers"] + other_queried,
                    sources_succeeded=["known_papers"] + other_succeeded,
                    sources_failed=source.sources_failed,
                    api_exhausted=source.api_exhausted,
                    url_status=source.url_status,
                    url_status_code=source.url_status_code,
                    archive_url=getattr(source, "archive_url", None),
                    is_retracted=getattr(source, "is_retracted", False),
                    html_meta=getattr(source, "html_meta", None),
                    repaired_doi=_src_repaired_doi,
                    raw_extracted_doi=_src_raw_extracted_doi,
                )
                features = self.feature_calculator.compute(citation, enhanced_source, effective_context)
                if is_bib_only:
                    _clear_non_prose_alignment_features(features, context_source="bibliography_only")
                elif is_uncited_ref:
                    _clear_non_prose_alignment_features(features)
                else:
                    self._evaluate_cross_lingual_context_alignment(
                        citation, enhanced_source, features, effective_context
                    )
                features.html_meta = hm_dict_early
                features.html_meta_title_sim = hm_title_sim_early
                features.has_scholarly_candidate = True
                known_rules = ["R-KNOWN-PAPER"]
                kp_intext_has_abs = bool(
                    known_candidate.abstract and len(str(known_candidate.abstract).strip()) >= 40
                )
                kp_intext_explicit = is_explicit_or_named_refutation_context(
                    features,
                    citation_authors=citation.authors,
                    candidate_authors=known_candidate.authors,
                    mapping_status=mapping_status,
                )
                kp_intext_contradicts = False
                if (
                    self.enable_content_alignment
                    and effective_context
                    and not is_bib_only
                    and not is_uncited_ref
                    and kp_intext_has_abs
                    and kp_intext_explicit
                ):
                    kp_intext_contradicts = detect_claim_abstract_contradiction(
                        getattr(features, "best_cited_sentence", "") or effective_context,
                        known_candidate.abstract,
                        known_candidate.title,
                    )
                    if kp_intext_contradicts:
                        features.stance_label = "contradiction_risk"
                        features.content_is_aligned = False
                if (
                    self.enable_content_alignment
                    and effective_context
                    and not is_bib_only
                    and not is_uncited_ref
                    and kp_intext_has_abs
                    and kp_intext_explicit
                    and getattr(features, "stance_label", "") == "contradiction_risk"
                ):
                    known_rules.append("R-CONTENT-MISMATCH")
                    err_intext_reason = (
                        f"Matched known seminal paper '{paper_info.get('title')}', "
                        f"but in-text claim conflicts with canonical source content."
                    )
                    return self._apply_dead_link_exception(
                        CitationVerdict(
                            citation=citation,
                            label=ValidationLabel.METADATA_ERROR,
                            confidence=0.78,
                            matched_source=enhanced_source,
                            features=features,
                            reasoning=self._enhance_reasoning_with_neural(
                                err_intext_reason,
                                features,
                                known_rules,
                                source=enhanced_source,
                                citation_context=effective_context,
                            ),
                            triggered_rules=known_rules,
                            mismatched_fields=["content"],
                        ),
                        enhanced_source,
                    )
                if (
                    self.enable_content_alignment
                    and effective_context
                    and not is_bib_only
                    and not is_uncited_ref
                    and getattr(features, "cross_lingual_detected", False)
                    and getattr(features, "content_is_aligned", False)
                ):
                    known_rules.append("R-CROSS-LINGUAL-ALIGNMENT")
                known_note = (
                    "APIs failed but paper is well-documented."
                    if (source.sources_failed or source.api_exhausted)
                    else "Verified against curated canonical scholarly registry."
                )
                base_reason = (
                    f"Known seminal paper verified via known papers database: '{paper_info.get('title')}'. "
                    f"{known_note}"
                )

                return self._apply_dead_link_exception(
                    CitationVerdict(
                        citation=citation,
                        label=ValidationLabel.VERIFIED,
                        confidence=0.90,
                        matched_source=enhanced_source,
                        features=features,
                        reasoning=self._enhance_reasoning_with_neural(
                            base_reason,
                            features,
                            known_rules,
                            source=enhanced_source,
                            citation_context=effective_context,
                        ),
                        triggered_rules=known_rules,
                        mismatched_fields=[],
                    ),
                    enhanced_source,
                )

        # Compute features với context (nếu có) cho Neural content alignment
        features = (
            precomputed_features
            if precomputed_features is not None
            else self.feature_calculator.compute(citation, source, effective_context)
        )
        if is_bib_only:
            _clear_non_prose_alignment_features(features, context_source="bibliography_only")
        elif is_uncited_ref:
            _clear_non_prose_alignment_features(features)
        else:
            self._evaluate_cross_lingual_context_alignment(
                citation, source, features, effective_context
            )
            best_for_contra = source.best_candidate() if source and source.candidates else None
            if (
                self.enable_content_alignment
                and effective_context
                and best_for_contra is not None
                and best_for_contra.abstract
                and detect_claim_abstract_contradiction(
                    getattr(features, "best_cited_sentence", "") or effective_context,
                    best_for_contra.abstract,
                    best_for_contra.title,
                )
            ):
                features.stance_label = "contradiction_risk"
                features.content_is_aligned = False
        features.html_meta = hm_dict_early
        features.html_meta_title_sim = hm_title_sim_early
        has_found_scholarly_cand = any(
            bool(getattr(c, "found", False)) for c in (source.candidates or [])
        )
        features.has_scholarly_candidate = has_found_scholarly_cand

        # Apply symbolic rules với content alignment features
        effective_citation_doi = effective_input_doi
        if not effective_citation_doi and has_html_doi_candidate and features.doi_exact_match:
            effective_citation_doi = getattr(
                getattr(source, "html_meta", None), "citation_doi", None
            )

        outcome = self.rules.apply(
            features,
            source,
            mapping_status=mapping_status,
            style_profile=style_profile,
            citation_doi=effective_citation_doi,
            citation_url=citation.url,
            # NEW v1.3: Provenance tracking
            api_exhausted=api_exhausted,
            used_local_db=used_local_db,
            # NEW v1.3: Citation info for METADATA_ERROR detection
            citation_authors=citation.authors,
            citation_year=citation.year,
            citation_raw=citation.raw_text,
            citation_venue=citation.venue,
            citation_title=citation.title,
            citation_type=citation.citation_type,
        )
        if outcome.triggered_rules in (
            ["R-INCOMPLETE-METADATA"],
            ["R-URL-CONTENT-MISMATCH"],
        ):
            features.has_scholarly_candidate = False
        if has_rejected_github_subpath and outcome.label in (
            ValidationLabel.RESOURCE,
            ValidationLabel.UNRESOLVED,
        ):
            rej_ext_ids = (
                getattr(rejected_github_subpath_cand, "external_ids", None) or {}
                if rejected_github_subpath_cand is not None
                else {}
            )
            subpath_label = str(rej_ext_ids.get("github_subpath") or "").strip()
            repo_label = str(
                rej_ext_ids.get("github_repo")
                or getattr(rejected_github_subpath_cand, "title", None)
                or ""
            ).strip()
            features.has_scholarly_candidate = False
            outcome.label = ValidationLabel.SUSPECTED_HALLUCINATION
            outcome.confidence = max(0.0, 0.85 - outcome.style_penalty)
            outcome.triggered_rules = ["R-DEAD-URL"]
            outcome.mismatched_fields = ["url"]
            outcome.reasoning = (
                f"Cited GitHub repository subpath '{subpath_label}' inside '{repo_label}' "
                f"does not exist (HTTP 404). Suspected fabricated deep-link."
                if subpath_label or repo_label
                else "Cited GitHub repository subpath does not exist (HTTP 404). Suspected fabricated deep-link."
            )
        if (
            specialist_explicitly_not_found or specialist_confirmed_not_found
        ) and outcome.label == ValidationLabel.RESOURCE:
            features.has_scholarly_candidate = False
            specialist_label = ", ".join(queried_specialists) or "tech_standard"
            if specialist_confirmed_not_found:
                has_cit_url = bool(effective_url_check or citation.url)
                outcome.label = ValidationLabel.SUSPECTED_HALLUCINATION
                outcome.confidence = max(0.0, 0.85 - outcome.style_penalty)
                outcome.triggered_rules = (
                    ["R-DEAD-URL", "R-NO-CANDIDATE"]
                    if has_cit_url
                    else ["R-NO-CANDIDATE", "R-NO-SCHOLARLY-RECORD"]
                )
                outcome.mismatched_fields = ["url"] if has_cit_url else ["title"]
                outcome.reasoning = (
                    f"Authoritative specialist registry ({specialist_label}) "
                    f"explicitly reported the cited artifact/repository as not found, "
                    f"overriding web/URL resource fallback."
                )
            else:
                outcome.label = ValidationLabel.UNRESOLVED
                outcome.confidence = max(0.0, 0.45 - outcome.style_penalty)
                outcome.triggered_rules = (
                    ["R-NO-CANDIDATE", "R-RATE-LIMITED-ABSTAIN"]
                    if specialist_has_transient_err
                    else ["R-NO-CANDIDATE"]
                )
                outcome.mismatched_fields = []
                outcome.reasoning = (
                    f"Authoritative specialist registry ({specialist_label}) "
                    f"returned no matching record — abstaining from RESOURCE verdict pending verification."
                )
        if (
            not effective_input_doi
            and has_html_doi_candidate
            and outcome.label == ValidationLabel.UNRESOLVED
            and url_stat_early in ("alive", "restricted_alive")
            and not has_url_mismatch_early
            and not is_scholarly_paper_url
            and not has_rejected_github_subpath
            and not specialist_explicitly_not_found
            and not specialist_confirmed_not_found
        ):
            features.has_scholarly_candidate = False
            return CitationVerdict(
                citation=citation,
                label=ValidationLabel.RESOURCE,
                confidence=0.95,
                matched_source=source,
                features=features,
                reasoning=(
                    f"Citation URL '{effective_url_check or citation.url}' is reachable "
                    f"and matches online documentation/web resource criteria."
                ),
                triggered_rules=["R-URL-RESOURCE"],
                mismatched_fields=[],
            )

        final_rules = list(outcome.triggered_rules)
        has_active_ctx = bool(
            not is_bib_only
            and not is_uncited_ref
            and (
                effective_context
                or getattr(features, "context_source", "") == "implicit_body_discovery"
                or getattr(features, "best_cited_sentence", "")
                or float(getattr(features, "content_alignment_score", 0.0) or 0.0) > 0.0
            )
        )
        if (
            self.enable_content_alignment
            and has_active_ctx
            and getattr(features, "stance_label", "") == "contradiction_risk"
            and outcome.label not in (ValidationLabel.VERIFIED, ValidationLabel.RESOURCE)
            and "R-CONTENT-MISMATCH" not in final_rules
        ):
            final_rules.append("R-CONTENT-MISMATCH")
        if (
            self.enable_content_alignment
            and has_active_ctx
            and getattr(features, "cross_lingual_detected", False)
            and getattr(features, "content_is_aligned", False)
            and outcome.label != ValidationLabel.SUSPECTED_HALLUCINATION
            and outcome.triggered_rules != ["R-INCOMPLETE-METADATA"]
            and "R-CROSS-LINGUAL-ALIGNMENT" not in final_rules
        ):
            final_rules.append("R-CROSS-LINGUAL-ALIGNMENT")

        # Enhance reasoning với content alignment info (Neural layer feedback)
        enhanced_reasoning = self._enhance_reasoning_with_neural(
            outcome.reasoning,
            features,
            final_rules,
            source=source,
            citation_context=effective_context,
        )

        final_confidence = outcome.confidence
        if self.enable_calibration and self.hybrid_scorer is not None and outcome.confidence > 0.0:
            from integrity_checker.logic.rules import _extract_registered_no_csl_ra

            has_cand = any(getattr(c, "found", True) for c in (source.candidates or []))
            features.api_exhausted = bool(
                api_exhausted or getattr(source, "api_exhausted", False)
            )
            if _extract_registered_no_csl_ra(source):
                features.doi_ra_status = "registered_no_csl"
            final_confidence = self.hybrid_scorer.calibrate_verdict_confidence(
                symbolic_label=outcome.label.value,
                symbolic_confidence=outcome.confidence,
                features=features,
                has_candidate=has_cand,
                style_penalty=outcome.style_penalty,
                triggered_rules=final_rules,
            )
            if "R-AMBIGUOUS-MAPPING" in final_rules:
                final_confidence = min(final_confidence, self.rules.ambiguous_confidence_cap)

        return self._apply_dead_link_exception(
            CitationVerdict(
                citation=citation,
                label=outcome.label,
                confidence=final_confidence,
                matched_source=source,
                features=features,
                reasoning=enhanced_reasoning,
                triggered_rules=final_rules,
                mismatched_fields=list(outcome.mismatched_fields),
                style_penalty=outcome.style_penalty,
                domain_exception=outcome.domain_exception,
            ),
            source,
        )

    @staticmethod
    def _apply_dead_link_exception(
        verdict: CitationVerdict,
        source: SourceResult,
    ) -> CitationVerdict:
        """Post-process verdict for dead-link domain exceptions, Wayback archives, and retractions."""
        if (
            getattr(source, "url_status", None) == "dead_link"
            and verdict.label in (ValidationLabel.VERIFIED, ValidationLabel.METADATA_ERROR)
        ):
            verdict.domain_exception = True
            if "R-DOMAIN-EXCEPTION" not in verdict.triggered_rules:
                verdict.triggered_rules.append("R-DOMAIN-EXCEPTION")
            if "R-BROKEN-LINK" not in verdict.triggered_rules:
                verdict.triggered_rules.append("R-BROKEN-LINK")
            if "url" not in verdict.mismatched_fields:
                verdict.mismatched_fields.append("url")
            verdict.reasoning += (
                " [Link check: Cited URL is dead/unreachable, but scholarly record exists in academic registries.]"
            )

        archive_url = getattr(source, "archive_url", None)
        if archive_url and not verdict.archive_url:
            verdict.archive_url = archive_url

        if getattr(source, "url_status", None) == "archived_alive":
            if "R-WAYBACK-ARCHIVED" not in verdict.triggered_rules:
                verdict.triggered_rules.append("R-WAYBACK-ARCHIVED")
            if archive_url and "[Web Archive:" not in verdict.reasoning and "Wayback Machine" not in verdict.reasoning:
                verdict.reasoning += (
                    f" [Web Archive: Original URL experienced link rot, verified via Wayback Machine snapshot: {archive_url}]"
                )

        is_retracted = bool(
            getattr(source, "is_retracted", False)
            or (hasattr(source, "has_retracted_candidate") and source.has_retracted_candidate())
        )
        if is_retracted:
            if hasattr(source, "is_retracted"):
                source.is_retracted = True
            verdict.is_retracted = True
            if verdict.label in (ValidationLabel.VERIFIED, ValidationLabel.UNRESOLVED):
                verdict.label = ValidationLabel.METADATA_ERROR
            if "R-RETRACTED-PAPER" not in verdict.triggered_rules:
                verdict.triggered_rules.append("R-RETRACTED-PAPER")
            if "retracted" not in verdict.mismatched_fields:
                verdict.mismatched_fields.append("retracted")
            if "retracted_paper" not in verdict.mismatched_fields:
                verdict.mismatched_fields.append("retracted_paper")
            if "[RETRACTION WARNING:" not in verdict.reasoning:
                verdict.reasoning += (
                    " [RETRACTION WARNING: This publication has been officially RETRACTED in scholarly registries "
                    "(Retraction Watch / OpenAlex / Crossref).]"
                )
        return verdict

    def _resolve_cross_lingual_tag_direction(
        self,
        features: MatchFeatures,
        source: SourceResult | None = None,
        citation_context: str | None = None,
    ) -> str:
        """Resolve accurate cross-lingual diagnostic direction ('VI->EN' or 'EN->VI')."""
        explicit_dir = getattr(features, "_cross_lingual_direction", "")
        if explicit_dir in ("VI->EN", "EN->VI"):
            return explicit_dir

        ctx_probe = (
            citation_context
            or getattr(features, "best_cited_sentence", "")
            or ""
        ).strip()
        best_cand = source.best_candidate() if source and source.candidates else None
        src_probe = (
            f"{(best_cand.title if best_cand and best_cand.title else '') or ''} "
            f"{(getattr(best_cand, 'abstract', '') if best_cand else '') or ''}".strip()
            or (getattr(features, "best_evidence_sentence", "") or "").strip()
        )
        if ctx_probe and src_probe:
            inferred = detect_cross_lingual_direction(ctx_probe, src_probe, min_diacritics=1)
            if inferred in ("VI->EN", "EN->VI"):
                return inferred

        for item in getattr(features, "bridged_concepts", None) or []:
            sep = "→" if "→" in item else ("->" if "->" in item else "")
            if sep:
                left, right = item.split(sep, 1)
                l_vn = is_vietnamese_text(left, min_diacritics=1)
                r_vn = is_vietnamese_text(right, min_diacritics=1)
                if not l_vn and r_vn:
                    return "EN->VI"
                if l_vn and not r_vn:
                    return "VI->EN"

        return "VI->EN"

    def _enhance_reasoning_with_neural(
        self,
        symbolic_reasoning: str,
        features: MatchFeatures,
        triggered_rules: list[str],
        source: SourceResult | None = None,
        citation_context: str | None = None,
    ) -> str:
        """Enhance symbolic reasoning với Neural content alignment & evidence info."""
        if not self.enable_content_alignment:
            return symbolic_reasoning

        stance = getattr(features, "stance_label", "")
        if features.content_alignment_score > 0 or stance == "contradiction_risk":
            alignment_info = (
                f" [Neural: content alignment score={features.content_alignment_score:.2f} "
                f"({features.content_alignment_confidence})"
            )
            intent = getattr(features, "citation_intent", "")
            ev_score = getattr(features, "best_evidence_score", 0.0)
            if intent:
                alignment_info += f", intent={intent}"
            if stance:
                alignment_info += f", stance={stance}"
            if ev_score and ev_score > 0:
                alignment_info += f", evidence_sim={ev_score:.2f}"
            if getattr(features, "cross_lingual_detected", False):
                xl_dir = self._resolve_cross_lingual_tag_direction(
                    features, source=source, citation_context=citation_context
                )
                bridged = getattr(features, "bridged_concepts", None) or []
                if bridged:
                    alignment_info += f", cross_lingual={xl_dir} ({'; '.join(bridged[:3])})"
                else:
                    alignment_info += f", cross_lingual={xl_dir}"

            if stance == "contradiction_risk":
                alignment_info += " - WARNING: citation claim may contradict or be off-topic from source"
            elif features.content_is_aligned and "VERIFIED" not in triggered_rules:
                alignment_info += " - content semantically aligned with source"
            elif not features.content_is_aligned and features.content_alignment_score > 0.3:
                alignment_info += " - WARNING: content may not align with source"

            alignment_info += "]"
            return symbolic_reasoning + alignment_info

        return symbolic_reasoning
