"""Comprehensive offline regression suite for Full-Scope (L1–L5) Provenance-Scoped
Disambiguation of PDF Line-Break Hyphens in DOIs & URLs.

Covers every layer (L1–L4 backend + L5 API/serialization parity) and every invariant/P0/P1
hardening contract from ``implementation_plan.md`` & Chief Architect audit ``#20``:

1. **L1 & L2 Provenance & Extraction**
   - Real PDF extraction on ``FinalReport_Releases/CITRA_Thesis_EN.pdf`` & ``CITRA_Thesis_VN.pdf``
   - ``MuPdfParser`` L1 HTTP(S) ``LINK_URI`` extraction & safety
   - All wrap patterns (UPPERCASE, mixed real+artificial, multi-break ``k <= 3``, prefix slash,
     prefix split, dot+alpha, SICI, APA/plainnat, inline body DOIs, IEEE venue stripping,
     prose/boilerplate guards)
   - Unicode dashes (``\\u2010-\\u2014``, ``\\u2212``) + ``\\u00ad`` + ``\\u200b`` + ``\\u037e``
     parity across all 6 DOI normalizers
   - GROBID TEI ``<note type="raw_reference">`` ``"- "`` provenance + strict ``<ptr>`` rescue
     + DocumentParser L2b bidirectional recovery + safe L1 ``LINK_URI`` reconciliation
   - Strict negative provenance guards (inline 1-line typos & same-section co-occurrence isolation)

2. **L3 Retrieval, Cache, LocalDB, Wave-0, Singleflight & Wrapped URL Fallback**
   - Tier-0 LocalDB true-miss probing, chimeric primary preservation, adversarial Case C4 rejection
   - Multi-pass ``get_many()`` (2 SQLite queries for ``len(plan) >= 3`` in priority order),
     pristine shared-cache isolation, stale ``meta_key`` auto-heal (row-171 shape, sticky
     ``dead_link`` reset, ``doi=None`` + ``doi_ra`` nonexistent bypass, row immutability)
   - Wave-0 batch piggyback (Class (b) primary wins, artificial EOL promotes before cache/DB/URL,
     single-source Wave-0 promotion)
   - Single-citation Hook A (exact-DOI only, not gated by ``_six_core_only_explicit_mode``,
     skips Tier-2/``doi_ra``) & Hook B (prunes stale ``doi_ra`` nonexistent, bare wrapped DOI
     ``registered_no_csl`` rescue, ``final_res.repaired_doi`` stamped)
   - Singleflight & negative-cache isolation (wrapped vs inline typo never cross-contaminate;
     identical wrapped citations coalesce and sync both leader & follower)
   - Wrapped URL 404/410 fallback (``ALIVE``/``RESTRICTED_ALIVE``, skips ``doi.org/``, rejects
     fake URLs & soft-404, max-2 probe cap, propagates ``archive_url`` & ``_LAST_HTML_META``)

3. **L4 Pipeline Sync, Direct Checker, DB, Report API, Sandbox, Shared Reports & Serialization**
   - Full ``IntegrityPipeline`` E2E (mocked retrieval): wrapped ``[47]`` -> ``VERIFIED``,
     duplicate ref sync, multi-ref ``[9, 10]`` ``in_text_citations`` sync, ``raw_text`` intact,
     co-occurring inline typo stays ``METADATA_ERROR`` + ``R-DOI-CONFLICT``
   - Direct ``FeatureCalculator.compute()`` & ``NeuroSymbolicChecker.check()``
   - ``Repository.add_verdicts()`` JSON persistence, ``report._json_response()`` ``cited_doi``,
     ``reference_list``-preferring ``cit_url_by_raw``, repaired GROBID fallback ``cited_url``
     rewrite (including over-dehyphenated Class (b) & soft-hyphen EOL wraps)
   - Sandbox pre-``checker.check`` promotion + ``features_payload`` + public shared report allowlist
   - Serialization round-trip + legacy dict backward compatibility + ``_REPORT_CACHE_VERSION``
"""

from __future__ import annotations

import asyncio
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from integrity_checker.api import deps
from integrity_checker.api.main import create_app
from integrity_checker.api.routes import essays as essays_mod
from integrity_checker.api.routes import report as report_mod
from integrity_checker.config import get_settings
from integrity_checker.db import session as db_session_mod
from integrity_checker.db.models import (
    Base,
    CitationRecord,
    EssayRecord,
    VerdictRecord,
)
from integrity_checker.db.repository import Repository
from integrity_checker.export.bibliography_formatter import remediate_verdicts
from integrity_checker.export.docx_exporter import export_auto_healed_docx
from integrity_checker.extraction.base import Document, Page
from integrity_checker.extraction.citation_extractor import CitationExtractor
from integrity_checker.extraction.document_parser import (
    DocumentParser,
    _reconcile_refs_with_page_links,
)
from integrity_checker.extraction.grobid_adapter import _grobid_bib_to_citation
from integrity_checker.extraction.grobid_parser import parse_tei
from integrity_checker.extraction.mupdf_parser import MuPdfParser
from integrity_checker.extraction.patterns.ieee import IEEEFormat
from integrity_checker.extraction.patterns.utils import (
    apply_resolved_citation_doi,
    attach_wrap_candidates_from_raw,
    collect_line_wrap_doi_variants,
    collect_line_wrap_url_variants,
    extract_doi,
    extract_raw_wrapped_doi_pairs,
)
from integrity_checker.extraction.reference_parser import ReferenceListParser
from integrity_checker.extraction.section_segmenter import DocumentSection, SectionType
from integrity_checker.linking.citation_linker import CitationLinker
from integrity_checker.linking.duplicate_detector import DuplicateDetector
from integrity_checker.linking.statuses import CitationMappingStatus
from integrity_checker.logic.neuro_symbolic_checker import NeuroSymbolicChecker
from integrity_checker.matching.features import FeatureCalculator
from integrity_checker.models.citation import Citation, CitationType
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import (
    CitationVerdict,
    MappingMethod,
    MatchFeatures,
    ValidationLabel,
)
from integrity_checker.pipeline.integrity_pipeline import (
    _REPORT_CACHE_VERSION,
    AnalysisReport,
    IntegrityPipeline,
    _deserialize_citation,
    _match_features_from_dict,
    _serialize_citation,
    _serialize_verdict_for_json,
)
from integrity_checker.retrieval.circuit_breaker import CircuitBreakerRegistry
from integrity_checker.retrieval.html_meta_verifier import HtmlPageMeta
from integrity_checker.retrieval.link_validator import LinkCheckResult, LinkStatus
from integrity_checker.retrieval.normalization import normalize_doi
from integrity_checker.retrieval.persistent_cache import (
    POSITIVE_MATCH_TTL_SECONDS,
    PersistentVerificationCache,
    build_metadata_bound_cache_key,
)
from integrity_checker.retrieval.retrieval_orchestrator import (
    _LAST_HTML_META,
    RetrievalOrchestrator,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
THESIS_EN_PDF = REPO_ROOT / "FinalReport_Releases" / "CITRA_Thesis_EN.pdf"
THESIS_VN_PDF = REPO_ROOT / "FinalReport_Releases" / "CITRA_Thesis_VN.pdf"

PLATT_RAW_DOI = "10.7551/mit-press/1113.003.0008"
PLATT_CANON_DOI = "10.7551/mitpress/1113.003.0008"
PLATT_TITLE = "Probabilities for SV machines"
PLATT_AUTHORS = ["J. C. Platt"]
PLATT_YEAR = "2000"
PLATT_VENUE = "Advances in Large Margin Classifiers"

CHAWLA_DOI = "10.1007/978-0-387-09823-4_45"
CHAWLA_OVER_DEHYPH_DOI = "10.1007/978-0387-09823-4_45"
CHAWLA_TITLE = "Data mining for imbalanced datasets: An overview"


# =============================================================================
# Shared Offline Helpers & Stubs
# =============================================================================


class _StubScholarClient:
    """100% offline deterministic scholar client stub with optional batch support."""

    def __init__(
        self,
        name: str,
        *,
        lookup_fn=None,
        batch_dois_fn=None,
        batch_arxiv_fn=None,
    ) -> None:
        self.name = name
        self._lookup_fn = lookup_fn
        self.calls: list[Citation] = []
        self.batch_doi_calls: list[list[str]] = []
        self.batch_arxiv_calls: list[list[str]] = []
        if batch_dois_fn is not None:
            self.lookup_dois_batch = self._make_batch_dois(batch_dois_fn)
        if batch_arxiv_fn is not None:
            self.lookup_arxiv_batch = self._make_batch_arxiv(batch_arxiv_fn)

    def _make_batch_dois(self, fn):
        async def _batch(dois: list[str]) -> dict[str, SourceCandidate]:
            self.batch_doi_calls.append(list(dois))
            res = fn(dois)
            if asyncio.iscoroutine(res):
                return await res
            return res

        return _batch

    def _make_batch_arxiv(self, fn):
        async def _batch(ids: list[str]) -> dict[str, SourceCandidate]:
            self.batch_arxiv_calls.append(list(ids))
            res = fn(ids)
            if asyncio.iscoroutine(res):
                return await res
            return res

        return _batch

    async def lookup(self, citation: Citation) -> SourceCandidate:
        self.calls.append(copy.copy(citation))
        if self._lookup_fn is not None:
            res = self._lookup_fn(citation)
            if asyncio.iscoroutine(res):
                return await res
            return res
        return SourceCandidate(source_name=self.name, found=False, error="No results found")


def _offline_orchestrator(
    *,
    crossref: Any | None = None,
    openalex: Any | None = None,
    dblp: Any | None = None,
    arxiv: Any | None = None,
    openlibrary: Any | None = None,
    europepmc: Any | None = None,
    datacite: Any | None = None,
    doi_ra: Any | None = None,
    doaj: Any | None = None,
    openaire_hal: Any | None = None,
    ncbi_biorxiv: Any | None = None,
    huggingface: Any | None = None,
    tech_standard: Any | None = None,
    wikidata_opencitations: Any | None = None,
    six_core_only: bool = False,
    local_db: Any | None = None,
    persistent_cache: PersistentVerificationCache | None = None,
    link_validator: Any | None = None,
    enable_link_validation: bool = False,
) -> RetrievalOrchestrator:
    """Build a 100% offline RetrievalOrchestrator with stubbed clients (zero real HTTP)."""
    kwargs: dict[str, Any] = {
        "crossref": crossref or _StubScholarClient("crossref"),
        "openalex": openalex or _StubScholarClient("openalex"),
        "dblp": dblp or _StubScholarClient("dblp"),
        "arxiv": arxiv or _StubScholarClient("arxiv"),
        "openlibrary": openlibrary or _StubScholarClient("openlibrary"),
        "europepmc": europepmc or _StubScholarClient("europepmc"),
        "local_db": local_db,
        "use_local_db": local_db is not None,
        "persistent_cache": persistent_cache,
        "use_persistent_cache": persistent_cache is not None,
        "link_validator": link_validator,
        "enable_link_validation": enable_link_validation,
        "circuit_breakers": CircuitBreakerRegistry(),
    }
    if not six_core_only:
        kwargs.update(
            {
                "datacite": datacite or _StubScholarClient("datacite"),
                "doi_ra": doi_ra or _StubScholarClient("doi_ra"),
                "doaj": doaj or _StubScholarClient("doaj"),
                "openaire_hal": openaire_hal or _StubScholarClient("openaire_hal"),
                "ncbi_biorxiv": ncbi_biorxiv or _StubScholarClient("ncbi_biorxiv"),
                "huggingface": huggingface or _StubScholarClient("huggingface"),
                "tech_standard": tech_standard or _StubScholarClient("tech_standard"),
                "wikidata_opencitations": wikidata_opencitations
                or _StubScholarClient("wikidata_opencitations"),
            }
        )
    return RetrievalOrchestrator(**kwargs)


def _offline_doc_parser() -> DocumentParser:
    cfg = copy.deepcopy(get_settings())
    cfg.extraction.grobid.enabled = False
    return DocumentParser(config=cfg)


def _platt_candidate(
    source_name: str = "crossref",
    *,
    doi: str = PLATT_CANON_DOI,
    title: str = PLATT_TITLE,
    authors: list[str] | None = None,
    year: str = PLATT_YEAR,
    venue: str = PLATT_VENUE,
    abstract: str | None = "Probabilistic outputs for support vector machines.",
) -> SourceCandidate:
    return SourceCandidate(
        source_name=source_name,
        found=True,
        doi=doi,
        title=title,
        authors=list(authors) if authors is not None else ["John C. Platt"],
        year=year,
        venue=venue,
        abstract=abstract,
        confidence=0.98,
    )


def _platt_citation(
    *,
    doi: str = PLATT_RAW_DOI,
    wrap_candidates: list[str] | None = None,
    url: str | None = None,
    raw_text: str | None = None,
    title: str | None = PLATT_TITLE,
    authors: list[str] | None = None,
    year: str | None = PLATT_YEAR,
    venue: str | None = PLATT_VENUE,
    numeric_index: int | None = 47,
) -> Citation:
    return Citation(
        raw_text=raw_text
        or (
            '[47] J. C. Platt, "Probabilities for SV machines," in Advances in Large Margin '
            f"Classifiers, 2000, pp. 61-74, doi: {doi}."
        ),
        citation_type=CitationType.REFERENCE_LIST,
        title=title,
        authors=list(authors) if authors is not None else list(PLATT_AUTHORS),
        year=year,
        venue=venue,
        doi=doi,
        url=url,
        numeric_index=numeric_index,
        doi_wrap_candidates=list(wrap_candidates) if wrap_candidates is not None else [],
    )


def _make_sqlite_cache(tmp_path: Path, name: str = "cache.db") -> tuple[PersistentVerificationCache, Any]:
    db_path = tmp_path / name
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cache = PersistentVerificationCache(session_factory=factory)
    return cache, engine


async def _read_streaming_json(response) -> dict[str, Any]:
    chunks: list[bytes] = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode("utf-8"))
    return json.loads(b"".join(chunks).decode("utf-8"))


# =============================================================================
# 1. L1 & L2 Provenance & Extraction
# =============================================================================


class TestL1AndL2RealPdfAndLinkExtraction:
    """Real PDF extraction on CITRA_Thesis_EN/VN + MuPdfParser L1 URI capture."""

    @pytest.mark.skipif(not THESIS_EN_PDF.is_file(), reason="CITRA_Thesis_EN.pdf missing")
    def test_real_pdf_citra_thesis_en_references_47_17_48(self) -> None:
        parsed = _offline_doc_parser().parse(str(THESIS_EN_PDF), use_service_manager=False)
        by_idx = {r.numeric_index: r for r in parsed.references if r.numeric_index is not None}

        ref47 = by_idx[47]
        assert ref47.doi == PLATT_RAW_DOI
        assert ref47.doi_wrap_candidates == [PLATT_CANON_DOI]
        assert ref47.venue is not None
        assert not ref47.venue.lower().rstrip(" .,:;").endswith("doi")
        assert ", doi:" not in ref47.venue.lower()
        assert "mit-press/1113.003.0008" in ref47.raw_text or "mit-\npress" in ref47.raw_text

        ref17 = by_idx[17]
        assert ref17.doi == CHAWLA_DOI
        assert CHAWLA_OVER_DEHYPH_DOI in ref17.doi_wrap_candidates

        ref48 = by_idx[48]
        assert ref48.doi == "10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2"
        assert " " not in (ref48.doi or "")

    @pytest.mark.skipif(not THESIS_VN_PDF.is_file(), reason="CITRA_Thesis_VN.pdf missing")
    def test_real_pdf_citra_thesis_vn_preserves_legit_eol_hyphens(self) -> None:
        parsed = _offline_doc_parser().parse(str(THESIS_VN_PDF), use_service_manager=False)
        by_idx = {r.numeric_index: r for r in parsed.references if r.numeric_index is not None}

        assert by_idx[17].doi == CHAWLA_DOI
        assert by_idx[48].doi == "10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2"
        assert " " not in (by_idx[48].doi or "")
        assert by_idx[58].doi == "10.18653/v1/P18-1128"

    def test_mupdf_parser_extracts_unique_http_links_and_handles_errors(
        self, tmp_path: Path
    ) -> None:
        pdf_path = tmp_path / "links.pdf"
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_text((72, 72), "Page 1 body text " * 5)
        p1.insert_link(
            {"kind": fitz.LINK_URI, "from": fitz.Rect(72, 60, 200, 80), "uri": "https://doi.org/10.7551/mitpress/1113.003.0008"}
        )
        # Duplicate URI + non-HTTP schemes + empty host must be filtered/deduped
        p1.insert_link(
            {"kind": fitz.LINK_URI, "from": fitz.Rect(72, 90, 200, 110), "uri": "https://doi.org/10.7551/mitpress/1113.003.0008"}
        )
        p1.insert_link(
            {"kind": fitz.LINK_URI, "from": fitz.Rect(72, 120, 200, 140), "uri": "mailto:test@example.edu"}
        )
        p1.insert_link(
            {"kind": fitz.LINK_URI, "from": fitz.Rect(72, 150, 200, 170), "uri": "http://example.org/paper"}
        )
        p2 = doc.new_page()
        p2.insert_text((72, 72), "Page 2 without links " * 5)
        doc.save(str(pdf_path))
        doc.close()

        parsed = MuPdfParser().parse(str(pdf_path))
        assert parsed.pages[0].links == [
            "https://doi.org/10.7551/mitpress/1113.003.0008",
            "http://example.org/paper",
        ]
        assert parsed.pages[1].links == []
        assert parsed.metadata["page_links"] == {
            1: [
                "https://doi.org/10.7551/mitpress/1113.003.0008",
                "http://example.org/paper",
            ]
        }

        class _ExplodingPage:
            def get_links(self):
                raise RuntimeError("corrupt annotation stream")

        assert MuPdfParser._extract_page_links(_ExplodingPage()) == []


class TestL2WrapPatternsExtractorsAndGuards:
    """All wrap patterns, APA/plainnat/IEEE/inline extractors, prose guards & idempotency."""

    def test_wrap_patterns_uppercase_mixed_multibreak_slash_prefix_dot_alpha_sici(self) -> None:
        parser = ReferenceListParser()

        # 1. UPPERCASE EOL wrap
        upper_raw = (
            '[1] A. Smith, "Deep systems," IEEE Access, vol. 9, 2021, '
            "doi: 10.1109/AC-\nCESS.2021.3079639."
        )
        upper_refs = parser.parse_reference_section(upper_raw)
        assert len(upper_refs) == 1
        assert upper_refs[0].doi == "10.1109/AC-CESS.2021.3079639"
        assert upper_refs[0].doi_wrap_candidates == ["10.1109/ACCESS.2021.3079639"]

        # 2. Mixed real inline + artificial EOL hyphens: ONLY the EOL hyphen is toggled
        mixed_raw = (
            '[2] B. Lee, "Org psych review," Annu. Rev. Organ. Psychol., 2019, '
            "doi: 10.1146/annurev-or-\ngpsych-012119-044917."
        )
        mixed_refs = parser.parse_reference_section(mixed_raw)
        assert len(mixed_refs) == 1
        assert mixed_refs[0].doi == "10.1146/annurev-or-gpsych-012119-044917"
        assert mixed_refs[0].doi_wrap_candidates == [
            "10.1146/annurev-orgpsych-012119-044917"
        ]

        # 3. Multi-break (k = 2 -> 3 subsets, k = 3 -> 7 subsets, k = 4 -> capped at max_breaks=3 <= 7)
        two_break = "doi: 10.1000/al-\npha-be-\nta"
        v2 = collect_line_wrap_doi_variants(two_break, "10.1000/al-pha-be-ta")
        assert len(v2) == 3
        assert "10.1000/alpha-beta" in v2

        four_break = "doi: 10.1000/a-\nb-c-\nd-e-\nf-g-\nh"
        v4 = collect_line_wrap_doi_variants(four_break, "10.1000/a-b-c-d-e-f-g-h", max_breaks=3)
        assert len(v4) == 7

        # 4. Prefix slash & prefix split wraps
        slash_refs = parser.parse_reference_section(
            '[3] J. Platt, "Probabilities," MIT Press, 2000, doi: 10.7551/\nmitpress/1113.003.0008.'
        )
        assert slash_refs[0].doi == PLATT_CANON_DOI

        prefix_split_refs = parser.parse_reference_section(
            '[4] J. Platt, "Probabilities," MIT Press, 2000, doi: 10.\n7551/mitpress/1113.003.0008.'
        )
        assert prefix_split_refs[0].doi == PLATT_CANON_DOI

        # 5. Dot + alpha wraps
        dot1 = parser.parse_reference_section(
            '[5] K. Ng, "AI," Artificial Intelligence, 2020, doi: 10.1016/j.\nartint.2020.103299.'
        )
        assert dot1[0].doi == "10.1016/j.artint.2020.103299"

        dot2 = parser.parse_reference_section(
            '[6] M. Chen, "Bio," PLOS ONE, 2021, doi: 10.1371/journal.\npone.0123456.'
        )
        assert dot2[0].doi == "10.1371/journal.pone.0123456"

        # 6. SICI wrap (::AID-\nBDM318>3.0.CO;2-F)
        sici_raw = (
            '[7] R. Hogarth, "Judgment," J. Behav. Decis. Making, 1999, '
            "doi: 10.1002/(SICI)1099-0771(199912)12:4<257::AID-\nBDM318>3.0.CO;2-F."
        )
        sici_refs = parser.parse_reference_section(sici_raw)
        assert len(sici_refs) == 1
        assert sici_refs[0].doi == "10.1002/(SICI)1099-0771(199912)12:4<257::AID-BDM318>3.0.CO;2-F"
        assert "10.1002/(SICI)1099-0771(199912)12:4<257::AIDBDM318>3.0.CO;2-F" in sici_refs[0].doi_wrap_candidates

    def test_apa_plainnat_ieee_venue_and_inline_citation_extractor_wraps(self) -> None:
        parser = ReferenceListParser()

        # APA wrapped DOI
        apa_raw = (
            "Platt, J. C. (2000). Probabilities for SV machines. Advances in Large Margin "
            "Classifiers, 61-74. https://doi.org/10.7551/mit-\npress/1113.003.0008"
        )
        apa_refs = parser.parse_reference_section(apa_raw)
        assert len(apa_refs) == 1
        assert apa_refs[0].doi == PLATT_RAW_DOI
        assert apa_refs[0].doi_wrap_candidates == [PLATT_CANON_DOI]

        # Plainnat year-end wrapped DOI + dot+alpha
        plainnat_raw = (
            "John C. Platt. Probabilities for SV machines. MIT Press, 2000.\n"
            "https://doi.org/10.7551/mit-\npress/1113.003.0008.\n"
            "Jan de Vries. Economic history of early modern Europe. Cambridge, 2008.\n"
            "https://doi.org/10.1016/j.\nartint.2020.103299."
        )
        pn_refs = parser.parse_reference_section(plainnat_raw)
        assert len(pn_refs) == 2
        assert pn_refs[0].doi == PLATT_RAW_DOI
        assert pn_refs[0].doi_wrap_candidates == [PLATT_CANON_DOI]
        assert pn_refs[1].doi == "10.1016/j.artint.2020.103299"

        # IEEE venue stripping (doi:, https://doi.org/, schemeless doi.org/, trailing ", doi:")
        # while preserving https://doi.org/... in citation.url (Invariant #5)
        ieee = IEEEFormat()
        ieee_entry = (
            '[47] J. C. Platt, "Probabilities for SV machines," in Advances in Large Margin '
            "Classifiers, MIT Press, 2000, pp. 61-74, doi: https://doi.org/10.7551/mit-press/1113.003.0008."
        )
        parsed_ieee = ieee.parse_reference_entry(ieee_entry)
        assert parsed_ieee is not None
        assert parsed_ieee.venue is not None
        assert ", doi:" not in parsed_ieee.venue.lower()
        assert not parsed_ieee.venue.lower().rstrip(" .,:;").endswith("doi")

        ieee_schemeless = (
            '[49] A. Smith, "Study," IEEE Trans. Softw. Eng., 2021, doi: dx.doi.org/10.1109/TSE.2021.123456.'
        )
        parsed_schemeless = ieee.parse_reference_entry(ieee_schemeless)
        assert parsed_schemeless is not None
        assert "doi" not in (parsed_schemeless.venue or "").lower()

        # Invariant #5: IEEE fallback preserves https://doi.org/... in citation.url
        ieee_fallback = (
            "[50] J. C. Platt, Probabilities for SV machines, 2000. "
            "https://doi.org/10.7551/mit-press/1113.003.0008"
        )
        parsed_fb = parser.parse_reference_section(ieee_fallback)
        assert len(parsed_fb) == 1
        assert parsed_fb[0].url == f"https://doi.org/{PLATT_RAW_DOI}"

        # Inline body DOI wraps via CitationExtractor: SAME DOI both wrapped and inline on one page
        # -> wrapped occurrence gets [PLATT_CANON_DOI], inline occurrence gets []!
        extractor = CitationExtractor(include_utility=True, preserve_occurrences=True)
        body = (
            "As shown in doi: 10.7551/mit-\npress/1113.003.0008, calibration helps. "
            "Later on the same page, doi: 10.7551/mit-press/1113.003.0008 appears inline unwrapped."
        )
        inline_cits = [c for c in extractor.extract_from_text(body) if c.doi == PLATT_RAW_DOI]
        assert len(inline_cits) == 2
        assert inline_cits[0].doi_wrap_candidates == [PLATT_CANON_DOI]
        assert inline_cits[1].doi_wrap_candidates == []

        # parse_single_entry() provenance (#20 P0 #5) on bare wrapped DOI and wrapped URL
        bare_doi_cit = parser.parse_single_entry("10.7551/mit-\npress/1113.003.0008.")
        assert bare_doi_cit is not None
        assert bare_doi_cit.doi == PLATT_RAW_DOI
        assert bare_doi_cit.doi_wrap_candidates == [PLATT_CANON_DOI]

        wrapped_url_cit = parser.parse_single_entry(
            '[1] A. Smith, "Corpus," 2022. https://aclanthology.org/papers/nlp-\nbenchmark.pdf'
        )
        assert wrapped_url_cit is not None
        assert wrapped_url_cit.url == "https://aclanthology.org/papers/nlp-benchmark.pdf"
        assert wrapped_url_cit.url_wrap_candidates == [
            "https://aclanthology.org/papers/nlpbenchmark.pdf"
        ]

    def test_prose_and_boilerplate_guards_never_swallow_following_lines(self) -> None:
        # 1. Accessed / Retrieved boilerplate after hyphenated DOI must NOT be glued
        assert extract_doi("doi: 10.1000/abc-123-\nAccessed: Nov. 2026") == "10.1000/abc-123-"
        assert extract_doi("doi: 10.1000/abc-123-\nRetrieved from https://example.org") == "10.1000/abc-123-"

        # 2. Dutch/European name particle `de Vries` in APA must NOT glue onto previous DOI
        parser = ReferenceListParser()
        apa_two = (
            "Smith, A. (2020). First paper. Journal, 1(2). https://doi.org/10.1016/j.artint.2020.\n"
            "de Vries, J. (2021). Second paper. Review, 3(4)."
        )
        refs_two = parser.parse_reference_section(apa_two)
        assert len(refs_two) == 2
        assert "vries" not in (refs_two[0].doi or "").lower()

        # 3. Dot-numbered next entry `2. B. Jones`, NBSP `2.\u00a0B. Jones`, and bare-DOI `2. 10.1000/67890`
        for next_line, expected_min_refs in (
            ('2. B. Jones, "Second paper," ACM Computing Surveys, 2022.', 2),
            ('2.\u00a0B. Jones, "Second paper," ACM Computing Surveys, 2022.', 2),
            ("2. 10.1000/67890", 1),
        ):
            dot_numbered = (
                '1. A. Smith, "First paper," IEEE Access, 2021, doi: 10.1109/AC-\n'
                f"CESS.2021.3079639.\n{next_line}"
            )
            dn_refs = parser.parse_reference_section(dot_numbered)
            assert len(dn_refs) >= expected_min_refs
            assert dn_refs[0].doi == "10.1109/AC-CESS.2021.3079639"
            assert dn_refs[0].doi_wrap_candidates == ["10.1109/ACCESS.2021.3079639"]
            assert not any(c.endswith(".2") for c in dn_refs[0].doi_wrap_candidates)

        # 4. Consecutive DOI `10.1000/67890` on next line must NEVER be merged into previous DOI
        extractor = CitationExtractor(include_utility=True)
        consec = extractor.extract_from_text("See 10.1145/12345.\n10.1000/67890 in text.")
        dois = [c.doi for c in consec if c.doi]
        assert "10.1145/12345" in dois
        assert "10.1000/67890" in dois
        assert all("10.1000/67890" not in d or d == "10.1000/67890" for d in dois)

    def test_apply_resolved_citation_doi_idempotent_and_preserves_raw_text(self) -> None:
        raw_text = "[47] J. Platt. https://dx.doi.org/10.7551/mit-press/1113.003.0008."
        cit = _platt_citation(
            doi=PLATT_RAW_DOI,
            url=f"https://dx.doi.org/{PLATT_RAW_DOI}",
            raw_text=raw_text,
            wrap_candidates=[PLATT_CANON_DOI],
        )
        src = SourceResult(citation_raw=raw_text)

        changed_first = apply_resolved_citation_doi(cit, PLATT_CANON_DOI, result=src)
        assert changed_first is True
        assert cit.doi == PLATT_CANON_DOI
        assert cit.raw_extracted_doi == PLATT_RAW_DOI
        assert cit.doi_linebreak_repaired is True
        assert cit.url == f"https://doi.org/{PLATT_CANON_DOI}"
        assert cit.raw_text == raw_text  # Invariant #1: NEVER mutated
        assert src.repaired_doi == PLATT_CANON_DOI
        assert src.raw_extracted_doi == PLATT_RAW_DOI

        # Repeat call is idempotent and NEVER overwrites raw_extracted_doi
        changed_second = apply_resolved_citation_doi(cit, PLATT_CANON_DOI, result=src)
        assert changed_second is False
        assert cit.raw_extracted_doi == PLATT_RAW_DOI
        assert cit.raw_text == raw_text

        # Non-DOI url is NEVER overwritten
        cit_non_doi_url = _platt_citation(
            doi=PLATT_RAW_DOI,
            url="https://proceedings.neurips.cc/paper/2000/platt.pdf",
            raw_text=raw_text,
        )
        apply_resolved_citation_doi(cit_non_doi_url, PLATT_CANON_DOI)
        assert cit_non_doi_url.url == "https://proceedings.neurips.cc/paper/2000/platt.pdf"


class TestUnicodeDashAndSpecialCharNormalizationParity:
    """Parity across all 6 DOI normalizers + strict ASCII hyphen preservation."""

    @pytest.mark.parametrize("dash", ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"])
    def test_unicode_dashes_soft_hyphen_and_greek_semicolon_parity(self, dash: str) -> None:
        raw = f"https://dx.doi.org/10.1175/1520{dash}04\u00ad93\u200b(1950)078<0001:VOFEIT>2.0.CO\u037e2."
        expected = "10.1175/1520-0493(1950)078<0001:vofeit>2.0.co;2"

        assert normalize_doi(raw) == expected
        assert SourceResult._normalize_doi_key(raw) == expected
        assert SourceCandidate(source_name="crossref", found=True, doi=raw).fingerprint() == f"doi:{expected}"
        assert FeatureCalculator._normalize_doi_str(raw) == expected
        assert DuplicateDetector._normalize_doi(raw) == expected

        linker = CitationLinker()
        bib = Citation(
            raw_text=f"[48] Brier, 1950, {raw}",
            citation_type=CitationType.REFERENCE_LIST,
            doi=raw,
        )
        indexed = linker._index_by_doi([bib])
        assert expected in indexed
        assert linker._extract_doi(f"See {raw}") == expected

    def test_ascii_hyphen_differences_remain_distinct_across_dedup_and_linking(self) -> None:
        assert normalize_doi(PLATT_RAW_DOI) != normalize_doi(PLATT_CANON_DOI)
        assert SourceResult._normalize_doi_key(PLATT_RAW_DOI) != SourceResult._normalize_doi_key(PLATT_CANON_DOI)
        assert DuplicateDetector._normalize_doi(PLATT_RAW_DOI) != DuplicateDetector._normalize_doi(PLATT_CANON_DOI)

        # DuplicateDetector deduplicates Unicode dash == ASCII dash, but keeps mit-press != mitpress
        c_ascii = _platt_citation(doi="10.7551/mit-press/1113.003.0008", title="Paper A", numeric_index=1)
        c_en_dash = _platt_citation(doi="10.7551/mit\u2013press/1113.003.0008", title="Paper A", numeric_index=2)
        c_no_hyph = _platt_citation(doi="10.7551/mitpress/1113.003.0008", title="Paper B Completely Different", numeric_index=3)

        groups = DuplicateDetector().detect([c_ascii, c_en_dash, c_no_hyph])
        assert any(
            len(g.citations) == 2 and {c.numeric_index for c in g.citations} == {1, 2}
            for g in groups
        )
        assert not any(any(c.numeric_index == 3 for c in g.citations) for g in groups)

        # CitationLinker end-to-end link(): en-dash DOI links cleanly via DOI_EXACT,
        # while ASCII-hyphen typo `mit-press` MUST NOT link to `mitpress` (stays MISSING_REFERENCE)!
        linker = CitationLinker()
        bib_ascii = Citation(
            raw_text=f"[17] N. V. Chawla, 2010, doi: {CHAWLA_DOI}.",
            citation_type=CitationType.REFERENCE_LIST,
            authors=["N. V. Chawla"],
            year="2010",
            title=CHAWLA_TITLE,
            doi=CHAWLA_DOI,
            numeric_index=17,
            reference_id="ref-chawla",
        )
        bib_platt = _platt_citation(doi=PLATT_CANON_DOI, numeric_index=47)
        bib_platt.reference_id = "ref-platt"

        in_endash = Citation(
            raw_text="See 10.1007/978\u20130\u2013387\u201309823\u20134_45",
            citation_type=CitationType.DOI,
            doi="10.1007/978\u20130\u2013387\u201309823\u20134_45",
        )
        in_typo = Citation(
            raw_text="See 10.7551/mit-press/1113.003.0008",
            citation_type=CitationType.DOI,
            doi=PLATT_RAW_DOI,
        )
        link_result = linker.link([in_endash, in_typo], [bib_ascii, bib_platt])
        assert len(link_result.links) == 2

        endash_link, typo_link = link_result.links
        assert endash_link.status == CitationMappingStatus.MATCHED
        assert endash_link.method == MappingMethod.DOI_EXACT
        assert endash_link.reference_id == "ref-chawla"

        assert typo_link.status == CitationMappingStatus.MISSING_REFERENCE
        assert typo_link.reference_id is None


class TestGrobidDocumentParserAndNegativeProvenanceGuards:
    """GROBID TEI provenance + <ptr> rescue + L2b bidirectional + safe L1 LINK_URI + negative guards."""

    def test_grobid_tei_raw_reference_spaced_hyphen_and_strict_ptr_rescue(self) -> None:
        tei = """<?xml version="1.0" encoding="UTF-8"?>
        <TEI xmlns="http://www.tei-c.org/ns/1.0">
          <text><back><div type="references"><listBibl>
            <!-- b0: spaced hyphen in raw_reference, NO ptr -> captures wrap candidate -->
            <biblStruct xml:id="b0">
              <analytic><title level="a">Probabilities for SV machines</title></analytic>
              <monogr><imprint><date when="2000"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-press/1113.003.0008</idno>
              <note type="raw_reference">[47] J. Platt, Probabilities for SV machines, doi: 10.7551/mit- press/1113.003.0008.</note>
            </biblStruct>
            <!-- b1: broken wrapped idno rescued by clean ptr -->
            <biblStruct xml:id="b1">
              <analytic><title level="a">Probabilities for SV machines II</title></analytic>
              <monogr><imprint><date when="2000"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-press/1113.003.0008</idno>
              <ptr target="https://doi.org/10.7551/mitpress/1113.003.0008"/>
              <note type="raw_reference">[48] J. Platt, doi: 10.7551/mit- press/1113.003.0008.</note>
            </biblStruct>
            <!-- b2: CLEAN idno with hyphenated ptr -> MUST NOT downgrade clean idno! -->
            <biblStruct xml:id="b2">
              <analytic><title level="a">Clean IDNO Paper</title></analytic>
              <monogr><imprint><date when="2021"/></imprint></monogr>
              <idno type="DOI">10.7551/mitpress/1113.003.0008</idno>
              <ptr target="https://doi.org/10.7551/mit-press/1113.003.0008"/>
              <note type="raw_reference">[49] Author, doi: 10.7551/mit- press/1113.003.0008.</note>
            </biblStruct>
            <!-- b3: inline typo idno (NO spaced hyphen in raw_reference) with ptr -> MUST NOT excuse inline typo -->
            <biblStruct xml:id="b3">
              <analytic><title level="a">Inline Typo Paper</title></analytic>
              <monogr><imprint><date when="2021"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-press/1113.003.0008</idno>
              <ptr target="https://doi.org/10.7551/mitpress/1113.003.0008"/>
              <note type="raw_reference">[50] Author, doi: 10.7551/mit-press/1113.003.0008.</note>
            </biblStruct>
          </listBibl></div></back></text>
        </TEI>
        """
        out = parse_tei(tei)
        by_id = {b.id: b for b in out.bibliography}

        # b0: provenance preserved and forwarded by adapter
        assert by_id["b0"].doi == PLATT_RAW_DOI
        assert PLATT_CANON_DOI in by_id["b0"].doi_wrap_candidates
        c0 = _grobid_bib_to_citation(by_id["b0"], 0)
        assert PLATT_CANON_DOI in c0.doi_wrap_candidates

        # b1: broken wrapped idno rescued by clean ptr
        assert by_id["b1"].doi == PLATT_CANON_DOI

        # b2: clean idno NEVER downgraded to hyphenated ptr
        assert by_id["b2"].doi == PLATT_CANON_DOI

        # b3: inline typo (no wrap provenance) NOT excused by ptr
        assert by_id["b3"].doi == PLATT_RAW_DOI
        assert by_id["b3"].doi_wrap_candidates == []

        # Truncated idno (`10.7551/mit-`) rescued by clean ptr
        tei_trunc = """<?xml version="1.0" encoding="UTF-8"?>
        <TEI xmlns="http://www.tei-c.org/ns/1.0">
          <text><back><div type="references"><listBibl>
            <biblStruct xml:id="bt">
              <analytic><title level="a">Truncated IDNO Paper</title></analytic>
              <monogr><imprint><date when="2000"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-</idno>
              <ptr target="https://doi.org/10.7551/mitpress/1113.003.0008"/>
              <note type="raw_reference">[47] Platt, doi: 10.7551/mit- press/1113.003.0008.</note>
            </biblStruct>
          </listBibl></div></back></text>
        </TEI>
        """
        out_trunc = parse_tei(tei_trunc)
        assert out_trunc.bibliography[0].doi == PLATT_CANON_DOI

    def test_document_parser_regex_sections_attach_doi_and_url_wrap_candidates(self) -> None:
        dp = _offline_doc_parser()
        raw_bib = (
            '[1] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, '
            "doi: 10.7551/mit-\npress/1113.003.0008.\n"
            '[2] A. Researcher, "Open corpus," 2022. Available: '
            "https://aclanthology.org/papers/nlp-\nbenchmark.pdf\n"
        )
        sections = [
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                text=raw_bib,
                start_page=2,
                end_page=2,
            )
        ]
        refs = dp._extract_references_from_sections(sections)
        assert len(refs) == 2
        assert refs[0].doi == PLATT_RAW_DOI
        assert refs[0].doi_wrap_candidates == [PLATT_CANON_DOI]
        assert refs[1].url == "https://aclanthology.org/papers/nlp-benchmark.pdf"
        assert refs[1].url_wrap_candidates == ["https://aclanthology.org/papers/nlpbenchmark.pdf"]

    def test_document_parser_bidirectional_recovery_of_grobid_over_dehyphenated_class_b(self) -> None:
        dp = _offline_doc_parser()
        raw_bib = (
            "[17] N. V. Chawla, \"Data mining for imbalanced datasets: An overview,\" "
            "Springer, 2010, pp. 875-886, doi: 10.1007/978-0-\n387-09823-4_45.\n"
        )
        sections = [
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                text=raw_bib,
                start_page=2,
                end_page=2,
            )
        ]
        # GROBID over-dehyphenated Class (b) DOI (stripped legitimate `-` between 0 and 387)
        tei = """<?xml version="1.0" encoding="UTF-8"?>
        <TEI xmlns="http://www.tei-c.org/ns/1.0">
          <text><back><div type="references"><listBibl>
            <biblStruct xml:id="b0">
              <analytic><title level="a">Data mining for imbalanced datasets: An overview</title></analytic>
              <monogr><imprint><date when="2010"/></imprint></monogr>
              <idno type="DOI">10.1007/978-0387-09823-4_45</idno>
              <note type="raw_reference">[17] N. V. Chawla, Data mining for imbalanced datasets: An overview, 2010, doi: 10.1007/978-0387-09823-4_45.</note>
            </biblStruct>
          </listBibl></div></back></text>
        </TEI>
        """
        grobid_out = parse_tei(tei)
        assert grobid_out.is_available
        source_doc = Document(
            file_path="test.pdf",
            num_pages=2,
            pages=[Page(page_num=1, text="Intro"), Page(page_num=2, text=raw_bib)],
        )
        refs = dp._extract_references(sections, grobid_out, source_doc)
        assert len(refs) == 1
        assert refs[0].doi == CHAWLA_OVER_DEHYPH_DOI
        assert CHAWLA_DOI in refs[0].doi_wrap_candidates

        # Verify extract_raw_wrapped_doi_pairs directly emits (with_hyphen, without_hyphen, left_prefix)
        pairs = extract_raw_wrapped_doi_pairs(raw_bib)
        assert any(w == CHAWLA_DOI and wo == CHAWLA_OVER_DEHYPH_DOI for w, wo, _ in pairs)

    def test_document_parser_l2b_runs_before_l1_end_to_end_with_inline_isolation(self) -> None:
        """Prove L2b executes BEFORE L1 in DocumentParser._extract_references():
        GROBID emits 0 wrap candidates for both [1] and [2]; raw PyMuPDF bib text wraps ONLY [1].
        If L1 ran before L2b, [1] would lack wrap provenance and fail to reconcile!
        """
        dp = _offline_doc_parser()
        raw_bib = (
            '[1] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, '
            "doi: 10.7551/mit-\npress/1113.003.0008.\n"
            '[2] A. Author, "Inline Typo Control Study," Academic Review, 2022, '
            "doi: 10.7551/mit-press/1113.003.0008.\n"
        )
        sections = [
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                text=raw_bib,
                start_page=2,
                end_page=2,
            )
        ]
        # GROBID TEI has NO "- " wrap signal in raw_reference -> grobid doi_wrap_candidates == []
        tei = """<?xml version="1.0" encoding="UTF-8"?>
        <TEI xmlns="http://www.tei-c.org/ns/1.0">
          <text><back><div type="references"><listBibl>
            <biblStruct xml:id="b0">
              <analytic><title level="a">Probabilities for SV machines</title></analytic>
              <monogr><imprint><date when="2000"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-press/1113.003.0008</idno>
              <note type="raw_reference">[1] J. C. Platt, Probabilities for SV machines, 2000, doi: 10.7551/mit-press/1113.003.0008.</note>
            </biblStruct>
            <biblStruct xml:id="b1">
              <analytic><title level="a">Inline Typo Control Study</title></analytic>
              <monogr><imprint><date when="2022"/></imprint></monogr>
              <idno type="DOI">10.7551/mit-press/1113.003.0008</idno>
              <note type="raw_reference">[2] A. Author, Inline Typo Control Study, 2022, doi: 10.7551/mit-press/1113.003.0008.</note>
            </biblStruct>
          </listBibl></div></back></text>
        </TEI>
        """
        grobid_out = parse_tei(tei)
        assert all(b.doi_wrap_candidates == [] for b in grobid_out.bibliography)

        source_doc_no_links = Document(
            file_path="l2b_before_l1.pdf",
            num_pages=2,
            pages=[
                Page(page_num=1, text="Intro body page."),
                Page(page_num=2, text=raw_bib, links=[]),
            ],
        )
        baseline_refs = dp._extract_references(sections, grobid_out, source_doc_no_links)
        orig_raw_b0 = baseline_refs[0].raw_text
        orig_raw_b1 = baseline_refs[1].raw_text

        source_doc = Document(
            file_path="l2b_before_l1.pdf",
            num_pages=2,
            pages=[
                Page(page_num=1, text="Intro body page."),
                Page(
                    page_num=2,
                    text=raw_bib,
                    links=[f"https://doi.org/{PLATT_CANON_DOI}"],
                ),
            ],
        )
        refs = dp._extract_references(sections, grobid_out, source_doc)
        assert len(refs) == 2

        # [1] wrapped in raw PDF -> L2b attaches PLATT_CANON_DOI -> L1 reconciles cleanly!
        assert refs[0].doi == PLATT_CANON_DOI
        assert refs[0].doi_linebreak_repaired is True
        assert refs[0].raw_extracted_doi == PLATT_RAW_DOI
        assert refs[0].raw_text == orig_raw_b0
        assert PLATT_RAW_DOI in refs[0].raw_text

        # [2] inline 1-line typo in raw PDF -> L2b attaches [] -> L1 MUST NOT repair!
        assert refs[1].doi == PLATT_RAW_DOI
        assert refs[1].doi_linebreak_repaired is False
        assert refs[1].doi_wrap_candidates == []
        assert refs[1].raw_text == orig_raw_b1

    def test_l1_safe_link_uri_reconciliation_sici_collision_and_bib_page_scoping(self) -> None:
        bib_sections = [
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                text="References",
                start_page=2,
                end_page=2,
            )
        ]

        # 1. Valid wrapped ref + percent-encoded SICI link on bib page -> reconciles cleanly
        sici_wrapped = Citation(
            raw_text="[48] R. Hogarth, 1999, doi: 10.1002/(SICI)1099-0771(199912)12:4<257::AID-BDM318>3.0.CO;2-F.",
            citation_type=CitationType.REFERENCE_LIST,
            doi="10.1002/(SICI)1099-0771(199912)12:4<257::AIDBDM318>3.0.CO;2-F",
            doi_wrap_candidates=[
                "10.1002/(SICI)1099-0771(199912)12:4<257::AID-BDM318>3.0.CO;2-F"
            ],
        )
        sici_orig_raw = sici_wrapped.raw_text
        platt_wrapped = _platt_citation(
            doi=PLATT_RAW_DOI,
            wrap_candidates=[PLATT_CANON_DOI],
        )
        platt_orig_raw = platt_wrapped.raw_text
        # 2. Collision pair: two links share stripped key `10.1234/abcd` -> MUST abort!
        colliding_ref = Citation(
            raw_text="[99] Collision ref doi: 10.1234/ab-cd.",
            citation_type=CitationType.REFERENCE_LIST,
            doi="10.1234/ab-cd",
            doi_wrap_candidates=["10.1234/abcd"],
        )
        # 3. Inline typo (doi_wrap_candidates == []) even when bib page has clean link -> MUST NOT repair!
        inline_typo = _platt_citation(
            doi=PLATT_RAW_DOI,
            wrap_candidates=[],
            raw_text="[50] J. Platt inline typo doi: 10.7551/mit-press/1113.003.0008.",
        )

        # 4. Body-page link MUST NOT excuse ref when bib page has NO matching link!
        body_scoped_ref = Citation(
            raw_text="[51] Body-only link ref doi: 10.5555/foo-bar.",
            citation_type=CitationType.REFERENCE_LIST,
            doi="10.5555/foo-bar",
            doi_wrap_candidates=["10.5555/foobar"],
        )

        source_doc = Document(
            file_path="reconcile.pdf",
            num_pages=2,
            pages=[
                Page(
                    page_num=1,
                    text="Body page",
                    links=[
                        "https://doi.org/10.5555/foobar",
                        f"https://doi.org/{PLATT_CANON_DOI}",
                    ],
                ),
                Page(
                    page_num=2,
                    text="References",
                    links=[
                        f"https://doi.org/{PLATT_CANON_DOI}",
                        "https://doi.org/10.1002/%28SICI%291099-0771%28199912%2912:4%3C257::AID-BDM318%3E3.0.CO%3B2-F",
                        "https://doi.org/10.1234/ab-cd",
                        "https://doi.org/10.1234/abcd",
                    ],
                ),
            ],
        )

        _reconcile_refs_with_page_links(
            [platt_wrapped, sici_wrapped, colliding_ref, inline_typo, body_scoped_ref],
            bib_sections,
            source_doc,
        )

        assert platt_wrapped.doi == PLATT_CANON_DOI
        assert platt_wrapped.doi_linebreak_repaired is True
        assert platt_wrapped.raw_extracted_doi == PLATT_RAW_DOI
        assert platt_wrapped.raw_text == platt_orig_raw

        assert sici_wrapped.doi == "10.1002/(SICI)1099-0771(199912)12:4<257::AID-BDM318>3.0.CO;2-F"
        assert sici_wrapped.doi_linebreak_repaired is True
        assert sici_wrapped.raw_text == sici_orig_raw

        # Collision aborted
        assert colliding_ref.doi == "10.1234/ab-cd"
        assert colliding_ref.doi_linebreak_repaired is False

        # Inline typo (no wrap provenance) untouched
        assert inline_typo.doi == PLATT_RAW_DOI
        assert inline_typo.doi_linebreak_repaired is False

        # Body-page link ignored because bibliography page range is [2, 2]
        assert body_scoped_ref.doi == "10.5555/foo-bar"
        assert body_scoped_ref.doi_linebreak_repaired is False

        # Truncated prefix collision guard (#61 P1 #4): colliding prefix links MUST abort!
        trunc_collide = Citation(
            raw_text="[52] Truncated ref doi: 10.1234/ab-",
            citation_type=CitationType.REFERENCE_LIST,
            doi="10.1234/ab-",
        )
        _reconcile_refs_with_page_links([trunc_collide], bib_sections, source_doc)
        assert trunc_collide.doi == "10.1234/ab-"
        assert trunc_collide.doi_linebreak_repaired is False

    def test_negative_provenance_inline_typo_and_cooccurring_wrapped_isolation(self) -> None:
        parser = ReferenceListParser()

        # Pure inline 1-line hyphen typo -> []
        inline_only = (
            '[47] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, '
            "doi: 10.7551/mit-press/1113.003.0008."
        )
        refs_inline = parser.parse_reference_section(inline_only)
        assert len(refs_inline) == 1
        assert refs_inline[0].doi == PLATT_RAW_DOI
        assert refs_inline[0].doi_wrap_candidates == []

        # Same DOI appearing BOTH wrapped AND inline in one section:
        # wrapped entry gets variant, inline entry MUST get []!
        mixed_section = (
            '[1] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, '
            "doi: 10.7551/mit-\npress/1113.003.0008.\n"
            '[2] A. Author, "Unrelated Inline Typo Study," Journal, 2022, '
            "doi: 10.7551/mit-press/1113.003.0008."
        )
        refs_mixed = parser.parse_reference_section(mixed_section)
        assert len(refs_mixed) == 2
        assert refs_mixed[0].doi == PLATT_RAW_DOI
        assert refs_mixed[0].doi_wrap_candidates == [PLATT_CANON_DOI]
        assert refs_mixed[1].doi == PLATT_RAW_DOI
        assert refs_mixed[1].doi_wrap_candidates == []

        # Also verify attach_wrap_candidates_from_raw directly with reversed order (inline first)
        rev_section = (
            '[1] A. Author, "Unrelated Inline Typo Study," Journal, 2022, '
            "doi: 10.7551/mit-press/1113.003.0008.\n"
            '[2] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, '
            "doi: 10.7551/mit-\npress/1113.003.0008."
        )
        c_inline = _platt_citation(
            title="Unrelated Inline Typo Study",
            authors=["A. Author"],
            year="2022",
            numeric_index=1,
            raw_text='[1] A. Author, "Unrelated Inline Typo Study," Journal, 2022, doi: 10.7551/mit-press/1113.003.0008.',
        )
        c_wrapped = _platt_citation(
            title=PLATT_TITLE,
            authors=PLATT_AUTHORS,
            year=PLATT_YEAR,
            numeric_index=2,
            raw_text='[2] J. C. Platt, "Probabilities for SV machines," MIT Press, 2000, doi: 10.7551/mit-press/1113.003.0008.',
        )
        attach_wrap_candidates_from_raw(rev_section, [c_inline, c_wrapped])
        assert c_inline.doi_wrap_candidates == []
        assert c_wrapped.doi_wrap_candidates == [PLATT_CANON_DOI]


# =============================================================================
# 2. L3 Retrieval, Cache, LocalDB, Wave-0, Singleflight & Wrapped URL Fallback
# =============================================================================


class TestL3LocalDbCacheWave0HooksSingleflightAndUrlFallback:
    """Comprehensive offline L3 RetrievalOrchestrator tests."""

    def test_tier0_local_db_true_miss_chimeric_guard_and_case_c4_rejection(self) -> None:
        class _FakeLocalDB:
            def __init__(self, by_doi: dict[str, SimpleNamespace]) -> None:
                self._by_doi = by_doi
                self.queries: list[str] = []

            def find_by_doi(self, doi: str):
                self.queries.append(doi)
                return self._by_doi.get(doi)

            def find_by_arxiv_id(self, _aid: str):
                return None

            def search_by_title(self, *_a, **_kw):
                return []

            def log_query(self, *_a, **_kw):
                return None

        platt_paper = SimpleNamespace(
            id=47,
            doi=PLATT_CANON_DOI,
            title=PLATT_TITLE,
            authors=["John C. Platt"],
            year=2000,
            venue=PLATT_VENUE,
            abstract="Calibration probabilities for SVMs.",
            external_ids={},
        )
        unrelated_paper = SimpleNamespace(
            id=99,
            doi=PLATT_CANON_DOI,
            title="Quantum Thermodynamics of Black Hole Horizons",
            authors=["E. Hawking"],
            year=2019,
            venue="Physical Review D",
            abstract="Completely unrelated.",
            external_ids={},
        )

        # (a) Titled true None miss -> resolves alt_doi with 0 HTTP calls
        db_ok = _FakeLocalDB({PLATT_CANON_DOI: platt_paper})
        cr_spy = _StubScholarClient("crossref")
        orch_ok = _offline_orchestrator(crossref=cr_spy, local_db=db_ok)
        cit_titled = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        orig_raw_local = cit_titled.raw_text
        res_titled = orch_ok._lookup_local_db(cit_titled)
        assert res_titled is not None
        assert cit_titled.doi == PLATT_CANON_DOI
        assert cit_titled.doi_linebreak_repaired is True
        assert cit_titled.raw_extracted_doi == PLATT_RAW_DOI
        assert cit_titled.raw_text == orig_raw_local
        assert res_titled.repaired_doi == PLATT_CANON_DOI
        assert cr_spy.calls == []

        # (b) Titleless citation with matching authors -> resolves alt_doi
        cit_author_only = _platt_citation(
            title=None,
            authors=["J. Platt"],
            wrap_candidates=[PLATT_CANON_DOI],
        )
        res_author = orch_ok._lookup_local_db(cit_author_only)
        assert res_author is not None
        assert cit_author_only.doi == PLATT_CANON_DOI

        # (c) Bare wrapped DOI (title=None, authors=[]) -> resolves alt_doi
        cit_bare = _platt_citation(
            title=None,
            authors=[],
            year=None,
            venue=None,
            wrap_candidates=[PLATT_CANON_DOI],
        )
        res_bare = orch_ok._lookup_local_db(cit_bare)
        assert res_bare is not None
        assert cit_bare.doi == PLATT_CANON_DOI

        # (d) Chimeric primary DOI hit (primary EXISTS in DB with mismatched title) -> MUST NOT override!
        db_chimeric = _FakeLocalDB(
            {
                PLATT_RAW_DOI: SimpleNamespace(
                    id=10,
                    doi=PLATT_RAW_DOI,
                    title="Real Different Paper Registered At Hyphenated DOI",
                    authors=["Other Author"],
                    year=2018,
                    venue="Other Journal",
                    abstract="",
                    external_ids={},
                ),
                PLATT_CANON_DOI: platt_paper,
            }
        )
        orch_chimeric = _offline_orchestrator(local_db=db_chimeric)
        cit_chimeric = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_chimeric = orch_chimeric._lookup_local_db(cit_chimeric)
        assert res_chimeric is None
        assert cit_chimeric.doi == PLATT_RAW_DOI
        assert cit_chimeric.doi_linebreak_repaired is False
        assert PLATT_CANON_DOI not in db_chimeric.queries

        # (e) Adversarial Case C4: primary misses, alt_doi hits UNRELATED paper title -> REJECTED!
        db_c4 = _FakeLocalDB({PLATT_CANON_DOI: unrelated_paper})
        orch_c4 = _offline_orchestrator(local_db=db_c4)
        cit_c4 = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_c4 = orch_c4._lookup_local_db(cit_c4)
        assert res_c4 is None
        assert cit_c4.doi == PLATT_RAW_DOI
        assert cit_c4.doi_linebreak_repaired is False

    @pytest.mark.asyncio
    async def test_prefetch_multi_pass_get_many_priority_and_pristine_cache_isolation(
        self, tmp_path: Path
    ) -> None:
        cache, engine = _make_sqlite_cache(tmp_path, "multipass.db")
        try:
            # Seed alt2 (`10.1000/a-bc-d` -> alt1 `10.1000/abc-d` miss, alt2 `10.1000/a-bcd` hit, meta_key hit)
            alt1 = "10.1000/abc-d"
            alt2 = "10.1000/a-bcd"
            primary = "10.1000/a-b-c-d"
            title = "Priority Order Multi Break Verification Study"

            cit = Citation(
                raw_text=f"[1] Author. {title}. doi: {primary}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=title,
                authors=["Alice Smith"],
                year="2023",
                doi=primary,
                doi_wrap_candidates=[alt1, alt2],
            )
            orig_meta_key = build_metadata_bound_cache_key(cit)
            plan = RetrievalOrchestrator._cache_read_plan(cit)
            assert [k for k, _ in plan] == [
                f"doi:{primary}",
                f"doi:{alt1}",
                f"doi:{alt2}",
                orig_meta_key,
            ]
            assert len(plan) == 4

            # Seed BOTH alt2 and meta_key so priority order (alt2 > meta_key) is tested
            alt2_res = SourceResult(
                citation_raw="seed",
                candidates=[
                    SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi=alt2,
                        title=title,
                        authors=["Alice Smith"],
                        year="2023",
                        confidence=0.95,
                    )
                ],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            )
            meta_res = SourceResult(
                citation_raw="seed-meta",
                candidates=[
                    SourceCandidate(
                        source_name="openalex",
                        found=True,
                        doi="10.9999/other",
                        title=title,
                        authors=["Alice Smith"],
                        year="2023",
                        confidence=0.90,
                    )
                ],
                sources_queried=["openalex"],
                sources_succeeded=["openalex"],
            )
            cache.set(f"doi:{alt2}", alt2_res, POSITIVE_MATCH_TTL_SECONDS)
            cache.set(orig_meta_key, meta_res, POSITIVE_MATCH_TTL_SECONDS)

            get_many_calls: list[list[str]] = []
            orig_get_many = cache.get_many

            def _spy_get_many(keys: list[str]):
                get_many_calls.append(list(keys))
                return orig_get_many(keys)

            cache.get_many = _spy_get_many  # type: ignore[method-assign]

            orch = _offline_orchestrator(persistent_cache=cache)
            resolved = await orch.prefetch_identifiers([cit])

            # Exactly 2 SQLite get_many() queries for len(plan) == 4!
            assert len(get_many_calls) == 2
            assert get_many_calls[0] == [f"doi:{primary}"]
            assert get_many_calls[1] == [f"doi:{alt1}", f"doi:{alt2}", orig_meta_key]
            assert id(cit) in resolved
            assert cit.doi == alt2
            assert cit.doi_linebreak_repaired is True
            assert resolved[id(cit)].repaired_doi == alt2

            # Pristine shared cache isolation: persist repaired result, then fetch with clean unwrapped citation
            orch._persist_verification_result(cit, resolved[id(cit)])
            orch._put_wave0_memory_hit(f"doi:{alt2}", resolved[id(cit)])

            clean_cit = Citation(
                raw_text=f"[9] Author. {title}. doi: {alt2}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=title,
                authors=["Alice Smith"],
                year="2023",
                doi=alt2,
            )
            clean_sql_hit = await orch._resolve_from_verification_caches(clean_cit)
            assert clean_sql_hit is not None
            assert clean_sql_hit.repaired_doi is None
            assert clean_sql_hit.raw_extracted_doi is None
            assert clean_cit.doi_linebreak_repaired is False

            # Also verify Wave-0 memory cache directly stays pristine
            mem_direct = orch._get_wave0_memory_hit(f"doi:{alt2}")
            assert mem_direct is not None
            assert mem_direct.repaired_doi is None
            assert mem_direct.raw_extracted_doi is None

            # Verify full priority chain: primary > alt1 > alt2 > meta_key
            alt1_res = SourceResult(
                citation_raw="seed-alt1",
                candidates=[
                    SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi=alt1,
                        title=title,
                        authors=["Alice Smith"],
                        year="2023",
                        confidence=0.96,
                    )
                ],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            )
            cache.set(f"doi:{alt1}", alt1_res, POSITIVE_MATCH_TTL_SECONDS)
            cit_p1 = Citation(
                raw_text=f"[2] Author. {title}. doi: {primary}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=title,
                authors=["Alice Smith"],
                year="2023",
                doi=primary,
                doi_wrap_candidates=[alt1, alt2],
            )
            res_p1 = await orch.prefetch_identifiers([cit_p1])
            assert id(cit_p1) in res_p1
            assert cit_p1.doi == alt1  # alt1 beats alt2 & meta_key!

            primary_res = SourceResult(
                citation_raw="seed-primary",
                candidates=[
                    SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi=primary,
                        title=title,
                        authors=["Alice Smith"],
                        year="2023",
                        confidence=0.97,
                    )
                ],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            )
            cache.set(f"doi:{primary}", primary_res, POSITIVE_MATCH_TTL_SECONDS)
            cit_p0 = Citation(
                raw_text=f"[3] Author. {title}. doi: {primary}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=title,
                authors=["Alice Smith"],
                year="2023",
                doi=primary,
                doi_wrap_candidates=[alt1, alt2],
            )
            get_many_calls.clear()
            res_p0 = await orch.prefetch_identifiers([cit_p0])
            assert id(cit_p0) in res_p0
            assert len(get_many_calls) == 1  # resolved in pass 1!
            assert cit_p0.doi == primary
            assert cit_p0.doi_linebreak_repaired is False
        finally:
            engine.dispose()

    @pytest.mark.asyncio
    async def test_stale_meta_key_auto_heal_row171_sticky_dead_link_and_doi_ra_bypass(
        self, tmp_path: Path
    ) -> None:
        cache, engine = _make_sqlite_cache(tmp_path, "stale_meta.db")
        try:
            # --- Case A: Row-171 shape (title hit has alt_doi + stale doi_ra nonexistent + sticky dead_link 404) ---
            cit_171 = _platt_citation(
                doi=PLATT_RAW_DOI,
                url=f"https://doi.org/{PLATT_RAW_DOI}",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            meta_key_171 = build_metadata_bound_cache_key(cit_171)
            stale_171 = SourceResult(
                citation_raw=cit_171.raw_text,
                candidates=[
                    _platt_candidate("crossref", doi=PLATT_CANON_DOI),
                    SourceCandidate(
                        source_name="doi_ra",
                        found=False,
                        error="DOI does not exist",
                        external_ids={"doi_ra_status": "nonexistent"},
                    ),
                ],
                sources_queried=["crossref", "doi_ra"],
                sources_succeeded=["crossref"],
                sources_failed={"doi_ra": "DOI does not exist"},
                url_status="dead_link",
                url_status_code=404,
                archive_url="https://web.archive.org/old",
                html_meta=HtmlPageMeta(page_title="404 Not Found"),
            )
            cache.set(meta_key_171, stale_171, POSITIVE_MATCH_TTL_SECONDS)

            validated_urls: list[str] = []

            class _FakeLinkValidator:
                async def validate_url(self, url: str) -> LinkCheckResult:
                    validated_urls.append(url)
                    return LinkCheckResult(
                        url=url,
                        status=LinkStatus.ALIVE,
                        status_code=200,
                        final_url=url,
                    )

            orch = _offline_orchestrator(
                persistent_cache=cache,
                link_validator=_FakeLinkValidator(),
                enable_link_validation=True,
            )
            healed = await orch._resolve_from_verification_caches(cit_171)
            assert healed is not None
            assert cit_171.doi == PLATT_CANON_DOI
            assert cit_171.url == f"https://doi.org/{PLATT_CANON_DOI}"
            assert cit_171.doi_linebreak_repaired is True
            assert healed.repaired_doi == PLATT_CANON_DOI
            assert healed.raw_extracted_doi == PLATT_RAW_DOI
            # Stale doi_ra pruned & sticky dead_link/archive_url/html_meta cleared and re-validated!
            assert not any(c.source_name == "doi_ra" for c in healed.candidates)
            assert "doi_ra" not in healed.sources_failed
            assert validated_urls == [f"https://doi.org/{PLATT_CANON_DOI}"]
            assert healed.url_status == "alive"
            assert healed.url_status_code == 200
            assert healed.archive_url is None
            assert healed.html_meta is None

            # Also verify row-171 auto-heal through prefetch_identifiers() batch path
            # (proving _flush_url_validations runs even when `not id_targets`)!
            validated_urls.clear()
            cit_171_batch = _platt_citation(
                doi=PLATT_RAW_DOI,
                url=f"https://doi.org/{PLATT_RAW_DOI}",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            batch_res = await orch.prefetch_identifiers([cit_171_batch])
            assert id(cit_171_batch) in batch_res
            mat_batch = batch_res[id(cit_171_batch)]
            assert cit_171_batch.doi == PLATT_CANON_DOI
            assert cit_171_batch.url == f"https://doi.org/{PLATT_CANON_DOI}"
            assert validated_urls == [f"https://doi.org/{PLATT_CANON_DOI}"]
            assert mat_batch.url_status == "alive"
            assert mat_batch.url_status_code == 200
            assert mat_batch.archive_url is None
            assert mat_batch.html_meta is None

            # Stored SQLite meta_key row MUST remain 100% unmutated!
            stored_after = cache.get(meta_key_171)
            assert stored_after is not None
            assert stored_after.url_status == "dead_link"
            assert stored_after.url_status_code == 404
            assert stored_after.archive_url == "https://web.archive.org/old"
            assert stored_after.html_meta is not None
            assert stored_after.repaired_doi is None
            assert any(c.source_name == "doi_ra" for c in stored_after.candidates)

            # --- Case B: Stale meta_key with doi=None title hit (openlibrary) + doi_ra nonexistent -> BYPASS! ---
            cit_ol = _platt_citation(
                doi=PLATT_RAW_DOI,
                title="Probabilities for SV Machines Book Edition",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            meta_key_ol = build_metadata_bound_cache_key(cit_ol)
            stale_ol = SourceResult(
                citation_raw=cit_ol.raw_text,
                candidates=[
                    SourceCandidate(
                        source_name="openlibrary",
                        found=True,
                        doi=None,
                        title="Probabilities for SV Machines Book Edition",
                        authors=["John C. Platt"],
                        year="2000",
                    ),
                    SourceCandidate(
                        source_name="doi_ra",
                        found=False,
                        external_ids={"doi_ra_status": "nonexistent"},
                    ),
                ],
                sources_queried=["openlibrary", "doi_ra"],
                sources_succeeded=["openlibrary"],
                sources_failed={"doi_ra": "DOI does not exist"},
                url_status="dead_link",
                url_status_code=404,
            )
            cache.set(meta_key_ol, stale_ol, POSITIVE_MATCH_TTL_SECONDS)

            # Wrapped citation bypasses stale row (returns None so live Wave-0/Hook A/B runs)
            assert await orch._resolve_from_verification_caches(cit_ol) is None
            assert cit_ol.doi == PLATT_RAW_DOI

            # Unwrapped citation hitting the same stale meta_key is NOT bypassed
            cit_ol_unwrapped = _platt_citation(
                doi=PLATT_RAW_DOI,
                title="Probabilities for SV Machines Book Edition",
                wrap_candidates=[],
            )
            hit_unwrapped = await orch._resolve_from_verification_caches(cit_ol_unwrapped)
            assert hit_unwrapped is not None

            # --- Case C: Stale meta_key with sources_failed["doi_ra"] only (no doi_ra candidate) -> BYPASS! ---
            cit_fail_only = _platt_citation(
                doi=PLATT_RAW_DOI,
                title="Probabilities for SV Machines Failed Map Only",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            mk_fail = build_metadata_bound_cache_key(cit_fail_only)
            cache.set(
                mk_fail,
                SourceResult(
                    citation_raw=cit_fail_only.raw_text,
                    candidates=[
                        SourceCandidate(
                            source_name="openlibrary",
                            found=True,
                            doi=None,
                            title="Probabilities for SV Machines Failed Map Only",
                            authors=["John C. Platt"],
                            year="2000",
                        )
                    ],
                    sources_queried=["openlibrary", "doi_ra"],
                    sources_succeeded=["openlibrary"],
                    sources_failed={"doi_ra": "DOI does not exist"},
                ),
                POSITIVE_MATCH_TTL_SECONDS,
            )
            assert await orch._resolve_from_verification_caches(cit_fail_only) is None

            # --- Case D: Stale meta_key clean-miss (0 found candidates) -> BYPASS for wrapped! ---
            cit_clean_miss = _platt_citation(
                doi=PLATT_RAW_DOI,
                title="Probabilities for SV Machines Clean Miss",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            mk_miss = build_metadata_bound_cache_key(cit_clean_miss)
            cache.set(
                mk_miss,
                SourceResult(
                    citation_raw=cit_clean_miss.raw_text,
                    candidates=[],
                    sources_queried=["crossref"],
                    sources_succeeded=[],
                    sources_failed={"crossref": "No results found"},
                ),
                POSITIVE_MATCH_TTL_SECONDS,
            )
            assert await orch._resolve_from_verification_caches(cit_clean_miss) is None
        finally:
            engine.dispose()

    @pytest.mark.asyncio
    async def test_wave0_batch_piggyback_primary_wins_promotion_order_and_single_source(
        self, tmp_path: Path
    ) -> None:
        cache, engine = _make_sqlite_cache(tmp_path, "wave0.db")
        try:
            # 1. Class (b) legit hyphen [17]: primary wins even when alt also in mock map
            cit_class_b = Citation(
                raw_text=f"[17] Chawla. {CHAWLA_TITLE}. doi: {CHAWLA_DOI}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=CHAWLA_TITLE,
                authors=["N. V. Chawla"],
                year="2010",
                doi=CHAWLA_DOI,
                doi_wrap_candidates=[CHAWLA_OVER_DEHYPH_DOI],
            )
            # 2. Artificial EOL hyphen [47]: primary misses, alt hits both Crossref + OpenAlex
            cit_47 = _platt_citation(
                doi=PLATT_RAW_DOI,
                url=f"https://doi.org/{PLATT_RAW_DOI}",
                wrap_candidates=[PLATT_CANON_DOI],
            )
            orig_raw_47 = cit_47.raw_text
            # 3. Single-source Wave-0 hit (only OpenAlex finds alt_doi) -> promotes cit.doi for Tier-1
            single_raw = "10.1109/AC-CESS.2021.3079639"
            single_canon = "10.1109/ACCESS.2021.3079639"
            single_title = "Single Source Wave Zero Promotion Verification"
            cit_single = Citation(
                raw_text=f"[3] Author. {single_title}. doi: {single_raw}.",
                citation_type=CitationType.REFERENCE_LIST,
                title=single_title,
                authors=["A. Researcher"],
                year="2021",
                doi=single_raw,
                doi_wrap_candidates=[single_canon],
            )

            def _oa_batch(dois: list[str]) -> dict[str, SourceCandidate]:
                out: dict[str, SourceCandidate] = {}
                if CHAWLA_DOI in dois:
                    out[CHAWLA_DOI] = SourceCandidate(
                        source_name="openalex",
                        found=True,
                        doi=CHAWLA_DOI,
                        title=CHAWLA_TITLE,
                        authors=["Nitesh V. Chawla"],
                        year="2010",
                    )
                if CHAWLA_OVER_DEHYPH_DOI in dois:
                    out[CHAWLA_OVER_DEHYPH_DOI] = SourceCandidate(
                        source_name="openalex",
                        found=True,
                        doi=CHAWLA_OVER_DEHYPH_DOI,
                        title=CHAWLA_TITLE,
                        authors=["Nitesh V. Chawla"],
                        year="2010",
                    )
                if PLATT_CANON_DOI in dois:
                    out[PLATT_CANON_DOI] = _platt_candidate("openalex")
                single_canon_norm = normalize_doi(single_canon)
                if single_canon_norm and single_canon_norm in dois:
                    out[single_canon_norm] = SourceCandidate(
                        source_name="openalex",
                        found=True,
                        doi=single_canon,
                        title=single_title,
                        authors=["A. Researcher"],
                        year="2021",
                    )
                return out

            def _cr_batch(dois: list[str]) -> dict[str, SourceCandidate]:
                out: dict[str, SourceCandidate] = {}
                if CHAWLA_DOI in dois:
                    out[CHAWLA_DOI] = SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi=CHAWLA_DOI,
                        title=CHAWLA_TITLE,
                        authors=["Nitesh V. Chawla"],
                        year="2010",
                    )
                if CHAWLA_OVER_DEHYPH_DOI in dois:
                    out[CHAWLA_OVER_DEHYPH_DOI] = SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi=CHAWLA_OVER_DEHYPH_DOI,
                        title=CHAWLA_TITLE,
                        authors=["Nitesh V. Chawla"],
                        year="2010",
                    )
                if PLATT_CANON_DOI in dois:
                    out[PLATT_CANON_DOI] = _platt_candidate("crossref")
                return out

            oa = _StubScholarClient("openalex", batch_dois_fn=_oa_batch)
            cr = _StubScholarClient("crossref", batch_dois_fn=_cr_batch)
            validated_urls: list[str] = []

            class _FakeLV:
                async def validate_url(self, url: str) -> LinkCheckResult:
                    validated_urls.append(url)
                    return LinkCheckResult(url=url, status=LinkStatus.ALIVE, status_code=200)

            synced_dois: list[str | None] = []

            class _SpyLocalDB:
                def upsert_paper(self, *_a, **_kw):
                    return 1

                def log_query(self, *_a, **_kw):
                    return None

            orch = _offline_orchestrator(
                crossref=cr,
                openalex=oa,
                local_db=_SpyLocalDB(),
                persistent_cache=cache,
                link_validator=_FakeLV(),
                enable_link_validation=True,
            )
            orig_sync = orch._sync_to_local_db

            def _spy_sync(cands, succ, *, citation=None):
                synced_dois.append(citation.doi if citation is not None else None)
                return orig_sync(cands, succ, citation=citation)

            orch._sync_to_local_db = _spy_sync  # type: ignore[method-assign]
            resolved = await orch.prefetch_identifiers([cit_class_b, cit_47, cit_single])

            # 0 extra RTT: single batch call per provider containing both primary & wrap candidates!
            assert len(oa.batch_doi_calls) == 1
            assert len(cr.batch_doi_calls) == 1
            assert PLATT_RAW_DOI in oa.batch_doi_calls[0]
            assert PLATT_CANON_DOI in oa.batch_doi_calls[0]

            # Class (b) primary wins
            assert id(cit_class_b) in resolved
            assert cit_class_b.doi == CHAWLA_DOI
            assert cit_class_b.doi_linebreak_repaired is False

            # Artificial EOL promoted BEFORE cache write, _sync_to_local_db, & URL validation!
            assert id(cit_47) in resolved
            assert cit_47.doi == PLATT_CANON_DOI
            assert cit_47.doi_linebreak_repaired is True
            assert cit_47.raw_text == orig_raw_47
            assert cit_47.url == f"https://doi.org/{PLATT_CANON_DOI}"
            assert resolved[id(cit_47)].repaired_doi == PLATT_CANON_DOI
            assert PLATT_CANON_DOI in synced_dois
            assert PLATT_RAW_DOI not in synced_dois
            assert validated_urls == [f"https://doi.org/{PLATT_CANON_DOI}"]
            # Cached under canonical DOI key (NOT broken DOI key!) and pristine (repaired_doi=None)
            cached_canon = cache.get(f"doi:{PLATT_CANON_DOI}")
            assert cached_canon is not None
            assert cached_canon.repaired_doi is None
            assert cached_canon.raw_extracted_doi is None
            assert cache.get(f"doi:{PLATT_RAW_DOI}") is None

            # Also verify Wave-0 in-memory cache (when persistent_cache is disabled) stays pristine!
            orch_mem = _offline_orchestrator(
                crossref=_StubScholarClient("crossref", batch_dois_fn=_cr_batch),
                openalex=_StubScholarClient("openalex", batch_dois_fn=_oa_batch),
                persistent_cache=None,
            )
            cit_47_mem = _platt_citation(
                doi=PLATT_RAW_DOI,
                wrap_candidates=[PLATT_CANON_DOI],
            )
            mem_resolved = await orch_mem.prefetch_identifiers([cit_47_mem])
            assert id(cit_47_mem) in mem_resolved
            assert cit_47_mem.doi == PLATT_CANON_DOI
            wave0_mem_entry = orch_mem._get_wave0_memory_hit(f"doi:{PLATT_CANON_DOI}")
            assert wave0_mem_entry is not None
            assert wave0_mem_entry.repaired_doi is None
            assert wave0_mem_entry.raw_extracted_doi is None

            # Single-source Wave-0 hit did NOT short-circuit (<2 consensus) BUT promoted cit_single.doi!
            assert id(cit_single) not in resolved
            assert cit_single.doi == single_canon
            assert cit_single.doi_linebreak_repaired is True
            assert cit_single.raw_extracted_doi == single_raw
        finally:
            engine.dispose()

    @pytest.mark.asyncio
    async def test_hook_a_exact_doi_only_six_core_mode_and_skips_tier2_and_doi_ra(self) -> None:
        # 1. Exact-DOI only: fuzzy search returning DIFFERENT DOI MUST NOT trigger Hook A promotion
        def _cr_fuzzy_wrong_doi(_cit: Citation) -> SourceCandidate:
            return SourceCandidate(
                source_name="crossref",
                found=True,
                doi="10.9999/completely-different",
                title=PLATT_TITLE,
                authors=["John C. Platt"],
                year=PLATT_YEAR,
            )

        orch_reject = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", lookup_fn=_cr_fuzzy_wrong_doi),
            openalex=_StubScholarClient("openalex"),
            six_core_only=True,
        )
        assert orch_reject._six_core_only_explicit_mode is True
        cit_rej = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_rej = await orch_reject.retrieve(cit_rej)
        assert cit_rej.doi == PLATT_RAW_DOI
        assert cit_rej.doi_linebreak_repaired is False
        assert res_rej.repaired_doi is None

        # 2. Hook A succeeds on alt_doi even under _six_core_only_explicit_mode=True AND skips Tier-2 / doi_ra
        def _lookup_exact(source_name: str):
            def _fn(cit: Citation) -> SourceCandidate:
                if normalize_doi(cit.doi) == PLATT_CANON_DOI:
                    return _platt_candidate(source_name)
                return SourceCandidate(source_name=source_name, found=False, error="No results found")

            return _fn

        tier2_datacite = _StubScholarClient("datacite")
        doi_ra_spy = _StubScholarClient("doi_ra")
        orch_six_core = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", lookup_fn=_lookup_exact("crossref")),
            openalex=_StubScholarClient("openalex", lookup_fn=_lookup_exact("openalex")),
            six_core_only=True,
        )
        assert orch_six_core._six_core_only_explicit_mode is True
        cit_six = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_six = await orch_six_core.retrieve(cit_six)
        assert cit_six.doi == PLATT_CANON_DOI
        assert cit_six.doi_linebreak_repaired is True
        assert res_six.repaired_doi == PLATT_CANON_DOI
        assert res_six.raw_extracted_doi == PLATT_RAW_DOI

        # Full 14-client mode: verify Tier-2 (datacite) and Stage 3.5 (doi_ra) are SKIPPED after Hook A!
        orch_full = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", lookup_fn=_lookup_exact("crossref")),
            openalex=_StubScholarClient("openalex", lookup_fn=_lookup_exact("openalex")),
            datacite=tier2_datacite,
            doi_ra=doi_ra_spy,
        )
        cit_full = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        orig_raw_full = cit_full.raw_text
        res_full = await orch_full.retrieve(cit_full)
        assert cit_full.doi == PLATT_CANON_DOI
        assert cit_full.raw_text == orig_raw_full
        assert res_full.repaired_doi == PLATT_CANON_DOI
        assert tier2_datacite.calls == []
        assert doi_ra_spy.calls == []

        # 3. Hook A Step A1 (0 extra probe calls when Tier-1 already returned strong-matching alt_doi!)
        cr_a1 = _StubScholarClient("crossref", lookup_fn=lambda _c: _platt_candidate("crossref"))
        oa_a1 = _StubScholarClient("openalex", lookup_fn=lambda _c: _platt_candidate("openalex"))
        orch_a1 = _offline_orchestrator(crossref=cr_a1, openalex=oa_a1, six_core_only=True)
        cit_a1 = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_a1 = await orch_a1.retrieve(cit_a1)
        assert cit_a1.doi == PLATT_CANON_DOI
        assert cit_a1.doi_linebreak_repaired is True
        assert res_a1.repaired_doi == PLATT_CANON_DOI
        assert len(cr_a1.calls) == 1
        assert len(oa_a1.calls) == 1

    @pytest.mark.asyncio
    async def test_hook_b_prunes_stale_doi_ra_nonexistent_and_rescues_bare_registered_no_csl(
        self,
    ) -> None:
        # Case 1: Crossref & OpenAlex miss both primary & alt; doi_ra returns nonexistent on primary,
        # DataCite + doi_ra confirm alt_doi in Hook B -> stale doi_ra nonexistent MUST be pruned!
        def _datacite_fn(cit: Citation) -> SourceCandidate:
            if normalize_doi(cit.doi) == PLATT_CANON_DOI:
                return _platt_candidate("datacite")
            return SourceCandidate(source_name="datacite", found=False, error="No results found")

        def _doi_ra_fn(cit: Citation) -> SourceCandidate:
            if normalize_doi(cit.doi) == PLATT_RAW_DOI:
                return SourceCandidate(
                    source_name="doi_ra",
                    found=False,
                    error="DOI does not exist",
                    external_ids={"doi_ra_status": "nonexistent"},
                )
            return SourceCandidate(source_name="doi_ra", found=False, error="No results found")

        doi_ra_client = _StubScholarClient("doi_ra", lookup_fn=_doi_ra_fn)
        orch = _offline_orchestrator(
            datacite=_StubScholarClient("datacite", lookup_fn=_datacite_fn),
            doi_ra=doi_ra_client,
        )
        cit = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        orig_raw_hook_b = cit.raw_text
        res = await orch.retrieve(cit)
        # Prove Stage 3.5 actually queried PLATT_RAW_DOI (emitting nonexistent) BEFORE Hook B pruned it!
        assert any(normalize_doi(c.doi) == PLATT_RAW_DOI for c in doi_ra_client.calls)
        assert cit.doi == PLATT_CANON_DOI
        assert cit.doi_linebreak_repaired is True
        assert cit.raw_text == orig_raw_hook_b
        assert res.repaired_doi == PLATT_CANON_DOI
        assert res.raw_extracted_doi == PLATT_RAW_DOI
        assert not any(
            (getattr(c, "external_ids", None) or {}).get("doi_ra_status") == "nonexistent"
            for c in res.candidates
        )
        assert "doi_ra" not in res.sources_failed
        verdict_b = NeuroSymbolicChecker().check(cit, res)
        assert "R-NONEXISTENT-DOI" not in verdict_b.triggered_rules
        assert verdict_b.label == ValidationLabel.VERIFIED

        # Case 2: Bare wrapped DOI rescued by `registered_no_csl` sentinel in Hook B
        def _doi_ra_bare(cit_in: Citation) -> SourceCandidate:
            if normalize_doi(cit_in.doi) == PLATT_RAW_DOI:
                return SourceCandidate(
                    source_name="doi_ra",
                    found=False,
                    error="DOI does not exist",
                    external_ids={"doi_ra_status": "nonexistent"},
                )
            if normalize_doi(cit_in.doi) == PLATT_CANON_DOI:
                return SourceCandidate(
                    source_name="doi_ra",
                    found=False,
                    doi=PLATT_CANON_DOI,
                    external_ids={"doi_ra_status": "registered_no_csl"},
                )
            return SourceCandidate(source_name="doi_ra", found=False, error="No results found")

        orch_bare = _offline_orchestrator(
            doi_ra=_StubScholarClient("doi_ra", lookup_fn=_doi_ra_bare),
        )
        bare_cit = Citation(
            raw_text=f"doi: {PLATT_RAW_DOI}",
            citation_type=CitationType.REFERENCE_LIST,
            title=None,
            authors=[],
            doi=PLATT_RAW_DOI,
            doi_wrap_candidates=[PLATT_CANON_DOI],
        )
        res_bare = await orch_bare.retrieve(bare_cit)
        assert bare_cit.doi == PLATT_CANON_DOI
        assert bare_cit.doi_linebreak_repaired is True
        assert res_bare.repaired_doi == PLATT_CANON_DOI
        assert res_bare.raw_extracted_doi == PLATT_RAW_DOI
        assert any(
            (c.external_ids or {}).get("doi_ra_status") == "registered_no_csl"
            for c in res_bare.candidates
        )
        assert not any(
            (c.external_ids or {}).get("doi_ra_status") == "nonexistent"
            for c in res_bare.candidates
        )

    @pytest.mark.asyncio
    async def test_case_c4_wrong_paper_collision_rejected_across_cache_wave0_hook_a_and_hook_b(
        self, tmp_path: Path
    ) -> None:
        """Adversarial Case C4: alt_doi resolves to an UNRELATED paper title -> Metadata Gate
        (Invariant #4, title_sim < 0.75) MUST reject promotion in shared cache, Wave-0, Hook A,
        and Hook B (including rejecting `registered_no_csl` on titled citations).
        """
        unrelated_title = "Quantum Thermodynamics of Black Hole Event Horizons"
        unrelated_authors = ["E. Hawking"]

        def _unrelated_cand(source_name: str) -> SourceCandidate:
            return SourceCandidate(
                source_name=source_name,
                found=True,
                doi=PLATT_CANON_DOI,
                title=unrelated_title,
                authors=unrelated_authors,
                year="2019",
                venue="Physical Review D",
                abstract="Completely unrelated astrophysics paper.",
                confidence=0.98,
            )

        # 1. Shared cache (`doi:{alt}` hit with unrelated paper -> returns None, no promotion)
        cache, engine = _make_sqlite_cache(tmp_path, "case_c4_cache.db")
        try:
            cache.set(
                f"doi:{PLATT_CANON_DOI}",
                SourceResult(
                    citation_raw="seed",
                    candidates=[_unrelated_cand("crossref"), _unrelated_cand("openalex")],
                    sources_queried=["crossref", "openalex"],
                    sources_succeeded=["crossref", "openalex"],
                ),
                POSITIVE_MATCH_TTL_SECONDS,
            )
            orch_cache = _offline_orchestrator(persistent_cache=cache)
            cit_cache = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
            assert await orch_cache._resolve_from_verification_caches(cit_cache) is None
            assert cit_cache.doi == PLATT_RAW_DOI
            assert cit_cache.doi_linebreak_repaired is False
        finally:
            engine.dispose()

        # 2. Wave-0 batch piggyback (Crossref + OpenAlex return unrelated paper for alt_doi -> rejected)
        def _batch_unrelated(src: str):
            def _fn(dois: list[str]) -> dict[str, SourceCandidate]:
                return {PLATT_CANON_DOI: _unrelated_cand(src)} if PLATT_CANON_DOI in dois else {}

            return _fn

        orch_w0 = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", batch_dois_fn=_batch_unrelated("crossref")),
            openalex=_StubScholarClient("openalex", batch_dois_fn=_batch_unrelated("openalex")),
        )
        cit_w0 = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        w0_res = await orch_w0.prefetch_identifiers([cit_w0])
        assert id(cit_w0) not in w0_res
        assert cit_w0.doi == PLATT_RAW_DOI
        assert cit_w0.doi_linebreak_repaired is False

        # 3. Hook A (Crossref & OpenAlex return exact doi=PLATT_CANON_DOI with unrelated title -> rejected)
        def _lookup_unrelated(src: str):
            def _fn(cit: Citation) -> SourceCandidate:
                if normalize_doi(cit.doi) == PLATT_CANON_DOI:
                    return _unrelated_cand(src)
                return SourceCandidate(source_name=src, found=False, error="No results found")

            return _fn

        orch_ha = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", lookup_fn=_lookup_unrelated("crossref")),
            openalex=_StubScholarClient("openalex", lookup_fn=_lookup_unrelated("openalex")),
            six_core_only=True,
        )
        cit_ha = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_ha = await orch_ha.retrieve(cit_ha)
        assert cit_ha.doi == PLATT_RAW_DOI
        assert cit_ha.doi_linebreak_repaired is False
        assert res_ha.repaired_doi is None

        # 4. Hook B (DataCite returns unrelated title for alt_doi AND doi_ra returns registered_no_csl
        # on a TITLED citation -> MUST NOT promote!)
        def _doi_ra_c4(cit: Citation) -> SourceCandidate:
            if normalize_doi(cit.doi) == PLATT_RAW_DOI:
                return SourceCandidate(
                    source_name="doi_ra",
                    found=False,
                    error="DOI does not exist",
                    external_ids={"doi_ra_status": "nonexistent"},
                )
            if normalize_doi(cit.doi) == PLATT_CANON_DOI:
                return SourceCandidate(
                    source_name="doi_ra",
                    found=False,
                    doi=PLATT_CANON_DOI,
                    external_ids={"doi_ra_status": "registered_no_csl"},
                )
            return SourceCandidate(source_name="doi_ra", found=False, error="No results found")

        orch_hb = _offline_orchestrator(
            datacite=_StubScholarClient("datacite", lookup_fn=_lookup_unrelated("datacite")),
            doi_ra=_StubScholarClient("doi_ra", lookup_fn=_doi_ra_c4),
        )
        cit_hb = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_hb = await orch_hb.retrieve(cit_hb)
        assert cit_hb.doi == PLATT_RAW_DOI
        assert cit_hb.doi_linebreak_repaired is False
        assert res_hb.repaired_doi is None

    @pytest.mark.asyncio
    async def test_singleflight_and_negative_cache_isolation_and_follower_sync(self) -> None:
        async def _slow_lookup(source_name: str, cit: Citation) -> SourceCandidate:
            await asyncio.sleep(0.02)
            if normalize_doi(cit.doi) == PLATT_CANON_DOI:
                return _platt_candidate(source_name)
            return SourceCandidate(source_name=source_name, found=False, error="No results found")

        cr = _StubScholarClient("crossref", lookup_fn=lambda c: _slow_lookup("crossref", c))
        oa = _StubScholarClient("openalex", lookup_fn=lambda c: _slow_lookup("openalex", c))
        orch = _offline_orchestrator(crossref=cr, openalex=oa, six_core_only=True)

        # 1. Concurrent wrapped vs inline-typo same-DOI citations NEVER cross-contaminate!
        cit_wrapped = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        cit_inline = _platt_citation(wrap_candidates=[])
        assert orch._singleflight_citation_key(
            cit_wrapped, serpapi_enabled=False
        ) != orch._singleflight_citation_key(cit_inline, serpapi_enabled=False)
        res_wrapped, res_inline = await asyncio.gather(
            orch.retrieve(cit_wrapped),
            orch.retrieve(cit_inline),
        )
        assert cit_wrapped.doi == PLATT_CANON_DOI
        assert cit_wrapped.doi_linebreak_repaired is True
        assert res_wrapped.repaired_doi == PLATT_CANON_DOI

        assert cit_inline.doi == PLATT_RAW_DOI
        assert cit_inline.doi_linebreak_repaired is False
        assert res_inline.repaired_doi is None

        # Sequential wrapped call after inline typo negative-cache STILL succeeds cleanly
        cit_wrapped_after = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        res_after = await orch.retrieve(cit_wrapped_after)
        assert cit_wrapped_after.doi == PLATT_CANON_DOI
        assert res_after.repaired_doi == PLATT_CANON_DOI

        # 2. Identical wrapped citations coalesce and sync BOTH leader & follower!
        orch2 = _offline_orchestrator(
            crossref=_StubScholarClient("crossref", lookup_fn=lambda c: _slow_lookup("crossref", c)),
            openalex=_StubScholarClient("openalex", lookup_fn=lambda c: _slow_lookup("openalex", c)),
            six_core_only=True,
        )
        w1 = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        w2 = _platt_citation(wrap_candidates=[PLATT_CANON_DOI])
        r1, r2 = await asyncio.gather(orch2.retrieve(w1), orch2.retrieve(w2))
        assert orch2._singleflight.coalesced_hits >= 1
        assert w1.doi == PLATT_CANON_DOI and w1.doi_linebreak_repaired is True
        assert w2.doi == PLATT_CANON_DOI and w2.doi_linebreak_repaired is True
        assert r1.repaired_doi == PLATT_CANON_DOI
        assert r2.repaired_doi == PLATT_CANON_DOI

    @pytest.mark.asyncio
    async def test_ttl_negative_cache_l1_repaired_isolation_and_per_citation_raw_doi(
        self,
    ) -> None:
        """L1-repaired clean miss in _TTLNegativeCache must NEVER leak repaired_doi /
        raw_extracted_doi onto a subsequent unwrapped citation sharing the same sf_key,
        while a second L1-repaired citation retains its own raw_extracted_doi.
        """
        fake_canon_doi = "10.5555/unregisteredfoo.2024"
        fake_raw_1 = "10.5555/unregistered-foo.2024"
        fake_raw_3 = "10.5555/unregisteredfoo.-2024"

        cr = _StubScholarClient("crossref")
        oa = _StubScholarClient("openalex")
        dblp = _StubScholarClient("dblp")
        arxiv = _StubScholarClient("arxiv")
        openlib = _StubScholarClient("openlibrary")
        epmc = _StubScholarClient("europepmc")
        orch = _offline_orchestrator(
            crossref=cr,
            openalex=oa,
            dblp=dblp,
            arxiv=arxiv,
            openlibrary=openlib,
            europepmc=epmc,
            six_core_only=True,
        )

        ref1 = Citation(
            raw_text="[1] A. Nonexistent, Synthetic Study, 2024, doi: 10.5555/unregistered-\nfoo.2024.",
            citation_type=CitationType.REFERENCE_LIST,
            title="Synthetic Study on Isolated Negative Cache",
            authors=["A. Nonexistent"],
            year="2024",
            doi=fake_canon_doi,
            doi_linebreak_repaired=True,
            raw_extracted_doi=fake_raw_1,
            doi_wrap_candidates=[],
            url=None,
        )
        ref2 = Citation(
            raw_text="[2] A. Nonexistent, Synthetic Study, 2024, doi: 10.5555/unregisteredfoo.2024.",
            citation_type=CitationType.REFERENCE_LIST,
            title="Synthetic Study on Isolated Negative Cache",
            authors=["A. Nonexistent"],
            year="2024",
            doi=fake_canon_doi,
            doi_linebreak_repaired=False,
            raw_extracted_doi=None,
            doi_wrap_candidates=[],
            url=None,
        )
        ref3 = Citation(
            raw_text="[3] A. Nonexistent, Synthetic Study, 2024, doi: 10.5555/unregisteredfoo.-\n2024.",
            citation_type=CitationType.REFERENCE_LIST,
            title="Synthetic Study on Isolated Negative Cache",
            authors=["A. Nonexistent"],
            year="2024",
            doi=fake_canon_doi,
            doi_linebreak_repaired=True,
            raw_extracted_doi=fake_raw_3,
            doi_wrap_candidates=[],
            url=None,
        )

        sf_key_1 = orch._singleflight_citation_key(ref1, serpapi_enabled=False)
        sf_key_2 = orch._singleflight_citation_key(ref2, serpapi_enabled=False)
        sf_key_3 = orch._singleflight_citation_key(ref3, serpapi_enabled=False)
        assert sf_key_1 == sf_key_2 == sf_key_3

        # 1. ref1 (L1-repaired nonexistent DOI) populates _TTLNegativeCache via clean miss
        res1 = await orch.retrieve(ref1, allow_serpapi=False)
        assert len(res1.candidates) == 0
        assert len(res1.sources_queried) >= 3
        assert res1.repaired_doi == fake_canon_doi
        assert res1.raw_extracted_doi == fake_raw_1
        assert len(orch._negative_cache) == 1

        # Stored snapshot inside _TTLNegativeCache must be strictly pristine
        stored_snapshot = orch._negative_cache.get(sf_key_1)
        assert stored_snapshot is not None
        assert stored_snapshot.repaired_doi is None
        assert stored_snapshot.raw_extracted_doi is None
        # Reset hit counter after inspection so we prove ref2 & ref3 hit cache
        hits_before_ref2 = orch._negative_cache.hits
        calls_before_ref2 = (
            len(cr.calls) + len(oa.calls) + len(dblp.calls) + len(arxiv.calls)
        )

        # 2. Subsequent unwrapped ref2 hits the exact same negative-cache key without taint
        res2 = await orch.retrieve(ref2, allow_serpapi=False)
        assert orch._negative_cache.hits == hits_before_ref2 + 1
        assert (
            len(cr.calls) + len(oa.calls) + len(dblp.calls) + len(arxiv.calls)
            == calls_before_ref2
        )
        assert res2.repaired_doi is None
        assert res2.raw_extracted_doi is None
        assert res2.citation_raw == ref2.raw_text
        assert ref2.doi_linebreak_repaired is False
        assert ref2.raw_extracted_doi is None

        # 3. Second L1-repaired ref3 hits the same negative-cache key and keeps ITS OWN raw DOI
        res3 = await orch.retrieve(ref3, allow_serpapi=False)
        assert orch._negative_cache.hits == hits_before_ref2 + 2
        assert (
            len(cr.calls) + len(oa.calls) + len(dblp.calls) + len(arxiv.calls)
            == calls_before_ref2
        )
        assert res3.repaired_doi == fake_canon_doi
        assert res3.raw_extracted_doi == fake_raw_3
        assert res3.citation_raw == ref3.raw_text
        assert ref3.raw_extracted_doi == fake_raw_3

        # 4. Caller's original res1 was never mutated by cache storage
        assert res1.repaired_doi == fake_canon_doi
        assert res1.raw_extracted_doi == fake_raw_1

    @pytest.mark.asyncio
    async def test_wrapped_url_404_410_fallback_guards_cap_and_meta_propagation(self) -> None:
        # 1. Promotes on ALIVE & RESTRICTED_ALIVE, updates archive_url + _LAST_HTML_META
        probed: list[str] = []

        class _FakeLV:
            def __init__(self, responses: dict[str, LinkCheckResult]) -> None:
                self._responses = responses

            async def validate_url(self, url: str) -> LinkCheckResult:
                probed.append(url)
                return self._responses[url]

        good_meta = HtmlPageMeta(page_title="Real Paper Page", citation_title="Real Paper")
        lv_alive = _FakeLV(
            {
                "https://aclweb.org/anthology/P18-11-\n28": LinkCheckResult(
                    url="https://aclweb.org/anthology/P18-11-\n28",
                    status=LinkStatus.DEAD_LINK,
                    status_code=404,
                ),
                "https://aclweb.org/anthology/P18-11-28": LinkCheckResult(
                    url="https://aclweb.org/anthology/P18-11-28",
                    status=LinkStatus.DEAD_LINK,
                    status_code=404,
                ),
                "https://aclweb.org/anthology/P18-1128": LinkCheckResult(
                    url="https://aclweb.org/anthology/P18-1128",
                    status=LinkStatus.RESTRICTED_ALIVE,
                    status_code=403,
                    archive_url="https://web.archive.org/web/2024/https://aclweb.org/anthology/P18-1128",
                    html_meta=good_meta,
                ),
            }
        )
        orch = _offline_orchestrator(link_validator=lv_alive, enable_link_validation=True)
        orig_raw = "[1] Paper. https://aclweb.org/anthology/P18-11-\n28"
        cit_url = Citation(
            raw_text=orig_raw,
            citation_type=CitationType.REFERENCE_LIST,
            url="https://aclweb.org/anthology/P18-11-28",
            url_wrap_candidates=["https://aclweb.org/anthology/P18-1128"],
        )
        assert collect_line_wrap_url_variants(orig_raw, "https://aclweb.org/anthology/P18-11-28") == [
            "https://aclweb.org/anthology/P18-1128"
        ]
        status, code, archive = await orch._validate_citation_url_with_archive(cit_url)
        assert status == "restricted_alive"
        assert code == 403
        assert archive == "https://web.archive.org/web/2024/https://aclweb.org/anthology/P18-1128"
        assert _LAST_HTML_META.get() is good_meta
        assert cit_url.url == "https://aclweb.org/anthology/P18-1128"
        assert cit_url.raw_text == orig_raw

        # 1b. Also verifies ALIVE (200) promotion on 410 Gone
        alive_meta = HtmlPageMeta(page_title="Alive Landing Page", citation_title="Paper")
        lv_200 = _FakeLV(
            {
                "https://aclanthology.org/P18-11-28": LinkCheckResult(
                    url="https://aclanthology.org/P18-11-28",
                    status=LinkStatus.DEAD_LINK,
                    status_code=410,
                ),
                "https://aclanthology.org/P18-1128": LinkCheckResult(
                    url="https://aclanthology.org/P18-1128",
                    status=LinkStatus.ALIVE,
                    status_code=200,
                    html_meta=alive_meta,
                ),
            }
        )
        orch_200 = _offline_orchestrator(link_validator=lv_200, enable_link_validation=True)
        cit_200 = Citation(
            raw_text="[2] https://aclanthology.org/P18-11-\n28",
            citation_type=CitationType.REFERENCE_LIST,
            url="https://aclanthology.org/P18-11-28",
            url_wrap_candidates=["https://aclanthology.org/P18-1128"],
        )
        st200, code200, _ = await orch_200._validate_citation_url_with_archive(cit_200)
        assert st200 == "alive"
        assert code200 == 200
        assert cit_200.url == "https://aclanthology.org/P18-1128"
        assert _LAST_HTML_META.get() is alive_meta

        # 2. Strictly skips doi.org/ URLs (both primary & alt_url)
        probed.clear()
        lv_doi = _FakeLV(
            {
                f"https://doi.org/{PLATT_RAW_DOI}": LinkCheckResult(
                    url=f"https://doi.org/{PLATT_RAW_DOI}",
                    status=LinkStatus.DEAD_LINK,
                    status_code=404,
                )
            }
        )
        orch_doi = _offline_orchestrator(link_validator=lv_doi, enable_link_validation=True)
        cit_doi_url = Citation(
            raw_text="doi url",
            citation_type=CitationType.REFERENCE_LIST,
            url=f"https://doi.org/{PLATT_RAW_DOI}",
            url_wrap_candidates=[f"https://doi.org/{PLATT_CANON_DOI}"],
        )
        st_doi, _, _ = await orch_doi._validate_citation_url_with_archive(cit_doi_url)
        assert st_doi == "dead_link"
        assert probed == [f"https://doi.org/{PLATT_RAW_DOI}"]  # alt doi.org NEVER probed!

        # 3. Rejects fake URLs, rejects soft-404, and caps probes at 2!
        probed.clear()
        lv_cap = _FakeLV(
            {
                "https://realpublisher.org/a-b-c": LinkCheckResult(
                    url="https://realpublisher.org/a-b-c",
                    status=LinkStatus.DEAD_LINK,
                    status_code=410,
                ),
                "https://realpublisher.org/ab-c": LinkCheckResult(
                    url="https://realpublisher.org/ab-c",
                    status=LinkStatus.ALIVE,
                    status_code=200,
                    html_meta=HtmlPageMeta(page_title="Not Found", is_soft_404=True),
                ),
                "https://realpublisher.org/a-bc": LinkCheckResult(
                    url="https://realpublisher.org/a-bc",
                    status=LinkStatus.DEAD_LINK,
                    status_code=404,
                ),
                "https://realpublisher.org/abc": LinkCheckResult(
                    url="https://realpublisher.org/abc",
                    status=LinkStatus.ALIVE,
                    status_code=200,
                ),
            }
        )
        orch_cap = _offline_orchestrator(link_validator=lv_cap, enable_link_validation=True)
        cit_cap = Citation(
            raw_text="cap test",
            citation_type=CitationType.REFERENCE_LIST,
            url="https://realpublisher.org/a-b-c",
            url_wrap_candidates=[
                "https://example.com/fake-url",  # fake domain -> skipped without consuming cap
                f"https://doi.org/{PLATT_CANON_DOI}",  # doi.org -> skipped without consuming cap
                "https://realpublisher.org/ab-c",  # probe 1: soft-404 -> rejected!
                "https://realpublisher.org/a-bc",  # probe 2: 404 -> rejected!
                "https://realpublisher.org/abc",  # probe 3: MUST NOT be probed (cap=2)!
            ],
        )
        st_cap, _, _ = await orch_cap._validate_citation_url_with_archive(cit_cap)
        assert st_cap == "dead_link"
        assert cit_cap.url == "https://realpublisher.org/a-b-c"
        assert probed == [
            "https://realpublisher.org/a-b-c",
            "https://realpublisher.org/ab-c",
            "https://realpublisher.org/a-bc",
        ]


# =============================================================================
# 3. L4 Pipeline Sync, Direct Checker, DB, Report API, Sandbox & Shared Reports
# =============================================================================


class TestL4PipelineCheckerDbReportSandboxAndSerialization:
    """Full IntegrityPipeline E2E, direct FeatureCalculator/Checker, DB, API, Sandbox & Serialization."""

    def test_full_integrity_pipeline_e2e_sync_duplicates_multiref_and_inline_typo(
        self, tmp_path: Path
    ) -> None:
        # Build deterministic synthetic 2-page PDF:
        # Page 1: body citing [1, 2] (multi-ref), [3] (inline typo), [4] (duplicate wrapped ref)
        # Page 2: References with [1] normal, [2] wrapped mit-\npress, [3] inline 1-line mit-press typo,
        #         [4] duplicate wrapped mit-\npress
        pdf_path = tmp_path / "e2e_wrapped_vs_inline.pdf"
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_text(
            (72, 72),
            (
                "1. Introduction\n\n"
                "Support vector calibration has been widely studied [1, 2].\n"
                "Another study examines an inline typo citation [3] and a repeated entry [4].\n"
            ),
            fontsize=11,
        )
        p2 = doc.new_page()
        p2.insert_text(
            (48, 72),
            (
                "References\n\n"
                '[1] C. Cortes and V. Vapnik, "Support-vector networks,"\n'
                "Machine Learning, vol. 20, no. 3, pp. 273-297, 1995.\n"
                '[2] J. C. Platt, "Probabilities for SV machines," in Advances in\n'
                "Large Margin Classifiers, MIT Press, 2000, pp. 61-74, doi: 10.7551/mit-\n"
                "press/1113.003.0008.\n"
                '[3] J. C. Platt, "Probabilities for SV machines," in Advances in\n'
                "Large Margin Classifiers, MIT Press, 2000, pp. 61-74,\n"
                "doi: 10.7551/mit-press/1113.003.0008.\n"
                '[4] J. C. Platt, "Probabilities for SV machines," in Advances in\n'
                "Large Margin Classifiers, MIT Press, 2000, pp. 61-74, doi: 10.7551/mit-\n"
                "press/1113.003.0008.\n"
            ),
            fontsize=9,
        )
        doc.save(str(pdf_path))
        doc.close()

        # Pre-parse once to capture exact pre-retrieval raw_text values for before == after equality
        pre_parsed = _offline_doc_parser().parse(str(pdf_path), use_service_manager=False)
        pre_raw_by_num = {
            r.numeric_index: r.raw_text
            for r in pre_parsed.references
            if r.numeric_index is not None
        }
        retrieve_calls: list[int | None] = []

        class _MockPipelineOrch:
            async def retrieve(self, cit: Citation) -> SourceResult:
                retrieve_calls.append(cit.numeric_index)
                norm = normalize_doi(cit.doi)
                if "support-vector" in (cit.title or cit.raw_text or "").lower():
                    return SourceResult(
                        citation_raw=cit.raw_text,
                        candidates=[
                            SourceCandidate(
                                source_name="crossref",
                                found=True,
                                doi="10.1007/BF00994018",
                                title="Support-vector networks",
                                authors=["Corinna Cortes", "Vladimir Vapnik"],
                                year="1995",
                                venue="Machine Learning",
                                confidence=0.98,
                            ),
                            SourceCandidate(
                                source_name="openalex",
                                found=True,
                                doi="10.1007/BF00994018",
                                title="Support-vector networks",
                                authors=["Corinna Cortes", "Vladimir Vapnik"],
                                year="1995",
                                venue="Machine Learning",
                                confidence=0.98,
                            ),
                        ],
                        sources_queried=["crossref", "openalex"],
                        sources_succeeded=["crossref", "openalex"],
                    )
                if norm == PLATT_RAW_DOI and PLATT_CANON_DOI in (cit.doi_wrap_candidates or []):
                    res = SourceResult(
                        citation_raw=cit.raw_text,
                        candidates=[
                            _platt_candidate("crossref"),
                            _platt_candidate("openalex"),
                        ],
                        sources_queried=["crossref", "openalex"],
                        sources_succeeded=["crossref", "openalex"],
                    )
                    apply_resolved_citation_doi(cit, PLATT_CANON_DOI, result=res)
                    return res
                # Inline typo (no wrap candidates): Crossref title search finds canonical Platt DOI,
                # exposing the genuine cited-vs-published DOI conflict!
                return SourceResult(
                    citation_raw=cit.raw_text,
                    candidates=[
                        _platt_candidate("crossref"),
                        _platt_candidate("openalex"),
                    ],
                    sources_queried=["crossref", "openalex"],
                    sources_succeeded=["crossref", "openalex"],
                )

        pipeline = IntegrityPipeline(
            parser=_offline_doc_parser(),
            orchestrator=_MockPipelineOrch(),
        )
        report = pipeline.run(str(pdf_path), essay_id=42)

        verdicts_by_num = {
            v.citation.numeric_index: v
            for v in report.verdicts
            if v.citation.numeric_index is not None
        }
        assert {1, 2, 3, 4}.issubset(verdicts_by_num.keys())
        # [4] coalesced onto [2]'s source_by_key entry -> exactly 3 unique retrieve calls ([1], [2], [3])!
        assert len(retrieve_calls) == 3

        # [2] wrapped -> VERIFIED, repaired metadata populated, raw_text EXACTLY UNCHANGED!
        v2 = verdicts_by_num[2]
        assert v2.label == ValidationLabel.VERIFIED
        assert v2.citation.doi == PLATT_CANON_DOI
        assert v2.citation.doi_linebreak_repaired is True
        assert v2.citation.raw_extracted_doi == PLATT_RAW_DOI
        assert v2.features is not None
        assert v2.features.doi_linebreak_repaired is True
        assert v2.features.raw_extracted_doi == PLATT_RAW_DOI
        assert v2.citation.raw_text == pre_raw_by_num[2]
        assert "R-DOI-CONFLICT" not in v2.triggered_rules

        # [4] duplicate wrapped ref skipped from unique_list -> ALSO synced & VERIFIED, raw_text unchanged!
        v4 = verdicts_by_num[4]
        assert v4.label == ValidationLabel.VERIFIED
        assert v4.citation.doi == PLATT_CANON_DOI
        assert v4.citation.doi_linebreak_repaired is True
        assert v4.citation.raw_text == pre_raw_by_num[4]
        assert v4.features is not None and v4.features.doi_linebreak_repaired is True

        # [3] co-occurring inline 1-line typo -> stays METADATA_ERROR + R-DOI-CONFLICT!
        v3 = verdicts_by_num[3]
        assert v3.label == ValidationLabel.METADATA_ERROR
        assert "R-DOI-CONFLICT" in v3.triggered_rules
        assert v3.citation.doi == PLATT_RAW_DOI
        assert v3.citation.doi_linebreak_repaired is False
        assert v3.citation.raw_text == pre_raw_by_num[3]
        assert v3.features is not None and v3.features.doi_linebreak_repaired is False

        # Multi-ref in-text citation `[1, 2]` copied [2]'s DOI (since [1] has no DOI) and MUST be
        # synchronized via links_by_key_multi to canonical DOI without mutating raw_text!
        multi_in_text = [
            c
            for c in report.extracted_citations
            if c.citation_type != CitationType.REFERENCE_LIST and "[1, 2]" in (c.raw_text or "")
        ]
        assert multi_in_text
        for in_cit in multi_in_text:
            assert in_cit.raw_text == "[1, 2]"
            assert in_cit.doi == PLATT_CANON_DOI
            assert in_cit.doi_linebreak_repaired is True

        # In-text citation `[3]` linked to inline typo [3] MUST stay unrepaired!
        typo_in_text = [
            c
            for c in report.extracted_citations
            if c.citation_type != CitationType.REFERENCE_LIST and (c.raw_text or "").strip() == "[3]"
        ]
        assert typo_in_text
        for in_t3 in typo_in_text:
            assert in_t3.doi == PLATT_RAW_DOI
            assert in_t3.doi_linebreak_repaired is False

    def test_direct_feature_calculator_and_neuro_symbolic_checker_repaired_vs_inline(self) -> None:
        calc = FeatureCalculator()
        checker = NeuroSymbolicChecker()

        # 1. Direct caller passing source.repaired_doi (without mutating citation.doi first)
        cit_rep = _platt_citation(doi=PLATT_RAW_DOI)
        src_rep = SourceResult(
            citation_raw=cit_rep.raw_text,
            candidates=[_platt_candidate("crossref"), _platt_candidate("openalex")],
            sources_queried=["crossref", "openalex"],
            sources_succeeded=["crossref", "openalex"],
            repaired_doi=PLATT_CANON_DOI,
            raw_extracted_doi=PLATT_RAW_DOI,
        )
        feats_rep = calc.compute(cit_rep, src_rep)
        assert feats_rep.doi_exact_match is True
        assert feats_rep.doi_linebreak_repaired is True
        assert feats_rep.raw_extracted_doi == PLATT_RAW_DOI

        verdict_rep = checker.check(cit_rep, src_rep)
        assert verdict_rep.label == ValidationLabel.VERIFIED
        assert "R-DOI-CONFLICT" not in verdict_rep.triggered_rules

        # 2. Direct caller with source.repaired_doi=None -> genuine inline ASCII hyphen conflict caught!
        cit_typo = _platt_citation(doi=PLATT_RAW_DOI)
        src_typo = SourceResult(
            citation_raw=cit_typo.raw_text,
            candidates=[_platt_candidate("crossref"), _platt_candidate("openalex")],
            sources_queried=["crossref", "openalex"],
            sources_succeeded=["crossref", "openalex"],
            repaired_doi=None,
            raw_extracted_doi=None,
        )
        feats_typo = calc.compute(cit_typo, src_typo)
        assert feats_typo.doi_exact_match is False
        assert feats_typo.doi_linebreak_repaired is False

        verdict_typo = checker.check(cit_typo, src_typo)
        assert verdict_typo.label == ValidationLabel.METADATA_ERROR
        assert "R-DOI-CONFLICT" in verdict_typo.triggered_rules

    @pytest.mark.asyncio
    async def test_repository_persistence_and_report_json_response_cited_doi_and_fallback_urls(
        self, tmp_path: Path
    ) -> None:
        db_path = tmp_path / "repo_report.db"
        engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        session = SessionLocal()
        try:
            repo = Repository(session)
            essay = EssayRecord(
                filename="test_report.pdf",
                num_pages=2,
                job_status="completed",
            )
            session.add(essay)
            session.commit()
            session.refresh(essay)

            # Persist repaired verdict via Repository.add_verdicts()
            cit_repaired = _platt_citation(doi=PLATT_CANON_DOI)
            cit_repaired.doi_linebreak_repaired = True
            cit_repaired.raw_extracted_doi = PLATT_RAW_DOI
            verdict_repaired = CitationVerdict(
                citation=cit_repaired,
                label=ValidationLabel.VERIFIED,
                confidence=0.97,
                reasoning="Verified after PDF line-break hyphen repair.",
                features=MatchFeatures(
                    doi_exact_match=True,
                    title_sim_fuzzy=1.0,
                    doi_linebreak_repaired=True,
                    raw_extracted_doi=PLATT_RAW_DOI,
                ),
            )
            repo.add_verdicts(essay.id, [verdict_repaired])
            saved_verdicts = repo.get_verdicts(essay.id)
            assert len(saved_verdicts) == 1
            persisted_feats = json.loads(saved_verdicts[0].features)
            assert persisted_feats["doi_linebreak_repaired"] is True
            assert persisted_feats["raw_extracted_doi"] == PLATT_RAW_DOI

            # Test report._json_response():
            # (1) cit_url_by_raw & cit_doi_by_raw prefer `reference_list` over stale `in_text`
            shared_raw = "[47] J. Platt. https://doi.org/10.7551/mit-press/1113.003.0008"
            c_in_text = CitationRecord(
                essay_id=essay.id,
                citation_type="in_text",
                raw_text=shared_raw,
                doi=PLATT_RAW_DOI,
                url=f"https://doi.org/{PLATT_RAW_DOI}",
            )
            c_ref_list = CitationRecord(
                essay_id=essay.id,
                citation_type="reference_list",
                raw_text=shared_raw,
                doi=PLATT_CANON_DOI,
                url=f"https://doi.org/{PLATT_CANON_DOI}",
            )
            v_pref = VerdictRecord(
                essay_id=essay.id,
                citation_raw=shared_raw,
                label="verified",
                confidence=0.98,
                features=json.dumps(
                    {
                        "doi_linebreak_repaired": True,
                        "raw_extracted_doi": PLATT_RAW_DOI,
                    }
                ),
                triggered_rules="[]",
            )

            # (2) Repaired GROBID fallback (no cit_url_by_raw): over-dehyphenated Class (b)
            raw_class_b = (
                "[17] Chawla. Data mining. https://doi.org/10.1007/978-0-\n387-09823-4_45."
            )
            v_class_b = VerdictRecord(
                essay_id=essay.id,
                citation_raw=raw_class_b,
                label="verified",
                confidence=0.97,
                features=json.dumps(
                    {
                        "cited_doi": CHAWLA_DOI,
                        "doi_linebreak_repaired": True,
                        "raw_extracted_doi": CHAWLA_OVER_DEHYPH_DOI,
                    }
                ),
                triggered_rules="[]",
            )

            # (3) Repaired GROBID fallback: soft-hyphen EOL wrap
            raw_shy = "[47b] Platt. https://doi.org/10.7551/mit\u00ad\npress/1113.003.0008."
            v_shy = VerdictRecord(
                essay_id=essay.id,
                citation_raw=raw_shy,
                label="verified",
                confidence=0.97,
                features=json.dumps(
                    {
                        "cited_doi": PLATT_CANON_DOI,
                        "doi_linebreak_repaired": True,
                        "raw_extracted_doi": PLATT_RAW_DOI,
                    }
                ),
                triggered_rules="[]",
            )

            # (4) Negative controls: unrepaired inline typo, unrelated DOI URL, non-DOI URL MUST NOT rewrite!
            raw_inline = "[50] Platt inline typo https://doi.org/10.7551/mit-press/1113.003.0008."
            v_inline = VerdictRecord(
                essay_id=essay.id,
                citation_raw=raw_inline,
                label="metadata_error",
                confidence=0.92,
                features=json.dumps(
                    {
                        "cited_doi": PLATT_RAW_DOI,
                        "doi_linebreak_repaired": False,
                        "raw_extracted_doi": None,
                    }
                ),
                triggered_rules='["R-DOI-CONFLICT"]',
            )
            raw_unrelated = "[51] Platt repaired but unrelated URL https://doi.org/10.9999/other."
            v_unrelated = VerdictRecord(
                essay_id=essay.id,
                citation_raw=raw_unrelated,
                label="verified",
                confidence=0.95,
                features=json.dumps(
                    {
                        "cited_doi": PLATT_CANON_DOI,
                        "doi_linebreak_repaired": True,
                        "raw_extracted_doi": PLATT_RAW_DOI,
                    }
                ),
                triggered_rules="[]",
            )
            raw_non_doi = "[52] Repo https://github.com/org/repo."
            v_non_doi = VerdictRecord(
                essay_id=essay.id,
                citation_raw=raw_non_doi,
                label="verified",
                confidence=0.95,
                features=json.dumps(
                    {
                        "cited_doi": PLATT_CANON_DOI,
                        "doi_linebreak_repaired": True,
                        "raw_extracted_doi": PLATT_RAW_DOI,
                    }
                ),
                triggered_rules="[]",
            )

            resp = report_mod._json_response(
                essay.filename,
                essay,
                [v_pref, v_class_b, v_shy, v_inline, v_unrelated, v_non_doi],
                citations=[c_in_text, c_ref_list],
                repo=repo,
            )
            payload = await _read_streaming_json(resp)
            by_raw = {item["citation_raw"]: item for item in payload["verdicts"]}

            assert by_raw[shared_raw]["cited_doi"] == PLATT_CANON_DOI
            assert by_raw[shared_raw]["cited_url"] == f"https://doi.org/{PLATT_CANON_DOI}"

            assert by_raw[raw_class_b]["cited_doi"] == CHAWLA_DOI
            assert by_raw[raw_class_b]["cited_url"] == f"https://doi.org/{CHAWLA_DOI}"

            assert by_raw[raw_shy]["cited_doi"] == PLATT_CANON_DOI
            assert by_raw[raw_shy]["cited_url"] == f"https://doi.org/{PLATT_CANON_DOI}"

            assert by_raw[raw_inline]["cited_doi"] == PLATT_RAW_DOI
            assert by_raw[raw_inline]["cited_url"] == f"https://doi.org/{PLATT_RAW_DOI}"

            assert by_raw[raw_unrelated]["cited_url"] == "https://doi.org/10.9999/other"
            assert by_raw[raw_non_doi]["cited_url"] == "https://github.com/org/repo"
        finally:
            session.close()
            engine.dispose()

    def test_sandbox_promotion_and_public_shared_report_allowlist(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_path = tmp_path / "sandbox_shared.db"
        engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(engine, "connect")
        def _set_pragma(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        def _get_session() -> Session:
            return session_factory()

        def _override_get_db():
            db = session_factory()
            try:
                yield db
            finally:
                db.close()

        monkeypatch.setattr(db_session_mod, "get_session", _get_session)
        with essays_mod._active_share_cache_lock:
            essays_mod._ACTIVE_SHARE_TOKEN_CACHE.clear()
        with essays_mod._public_sandbox_rate_lock:
            essays_mod._public_sandbox_rate_buckets.clear()

        checker_seen_dois: list[str | None] = []
        real_checker = NeuroSymbolicChecker()

        class _SandboxOrch:
            async def retrieve(self, cit: Citation, *, allow_serpapi=None) -> SourceResult:
                # Gate repair strictly on extracted wrap provenance (WITHOUT mutating cit yet)
                # so we prove Sandbox BOTH extracted wrap candidates AND promotes BEFORE checker.check()!
                has_wrap = PLATT_CANON_DOI in (cit.doi_wrap_candidates or [])
                return SourceResult(
                    citation_raw=cit.raw_text,
                    candidates=[_platt_candidate("crossref"), _platt_candidate("openalex")],
                    sources_queried=["crossref", "openalex"],
                    sources_succeeded=["crossref", "openalex"],
                    repaired_doi=PLATT_CANON_DOI if has_wrap else None,
                    raw_extracted_doi=PLATT_RAW_DOI if has_wrap else None,
                )

        class _SpyChecker:
            def check(self, citation: Citation, source: SourceResult, **kw) -> CitationVerdict:
                checker_seen_dois.append(citation.doi)
                return real_checker.check(citation, source, **kw)

        fake_pipeline = IntegrityPipeline(
            parser=_offline_doc_parser(),
            orchestrator=_SandboxOrch(),  # type: ignore[arg-type]
            checker=_SpyChecker(),  # type: ignore[arg-type]
        )

        app = create_app()
        app.dependency_overrides[deps.get_db] = _override_get_db
        app.dependency_overrides[deps.get_pipeline] = lambda: fake_pipeline
        try:
            with TestClient(app) as client:
                # 1a. Sandbox wrapped DOI promotes BEFORE checker.check & exposes repair fields
                sb_resp = client.post(
                    "/api/essays/sandbox/public-verify",
                    json={
                        "references_text": (
                            '[47] J. C. Platt, "Probabilities for SV machines," '
                            "in Advances in Large Margin Classifiers, 2000, "
                            "doi: 10.7551/mit-\npress/1113.003.0008."
                        ),
                        "lang": "en",
                    },
                )
                assert sb_resp.status_code == 200, sb_resp.text
                sb_data = sb_resp.json()
                assert checker_seen_dois == [PLATT_CANON_DOI]
                verdict_item = sb_data["results"][0]
                assert verdict_item["label"] == "verified"
                assert verdict_item["features"]["doi_linebreak_repaired"] is True
                assert verdict_item["features"]["raw_extracted_doi"] == PLATT_RAW_DOI

                # 1b. Sandbox negative control: 1-line inline typo MUST stay metadata_error + R-DOI-CONFLICT!
                sb_typo_resp = client.post(
                    "/api/essays/sandbox/public-verify",
                    json={
                        "references_text": (
                            '[47] J. C. Platt, "Probabilities for SV machines," '
                            "in Advances in Large Margin Classifiers, 2000, "
                            "doi: 10.7551/mit-press/1113.003.0008."
                        ),
                        "lang": "en",
                    },
                )
                assert sb_typo_resp.status_code == 200, sb_typo_resp.text
                typo_item = sb_typo_resp.json()["results"][0]
                assert checker_seen_dois == [PLATT_CANON_DOI, PLATT_RAW_DOI]
                assert typo_item["label"] == "metadata_error"
                assert "R-DOI-CONFLICT" in typo_item["triggered_rules"]
                assert typo_item["features"]["doi_linebreak_repaired"] is False

                # 2. Public shared report allowlist includes cited_doi, doi_linebreak_repaired, raw_extracted_doi
                with session_factory() as db:
                    essay = EssayRecord(
                        filename="shared_thesis.pdf",
                        num_pages=10,
                        job_status="completed",
                    )
                    db.add(essay)
                    db.commit()
                    db.refresh(essay)

                    cit_raw = "[47] J. C. Platt, Probabilities for SV machines, 2000."
                    db.add(
                        CitationRecord(
                            essay_id=essay.id,
                            citation_type="reference_list",
                            raw_text=cit_raw,
                            doi=PLATT_CANON_DOI,
                        )
                    )
                    db.add(
                        VerdictRecord(
                            essay_id=essay.id,
                            citation_raw=cit_raw,
                            label="verified",
                            confidence=0.98,
                            reasoning="Verified cleanly.",
                            features=json.dumps(
                                {
                                    "doi_match": 1.0,
                                    "doi_linebreak_repaired": True,
                                    "raw_extracted_doi": PLATT_RAW_DOI,
                                    "private_internal_note": "MUST_BE_STRIPPED",
                                }
                            ),
                            triggered_rules="[]",
                        )
                    )
                    share_info = essays_mod.get_or_create_active_share_token(db, essay.id)
                    db.commit()
                    share_tok = share_info["share_token"]

                share_resp = client.get(f"/api/essays/shared/{share_tok}")
                assert share_resp.status_code == 200, share_resp.text
                share_data = share_resp.json()
                shared_v = share_data["verdicts"][0]
                assert shared_v["cited_doi"] == PLATT_CANON_DOI
                assert shared_v["features"]["doi_linebreak_repaired"] is True
                assert shared_v["features"]["raw_extracted_doi"] == PLATT_RAW_DOI
                assert "private_internal_note" not in shared_v["features"]
        finally:
            with essays_mod._active_share_cache_lock:
                essays_mod._ACTIVE_SHARE_TOKEN_CACHE.clear()
            with essays_mod._public_sandbox_rate_lock:
                essays_mod._public_sandbox_rate_buckets.clear()
            app.dependency_overrides.clear()
            engine.dispose()

    def test_serialization_roundtrip_and_legacy_backward_compat(self) -> None:
        assert _REPORT_CACHE_VERSION == "report-v22"

        cit = _platt_citation(
            doi=PLATT_CANON_DOI,
            wrap_candidates=[PLATT_RAW_DOI],
        )
        cit.url_wrap_candidates = ["https://example.org/ab"]
        cit.raw_extracted_doi = PLATT_RAW_DOI
        cit.doi_linebreak_repaired = True

        # 1. _serialize_citation / _deserialize_citation round-trip
        ser_cit = _serialize_citation(cit)
        assert ser_cit["doi_wrap_candidates"] == [PLATT_RAW_DOI]
        assert ser_cit["url_wrap_candidates"] == ["https://example.org/ab"]
        assert ser_cit["raw_extracted_doi"] == PLATT_RAW_DOI
        assert ser_cit["doi_linebreak_repaired"] is True

        restored_cit = _deserialize_citation(ser_cit)
        assert restored_cit.doi_wrap_candidates == [PLATT_RAW_DOI]
        assert restored_cit.url_wrap_candidates == ["https://example.org/ab"]
        assert restored_cit.raw_extracted_doi == PLATT_RAW_DOI
        assert restored_cit.doi_linebreak_repaired is True

        # Legacy citation dict (missing all 4 new keys) deserializes safely with defaults
        legacy_cit_dict = {
            "raw_text": "[1] Legacy citation",
            "citation_type": "reference_list",
            "doi": PLATT_CANON_DOI,
        }
        legacy_cit = _deserialize_citation(legacy_cit_dict)
        assert legacy_cit.doi_wrap_candidates == []
        assert legacy_cit.url_wrap_candidates == []
        assert legacy_cit.raw_extracted_doi is None
        assert legacy_cit.doi_linebreak_repaired is False

        # 2. _match_features_from_dict & _serialize_verdict_for_json
        feats = MatchFeatures(
            doi_exact_match=True,
            doi_linebreak_repaired=True,
            raw_extracted_doi=PLATT_RAW_DOI,
        )
        verdict = CitationVerdict(
            citation=cit,
            label=ValidationLabel.VERIFIED,
            confidence=0.98,
            reasoning="Matched",
            features=feats,
        )
        ser_v = _serialize_verdict_for_json(verdict)
        assert ser_v["features"]["doi_linebreak_repaired"] is True
        assert ser_v["features"]["raw_extracted_doi"] == PLATT_RAW_DOI

        restored_feats = _match_features_from_dict(ser_v["features"])
        assert restored_feats.doi_linebreak_repaired is True
        assert restored_feats.raw_extracted_doi == PLATT_RAW_DOI

        legacy_feats = _match_features_from_dict({"doi_exact_match": True})
        assert legacy_feats.doi_linebreak_repaired is False
        assert legacy_feats.raw_extracted_doi is None

        # 3. AnalysisReport.to_dict() / AnalysisReport.from_dict() round-trip + legacy compat
        report = AnalysisReport(
            essay_id=1,
            filename="roundtrip.pdf",
            num_pages=2,
            num_citations=1,
            extracted_citations=[cit],
            verdicts=[verdict],
        )
        report_dict = report.to_dict()
        assert report_dict["verdicts"][0]["features"]["doi_linebreak_repaired"] is True
        assert report_dict["verdicts"][0]["features"]["raw_extracted_doi"] == PLATT_RAW_DOI
        assert report_dict["extracted_citations"][0]["doi_linebreak_repaired"] is True

        restored_report = AnalysisReport.from_dict(report_dict)
        assert restored_report.verdicts[0].features is not None
        assert restored_report.verdicts[0].features.doi_linebreak_repaired is True
        assert restored_report.verdicts[0].features.raw_extracted_doi == PLATT_RAW_DOI
        assert restored_report.extracted_citations[0].raw_extracted_doi == PLATT_RAW_DOI

        # Legacy report dict without new keys still parses cleanly
        legacy_report_dict = copy.deepcopy(report_dict)
        for key in ("doi_wrap_candidates", "url_wrap_candidates", "raw_extracted_doi", "doi_linebreak_repaired"):
            legacy_report_dict["extracted_citations"][0].pop(key, None)
            legacy_report_dict["verdicts"][0]["citation"].pop(key, None)
        legacy_report_dict["verdicts"][0]["features"].pop("doi_linebreak_repaired", None)
        legacy_report_dict["verdicts"][0]["features"].pop("raw_extracted_doi", None)
        restored_legacy = AnalysisReport.from_dict(legacy_report_dict)
        assert restored_legacy.extracted_citations[0].doi_linebreak_repaired is False
        assert restored_legacy.verdicts[0].features is not None
        assert restored_legacy.verdicts[0].features.doi_linebreak_repaired is False

    def test_remediate_verdicts_repaired_doi_and_metadata_error_url_sync(self) -> None:
        """remediate_verdicts() must NEVER emit a dead broken doi.org/ URL alongside a
        repaired/canonical DOI in BibTeX/RIS/APA, both when matched_sources has a DOI and
        when matched_sources lacks a DOI (local/title match), as well as on metadata_error
        DOI repairs — while NEVER modifying non-DOI URLs.
        """
        broken_raw = (
            '[47] J. C. Platt (2000). "Probabilities for SV machines." '
            "Advances in Large Margin Classifiers. "
            f"https://doi.org/{PLATT_RAW_DOI}"
        )
        canonical_url = f"https://doi.org/{PLATT_CANON_DOI}"
        canonical_src = {
            "source_name": "crossref",
            "found": True,
            "title": PLATT_TITLE,
            "authors": ["John C. Platt"],
            "year": PLATT_YEAR,
            "venue": PLATT_VENUE,
            "doi": PLATT_CANON_DOI,
            "score": 0.99,
        }

        # (a) Verified + doi_linebreak_repaired=True WITH matched_sources having canonical DOI
        cit_repaired = Citation(
            raw_text=broken_raw,
            citation_type=CitationType.REFERENCE_LIST,
            title=PLATT_TITLE,
            authors=list(PLATT_AUTHORS),
            year=PLATT_YEAR,
            venue=PLATT_VENUE,
            doi=PLATT_CANON_DOI,
            url=canonical_url,
            doi_linebreak_repaired=True,
            raw_extracted_doi=PLATT_RAW_DOI,
        )
        v_with_doi = {
            "citation_id": "v1",
            "citation_raw": broken_raw,
            "cited_doi": PLATT_CANON_DOI,
            "label": "verified",
            "reasoning": "Verified via repaired line-break DOI.",
            "features": {
                "doi_linebreak_repaired": True,
                "raw_extracted_doi": PLATT_RAW_DOI,
                "title_sim_fuzzy": 0.99,
            },
            "matched_sources": [canonical_src],
        }
        e_with_doi = remediate_verdicts([v_with_doi], style="apa", citations=[cit_repaired])[0]
        assert e_with_doi.canonical_metadata["doi"] == PLATT_CANON_DOI
        assert e_with_doi.canonical_metadata["url"] == canonical_url
        assert f"doi = {{{PLATT_CANON_DOI}}}" in e_with_doi.bibtex
        assert f"url = {{{canonical_url}}}" in e_with_doi.bibtex
        assert "mit-press" not in e_with_doi.bibtex
        assert f"DO  - {PLATT_CANON_DOI}" in e_with_doi.ris
        assert f"UR  - {canonical_url}" in e_with_doi.ris
        assert "mit-press" not in e_with_doi.ris
        assert canonical_url in e_with_doi.apa
        assert "mit-press" not in e_with_doi.apa

        # (b) Verified + doi_linebreak_repaired=True WITH matched_sources LACKING DOI
        # (local/title match) and WITHOUT passing matched_cit (Sandbox/DOCX shape via cited_doi)
        local_no_doi_src = {
            "source_name": "local_db",
            "found": True,
            "title": PLATT_TITLE,
            "authors": ["John C. Platt"],
            "year": PLATT_YEAR,
            "venue": PLATT_VENUE,
            "doi": "",
            "score": 0.96,
        }
        v_local_no_doi = {
            "citation_id": "v2",
            "citation_raw": broken_raw,
            "cited_doi": PLATT_CANON_DOI,
            "cited_url": f"https://doi.org/{PLATT_RAW_DOI}",
            "label": "verified",
            "reasoning": "Matched via local corpus title.",
            "features": {
                "doi_linebreak_repaired": True,
                "raw_extracted_doi": PLATT_RAW_DOI,
                "title_sim_fuzzy": 0.98,
            },
            "matched_sources": [local_no_doi_src],
        }
        e_local = remediate_verdicts([v_local_no_doi], style="apa")[0]
        assert e_local.canonical_metadata["doi"] == PLATT_CANON_DOI
        assert e_local.canonical_metadata["url"] == canonical_url
        assert f"doi = {{{PLATT_CANON_DOI}}}" in e_local.bibtex
        assert f"url = {{{canonical_url}}}" in e_local.bibtex
        assert "mit-press" not in e_local.bibtex
        assert f"DO  - {PLATT_CANON_DOI}" in e_local.ris
        assert f"UR  - {canonical_url}" in e_local.ris
        assert "mit-press" not in e_local.ris
        assert "mit-press" not in e_local.apa

        # (c) Verified + doi_linebreak_repaired=True with translated/short title where ONLY
        # doi_matches (via effective_cited_doi) can recognize is_same_work=True
        short_raw = f"[47] Platt, J. (2000). Xác suất cho máy SVM. https://doi.org/{PLATT_RAW_DOI}"
        v_short_title = {
            "citation_id": "v3",
            "citation_raw": short_raw,
            "cited_doi": PLATT_CANON_DOI,
            "label": "verified",
            "reasoning": "Matched via repaired DOI.",
            "features": {
                "doi_linebreak_repaired": True,
                "raw_extracted_doi": PLATT_RAW_DOI,
                "title_sim_fuzzy": 0.25,
            },
            "matched_sources": [canonical_src],
        }
        e_short = remediate_verdicts([v_short_title], style="apa")[0]
        assert e_short.source_used == "crossref"
        assert e_short.canonical_metadata["title"] == PLATT_TITLE
        assert e_short.canonical_metadata["doi"] == PLATT_CANON_DOI
        assert e_short.canonical_metadata["url"] == canonical_url
        assert "mit-press" not in e_short.bibtex
        assert "mit-press" not in e_short.ris

        # (d) metadata_error DOI repair (NOT line-break-repaired): dx.doi.org URL synced to
        # canonical DOI (even when matched_sources stores OpenAlex full-URL DOI form)
        typo_raw = (
            '[47] J. C. Platt (2000). "Probabilities for SV machines." '
            "Advances in Large Margin Classifiers. "
            f"http://dx.doi.org/{PLATT_RAW_DOI}"
        )
        v_meta_err = {
            "citation_id": "v4",
            "citation_raw": typo_raw,
            "label": "metadata_error",
            "reasoning": "DOI mismatch detected.",
            "mismatched_fields": ["doi"],
            "features": {
                "doi_linebreak_repaired": False,
                "title_sim_fuzzy": 0.99,
            },
            "matched_sources": [{**canonical_src, "doi": canonical_url}],
        }
        e_meta = remediate_verdicts([v_meta_err], style="apa")[0]
        assert e_meta.was_modified is True
        assert "doi" in e_meta.diff_fields
        assert e_meta.canonical_metadata["doi"] == PLATT_CANON_DOI
        assert e_meta.canonical_metadata["url"] == canonical_url
        assert f"doi = {{{PLATT_CANON_DOI}}}" in e_meta.bibtex
        assert f"url = {{{canonical_url}}}" in e_meta.bibtex
        assert "mit-press" not in e_meta.bibtex
        assert f"DO  - {PLATT_CANON_DOI}" in e_meta.ris
        assert f"UR  - {canonical_url}" in e_meta.ris
        assert "mit-press" not in e_meta.ris

        # (e) Non-DOI URLs MUST remain untouched on both doi_linebreak_repaired and metadata_error
        non_doi_url = "https://mitpress.mit.edu/books/advances-large-margin-classifiers"
        non_doi_raw = (
            '[47] J. C. Platt (2000). "Probabilities for SV machines." '
            f"Advances in Large Margin Classifiers. doi: {PLATT_RAW_DOI} {non_doi_url}"
        )
        v_non_doi_lbr = {
            "citation_id": "v5",
            "citation_raw": non_doi_raw,
            "cited_doi": PLATT_CANON_DOI,
            "cited_url": non_doi_url,
            "label": "verified",
            "reasoning": "Verified via repaired DOI with publisher page URL.",
            "features": {
                "doi_linebreak_repaired": True,
                "raw_extracted_doi": PLATT_RAW_DOI,
                "title_sim_fuzzy": 0.99,
            },
            "matched_sources": [canonical_src],
        }
        v_non_doi_err = {
            "citation_id": "v6",
            "citation_raw": non_doi_raw,
            "label": "metadata_error",
            "reasoning": "DOI mismatch with publisher page URL.",
            "mismatched_fields": ["doi"],
            "features": {
                "doi_linebreak_repaired": False,
                "title_sim_fuzzy": 0.99,
            },
            "matched_sources": [canonical_src],
        }
        e_non_lbr, e_non_err = remediate_verdicts([v_non_doi_lbr, v_non_doi_err], style="apa")
        for entry in (e_non_lbr, e_non_err):
            assert entry.canonical_metadata["doi"] == PLATT_CANON_DOI
            assert entry.canonical_metadata["url"] == non_doi_url
            assert f"url = {{{non_doi_url}}}" in entry.bibtex
            assert f"UR  - {non_doi_url}" in entry.ris

        # (f) Real DB -> export_auto_healed_docx() shape: citations=None, NO top-level
        # cited_doi/cited_url, persisted features["checked_url"] + doi_exact_match
        # (1) local_db without DOI + checked_url
        v_db_local_no_doi = VerdictRecord(
            id=101,
            essay_id=1,
            citation_raw=broken_raw,
            label="verified",
            confidence=0.98,
            reasoning="Matched via local_db with repaired DOI.",
            triggered_rules="[]",
            mismatched_fields="[]",
            features=json.dumps(
                {
                    "doi_linebreak_repaired": True,
                    "raw_extracted_doi": PLATT_RAW_DOI,
                    "doi_exact_match": True,
                    "checked_url": canonical_url,
                    "title_sim_fuzzy": 0.98,
                    "matched_sources": [local_no_doi_src],
                }
            ),
        )
        # (2) short/translated title WITH checked_url
        v_db_short_checked_url = VerdictRecord(
            id=102,
            essay_id=1,
            citation_raw=short_raw,
            label="verified",
            confidence=0.98,
            reasoning="Matched via repaired DOI.",
            triggered_rules="[]",
            mismatched_fields="[]",
            features=json.dumps(
                {
                    "doi_linebreak_repaired": True,
                    "raw_extracted_doi": PLATT_RAW_DOI,
                    "doi_exact_match": True,
                    "checked_url": canonical_url,
                    "title_sim_fuzzy": 0.25,
                    "matched_sources": [canonical_src],
                }
            ),
        )
        # (3) bare doi: (checked_url=None) + short/translated title + doi_exact_match=True
        bare_short_raw = f"[47] Platt, J. (2000). Xác suất cho máy SVM. doi: {PLATT_RAW_DOI}"
        v_db_bare_short = VerdictRecord(
            id=103,
            essay_id=1,
            citation_raw=bare_short_raw,
            label="verified",
            confidence=0.98,
            reasoning="Matched via bare repaired DOI.",
            triggered_rules="[]",
            mismatched_fields="[]",
            features=json.dumps(
                {
                    "doi_linebreak_repaired": True,
                    "raw_extracted_doi": PLATT_RAW_DOI,
                    "doi_exact_match": True,
                    "checked_url": None,
                    "title_sim_fuzzy": 0.25,
                    "matched_sources": [canonical_src],
                }
            ),
        )
        # (4) bare doi: (checked_url=None) + canonical DOI match -> MUST NOT spuriously mark repaired
        bare_full_raw = (
            '[47] J. C. Platt (2000). "Probabilities for SV machines." '
            f"Advances in Large Margin Classifiers. doi: {PLATT_RAW_DOI}"
        )
        v_db_bare_full = VerdictRecord(
            id=104,
            essay_id=1,
            citation_raw=bare_full_raw,
            label="verified",
            confidence=0.99,
            reasoning="Verified via bare repaired DOI.",
            triggered_rules="[]",
            mismatched_fields="[]",
            features=json.dumps(
                {
                    "doi_linebreak_repaired": True,
                    "raw_extracted_doi": PLATT_RAW_DOI,
                    "doi_exact_match": True,
                    "checked_url": None,
                    "title_sim_fuzzy": 0.99,
                    "matched_sources": [canonical_src],
                }
            ),
        )
        db_entries = remediate_verdicts(
            [v_db_local_no_doi, v_db_short_checked_url, v_db_bare_short, v_db_bare_full],
            style="apa",
        )
        for db_e in db_entries:
            assert db_e.canonical_metadata["doi"] == PLATT_CANON_DOI
            assert db_e.remediation_status == "verified"
            assert db_e.was_modified is False
            assert db_e.diff_fields == []
            assert f"doi = {{{PLATT_CANON_DOI}}}" in db_e.bibtex
            assert "mit-press" not in db_e.bibtex
            assert f"DO  - {PLATT_CANON_DOI}" in db_e.ris
            assert "mit-press" not in db_e.ris
            assert canonical_url in db_e.apa
            assert "mit-press" not in db_e.apa
        assert db_entries[0].canonical_metadata["url"] == canonical_url
        assert db_entries[1].source_used == "crossref"
        assert db_entries[1].canonical_metadata["title"] == PLATT_TITLE
        assert db_entries[1].canonical_metadata["url"] == canonical_url
        assert db_entries[2].source_used == "crossref"
        assert db_entries[2].canonical_metadata["title"] == PLATT_TITLE

        # End-to-end export_auto_healed_docx() on the exact DB VerdictRecord payload
        from docx import Document as DocxDocument

        healed_bytes = export_auto_healed_docx(
            essay_filename="thesis.pdf",
            verdicts=[v_db_local_no_doi, v_db_short_checked_url, v_db_bare_short],  # type: ignore[list-item]
            style="apa",
            lang="en",
        )
        healed_doc = DocxDocument(io.BytesIO(healed_bytes))
        healed_text = "\n".join(p.text for p in healed_doc.paragraphs)
        assert canonical_url in healed_text
        assert "mit-press" not in healed_text

        # (g) Genuine unrepaired inline typo (doi_linebreak_repaired=False, unmatched):
        # original raw broken DOI & URL MUST remain untouched!
        v_unrepaired_typo = {
            "citation_id": "v7",
            "citation_raw": broken_raw,
            "label": "metadata_error",
            "reasoning": "Broken inline DOI typo without candidate match.",
            "mismatched_fields": ["doi"],
            "features": {
                "doi_linebreak_repaired": False,
                "doi_exact_match": False,
                "checked_url": f"https://doi.org/{PLATT_RAW_DOI}",
            },
            "matched_sources": [],
        }
        e_unrepaired = remediate_verdicts([v_unrepaired_typo], style="apa")[0]
        assert e_unrepaired.was_modified is False
        assert e_unrepaired.remediation_status == "manual_review"
        assert e_unrepaired.canonical_metadata["doi"] == PLATT_RAW_DOI
        assert e_unrepaired.canonical_metadata["url"] == f"https://doi.org/{PLATT_RAW_DOI}"
        assert f"https://doi.org/{PLATT_RAW_DOI}" in e_unrepaired.apa
        assert PLATT_CANON_DOI not in e_unrepaired.apa

    def test_sandbox_defense_in_depth_blocks_leaked_repaired_doi_on_unwrapped_citation(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Even if a mocked/cached SourceResult leaks repaired_doi + raw_extracted_doi onto
        an unwrapped citation (doi_wrap_candidates == [], doi_linebreak_repaired == False),
        Sandbox (essays.py:5223-5229) must refuse to promote it and clear the leaked fields.
        """
        db_url = f"sqlite:///{tmp_path / 'sandbox_guard.db'}"
        engine = create_engine(db_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        def _override_get_db():
            db = session_factory()
            try:
                yield db
            finally:
                db.close()

        monkeypatch.setattr(db_session_mod, "get_session", lambda: session_factory())
        with essays_mod._public_sandbox_rate_lock:
            essays_mod._public_sandbox_rate_buckets.clear()

        seen_before_check: list[tuple[str | None, bool, str | None, str | None, str | None]] = []
        real_checker = NeuroSymbolicChecker()

        class _LeakySandboxOrch:
            async def retrieve(self, cit: Citation, *, allow_serpapi=None) -> SourceResult:
                # Deliberately leak repaired_doi + raw_extracted_doi unconditionally
                # (simulating a poisoned cache or buggy upstream client)
                return SourceResult(
                    citation_raw=cit.raw_text,
                    candidates=[_platt_candidate("crossref"), _platt_candidate("openalex")],
                    sources_queried=["crossref", "openalex"],
                    sources_succeeded=["crossref", "openalex"],
                    repaired_doi=PLATT_CANON_DOI,
                    raw_extracted_doi=PLATT_RAW_DOI,
                )

        class _SpyChecker:
            def check(self, citation: Citation, source: SourceResult, **kw) -> CitationVerdict:
                seen_before_check.append(
                    (
                        citation.doi,
                        bool(citation.doi_linebreak_repaired),
                        citation.raw_extracted_doi,
                        source.repaired_doi,
                        source.raw_extracted_doi,
                    )
                )
                return real_checker.check(citation, source, **kw)

        fake_pipeline = IntegrityPipeline(
            parser=_offline_doc_parser(),
            orchestrator=_LeakySandboxOrch(),  # type: ignore[arg-type]
            checker=_SpyChecker(),  # type: ignore[arg-type]
        )

        app = create_app()
        app.dependency_overrides[deps.get_db] = _override_get_db
        app.dependency_overrides[deps.get_pipeline] = lambda: fake_pipeline
        try:
            with TestClient(app) as client:
                # 1. Unwrapped 1-line inline typo: MUST refuse leaked repaired_doi!
                resp_unwrapped = client.post(
                    "/api/essays/sandbox/public-verify",
                    json={
                        "references_text": (
                            '[47] J. C. Platt, "Probabilities for SV machines," '
                            "in Advances in Large Margin Classifiers, 2000, "
                            f"https://doi.org/{PLATT_RAW_DOI}"
                        ),
                        "lang": "en",
                    },
                )
                assert resp_unwrapped.status_code == 200, resp_unwrapped.text
                data_unwrapped = resp_unwrapped.json()
                assert seen_before_check == [
                    (PLATT_RAW_DOI, False, None, None, None),
                ]
                item_u = data_unwrapped["results"][0]
                assert item_u["label"] == "metadata_error"
                assert "R-DOI-CONFLICT" in item_u["triggered_rules"]
                assert item_u["cited_doi"] == PLATT_RAW_DOI
                assert item_u["features"]["doi_linebreak_repaired"] is False
                assert item_u["features"]["raw_extracted_doi"] is None

                # 2. Genuinely wrapped reference: STILL promotes cleanly and remediation
                # emits synchronized doi.org URL with zero dead mit-press links!
                resp_wrapped = client.post(
                    "/api/essays/sandbox/public-verify",
                    json={
                        "references_text": (
                            '[47] J. C. Platt, "Probabilities for SV machines," '
                            "in Advances in Large Margin Classifiers, 2000, "
                            "https://doi.org/10.7551/mit-\npress/1113.003.0008"
                        ),
                        "lang": "en",
                    },
                )
                assert resp_wrapped.status_code == 200, resp_wrapped.text
                data_wrapped = resp_wrapped.json()
                item_w = data_wrapped["results"][0]
                assert item_w["label"] == "verified"
                assert item_w["cited_doi"] == PLATT_CANON_DOI
                assert item_w["features"]["doi_linebreak_repaired"] is True
                assert item_w["features"]["raw_extracted_doi"] == PLATT_RAW_DOI
                remediation = data_wrapped.get("remediation") or {}
                assert f"https://doi.org/{PLATT_CANON_DOI}" in remediation.get("combined_bibtex", "")
                assert "mit-press" not in remediation.get("combined_bibtex", "")
                assert f"https://doi.org/{PLATT_CANON_DOI}" in remediation.get("combined_ris", "")
                assert "mit-press" not in remediation.get("combined_ris", "")
        finally:
            with essays_mod._public_sandbox_rate_lock:
                essays_mod._public_sandbox_rate_buckets.clear()
            app.dependency_overrides.clear()
            engine.dispose()
