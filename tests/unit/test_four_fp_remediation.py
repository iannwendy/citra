"""Comprehensive unit, integration, and adversarial regression tests for the
Four False-Positive (FP) Remediation campaign across Wave 1 tracks:

- **Bug #1A–1E (`[31]` + `[32]` + `10.1000/182`)**:
  * IEEE corporate-author split in both ``IEEEFormat`` and ``GrobidParser``
    (including empty ``<analytic>`` + ``<idno type="DOI">``)
  * Fragment coalescing guards (``[32]`` never bleeds ``10.1000/182`` onto ``[31]``,
    legitimate bare wrapped DOIs still coalesce, ``_FRAGMENT_BOILERPLATE_RE`` preserves
    ``"Nonlinear WebSocket Models"``)
  * ``grobid_adapter`` neighbor DOI bleed guard (strips bleed despite ``v10.2``, preserves
    slash-dropped DOI URLs like ``.../doi/10.2766445384``)
  * Live ``numeric_index`` slot matching in ``DocumentParser._merge_reference_lists``
    (prevents stale ``grobid_by_num[32]`` from erasing ``[32]`` after a +1 shift)
  * ``DoiRaClient`` zero-extra-hop HTML landing extraction (``DOI® Handbook``), SSRF
    redirect guards, soft-404 / gatekeeper (including ``<meta citation_title>`` bypass) /
    bare-domain / trailing-Home rejection, while sparing hyphenated scientific titles
  * ``RetrievalOrchestrator`` Step 3.5 secondary reconciliation, poisoned OpenAlex/DOAJ
    stripping, abstract bleed prevention in ``_dedupe_candidates`` &
    ``_enrich_missing_abstract``, 1-word main titles (``BERT``, ``RoBERTa``, ``LoRA``,
    ``GPT-4``) vs version/generic separation (``GPT-3`` vs ``GPT-4: ...``, ``Editorial``),
    ``_sync_to_local_db()`` poisoned secondary blocking, and ``source_consensus`` separation
    of contradicting same-DOI titles (``independent_source_count == 1``)
  * Chimeric anti-spoofing (``J. Smith, Quantum LLM Survey, doi: 10.1000/182`` still
    triggers ``SUSPECTED_HALLUCINATION`` + ``R-CHIMERIC-DOI-MISMATCH``)
  * ``PersistentVerificationCache`` schema version 2 enforcement

- **Bug #2 (`[61]` EN & VN Law ``91/2025/QH15`` + PDF kerning)**:
  * GROBID ``<idno>`` preservation without mid-phrase bogus commas + verbatim
    ``raw_ref_str`` retention on VN legal docs (``hard_02 b1`` ``"của Bộ Tài chính"``)
  * ``_enrich_grobid_ref`` legal statute code restoration without false prose hits
  * ``apa.py`` EN & kerning-glued VN ``[61]`` recognition, leading ``"The "``,
    comma-year English Constitution, access-date year stripping, and rejection of
    scholarly papers / arXiv / Springer / SSRN / ACM / colon-subtitle commentary
  * ``vn_legal_verifier.py`` valid EN/VN/kerning/decree/organization-law/amended/foreign
    cases vs fabricated/mismatched/impossible/codeless-wrong-authority cases
  * ``rules.py`` ``_LEGAL_OR_STANDARD_SIGNAL_RE`` / ``_is_non_journal_or_unindexed_source``
    and ``NeuroSymbolicChecker`` integration

- **Bug #3 (`[37]` GitHub subpath)**:
  * ``TechStandardClient``: ``default_branch`` with ``/`` split, iterative percent-decode
    traversal blocking (0 outbound subpath requests), ``raw.githubusercontent.com`` probed
    FIRST before ``/contents/``, ATX & Setext H1 extraction, verified ``"true"`` vs 404 ``"false"``
  * ``rules.py``: ``[37]`` & personal-handle subdirs verify cleanly; fake deep-link
    ``github_subpath_verified="false"`` rejected across single-candidate, multi-candidate
    (noisy OpenAlex ``best``), and all ``url_status`` combos

- **Bug #4 (``I arxiv...`` math ghost ref)**:
  * NFKC word+compact non-bib filter drops ``I arxiv (canonical arXiv ID), I num (ordinal), and I ay``
    while preserving ligatures (``ﬁ``/``ﬂ``), short-title IEEE refs, body-mentioned refs, and
    page-footer-split bib refs
  * Unstructured grounding filter, ``teiCoordinates`` page gating (``GrobidBibEntry.page``
    -> ``Citation.page_num``), post-merge ghost cleanup (composite ``[1a]``/``[1b]`` safe),
    and ``CitationLinker._select_preferred_numeric_bib`` preference
"""

from __future__ import annotations

import copy
import json
import socket
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from integrity_checker.config import get_settings
from integrity_checker.database.local_db import LocalDatabase
from integrity_checker.database.models import Paper
from integrity_checker.db.models import Base, CitationCache
from integrity_checker.extraction.base import Document, Page
from integrity_checker.extraction.document_parser import (
    DocumentParser,
    _fragment_residual_alpha_count,
)
from integrity_checker.extraction.grobid_adapter import (
    _grobid_bib_to_citation,
    grobid_to_references,
)
from integrity_checker.extraction.grobid_parser import (
    GrobidAuthor,
    GrobidBibEntry,
    GrobidOutput,
    parse_tei,
)
from integrity_checker.extraction.patterns.apa import (
    is_vn_legal_reference,
    parse_vn_legal_reference,
)
from integrity_checker.extraction.patterns.ieee import IEEEFormat
from integrity_checker.extraction.section_segmenter import DocumentSection, SectionType
from integrity_checker.linking.citation_linker import CitationLinker
from integrity_checker.logic.neuro_symbolic_checker import NeuroSymbolicChecker
from integrity_checker.logic.rules import (
    _LEGAL_OR_STANDARD_SIGNAL_RE,
    SymbolicRules,
    _is_non_journal_or_unindexed_source,
)
from integrity_checker.logic.vn_legal_verifier import (
    _DOMESTIC_VN_LEGAL_MARKER_RE,
    _STATUTE_REGISTRY,
    verify_vn_legal_citation,
)
from integrity_checker.matching.features import FeatureCalculator
from integrity_checker.matching.source_consensus import analyze_consensus
from integrity_checker.models.citation import Citation, CitationStyle, CitationType
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import ValidationLabel
from integrity_checker.retrieval import tech_standard_client as tsc_mod
from integrity_checker.retrieval.circuit_breaker import CircuitBreakerRegistry
from integrity_checker.retrieval.doi_ra_client import DoiRaClient
from integrity_checker.retrieval.persistent_cache import (
    PERSISTENT_CACHE_SCHEMA_VERSION,
    POSITIVE_MATCH_TTL_SECONDS,
    PersistentVerificationCache,
)
from integrity_checker.retrieval.retrieval_orchestrator import RetrievalOrchestrator
from integrity_checker.retrieval.tech_standard_client import TechStandardClient

# =============================================================================
# Shared Offline Helpers & Stubs
# =============================================================================

THESIS_REF_31_RAW = (
    "[31] DataCite, DataCite REST API Documentation, 2024. "
    "Accessed: Nov. 1, 2026. [Online]. Available: https://support.datacite.org/docs/api"
)
THESIS_REF_32_RAW = "[32] International DOI Foundation, DOI Handbook, 2023, doi: 10.1000/182."
THESIS_REF_37_RAW = (
    "[37] Internet Archive, Wayback CDX Server API Documentation, 2024. "
    "Accessed: Nov. 1, 2026. [Online]. Available: "
    "https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server"
)
THESIS_REF_61_EN_RAW = (
    "[61] National Assembly of the Socialist Republic of Vietnam, "
    "Law on Personal Data Protection, Law No. 91/2025/QH15, Hanoi, Vietnam, Jun. 2025."
)
THESIS_REF_61_VN_KERNING_RAW = (
    "[61] Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam, "
    "Luật Bảo vệdữliệu cá nhân, Luật số91/2025/QH15, Hà Nội, Việt Nam, tháng 6/2025."
)


class _StubScholarClient:
    """100% offline deterministic scholar client stub."""

    def __init__(self, name: str, *, lookup_fn: Any = None) -> None:
        self.name = name
        self._lookup_fn = lookup_fn
        self.calls: list[Citation] = []

    async def lookup(self, citation: Citation) -> SourceCandidate:
        self.calls.append(copy.copy(citation))
        if self._lookup_fn is not None:
            res = self._lookup_fn(citation)
            if hasattr(res, "__await__"):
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
    local_db: Any | None = None,
    persistent_cache: PersistentVerificationCache | None = None,
) -> RetrievalOrchestrator:
    return RetrievalOrchestrator(
        crossref=crossref or _StubScholarClient("crossref"),
        openalex=openalex or _StubScholarClient("openalex"),
        dblp=dblp or _StubScholarClient("dblp"),
        arxiv=arxiv or _StubScholarClient("arxiv"),
        openlibrary=openlibrary or _StubScholarClient("openlibrary"),
        europepmc=europepmc or _StubScholarClient("europepmc"),
        datacite=datacite or _StubScholarClient("datacite"),
        doi_ra=doi_ra or _StubScholarClient("doi_ra"),
        doaj=doaj or _StubScholarClient("doaj"),
        openaire_hal=openaire_hal or _StubScholarClient("openaire_hal"),
        ncbi_biorxiv=ncbi_biorxiv or _StubScholarClient("ncbi_biorxiv"),
        huggingface=huggingface or _StubScholarClient("huggingface"),
        tech_standard=tech_standard or _StubScholarClient("tech_standard"),
        wikidata_opencitations=wikidata_opencitations
        or _StubScholarClient("wikidata_opencitations"),
        local_db=local_db,
        use_local_db=local_db is not None,
        persistent_cache=persistent_cache,
        use_persistent_cache=persistent_cache is not None,
        enable_link_validation=False,
        circuit_breakers=CircuitBreakerRegistry(),
    )


def _offline_doc_parser() -> DocumentParser:
    cfg = copy.deepcopy(get_settings())
    cfg.extraction.grobid.enabled = False
    return DocumentParser(config=cfg)


def _public_resolver(host: str, port: Any, *args: Any, **kwargs: Any) -> list[Any]:
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def _eval_rules(citation: Citation, source: SourceResult) -> Any:
    """Run real FeatureCalculator + SymbolicRules."""
    fc = FeatureCalculator(enable_content_alignment=False)
    features = fc.compute(citation, source)
    rules = SymbolicRules()
    return rules.evaluate(
        features,
        source,
        citation_raw=citation.raw_text,
        citation_authors=list(citation.authors or []),
        citation_title=citation.title,
        citation_year=citation.year,
        citation_doi=citation.doi,
        citation_venue=citation.venue,
        citation_url=citation.url,
    )


# =============================================================================
# BUG #1A–1E: [31] + [32] + 10.1000/182 (Extraction, Coalescing, DOI RA,
# Orchestrator Reconciliation, Consensus, Chimeric Anti-Spoofing, Cache v2)
# =============================================================================


def test_bug1a_ieee_corporate_author_split_and_disqualifiers() -> None:
    fmt = IEEEFormat()
    ref = fmt.parse_reference_entry(THESIS_REF_32_RAW)
    assert ref is not None
    assert ref.numeric_index == 32
    assert ref.title == "DOI Handbook"
    assert ref.year == "2023"
    assert ref.doi == "10.1000/182"
    assert any("international doi foundation" in str(a).lower() for a in (ref.authors or []))

    # Bare month segment between title and year is stripped from venue
    ref_month = fmt.parse_reference_entry(
        "[32] International DOI Foundation, DOI Handbook, Oct., 2023, doi: 10.1000/182."
    )
    assert ref_month is not None
    assert ref_month.title == "DOI Handbook"
    assert (ref_month.venue or "").strip().lower() != "oct."

    # Disqualifier 1: venue-like lead ("Proceedings of IEEE") must NOT be treated as corporate org
    ref_venue = fmt.parse_reference_entry(
        "[10] Proceedings of IEEE Foundation Workshop, Neural Verification, 2023."
    )
    assert ref_venue is not None
    assert not any(
        "proceedings of ieee" in str(a).lower() for a in (ref_venue.authors or [])
    )

    # Disqualifier 2: non-title 2nd segment ("2nd ed.") must NOT become title
    ref_ed = fmt.parse_reference_entry(
        "[11] International Institute of Standards, 2nd ed., 2023."
    )
    assert ref_ed is not None
    assert ref_ed.title != "2nd ed."

    # Disqualifier 3: personal initial name ("J. Foundation") must NOT enter corporate-org split
    ref_pers = fmt.parse_reference_entry(
        "[12] J. Foundation, Quantum Citation Verification, 2023."
    )
    assert ref_pers is not None
    assert ref_pers.title is not None and "quantum citation verification" in ref_pers.title.lower()


def test_bug1a_grobid_parser_empty_analytic_with_doi_and_corp_author_recovery() -> None:
    tei_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <TEI xmlns="http://www.tei-c.org/ns/1.0">
      <text><back><div type="references"><listBibl>
        <biblStruct xml:id="b31">
          <analytic>
            <title level="a" type="main"/>
            <idno type="DOI">10.1000/182</idno>
          </analytic>
          <monogr>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">{THESIS_REF_32_RAW}</note>
        </biblStruct>
        <biblStruct xml:id="b31_no_analytic">
          <monogr>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">{THESIS_REF_32_RAW}</note>
        </biblStruct>
        <biblStruct xml:id="b32">
          <monogr>
            <title level="m">DOI Handbook</title>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">{THESIS_REF_32_RAW}</note>
        </biblStruct>
        <biblStruct xml:id="b33">
          <monogr>
            <title level="m">Control Measurements</title>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">[33] Group A, Control Measurements, 2023.</note>
        </biblStruct>
        <biblStruct xml:id="b34">
          <monogr>
            <title level="m">Summary Metrics</title>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">[34] Table 1, Summary Metrics, 2023.</note>
        </biblStruct>
        <biblStruct xml:id="b35">
          <monogr>
            <title level="m">Workshop Notes</title>
            <imprint><date type="published" when="2023">2023</date></imprint>
          </monogr>
          <note type="raw_reference">[35] Proceedings of ACM Foundation, Workshop Notes, 2023.</note>
        </biblStruct>
      </listBibl></div></back></text>
    </TEI>"""
    out = parse_tei(tei_xml)
    by_id = {b.id: b for b in out.bibliography}

    # Empty <analytic> + DOI: recovers corporate author, title, year, DOI
    b31 = by_id["b31"]
    assert b31.title == "DOI Handbook"
    assert b31.doi == "10.1000/182"
    assert b31.year == "2023"
    assert [a.full_name for a in b31.authors] == ["International DOI Foundation"]

    # Report 146 [32] shape with NO <analytic> and NO <title>: recovers corp author, title, year, DOI
    b31_na = by_id["b31_no_analytic"]
    assert b31_na.title == "DOI Handbook"
    assert b31_na.doi == "10.1000/182"
    assert b31_na.year == "2023"
    assert [a.full_name for a in b31_na.authors] == ["International DOI Foundation"]

    # Present <title level="m"> without <author>: recovers corporate author
    b32 = by_id["b32"]
    assert b32.title == "DOI Handbook"
    assert [a.full_name for a in b32.authors] == ["International DOI Foundation"]

    # Disqualified org prefixes ("Group A", "Table 1", "Proceedings of ...") stay authorless
    assert by_id["b33"].authors == []
    assert by_id["b34"].authors == []
    assert by_id["b35"].authors == []


def test_bug1b_fragment_coalescing_guards_and_boilerplate_regex() -> None:
    # 1. _FRAGMENT_BOILERPLATE_RE must NOT eat substrings inside real words, while still
    #    stripping [Online] / [Trực tuyến] / Accessed / Truy cập / URL / DOI boilerplate to 0.
    residual = _fragment_residual_alpha_count(
        "Nonlinear WebSocket Models, 2024, doi: 10.1234/ws",
        doi="10.1234/ws",
    )
    assert residual >= 20, f"Expected full alpha count for 'Nonlinear WebSocket Models', got {residual}"
    assert (
        _fragment_residual_alpha_count(
            "Accessed: Nov. 1, 2026. [Online]. Available: https://doi.org/10.1234/abc",
            doi="10.1234/abc",
            url="https://doi.org/10.1234/abc",
        )
        == 0
    )
    assert (
        _fragment_residual_alpha_count(
            "Truy cập ngày 01/11/2026. [Trực tuyến]. Địa chỉ: https://doi.org/10.1234/abc",
            doi="10.1234/abc",
            url="https://doi.org/10.1234/abc",
        )
        == 0
    )

    # 2. Pre-indexing coalescing in DocumentParser._extract_references:
    #    [32] must NEVER bleed 10.1000/182 onto [31], even if GROBID left [32] title/author empty!
    parser = _offline_doc_parser()
    bib_text = f"{THESIS_REF_31_RAW}\n{THESIS_REF_32_RAW}\n"
    sections = [
        DocumentSection(
            section_type=SectionType.BIBLIOGRAPHY,
            text=bib_text,
            start_page=120,
            end_page=121,
        )
    ]
    grobid_no_bleed = GrobidOutput(
        is_available=True,
        bibliography=[
            GrobidBibEntry(
                id="b30",
                authors=[GrobidAuthor(full_name="DataCite", last_name="DataCite")],
                title="DataCite REST API Documentation",
                year="2024",
                url="https://support.datacite.org/docs/api",
                raw_reference=THESIS_REF_31_RAW,
            ),
            # Simulate worst-case GROBID parse of [32]: missing title/authors, only DOI & raw_reference
            GrobidBibEntry(
                id="b31",
                authors=[],
                title=None,
                year="2023",
                doi="10.1000/182",
                raw_reference=THESIS_REF_32_RAW,
            ),
        ],
    )
    extracted = parser._extract_references(sections, grobid_no_bleed)
    ref_31 = next(r for r in extracted if "datacite" in (r.title or r.raw_text).lower())
    ref_32 = next(r for r in extracted if r.doi == "10.1000/182")
    assert ref_31.doi is None, "[32]'s 10.1000/182 MUST NOT bleed onto [31]"
    assert ref_31.url == "https://support.datacite.org/docs/api"
    assert ref_32 is not ref_31
    assert "doi handbook" in (ref_32.title or ref_32.raw_text).lower()

    # 2b. Unnumbered, SAME-YEAR [32] variant on a non-web-resource preceding ref:
    #     no [32] marker, no year mismatch, no web-resource conflict -> ONLY residual_alpha >= 15
    #     blocks coalescing!
    unnumbered_32_raw = "International DOI Foundation, DOI Handbook, 2024, doi: 10.1000/182."
    grobid_residual_only = GrobidOutput(
        is_available=True,
        bibliography=[
            GrobidBibEntry(
                id="b_prev",
                authors=[GrobidAuthor(full_name="A. Smith", first_name="A.", last_name="Smith")],
                title="Citation Integrity Benchmarks",
                venue="Proc. ACL",
                year="2024",
                raw_reference="A. Smith, Citation Integrity Benchmarks, Proc. ACL, 2024.",
            ),
            GrobidBibEntry(
                id="b_unnum_32",
                authors=[],
                title=None,
                year="2024",
                doi="10.1000/182",
                raw_reference=unnumbered_32_raw,
            ),
        ],
    )
    sec_residual = [
        DocumentSection(
            section_type=SectionType.BIBLIOGRAPHY,
            text=f"A. Smith, Citation Integrity Benchmarks, Proc. ACL, 2024.\n{unnumbered_32_raw}\n",
            start_page=10,
            end_page=10,
        )
    ]
    res_residual = parser._extract_references(sec_residual, grobid_residual_only)
    prev_out = next(r for r in res_residual if "citation integrity benchmarks" in (r.title or "").lower())
    assert prev_out.doi is None, "residual_alpha >= 15 must block coalescing even without [N] or year conflict"
    assert any(r is not prev_out and r.doi == "10.1000/182" for r in res_residual)

    # 3. Split Pattern B in _merge_reference_lists must also protect standalone web resource [31]
    c31 = Citation(
        raw_text=THESIS_REF_31_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["DataCite"],
        title="DataCite REST API Documentation",
        year="2024",
        url="https://support.datacite.org/docs/api",
        numeric_index=31,
        source="grobid",
    )
    c32_frag = Citation(
        raw_text="[32] doi: 10.1000/182",
        citation_type=CitationType.REFERENCE_LIST,
        authors=[],
        title=None,
        year=None,
        doi="10.1000/182",
        numeric_index=32,
        source="grobid",
    )
    merged_guard = parser._merge_reference_lists([c31, c32_frag], [])
    assert len(merged_guard) == 2
    assert merged_guard[0].doi is None
    assert merged_guard[1].doi == "10.1000/182"

    # 4. Positive cases: legitimate bare wrapped DOIs MUST STILL coalesce onto preceding scholarly ref
    for frag_id, frag_raw, frag_doi, frag_url, frag_title in [
        (
            "f_url",
            "https://doi.org/10.1234/abc",
            "10.1234/abc",
            "https://doi.org/10.1234/abc",
            None,
        ),
        (
            "f_doi",
            "doi: 10.1109/xyz",
            "10.1109/xyz",
            None,
            None,
        ),
        (
            "f_space",
            "10.1007/ artificial-intelligence-review-2024",
            "10.1007/artificial-intelligence-review-2024",
            None,
            None,
        ),
    ]:
        g_coalesce = GrobidOutput(
            is_available=True,
            bibliography=[
                GrobidBibEntry(
                    id="b0",
                    authors=[GrobidAuthor(full_name="A. Smith", first_name="A.", last_name="Smith")],
                    title="Deep Citation Graph Verification",
                    venue="ACL",
                    year="2024",
                    raw_reference='[1] A. Smith, "Deep Citation Graph Verification," ACL, 2024.',
                ),
                GrobidBibEntry(
                    id=frag_id,
                    authors=[],
                    title=frag_title,
                    year=None,
                    doi=frag_doi,
                    url=frag_url,
                    raw_reference=frag_raw,
                ),
            ],
        )
        sec = [
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                text=f'[1] A. Smith, "Deep Citation Graph Verification," ACL, 2024. {frag_raw}',
                start_page=10,
                end_page=10,
            )
        ]
        out_refs = parser._extract_references(sec, g_coalesce)
        assert len(out_refs) == 1, f"Bare wrapped DOI fragment {frag_raw!r} failed to coalesce"
        assert out_refs[0].doi == frag_doi


def test_bug1b_grobid_adapter_strips_v10_2_neighbor_bleed_and_keeps_slash_dropped_doi() -> None:
    grobid_out = GrobidOutput(
        is_available=True,
        bibliography=[
            GrobidBibEntry(
                id="b30",
                authors=[GrobidAuthor(full_name="DataCite", last_name="DataCite")],
                title="DataCite REST API v10.2 Documentation",
                year="2024",
                doi="10.1000/182",  # Bled from neighbor b31; raw_reference has "v10.2" (contains "10.")!
                url="https://support.datacite.org/docs/api",
                raw_reference=(
                    "[31] DataCite, DataCite REST API v10.2 Documentation, 2024. "
                    "https://support.datacite.org/docs/api"
                ),
            ),
            GrobidBibEntry(
                id="b31",
                authors=[
                    GrobidAuthor(
                        full_name="International DOI Foundation",
                        last_name="International DOI Foundation",
                    )
                ],
                title="DOI Handbook",
                year="2023",
                doi="10.1000/182",
                raw_reference=THESIS_REF_32_RAW,
            ),
            GrobidBibEntry(
                id="b32",
                authors=[GrobidAuthor(full_name="J. Doe", first_name="J.", last_name="Doe")],
                title="Slash-Dropped Publisher DOI Test",
                year="2024",
                doi="10.2766/445384",
                url="https://publisher.example/doi/10.2766445384",
                raw_reference=(
                    "[33] J. Doe, Slash-Dropped Publisher DOI Test, 2024. "
                    "https://publisher.example/doi/10.2766445384"
                ),
            ),
            GrobidBibEntry(
                id="b33",
                authors=[GrobidAuthor(full_name="K. Roe", first_name="K.", last_name="Roe")],
                title="Companion Article",
                year="2024",
                doi="10.2766/445384",
                raw_reference="[34] K. Roe, Companion Article, 2024, doi: 10.2766/445384.",
            ),
            GrobidBibEntry(
                id="b34",
                authors=[GrobidAuthor(full_name="A. ZeroWidth", last_name="ZeroWidth")],
                title="Zero-Width Spaced DOI Preservation",
                year="2022",
                doi="10.1016/j",
                url="https://\u200bdoi.\u200borg/\u200b10.\u200b1016/j.\u200bekir.\u200b2022.\u200b02.\u200b016",
                raw_reference=(
                    "[35] A. ZeroWidth, Zero-Width Spaced DOI Preservation, 2022. "
                    "https://\u200bdoi.\u200borg/\u200b10.\u200b1016/j.\u200bekir.\u200b2022.\u200b02.\u200b016"
                ),
            ),
        ],
    )
    refs = grobid_to_references(grobid_out)
    assert len(refs) == 5
    assert refs[0].doi is None, "Neighbor DOI bleed must be stripped even when raw_ref contains 'v10.2'"
    assert refs[1].doi == "10.1000/182"
    assert refs[2].doi == "10.2766/445384", "Slash-dropped DOI URL must preserve legitimate DOI"
    assert refs[4].doi == "10.1016/j.ekir.2022.02.016", "Zero-width-spaced DOI URL must preserve DOI"


def test_bug1b_live_numeric_index_slot_matching_after_plus_one_shift() -> None:
    parser = _offline_doc_parser()

    # Simulate +1 shift from an earlier GROBID ghost:
    # GROBID [31] starts at numeric_index=32; GROBID [32] starts at numeric_index=33.
    g_31_shifted = Citation(
        raw_text="DataCite (2024). DataCite REST API Documentation. https://support.datacite.org/docs/api",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["DataCite"],
        title="DataCite REST API Documentation",
        year="2024",
        url="https://support.datacite.org/docs/api",
        numeric_index=32,
        order_index=32,
        source="grobid",
    )
    g_32_shifted = Citation(
        raw_text="International DOI Foundation (2023). DOI Handbook. DOI: 10.1000/182",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
        numeric_index=33,
        order_index=33,
        source="grobid",
    )
    # Regex parsed both cleanly with exact [31] and [32] indices (same year or different year):
    r_31 = Citation(
        raw_text=THESIS_REF_31_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["DataCite"],
        title="DataCite REST API Documentation",
        year="2024",
        url="https://support.datacite.org/docs/api",
        numeric_index=31,
        order_index=31,
        source="regex",
    )
    # Use a second regex entry at slot 32 that lacks GROBID counterpart to directly test
    # that stale slot 32 (formerly g_31_shifted) cannot swallow/erase regex [32]!
    r_32_missing_in_grobid = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2024",  # Same year as g_31_shifted to trigger stale-slot collision if snapshot existed!
        doi="10.1000/182",
        numeric_index=32,
        order_index=32,
        source="regex",
    )

    merged = parser._merge_reference_lists(
        [copy.deepcopy(g_31_shifted)],
        [copy.deepcopy(r_31), copy.deepcopy(r_32_missing_in_grobid)],
    )
    by_num = {m.numeric_index: m for m in merged}
    assert 31 in by_num and 32 in by_num, f"Expected both [31] and [32], got {sorted(by_num)}"
    assert by_num[31].doi is None
    assert by_num[31].url == "https://support.datacite.org/docs/api"
    assert by_num[32].doi == "10.1000/182"
    assert by_num[32].title == "DOI Handbook"

    # Also verify full shifted pair [g_31@32, g_32@33] + [r_31@31, r_32@32]
    r_32_real = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
        numeric_index=32,
        order_index=32,
        source="regex",
    )
    merged_pair = parser._merge_reference_lists(
        [g_31_shifted, g_32_shifted],
        [r_31, r_32_real],
    )
    assert len(merged_pair) == 2
    assert {m.numeric_index for m in merged_pair} == {31, 32}
    m31 = next(m for m in merged_pair if m.numeric_index == 31)
    m32 = next(m for m in merged_pair if m.numeric_index == 32)
    assert m31.doi is None
    assert m32.doi == "10.1000/182"


@pytest.mark.asyncio
async def test_bug1c_doi_ra_zero_extra_hop_html_landing_and_crossref_exclusion() -> None:
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url == "https://doi.org/doiRA/10.1000/182":
            return httpx.Response(200, json=[{"DOI": "10.1000/182", "RA": "IDF"}])
        if url == "https://doi.org/10.1000/182":
            return httpx.Response(
                302,
                headers={"Location": "https://www.doi.org/doi-handbook/HTML/"},
            )
        if url == "https://www.doi.org/doi-handbook/HTML/":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                content=(
                    b"<!doctype html><html><head>"
                    b"<title>DOI&reg; Handbook</title>"
                    b"<meta property='og:site_name' content='DOI Foundation'/>"
                    b"</head><body><h1>DOI Handbook</h1></body></html>"
                ),
            )
        if url == "https://doi.org/doiRA/10.1000/crossref-html":
            return httpx.Response(
                200, json=[{"DOI": "10.1000/crossref-html", "RA": "Crossref"}]
            )
        if url == "https://doi.org/10.1000/crossref-html":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                content=b"<html><head><title>Some Publisher Page</title></head></html>",
            )
        return httpx.Response(404)

    client = DoiRaClient(
        transport=httpx.MockTransport(_handler),
        resolver=_public_resolver,
    )
    cit = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
    )
    cand = await client.lookup(cit)
    assert cand.found is True
    assert cand.title == "DOI® Handbook"
    assert cand.doi == "10.1000/182"
    assert cand.url == "https://www.doi.org/doi-handbook/HTML/"
    assert cand.external_ids.get("doi_ra_landing_html") == "true"
    assert cand.external_ids.get("doi_ra") == "IDF"
    assert cand.confidence == pytest.approx(0.98)
    # Zero extra hops after receiving the 200 HTML response:
    assert requested_urls == [
        "https://doi.org/doiRA/10.1000/182",
        "https://doi.org/10.1000/182",
        "https://www.doi.org/doi-handbook/HTML/",
    ]

    # Crossref HTML response must NOT synthesize a landing candidate
    cr_cit = Citation(
        raw_text="Crossref test",
        citation_type=CitationType.REFERENCE_LIST,
        doi="10.1000/crossref-html",
    )
    cr_cand = await client.lookup(cr_cit)
    assert cr_cand.found is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("redirect_target", "dns_ip"),
    [
        ("http://127.0.0.1/secret", "93.184.216.34"),
        ("http://169.254.169.254/latest/meta-data/", "93.184.216.34"),
        ("http://localhost/admin", "93.184.216.34"),
        ("http://intranet/secret", "93.184.216.34"),
        ("https://rebind.evil.example/landing", "10.0.0.1"),
    ],
)
async def test_bug1c_doi_ra_ssrf_redirect_guards(
    redirect_target: str,
    dns_ip: str,
) -> None:
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url.endswith("/doiRA/10.1000/999"):
            return httpx.Response(200, json=[{"DOI": "10.1000/999", "RA": "IDF"}])
        if url == "https://doi.org/10.1000/999":
            return httpx.Response(302, headers={"Location": redirect_target})
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            content=b"<html><head><title>Leaked Internal Secret</title></head></html>",
        )

    def _resolver(host: str, port: Any, *args: Any, **kwargs: Any) -> list[Any]:
        ip = dns_ip if host == "rebind.evil.example" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]

    client = DoiRaClient(
        transport=httpx.MockTransport(_handler),
        resolver=_resolver,
    )
    cit = Citation(
        raw_text="SSRF probe",
        citation_type=CitationType.REFERENCE_LIST,
        doi="10.1000/999",
    )
    cand = await client.lookup(cit)
    assert cand.found is False
    assert cand.external_ids.get("doi_ra_status") == "registered_no_csl"
    assert redirect_target not in requested_urls, (
        f"SSRF redirect target {redirect_target!r} must never be fetched"
    )


@pytest.mark.parametrize(
    "html_head",
    [
        # Soft-404
        b"<title>404 Not Found</title>",
        b"<title>DOI Not Found - Resolver</title>",
        # Gatekeeper <title> WITH <meta citation_title> bypass attempt -> MUST still reject!
        (
            b"<title>Just a moment...</title>"
            b"<meta name='citation_title' content='Legitimate Looking Paper Title'/>"
        ),
        (
            b"<title>Access Denied | Publisher</title>"
            b"<meta name='citation_title' content='Bypassed Citation Title'/>"
        ),
        # Bare domain / URL
        b"<title>www.doi.org</title>",
        b"<title>https://www.doi.org/doi-handbook/</title>",
        b"<title>example.org</title>",
        # Trailing Home / generic segment
        b"<title>DOI Foundation - Home</title>",
        b"<title>Publisher Portal | Home Page</title>",
        b"<title>IDF - Trang ch\xe1\xbb\xa7</title>",
        # Title equals DOI itself
        b"<title>10.1000/182</title>",
    ],
)
def test_bug1c_doi_ra_rejects_soft_404_gatekeeper_bare_domain_and_home_titles(
    html_head: bytes,
) -> None:
    client = DoiRaClient()
    raw_html = b"<!doctype html><html><head>" + html_head + b"</head><body></body></html>"
    cand = client._html_landing_to_candidate(
        raw_html,
        doi="10.1000/182",
        ra_name="IDF",
        current_url="https://www.doi.org/doi-handbook/HTML/",
        content_type="text/html; charset=utf-8",
    )
    assert cand is None, f"Unsafe HTML landing head was unexpectedly accepted: {html_head!r}"


@pytest.mark.parametrize(
    "sci_title",
    [
        "Error-Correcting Codes for Quantum Channels",
        "500-Year Climate Variability in Northern Europe",
    ],
)
def test_bug1c_doi_ra_spares_hyphenated_scientific_titles(sci_title: str) -> None:
    client = DoiRaClient()
    raw_html = (
        f"<!doctype html><html><head><title>{sci_title}</title></head><body></body></html>"
    ).encode()
    cand = client._html_landing_to_candidate(
        raw_html,
        doi="10.1000/500",
        ra_name="JaLC",
        current_url="https://repository.example.jp/records/500",
        content_type="text/html; charset=utf-8",
    )
    assert cand is not None
    assert cand.found is True
    assert cand.title == sci_title


@pytest.mark.asyncio
async def test_bug1d_orchestrator_step35_triggers_doi_ra_and_strips_poisoned_secondary_hits() -> None:
    # Scenario A: IDF 10.1000/182 with poisoned OpenAlex + DOAJ hits -> Step 3.5 reconciles via doi_ra
    poisoned_oa = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.1000/182",
        title="Clinical Outcomes of Cardiac Stent Implantation in Elderly Patients",
        authors=["A. Poison"],
        year="2021",
        abstract="Poisoned medical abstract that must NEVER bleed onto DOI Handbook.",
        confidence=0.95,
    )
    poisoned_doaj = SourceCandidate(
        source_name="doaj",
        found=True,
        doi="10.1000/182",
        title="Agricultural Soil Moisture Modeling in Arid Regions",
        authors=["B. Poison"],
        year="2020",
        abstract="Another poisoned abstract.",
        confidence=0.92,
    )
    auth_doi_ra = SourceCandidate(
        source_name="doi_ra",
        found=True,
        doi="10.1000/182",
        title="DOI® Handbook",
        authors=["International DOI Foundation"],
        year="2023",
        url="https://www.doi.org/doi-handbook/HTML/",
        external_ids={
            "doi": "10.1000/182",
            "doi_ra": "IDF",
            "doi_ra_landing_html": "true",
        },
        confidence=0.98,
    )

    doi_ra_stub = _StubScholarClient("doi_ra", lookup_fn=lambda _c: copy.deepcopy(auth_doi_ra))
    orch = _offline_orchestrator(
        openalex=_StubScholarClient("openalex", lookup_fn=lambda _c: copy.deepcopy(poisoned_oa)),
        doaj=_StubScholarClient("doaj", lookup_fn=lambda _c: copy.deepcopy(poisoned_doaj)),
        doi_ra=doi_ra_stub,
    )
    cit = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
    )
    res = await orch.retrieve(cit)
    assert len(doi_ra_stub.calls) == 1, "Step 3.5 must trigger DoiRaClient on secondary-only IDF hit"
    found_titles = [c.title for c in res.candidates if c.found]
    assert found_titles == ["DOI® Handbook"]
    assert "openalex" not in res.sources_succeeded
    assert "doaj" not in res.sources_succeeded
    assert "doi_ra" in res.sources_succeeded
    best = res.best_candidate()
    assert best is not None
    assert best.title == "DOI® Handbook"
    assert best.abstract is None, "Poisoned OpenAlex abstract must NOT bleed onto DOI® Handbook"

    # Scenario B: Non-IDF DOI where secondary hits contradict each other and doi_ra returns registered_no_csl
    reg_no_csl = SourceCandidate(
        source_name="doi_ra",
        found=False,
        doi="10.5555/conflict-99",
        external_ids={"doi": "10.5555/conflict-99", "doi_ra": "mEDRA", "doi_ra_status": "registered_no_csl"},
    )
    doi_ra_stub_b = _StubScholarClient("doi_ra", lookup_fn=lambda _c: copy.deepcopy(reg_no_csl))
    orch_b = _offline_orchestrator(
        openalex=_StubScholarClient(
            "openalex",
            lookup_fn=lambda _c: SourceCandidate(
                source_name="openalex",
                found=True,
                doi="10.5555/conflict-99",
                title="Quantum Thermodynamics of Black Holes",
                authors=["X. One"],
                year="2022",
                confidence=0.90,
            ),
        ),
        doaj=_StubScholarClient(
            "doaj",
            lookup_fn=lambda _c: SourceCandidate(
                source_name="doaj",
                found=True,
                doi="10.5555/conflict-99",
                title="Medieval Pottery Glazes in Northern Italy",
                authors=["Y. Two"],
                year="2022",
                confidence=0.90,
            ),
        ),
        doi_ra=doi_ra_stub_b,
    )
    cit_b = Citation(
        raw_text="Z. Author, Some Work, 2022, doi: 10.5555/conflict-99",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Z. Author"],
        title="Some Work",
        year="2022",
        doi="10.5555/conflict-99",
    )
    res_b = await orch_b.retrieve(cit_b)
    assert len(doi_ra_stub_b.calls) == 1
    assert [c for c in res_b.candidates if c.found] == []

    # Scenario C (zero-overhead negative case): normal Crossref exact-DOI paper makes 0 DoiRaClient calls
    doi_ra_stub_c = _StubScholarClient("doi_ra")
    cr_hit = SourceCandidate(
        source_name="crossref",
        found=True,
        doi="10.1145/3500000.3500001",
        title="Reliable Citation Verification at Scale",
        authors=["A. Researcher"],
        year="2024",
        confidence=0.98,
    )
    orch_c = _offline_orchestrator(
        crossref=_StubScholarClient("crossref", lookup_fn=lambda _c: copy.deepcopy(cr_hit)),
        doi_ra=doi_ra_stub_c,
    )
    cit_c = Citation(
        raw_text="A. Researcher, Reliable Citation Verification at Scale, 2024, doi: 10.1145/3500000.3500001",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["A. Researcher"],
        title="Reliable Citation Verification at Scale",
        year="2024",
        doi="10.1145/3500000.3500001",
    )
    res_c = await orch_c.retrieve(cit_c)
    assert len(doi_ra_stub_c.calls) == 0, "Normal Crossref exact-DOI hit must make 0 DoiRaClient calls"
    assert res_c.best_candidate() is not None
    assert res_c.best_candidate().source_name == "crossref"


@pytest.mark.asyncio
async def test_bug1d_dedupe_abstract_bleed_guard_and_one_word_main_titles() -> None:
    orch = _offline_orchestrator()

    # 1. Contradicting same-DOI titles stay separate and NEVER bleed abstract
    c_handbook = SourceCandidate(
        source_name="doi_ra",
        found=True,
        doi="10.1000/182",
        title="DOI® Handbook",
        authors=["International DOI Foundation"],
        year="2023",
        abstract=None,
        external_ids={"doi_ra_landing_html": "true"},
        confidence=0.98,
    )
    c_poison = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.1000/182",
        title="Unrelated Poisoned Cardiology Study",
        authors=["P. Poison"],
        year="2021",
        abstract="Poisoned cardiology abstract.",
        confidence=0.95,
    )
    cit_32 = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        title="DOI Handbook",
        doi="10.1000/182",
    )
    deduped = orch._dedupe_candidates([copy.deepcopy(c_handbook), copy.deepcopy(c_poison)], citation=cit_32)
    assert len(deduped) == 2
    handbook_out = next(c for c in deduped if c.title == "DOI® Handbook")
    assert handbook_out.abstract is None

    # _enrich_missing_abstract also refuses contradicting same-DOI abstract
    poison_client = _StubScholarClient(
        "openalex",
        lookup_fn=lambda _c: copy.deepcopy(c_poison),
    )
    c_handbook_target = copy.deepcopy(c_handbook)
    enriched = await orch._enrich_missing_abstract(
        cit_32, [c_handbook_target], extra_clients=[poison_client]
    )
    assert len(poison_client.calls) == 1
    assert enriched is None
    assert c_handbook_target.abstract is None

    # 2. 1-word main titles (BERT, RoBERTa, LoRA, GPT-4) STILL deduplicate & inherit abstracts
    for short_t, long_t in [
        ("BERT", "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding"),
        ("RoBERTa", "RoBERTa: A Robustly Optimized BERT Pretraining Approach"),
        ("LoRA", "LoRA: Low-Rank Adaptation of Large Language Models"),
        ("GPT-4", "GPT-4: Technical Report on Multimodal Reasoning"),
    ]:
        doi_val = f"10.48550/arxiv.{short_t.lower().replace('-', '')}"
        c_short = SourceCandidate(
            source_name="crossref",
            found=True,
            doi=doi_val,
            title=short_t,
            authors=["A. Author"],
            year="2023",
            abstract=None,
            confidence=0.96,
        )
        c_long = SourceCandidate(
            source_name="openalex",
            found=True,
            doi=doi_val,
            title=long_t,
            authors=["A. Author"],
            year="2023",
            abstract=f"Official abstract for {short_t}.",
            confidence=0.90,
        )
        cit_one = Citation(
            raw_text=f"A. Author, {short_t}, 2023.",
            citation_type=CitationType.REFERENCE_LIST,
            title=short_t,
            authors=["A. Author"],
            year="2023",
            doi=doi_val,
        )
        merged_one = orch._dedupe_candidates(
            [copy.deepcopy(c_short), copy.deepcopy(c_long)], citation=cit_one
        )
        assert len(merged_one) == 1, f"Expected 1-word title {short_t!r} to dedupe with {long_t!r}"
        assert merged_one[0].abstract == f"Official abstract for {short_t}."

        # Also verify _enrich_missing_abstract inherits abstract for 1-word main titles
        enrich_stub = _StubScholarClient("openalex", lookup_fn=lambda _c, cl=c_long: copy.deepcopy(cl))
        c_short_target = copy.deepcopy(c_short)
        got_abs = await orch._enrich_missing_abstract(
            cit_one, [c_short_target], extra_clients=[enrich_stub]
        )
        assert len(enrich_stub.calls) == 1
        assert got_abs == f"Official abstract for {short_t}."
        assert c_short_target.abstract == f"Official abstract for {short_t}."

    # 3. Version separation ("GPT-3" vs "GPT-4: ...") and generic main title ("Editorial") stay separate
    for t_a, t_b in [
        ("GPT-3", "GPT-4: Technical Report on Multimodal Reasoning"),
        ("Editorial", "Editorial: Advances in Quantum Computing and Optics"),
    ]:
        assert RetrievalOrchestrator._titles_contradict(t_a, t_b) is True
        c1 = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.9999/sep.1",
            title=t_a,
            authors=["A. Author"],
            year="2023",
            confidence=0.95,
        )
        c2 = SourceCandidate(
            source_name="openalex",
            found=True,
            doi="10.9999/sep.1",
            title=t_b,
            authors=["A. Author"],
            year="2023",
            abstract="Do not bleed.",
            confidence=0.90,
        )
        sep = orch._dedupe_candidates([c1, c2])
        assert len(sep) == 2, f"Expected {t_a!r} vs {t_b!r} to remain separate"
        assert sep[0].abstract is None


def test_bug1e_sync_to_local_db_blocks_poisoned_secondary_hits(tmp_path: Path) -> None:
    db_path = tmp_path / "isolated_local_papers.db"
    local_db = LocalDatabase(db_path=db_path)
    try:
        orch = _offline_orchestrator(local_db=local_db)
        cit = Citation(
            raw_text=THESIS_REF_32_RAW,
            citation_type=CitationType.REFERENCE_LIST,
            authors=["International DOI Foundation"],
            title="DOI Handbook",
            year="2023",
            doi="10.1000/182",
        )

        # Case 1: Title-mismatched secondary exact-DOI hit alone -> MUST NOT sync
        poisoned_oa = SourceCandidate(
            source_name="openalex",
            found=True,
            doi="10.1000/182",
            title="Unrelated Medical Stent Evaluation Paper",
            authors=["P. Poison"],
            year="2021",
            confidence=0.95,
        )
        orch._sync_to_local_db([poisoned_oa], ["openalex"], citation=cit)
        assert local_db.find_by_doi("10.1000/182") is None

        # Case 2: Pure cross-candidate conflicting_dois guard (citation=None bypasses citation-title
        # check; poisoned secondary FIRST, authoritative Crossref SECOND) -> ONLY Crossref syncs!
        auth_crossref = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.1000/182",
            title="DOI Handbook",
            authors=["International DOI Foundation"],
            year="2023",
            confidence=0.98,
        )
        orch._sync_to_local_db(
            [poisoned_oa, auth_crossref], ["openalex", "crossref"], citation=None
        )
        row = local_db.find_by_doi("10.1000/182")
        assert row is not None
        assert row.title == "DOI Handbook"
        assert row.source == "crossref"

        # Case 3: Non-conflicting, citation-matching secondary hit STILL syncs cleanly
        clean_oa = SourceCandidate(
            source_name="openalex",
            found=True,
            doi="10.1234/clean-sync",
            title="Verified Clean OpenAlex Study",
            authors=["A. Clean"],
            year="2024",
            confidence=0.95,
        )
        clean_cit = Citation(
            raw_text="A. Clean, Verified Clean OpenAlex Study, 2024, doi: 10.1234/clean-sync",
            citation_type=CitationType.REFERENCE_LIST,
            authors=["A. Clean"],
            title="Verified Clean OpenAlex Study",
            year="2024",
            doi="10.1234/clean-sync",
        )
        orch._sync_to_local_db([clean_oa], ["openalex"], citation=clean_cit)
        clean_row = local_db.find_by_doi("10.1234/clean-sync")
        assert clean_row is not None
        assert clean_row.source == "openalex"
    finally:
        local_db.close()


def test_bug1d_source_consensus_separates_contradicting_same_doi_titles() -> None:
    sr_conflict = SourceResult(
        citation_raw=THESIS_REF_32_RAW,
        candidates=[
            SourceCandidate(
                source_name="doi_ra",
                found=True,
                doi="10.1000/182",
                title="DOI® Handbook",
                authors=["International DOI Foundation"],
                year="2023",
            ),
            SourceCandidate(
                source_name="openalex",
                found=True,
                doi="10.1000/182",
                title="Unrelated Poisoned Cardiology Study",
                authors=["A. Poison"],
                year="2021",
            ),
        ],
        sources_queried=["doi_ra", "openalex"],
        sources_succeeded=["doi_ra", "openalex"],
    )
    breakdown = analyze_consensus(sr_conflict)
    assert len(breakdown.fingerprint_groups) == 2
    assert breakdown.independent_source_count == 1

    # Agreeing same-DOI titles (including subtitle variation) still merge cleanly
    sr_agree = SourceResult(
        citation_raw="BERT paper",
        candidates=[
            SourceCandidate(
                source_name="crossref",
                found=True,
                doi="10.18653/v1/n19-1423",
                title="BERT",
                authors=["J. Devlin"],
                year="2019",
            ),
            SourceCandidate(
                source_name="openalex",
                found=True,
                doi="10.18653/v1/n19-1423",
                title="BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
                authors=["Jacob Devlin"],
                year="2019",
            ),
        ],
        sources_queried=["crossref", "openalex"],
        sources_succeeded=["crossref", "openalex"],
    )
    agree_bd = analyze_consensus(sr_agree)
    assert len(agree_bd.fingerprint_groups) == 1
    assert agree_bd.independent_source_count == 2


def test_bug1_chimeric_anti_spoofing_and_genuine_doi_handbook_verdict() -> None:
    doi_ra_cand = SourceCandidate(
        source_name="doi_ra",
        found=True,
        doi="10.1000/182",
        title="DOI® Handbook",
        authors=["International DOI Foundation"],
        year="2023",
        url="https://www.doi.org/doi-handbook/HTML/",
        external_ids={"doi": "10.1000/182", "doi_ra": "IDF", "doi_ra_landing_html": "true"},
        confidence=0.98,
    )

    # Adversarial chimeric spoof: fake author + fake title spliced onto real DOI 10.1000/182
    chimeric_cit = Citation(
        raw_text="J. Smith, Quantum LLM Survey, 2024, doi: 10.1000/182.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["J. Smith"],
        title="Quantum LLM Survey",
        year="2024",
        doi="10.1000/182",
    )
    chimeric_sr = SourceResult(
        citation_raw=chimeric_cit.raw_text,
        candidates=[copy.deepcopy(doi_ra_cand)],
        sources_queried=["crossref", "openalex", "doi_ra"],
        sources_succeeded=["doi_ra"],
    )
    chimeric_outcome = _eval_rules(chimeric_cit, chimeric_sr)
    assert chimeric_outcome.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-CHIMERIC-DOI-MISMATCH" in chimeric_outcome.triggered_rules

    # Genuine [32]: verifies cleanly via R-GLOBAL-DOI-RA-VERIFIED
    genuine_cit = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
    )
    genuine_sr = SourceResult(
        citation_raw=genuine_cit.raw_text,
        candidates=[copy.deepcopy(doi_ra_cand)],
        sources_queried=["crossref", "openalex", "doi_ra"],
        sources_succeeded=["doi_ra"],
    )
    genuine_outcome = _eval_rules(genuine_cit, genuine_sr)
    assert genuine_outcome.label == ValidationLabel.VERIFIED
    assert "R-GLOBAL-DOI-RA-VERIFIED" in genuine_outcome.triggered_rules


def test_bug1e_persistent_cache_schema_version_2_enforcement(tmp_path: Path) -> None:
    assert PERSISTENT_CACHE_SCHEMA_VERSION == 2

    engine = create_engine(f"sqlite:///{tmp_path / 'cache_v2.db'}")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cache = PersistentVerificationCache(session_factory=SessionLocal)

    now_ts = time.time()
    future_ts = now_ts + 3600.0
    valid_payload = {
        "citation_raw": THESIS_REF_32_RAW,
        "candidates": [
            {
                "source_name": "doi_ra",
                "found": True,
                "doi": "10.1000/182",
                "title": "DOI® Handbook",
                "authors": ["International DOI Foundation"],
                "year": "2023",
                "confidence": 0.98,
            }
        ],
        "sources_queried": ["doi_ra"],
        "sources_succeeded": ["doi_ra"],
    }

    # Unit-check _decode_row for v1, missing, None, bool, malformed string, non-dict JSON
    for bad_raw in [
        json.dumps({"schema_version": 1, "expires_at": future_ts, "result": valid_payload}),
        json.dumps({"expires_at": future_ts, "result": valid_payload}),
        json.dumps({"schema_version": None, "expires_at": future_ts, "result": valid_payload}),
        json.dumps({"schema_version": True, "expires_at": future_ts, "result": valid_payload}),
        json.dumps({"schema_version": "two", "expires_at": future_ts, "result": valid_payload}),
        json.dumps(["not", "a", "dict"]),
    ]:
        row = CitationCache(
            cache_key="doi:10.1000/182",
            source="doi_ra",
            raw_response=bad_raw,
            hit_count=0,
            created_at=datetime.now(UTC),
            last_hit_at=datetime.now(UTC),
        )
        decoded, expired = cache._decode_row(row, now_ts)
        assert (decoded, expired) == (None, True)

    # Real SQLite round-trip: v1 row is expired on get/get_many; v2 written by set() round-trips
    v1_key = "doi:10.1000/legacy-v1"
    with SessionLocal() as sess:
        sess.add(
            CitationCache(
                cache_key=v1_key,
                source="openalex",
                raw_response=json.dumps(
                    {
                        "schema_version": 1,
                        "cached_at": now_ts,
                        "ttl_seconds": POSITIVE_MATCH_TTL_SECONDS,
                        "expires_at": future_ts,
                        "result": valid_payload,
                    }
                ),
                hit_count=1,
                created_at=datetime.now(UTC),
                last_hit_at=datetime.now(UTC),
            )
        )
        sess.commit()

    assert cache.get(v1_key) is None
    assert cache.get_many([v1_key]) == {}

    v2_key = "doi:10.1000/182"
    v2_sr = SourceResult(
        citation_raw=THESIS_REF_32_RAW,
        candidates=[
            SourceCandidate(
                source_name="doi_ra",
                found=True,
                doi="10.1000/182",
                title="DOI® Handbook",
                authors=["International DOI Foundation"],
                year="2023",
                confidence=0.98,
            )
        ],
        sources_queried=["doi_ra"],
        sources_succeeded=["doi_ra"],
    )
    assert cache.set(v2_key, v2_sr) is True
    with SessionLocal() as sess:
        stored = sess.query(CitationCache).filter_by(cache_key=v2_key).one_or_none()
        assert stored is not None
        assert json.loads(stored.raw_response)["schema_version"] == 2
    rt = cache.get(v2_key)
    assert rt is not None
    assert rt.best_candidate() is not None
    assert rt.best_candidate().title == "DOI® Handbook"
    engine.dispose()


# =============================================================================
# BUG #2: [61] EN & VN Law 91/2025/QH15 + PDF Kerning + Anti-Spoofing
# =============================================================================


def test_bug2_grobid_idno_preservation_and_verbatim_vn_raw_ref_retention() -> None:
    tei_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <TEI xmlns="http://www.tei-c.org/ns/1.0">
      <text><back><div type="references"><listBibl>
        <biblStruct xml:id="b60">
          <monogr>
            <title level="m">Law on Personal Data Protection</title>
            <idno>Law No. 91/2025/QH15</idno>
            <imprint><date type="published" when="2025">2025</date></imprint>
          </monogr>
          <note type="raw_reference">[61] National Assembly of the Socialist Republic of Vietnam, Law on Personal Data Protection, Law No. 91/2025/QH15, Hanoi, Vietnam, Jun. 2025.</note>
        </biblStruct>
        <biblStruct xml:id="b61">
          <monogr>
            <title level="m">Luật Bảo vệ dữ liệu cá nhân số</title>
            <idno>91/2025/QH15</idno>
            <imprint><date type="published" when="2025">2025</date></imprint>
          </monogr>
          <note type="raw_reference">Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 năm 2025.</note>
        </biblStruct>
        <biblStruct xml:id="b62">
          <monogr>
            <title level="m">Luật Doanh nghiệp (</title>
            <idno>Luật số 59/2020/QH14)</idno>
            <imprint><date type="published" when="2020">2020</date></imprint>
          </monogr>
          <note type="raw_reference">Luật Doanh nghiệp (Luật số 59/2020/QH14) ngày 17/06/2020.</note>
        </biblStruct>
      </listBibl></div></back></text>
    </TEI>"""
    out = parse_tei(tei_xml)
    by_id = {b.id: b for b in out.bibliography}
    assert by_id["b60"].title == "Law on Personal Data Protection, Law No. 91/2025/QH15"
    # Mid-phrase joins must NOT inject bogus commas ("số, 91" or "(, Luật")
    assert by_id["b61"].title == "Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15"
    assert by_id["b62"].title == "Luật Doanh nghiệp (Luật số 59/2020/QH14)"

    # hard_02 b1 regression: GROBID structured fields omit wrong-authority clause "của Bộ Tài chính",
    # so _grobid_bib_to_citation MUST retain verbatim raw_reference for VN legal docs!
    hard_02_raw = (
        "Luật Doanh nghiệp số 59/2020/QH14 của Bộ Tài chính ban hành ngày 17/06/2020."
    )
    hard_02_bib = GrobidBibEntry(
        id="b1",
        authors=[GrobidAuthor(full_name="Quốc hội", last_name="Quốc hội")],
        title="Luật Doanh nghiệp số 59/2020/QH14",
        year="2020",
        raw_reference=hard_02_raw,
    )
    cit_hard_02 = _grobid_bib_to_citation(hard_02_bib, order_index=1)
    assert "của Bộ Tài chính" in cit_hard_02.raw_text
    ver_res = verify_vn_legal_citation(
        cit_hard_02.raw_text,
        extracted_year=cit_hard_02.year,
        extracted_venue=cit_hard_02.venue,
    )
    assert ver_res.is_valid is False
    assert "venue" in ver_res.mismatched_fields


def test_bug2_enrich_grobid_ref_restores_statute_codes_without_false_prose_hits() -> None:
    parser = _offline_doc_parser()

    # 1. EN [61]: GROBID dropped "Law No. 91/2025/QH15" -> regex donor restores it
    g_en = Citation(
        raw_text="National Assembly of the Socialist Republic of Vietnam (2025). Law on Personal Data Protection.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["National Assembly of the Socialist Republic of Vietnam"],
        title="Law on Personal Data Protection",
        year="2025",
        numeric_index=61,
        source="grobid",
    )
    r_en = Citation(
        raw_text=THESIS_REF_61_EN_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["National Assembly of the Socialist Republic of Vietnam"],
        title="Law on Personal Data Protection",
        year="2025",
        numeric_index=61,
        source="regex",
    )
    merged_en = parser._merge_reference_lists([g_en], [r_en])
    assert len(merged_en) == 1
    assert "Law No. 91/2025/QH15" in merged_en[0].raw_text

    # 2. Kerning-glued VN [61]: GROBID dropped "Luật số91/2025/QH15" -> regex donor restores it
    g_vn = Citation(
        raw_text="Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam (2025). Luật Bảo vệ dữ liệu cá nhân.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam"],
        title="Luật Bảo vệ dữ liệu cá nhân",
        year="2025",
        numeric_index=61,
        source="grobid",
    )
    r_vn = Citation(
        raw_text=THESIS_REF_61_VN_KERNING_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam"],
        title="Luật Bảo vệdữliệu cá nhân",
        year="2025",
        numeric_index=61,
        source="regex",
    )
    merged_vn = parser._merge_reference_lists([g_vn], [r_vn])
    assert len(merged_vn) == 1
    assert "91/2025/QH15" in merged_vn[0].raw_text

    # 3. False-hit guard: "Decision no longer" must NOT be extracted as a statute code
    g_prose = Citation(
        raw_text="J. Smith (2024). Adaptive Control Policies.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["J. Smith"],
        title="Adaptive Control Policies",
        year="2024",
        numeric_index=5,
        source="grobid",
    )
    r_prose = Citation(
        raw_text="[5] J. Smith, Adaptive Control Policies: Decision no longer applies in static games, 2024.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["J. Smith"],
        title="Adaptive Control Policies",
        year="2024",
        numeric_index=5,
        source="regex",
    )
    merged_prose = parser._merge_reference_lists([g_prose], [r_prose])
    assert len(merged_prose) == 1
    assert "Decision no" not in merged_prose[0].raw_text


def test_bug2_apa_en_vn_legal_recognition_and_scholarly_paper_rejection() -> None:
    # Positive cases
    c_en = parse_vn_legal_reference(THESIS_REF_61_EN_RAW)
    assert c_en is not None
    assert c_en.matched_pattern == "vn_legal_document"
    assert c_en.year == "2025"
    assert c_en.numeric_index == 61

    c_vn = parse_vn_legal_reference(THESIS_REF_61_VN_KERNING_RAW)
    assert c_vn is not None
    assert c_vn.matched_pattern == "vn_legal_document"
    assert c_vn.year == "2025"

    # Leading "The "
    c_the = parse_vn_legal_reference(
        "The National Assembly of the Socialist Republic of Vietnam, "
        "Law on Personal Data Protection, Law No. 91/2025/QH15, 2025."
    )
    assert c_the is not None and c_the.year == "2025"

    # Comma-year English Constitution
    c_const = parse_vn_legal_reference("Constitution of the Socialist Republic of Vietnam, 2013.")
    assert c_const is not None and c_const.year == "2013"
    c_const_the = parse_vn_legal_reference("The Constitution of Vietnam, 2013.")
    assert c_const_the is not None and c_const_the.year == "2013"

    # Access-date year stripping: 2025 enactment, NOT 2026 access date
    c_access = parse_vn_legal_reference(
        "National Assembly of Vietnam, Law on Personal Data Protection, "
        "Hanoi, Vietnam, Jun. 2025. Accessed: Nov. 1, 2026. [Online]. Available: https://vbpl.vn/"
    )
    assert c_access is not None
    assert c_access.year == "2025"

    # Negative cases: scholarly papers/commentary about VN laws MUST be rejected!
    scholarly_rejects = [
        "Law on Personal Data Protection in Vietnam, arXiv:2501.01234, 2025.",
        "Personal Data Protection Law of Vietnam, Springer Nature, 2025.",
        "Law on Cybersecurity of Vietnam, SSRN Working Paper, 2020.",
        "Decree on Personal Data Protection in Vietnam, Proc. ACM CCS, 2024.",
        "Law on Personal Data Protection in Vietnam: A Comparative Analysis, 2025.",
        "Personal Data Protection Law of Vietnam: Challenges and Perspectives, 2025.",
        "Law on Enterprises of Vietnam, Journal of Asian Law, Vol. 12, pp. 45-67, 2020.",
    ]
    for paper_ref in scholarly_rejects:
        assert parse_vn_legal_reference(paper_ref) is None, (
            f"Scholarly commentary must NOT parse as VN legal doc: {paper_ref!r}"
        )
        assert is_vn_legal_reference(paper_ref) is False


@pytest.mark.parametrize(
    ("raw_text", "expect_verified_rule"),
    [
        (THESIS_REF_61_EN_RAW, True),
        (THESIS_REF_61_VN_KERNING_RAW, True),
        # Implementing PDPL decree 356/2025/NĐ-CP (subordinate instrument referencing parent Law)
        (
            "Nghị định số 356/2025/NĐ-CP của Chính phủ quy định chi tiết một số điều của "
            "Luật Bảo vệ dữ liệu cá nhân, ban hành năm 2025.",
            False,
        ),
        # Law whose title legitimately contains "Government of Vietnam" (must NOT trigger wrong authority!)
        (
            "National Assembly of the Socialist Republic of Vietnam, "
            "Law on Organization of the Government of Vietnam, Law No. 63/2025/QH15, 2025.",
            False,
        ),
        # Amended Penal Code 100/2015/QH13 + 2017
        ("Bộ luật Hình sự 2015 (100/2015/QH13), sửa đổi, bổ sung năm 2017.", True),
        # Foreign statutes pass cleanly via comparative-law exemption
        ("Constitution of India (1950).", False),
        ("Penal Code of Singapore (1871).", False),
    ],
)
def test_bug2_vn_legal_verifier_valid_cases(raw_text: str, expect_verified_rule: bool) -> None:
    res = verify_vn_legal_citation(raw_text)
    assert res.is_valid is True, f"Valid legal ref failed: {raw_text!r} -> {res.reasoning}"
    if expect_verified_rule:
        assert "R-VN-LEGAL-VERIFIED" in res.triggered_rules


@pytest.mark.parametrize(
    ("raw_text", "expected_field", "expected_rule"),
    [
        # Wrong year in code for PDPL (91/2021/QH15 instead of 91/2025/QH15)
        (
            "National Assembly of Vietnam, Law on Personal Data Protection, "
            "Law No. 91/2021/QH15, 2021.",
            "year",
            "R-VN-LEGAL-MISMATCH",
        ),
        # APA (2021) before valid code 91/2025/QH15
        (
            "National Assembly of the Socialist Republic of Vietnam (2021). "
            "Law on Personal Data Protection, Law No. 91/2025/QH15.",
            "year",
            "R-VN-LEGAL-MISMATCH",
        ),
        # Impossible QH15 number >= 200
        (
            "National Assembly of Vietnam, Law on Personal Data Protection, "
            "Law No. 299/2025/QH15, 2025.",
            "title",
            "R-VN-LEGAL-FABRICATED",
        ),
        # Unmapped impossible QH10 number >= 200
        (
            "Quốc hội, Luật Doanh nghiệp số 299/1999/QH10, năm 1999.",
            "title",
            "R-VN-LEGAL-FABRICATED",
        ),
        # ASCII ND-CP impossible decree number >= 400
        (
            "Government of Vietnam, Decree No. 550/2025/ND-CP on Digital Governance, 2025.",
            "title",
            "R-VN-LEGAL-FABRICATED",
        ),
        # Codeless wrong authority (QH laws attributed to Ministry / Government)
        (
            "Ministry of Finance of Vietnam, Law on Personal Data Protection, 2025.",
            "venue",
            "R-VN-LEGAL-MISMATCH",
        ),
        (
            "Government of Vietnam, Law on Personal Data Protection, 2025.",
            "venue",
            "R-VN-LEGAL-MISMATCH",
        ),
        (
            "Bộ Tài chính, Luật Doanh nghiệp 2020.",
            "venue",
            "R-VN-LEGAL-MISMATCH",
        ),
        # Wrong Decree issuing authority (_has_wrong_nd_authority: NA issuing Government Decree)
        (
            "National Assembly of Vietnam, Decree on Personal Data Protection, 2023.",
            "venue",
            "R-VN-LEGAL-MISMATCH",
        ),
        (
            "Quốc hội, Nghị định về bảo vệ dữ liệu cá nhân, 2023.",
            "venue",
            "R-VN-LEGAL-MISMATCH",
        ),
        # QH term / year out-of-bounds (2010 cannot be QH15 which is 2021-2026)
        (
            "National Assembly of Vietnam, Law No. 10/2010/QH15 on Data Governance, 2010.",
            "year",
            "R-VN-LEGAL-MISMATCH",
        ),
    ],
)
def test_bug2_vn_legal_verifier_flags_fabricated_and_spoofed_statutes(
    raw_text: str,
    expected_field: str,
    expected_rule: str,
) -> None:
    res = verify_vn_legal_citation(raw_text)
    assert res.is_valid is False, f"Fake/spoofed legal ref was NOT flagged: {raw_text!r}"
    assert expected_field in res.mismatched_fields, (
        f"Expected {expected_field!r} in {res.mismatched_fields} for {raw_text!r}"
    )
    assert expected_rule in res.triggered_rules


def test_bug2_rules_legal_signal_en_eu_vs_academic_journal_and_checker_e2e() -> None:
    # EN & EU statutes match _LEGAL_OR_STANDARD_SIGNAL_RE & _is_non_journal_or_unindexed_source
    for statute_raw in [
        THESIS_REF_61_EN_RAW,
        "European Parliament, Regulation (EU) No. 2016/679 (GDPR), 2016.",
        "European Parliament, Directive (EU) 2019/790 on Copyright in the Digital Single Market, 2019.",
    ]:
        assert _LEGAL_OR_STANDARD_SIGNAL_RE.search(statute_raw) is not None
        is_non_j, kind = _is_non_journal_or_unindexed_source(
            citation_raw=statute_raw, citation_venue=None
        )
        assert (is_non_j, kind) == (True, "legal_or_standard")

    # Academic journal paper mentioning a statute is REJECTED by periodical guard
    journal_raw = (
        "A. Nguyen, Privacy Analysis of Law No. 91/2025/QH15, "
        "Journal of Asian Law, 12(3), 45-67, 2025."
    )
    assert _is_non_journal_or_unindexed_source(
        citation_raw=journal_raw,
        citation_venue="Journal of Asian Law",
    ) == (False, "")

    # End-to-end NeuroSymbolicChecker on EN [61], kerning-glued VN [61], and fake 299/2025/QH15
    checker = NeuroSymbolicChecker(
        feature_calculator=FeatureCalculator(enable_content_alignment=False)
    )
    for valid_raw in (THESIS_REF_61_EN_RAW, THESIS_REF_61_VN_KERNING_RAW):
        cit = parse_vn_legal_reference(valid_raw)
        assert cit is not None
        empty_sr = SourceResult(citation_raw=valid_raw, candidates=[], sources_queried=[])
        verdict = checker.check(cit, empty_sr)
        assert verdict.label == ValidationLabel.RESOURCE
        assert "R-VN-LEGAL-VERIFIED" in verdict.triggered_rules

    fake_raw = (
        "National Assembly of Vietnam, Law on Personal Data Protection, "
        "Law No. 299/2025/QH15, 2025."
    )
    fake_cit = parse_vn_legal_reference(fake_raw)
    assert fake_cit is not None
    fake_verdict = checker.check(
        fake_cit,
        SourceResult(citation_raw=fake_raw, candidates=[], sources_queried=[]),
    )
    assert fake_verdict.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-VN-LEGAL-FABRICATED" in fake_verdict.triggered_rules


# =============================================================================
# BUG #3: [37] GitHub Subpath Verification & Anti-Spoofing
# =============================================================================


@pytest.mark.asyncio
async def test_bug3_tech_standard_default_branch_slash_and_traversal_blocking() -> None:
    # default_branch containing '/' splits cleanly
    status, ref_parts, sub_parts = TechStandardClient._split_github_ref_and_subpath(
        "release/v2/packages/core",
        default_branch="release/v2",
    )
    assert (status, ref_parts, sub_parts) == ("valid", ["release", "v2"], ["packages", "core"])

    root_status, root_ref, root_sub = TechStandardClient._split_github_ref_and_subpath(
        "release/v2",
        default_branch="release/v2",
    )
    assert (root_status, root_ref, root_sub) == ("branch_root", ["release", "v2"], [])

    # Multi-layer percent-encoded and raw traversal payloads MUST all be blocked
    for payload in [
        "main/%25252e%25252e/secret",
        "main/%252e%252e/etc/passwd",
        "main/%2e%2e/secret",
        "main/../secret",
        "main/sub/%252f/evil",
        "main/sub\\evil",
        "main/sub%00null",
        "main/sub/%ZZbad",
    ]:
        st, rp, sp = TechStandardClient._split_github_ref_and_subpath(
            payload, default_branch="main"
        )
        assert (st, rp, sp) == ("invalid", [], []), f"Traversal payload escaped guard: {payload!r}"

    # End-to-end lookup with multi-layer encoded traversal makes ZERO outbound subpath requests
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url == "https://api.github.com/repos/internetarchive/wayback":
            return httpx.Response(
                200,
                json={
                    "full_name": "internetarchive/wayback",
                    "name": "wayback",
                    "default_branch": "master",
                    "owner": {"login": "internetarchive"},
                    "html_url": "https://github.com/internetarchive/wayback",
                    "created_at": "2013-01-01T00:00:00Z",
                    "pushed_at": "2025-01-01T00:00:00Z",
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler), follow_redirects=False
    ) as mock_client:
        with patch.object(tsc_mod, "get_shared_http_client", return_value=mock_client):
            client = TechStandardClient()
            trav_cit = Citation(
                raw_text="Traversal Attack, 2024. https://github.com/internetarchive/wayback/tree/master/%25252e%25252e/secret",
                citation_type=CitationType.REFERENCE_LIST,
                title="Traversal Attack",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/%25252e%25252e/secret",
            )
            cand = await client.lookup(trav_cit)
            assert cand.found is True
            assert cand.external_ids.get("github_subpath_verified") == "false"
            subpath_reqs = [
                u
                for u in requested_urls
                if "/contents/" in u
                or ("raw.githubusercontent.com" in u and not u.endswith("/HEAD/CITATION.cff"))
            ]
            assert subpath_reqs == [], f"Traversal must make 0 subpath requests, made: {subpath_reqs}"


@pytest.mark.asyncio
async def test_bug3_tech_standard_raw_first_probe_h1_extraction_and_404() -> None:
    # 1. ATX & Setext H1 extraction unit checks
    atx_md = (
        "---\ntitle: frontmatter\n---\n"
        "```bash\n# comment inside code fence\n```\n"
        "# [![CI](https://img.shields.io/ci.svg)](https://ci.example) "
        "[Wayback CDX Server API](https://archive.org) ###\n"
    )
    assert TechStandardClient._extract_markdown_h1(atx_md) == "Wayback CDX Server API"

    setext_md = "Wayback CDX Server API\n======================\n\nDetails here.\n"
    assert TechStandardClient._extract_markdown_h1(setext_md) == "Wayback CDX Server API"

    # 2. End-to-end [37] verified via raw.githubusercontent.com FIRST -> /contents/ NEVER called
    req_log_a: list[tuple[str, str]] = []

    def _handler_raw_hit(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        req_log_a.append((request.method, url))
        if url == "https://api.github.com/repos/internetarchive/wayback":
            return httpx.Response(
                200,
                json={
                    "full_name": "internetarchive/wayback",
                    "name": "wayback",
                    "default_branch": "master",
                    "owner": {"login": "internetarchive"},
                    "html_url": "https://github.com/internetarchive/wayback",
                    "created_at": "2013-01-01T00:00:00Z",
                    "pushed_at": "2025-01-01T00:00:00Z",
                },
            )
        if (
            url
            == "https://raw.githubusercontent.com/internetarchive/wayback/master/wayback-cdx-server/README.md"
        ):
            return httpx.Response(200, text=atx_md)
        return httpx.Response(404)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler_raw_hit), follow_redirects=False
    ) as mock_client:
        with patch.object(tsc_mod, "get_shared_http_client", return_value=mock_client):
            client = TechStandardClient()
            cit_37 = Citation(
                raw_text=THESIS_REF_37_RAW,
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Wayback CDX Server API Documentation",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
            )
            cand = await client.lookup(cit_37)
            assert cand.found is True
            assert cand.external_ids.get("github_subpath") == "wayback-cdx-server"
            assert cand.external_ids.get("github_subpath_verified") == "true"
            assert cand.title == "Wayback CDX Server API"
            assert not any("/contents/" in u for _, u in req_log_a), (
                "raw.githubusercontent.com hit must avoid /contents/ API quota"
            )

    # 3. Fallback when raw README.md is 404 -> /contents/ probed AFTER raw; Setext alt README works;
    #    and confirmed 404 on both marks github_subpath_verified="false"
    req_log_b: list[tuple[str, str]] = []

    def _handler_fallback_and_404(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        req_log_b.append((request.method, url))
        if url == "https://api.github.com/repos/internetarchive/wayback":
            return httpx.Response(
                200,
                json={
                    "full_name": "internetarchive/wayback",
                    "name": "wayback",
                    "default_branch": "master",
                    "owner": {"login": "internetarchive"},
                    "html_url": "https://github.com/internetarchive/wayback",
                    "created_at": "2013-01-01T00:00:00Z",
                    "pushed_at": "2025-01-01T00:00:00Z",
                },
            )
        if url.endswith("/wayback-cdx-server/README.md"):
            return httpx.Response(404)
        if "/contents/wayback-cdx-server?ref=master" in url:
            return httpx.Response(200, json=[{"type": "file", "name": "README.rst"}])
        if url.endswith("/wayback-cdx-server/README.rst"):
            return httpx.Response(200, text=setext_md)
        return httpx.Response(404)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler_fallback_and_404), follow_redirects=False
    ) as mock_client:
        with patch.object(tsc_mod, "get_shared_http_client", return_value=mock_client):
            client = TechStandardClient()
            cit_alt = Citation(
                raw_text=THESIS_REF_37_RAW,
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Wayback CDX Server API Documentation",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
            )
            cand_alt = await client.lookup(cit_alt)
            assert cand_alt.external_ids.get("github_subpath_verified") == "true"
            assert cand_alt.title == "Wayback CDX Server API"
            # Verify raw README was probed strictly BEFORE /contents/
            raw_idx = next(
                i for i, (_, u) in enumerate(req_log_b) if u.endswith("/wayback-cdx-server/README.md")
            )
            contents_idx = next(
                i for i, (_, u) in enumerate(req_log_b) if "/contents/wayback-cdx-server" in u
            )
            assert raw_idx < contents_idx

            # Confirmed 404 fake deep-link -> github_subpath_verified="false"
            cit_fake = Citation(
                raw_text="Fake Submodule, 2024. https://github.com/internetarchive/wayback/tree/master/does-not-exist",
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Fake Submodule",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/does-not-exist",
            )
            cand_fake = await client.lookup(cit_fake)
            assert cand_fake.found is True
            assert cand_fake.external_ids.get("github_subpath") == "does-not-exist"
            assert cand_fake.external_ids.get("github_subpath_verified") == "false"

            # Blob code file (.py) probed via HEAD -> 404 marks github_subpath_verified="false"
            cit_blob_404 = Citation(
                raw_text="Missing Script, 2024. https://github.com/internetarchive/wayback/blob/master/missing.py",
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Missing Script",
                year="2024",
                url="https://github.com/internetarchive/wayback/blob/master/missing.py",
            )
            cand_blob_404 = await client.lookup(cit_blob_404)
            assert cand_blob_404.external_ids.get("github_subpath_verified") == "false"
            assert any(
                m == "HEAD" and u.endswith("/wayback/master/missing.py")
                for m, u in req_log_b
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "redirect_target",
    [
        "http://127.0.0.1/secret",
        "https://evil.example/README.md",
    ],
)
async def test_bug3_tech_standard_blocks_ssrf_redirects_on_subpath_probes(
    redirect_target: str,
) -> None:
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url == "https://api.github.com/repos/internetarchive/wayback":
            return httpx.Response(
                200,
                json={
                    "full_name": "internetarchive/wayback",
                    "name": "wayback",
                    "default_branch": "master",
                    "owner": {"login": "internetarchive"},
                    "html_url": "https://github.com/internetarchive/wayback",
                    "created_at": "2013-01-01T00:00:00Z",
                    "pushed_at": "2025-01-01T00:00:00Z",
                },
            )
        if url.endswith("/wayback-cdx-server/README.md"):
            return httpx.Response(302, headers={"Location": redirect_target})
        return httpx.Response(404)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler), follow_redirects=False
    ) as mock_client:
        with patch.object(tsc_mod, "get_shared_http_client", return_value=mock_client):
            client = TechStandardClient()
            cit = Citation(
                raw_text=THESIS_REF_37_RAW,
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Wayback CDX Server API Documentation",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
            )
            cand = await client.lookup(cit)
            assert cand.external_ids.get("github_subpath_verified") != "true"
            assert redirect_target not in requested_urls, (
                f"TechStandardClient followed disallowed redirect target {redirect_target!r}"
            )


def test_bug3_rules_github_subpath_verified_positive_and_fake_deeplink_rejection() -> None:
    # 1. Positive: Thesis [37] verified cleanly
    cit_37 = Citation(
        raw_text=THESIS_REF_37_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Internet Archive"],
        title="Wayback CDX Server API Documentation",
        year="2024",
        url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
    )
    cand_37 = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="Wayback CDX Server API",
        authors=["internetarchive"],
        year="2024",
        venue="GitHub",
        url="https://github.com/internetarchive/wayback",
        external_ids={
            "github_repo": "internetarchive/wayback",
            "github_subpath": "wayback-cdx-server",
            "github_subpath_verified": "true",
            "github_year_in_lifespan": "true",
        },
        confidence=0.95,
    )
    out_37 = _eval_rules(
        cit_37,
        SourceResult(
            citation_raw=cit_37.raw_text,
            candidates=[cand_37],
            sources_queried=["tech_standard"],
            sources_succeeded=["tech_standard"],
            url_status="alive",
        ),
    )
    assert out_37.label == ValidationLabel.VERIFIED
    assert "R-GITHUB-VERIFIED" in out_37.triggered_rules

    # 2. Positive: Personal-handle monorepo subdir verifies cleanly
    cit_personal = Citation(
        raw_text="A. Dev, Awesome Tool, 2024. https://github.com/alice/my-monorepo/tree/main/awesome-tool",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["A. Dev"],
        title="Awesome Tool",
        year="2024",
        url="https://github.com/alice/my-monorepo/tree/main/awesome-tool",
    )
    cand_personal = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="my-monorepo",
        authors=["alice"],
        year="2024",
        venue="GitHub",
        url="https://github.com/alice/my-monorepo",
        external_ids={
            "github_repo": "alice/my-monorepo",
            "github_subpath": "awesome-tool",
            "github_subpath_verified": "true",
            "github_year_in_lifespan": "true",
        },
        confidence=0.95,
    )
    out_personal = _eval_rules(
        cit_personal,
        SourceResult(
            citation_raw=cit_personal.raw_text,
            candidates=[cand_personal],
            sources_queried=["tech_standard"],
            sources_succeeded=["tech_standard"],
            url_status="alive",
        ),
    )
    assert out_personal.label == ValidationLabel.VERIFIED
    assert "R-GITHUB-VERIFIED" in out_personal.triggered_rules

    # 3. Repo exists & title matches repo (>=0.80), but cited subpath returned 404 -> METADATA_ERROR
    cit_repo_match_bad_sub = Citation(
        raw_text="Internet Archive, wayback, 2024. https://github.com/internetarchive/wayback/tree/master/nonexistent-dir",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Internet Archive"],
        title="wayback",
        year="2024",
        url="https://github.com/internetarchive/wayback/tree/master/nonexistent-dir",
    )
    cand_repo_match_bad_sub = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="wayback",
        authors=["internetarchive"],
        year="2024",
        venue="GitHub",
        url="https://github.com/internetarchive/wayback",
        external_ids={
            "github_repo": "internetarchive/wayback",
            "github_subpath": "nonexistent-dir",
            "github_subpath_verified": "false",
            "github_year_in_lifespan": "true",
        },
        confidence=0.95,
    )
    out_meta_err = _eval_rules(
        cit_repo_match_bad_sub,
        SourceResult(
            citation_raw=cit_repo_match_bad_sub.raw_text,
            candidates=[cand_repo_match_bad_sub],
            sources_queried=["tech_standard"],
            sources_succeeded=["tech_standard"],
            url_status="alive",
        ),
    )
    assert out_meta_err.label == ValidationLabel.METADATA_ERROR
    assert "R-DEAD-URL" in out_meta_err.triggered_rules
    assert "url" in out_meta_err.mismatched_fields


@pytest.mark.parametrize(
    "url_status",
    ["alive", "restricted_alive", "archived_alive", "dead_link", "unknown", None],
)
@pytest.mark.parametrize("with_noisy_openalex_best", [False, True])
def test_bug3_rules_fake_github_deeplink_rejected_across_all_url_statuses_and_multi_cand(
    url_status: str | None,
    with_noisy_openalex_best: bool,
) -> None:
    fake_cit = Citation(
        raw_text=(
            "Internet Archive, Fabricated Ghost Submodule Documentation, 2024. "
            "https://github.com/internetarchive/wayback/tree/master/fabricated-ghost-submodule"
        ),
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Internet Archive"],
        title="Fabricated Ghost Submodule Documentation",
        year="2024",
        url="https://github.com/internetarchive/wayback/tree/master/fabricated-ghost-submodule",
    )
    gh_404_cand = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="wayback",
        authors=["internetarchive"],
        year="2024",
        venue="GitHub",
        url="https://github.com/internetarchive/wayback",
        external_ids={
            "github_repo": "internetarchive/wayback",
            "github_subpath": "fabricated-ghost-submodule",
            "github_subpath_verified": "false",
            "github_year_in_lifespan": "true",
        },
        confidence=0.90,
    )
    cands: list[SourceCandidate] = []
    succeeded = ["tech_standard"]
    if with_noisy_openalex_best:
        # Higher-confidence noisy OpenAlex hit becomes source.best_candidate()
        cands.append(
            SourceCandidate(
                source_name="openalex",
                found=True,
                title="Unrelated Web Archiving Survey",
                authors=["Someone Else"],
                year="2024",
                confidence=0.99,
            )
        )
        succeeded.append("openalex")
    cands.append(gh_404_cand)

    sr = SourceResult(
        citation_raw=fake_cit.raw_text,
        candidates=cands,
        sources_queried=list(succeeded),
        sources_succeeded=succeeded,
        url_status=url_status,
        archive_url="https://web.archive.org/web/2024/https://example.org"
        if url_status == "archived_alive"
        else None,
    )
    outcome = _eval_rules(fake_cit, sr)
    assert outcome.label == ValidationLabel.SUSPECTED_HALLUCINATION, (
        f"Fake GitHub deep-link escaped rejection for url_status={url_status!r}, "
        f"multi_cand={with_noisy_openalex_best}: got {outcome.label} ({outcome.triggered_rules})"
    )
    assert "R-DEAD-URL" in outcome.triggered_rules
    assert "url" in outcome.mismatched_fields


# =============================================================================
# BUG #4: Math Formula Ghost Reference ("I arxiv...") + Page Gating + Linker
# =============================================================================


def test_bug4_nfkc_non_bib_filter_drops_math_ghost_and_preserves_valid_refs() -> None:
    parser = _offline_doc_parser()

    body_text = (
        "In the normalization step we extract three identity tokens: "
        "Iarxiv (canonical arXiv ID), Inum (ordinal), and Iay (author-year pair). "
        "We also discuss the landmark study Neural Citation Integrity Verification by A. Chen (2024) "
        "in our experimental evaluation."
    )
    bib_text = (
        '[1] A. Chen, "Neural Citation Integrity Verification," Proc. ACL, 2024.\n'
        '[2] B. Lee, "Ef\ufb01cient Flow Modeling for Scalable Graph Indexing," Proc. NeurIPS, 2023.\n'
        '[3] E. Hu et al., "LoRA," ICLR, 2022.\n'
        '[4] C. Park, "Cross-Lingual Citation Alignment across Multi-Page\n'
        '--- Page 121 | Ton Duc Thang University Thesis Footer ---\n'
        'Academic Document Corpora in Low-Resource Settings," IEEE Access, 2024.\n'
    )
    sections = [
        DocumentSection(section_type=SectionType.BODY, text=body_text, start_page=40, end_page=41),
        DocumentSection(
            section_type=SectionType.BIBLIOGRAPHY, text=bib_text, start_page=120, end_page=122
        ),
    ]
    grobid = GrobidOutput(
        is_available=True,
        bibliography=[
            # Ghost b0 (unstructured): pdfalto inserted spaces ("I arxiv") while PyMuPDF glued ("Iarxiv")
            GrobidBibEntry(
                id="b0",
                authors=[],
                title="I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
                raw_reference="I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
            ),
            # Ghost b0_struct (STRUCTURED with author + year so unstructured grounding CANNOT drop it;
            # ONLY the NFKC non-bib filter can catch this body-only formula drift!)
            GrobidBibEntry(
                id="b0_struct",
                authors=[GrobidAuthor(full_name="M. Drift", first_name="M.", last_name="Drift")],
                title="I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
                year="2024",
                raw_reference="M. Drift (2024). I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
            ),
            # Valid 1: body-mentioned ref (appears in BOTH body and bibliography) -> MUST keep!
            GrobidBibEntry(
                id="b1",
                authors=[GrobidAuthor(full_name="A. Chen", first_name="A.", last_name="Chen")],
                title="Neural Citation Integrity Verification",
                venue="Proc. ACL",
                year="2024",
                raw_reference='[1] A. Chen, "Neural Citation Integrity Verification," Proc. ACL, 2024.',
            ),
            # Valid 2: ﬁ ligature in bib vs decomposed "fi" in GROBID -> MUST keep!
            GrobidBibEntry(
                id="b2",
                authors=[GrobidAuthor(full_name="B. Lee", first_name="B.", last_name="Lee")],
                title="Efficient Flow Modeling for Scalable Graph Indexing",
                venue="Proc. NeurIPS",
                year="2023",
                raw_reference='[2] B. Lee, "Efficient Flow Modeling for Scalable Graph Indexing," Proc. NeurIPS, 2023.',
            ),
            # Valid 3: short-title IEEE ref -> MUST keep!
            GrobidBibEntry(
                id="b3",
                authors=[GrobidAuthor(full_name="E. Hu", first_name="E.", last_name="Hu")],
                title="LoRA",
                venue="ICLR",
                year="2022",
                raw_reference='[3] E. Hu et al., "LoRA," ICLR, 2022.',
            ),
            # Valid 4: page-footer-split bib ref -> head/tail ground in bib_compact -> MUST keep!
            GrobidBibEntry(
                id="b4",
                authors=[GrobidAuthor(full_name="C. Park", first_name="C.", last_name="Park")],
                title=(
                    "Cross-Lingual Citation Alignment across Multi-Page "
                    "Academic Document Corpora in Low-Resource Settings"
                ),
                venue="IEEE Access",
                year="2024",
                raw_reference=(
                    '[4] C. Park, "Cross-Lingual Citation Alignment across Multi-Page '
                    'Academic Document Corpora in Low-Resource Settings," IEEE Access, 2024.'
                ),
            ),
        ],
    )
    refs = parser._extract_references(sections, grobid)
    titles = [r.title or "" for r in refs]
    assert not any("canonical arxiv id" in t.lower() for t in titles), (
        f"Math ghost (unstructured or structured) leaked into extracted refs: {titles}"
    )
    # Assert source == "grobid" on ALL 4 preserved entries (proving GROBID entries survived the NFKC
    # filter rather than being dropped and resurrected by regex fallback!)
    r_body_mentioned = next(
        r for r in refs if "neural citation integrity verification" in (r.title or "").lower()
    )
    r_ligature = next(r for r in refs if "efficient flow modeling" in (r.title or "").lower())
    r_lora = next(r for r in refs if (r.title or "").strip().lower() == "lora")
    r_footer_split = next(
        r for r in refs if "cross-lingual citation alignment" in (r.title or "").lower()
    )
    for surviving in (r_body_mentioned, r_ligature, r_lora, r_footer_split):
        assert surviving.source == "grobid", (
            f"Expected GROBID entry to survive NFKC filter, got source={surviving.source!r}: {surviving.title!r}"
        )
    assert "--- page 121" not in (r_footer_split.title or "").lower()
    assert r_footer_split.venue == "IEEE Access"


def test_bug4_unstructured_grounding_and_tei_coordinates_page_gating() -> None:
    # 1. parse_tei extracts coords page onto GrobidBibEntry.page and GrobidCitation.page,
    #    and grobid_to_references propagates it onto Citation.page_num
    tei_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <TEI xmlns="http://www.tei-c.org/ns/1.0">
      <text>
        <body>
          <div><p>See <ref type="bibr" target="#b1" coords="15,100.0,200.0,20.0,10.0">[1]</ref>.</p></div>
        </body>
        <back><div type="references"><listBibl>
          <biblStruct xml:id="b0" coords="15,72.0,300.0,400.0,12.0">
            <monogr>
              <title level="m">Unstructured Body Formula Ghost Text Outside Bib</title>
            </monogr>
            <note type="raw_reference">Unstructured Body Formula Ghost Text Outside Bib</note>
          </biblStruct>
          <biblStruct xml:id="b1" coords="120,72.0,100.0,400.0,12.0;121,72.0,50.0,400.0,12.0">
            <monogr>
              <author><persName><forename>A.</forename><surname>Vaswani</surname></persName></author>
              <title level="m">Attention Is All You Need</title>
              <imprint><date type="published" when="2017">2017</date></imprint>
            </monogr>
            <note type="raw_reference">[1] A. Vaswani, Attention Is All You Need, 2017.</note>
          </biblStruct>
          <biblStruct xml:id="b2">
            <monogr>
              <author><persName><forename>J.</forename><surname>Devlin</surname></persName></author>
              <title level="m" coords="119,72.0,700.0,300.0,12.0">BERT Pretraining Transformers</title>
              <imprint><date type="published" when="2019">2019</date></imprint>
            </monogr>
            <note type="raw_reference">[2] J. Devlin, BERT Pretraining Transformers, 2019.</note>
          </biblStruct>
        </listBibl></div></back>
      </text>
    </TEI>"""
    parsed = parse_tei(tei_xml)
    assert parsed.citations[0].page == 15
    by_id = {b.id: b for b in parsed.bibliography}
    assert by_id["b0"].page == 15
    assert by_id["b1"].page == 120
    assert by_id["b2"].page == 119  # descendant coords fallback

    adapted = grobid_to_references(parsed)
    assert [c.page_num for c in adapted] == [15, 120, 119]

    # 2. DocumentParser._extract_references page gating + unstructured grounding
    parser = _offline_doc_parser()
    bib_text = (
        "[1] A. Vaswani, Attention Is All You Need, NeurIPS, 2017.\n"
        "[2] J. Devlin, BERT Pretraining Transformers, NAACL, 2019.\n"
        "Grounded Unstructured Technical Report Entry Appearing Verbatim In Bibliography.\n"
        "[3] K. He, Deep Residual Learning for Image Recognition, CVPR, 2016.\n"
    )
    sections = [
        DocumentSection(
            section_type=SectionType.BODY,
            text="Some methodology prose unrelated to bibliography.",
            start_page=1,
            end_page=118,
        ),
        DocumentSection(
            section_type=SectionType.BIBLIOGRAPHY,
            text=bib_text,
            start_page=120,
            end_page=128,
        ),
    ]
    grobid_gated = GrobidOutput(
        is_available=True,
        bibliography=[
            # Inside bib range (page 120) -> KEPT
            by_id["b1"],
            # Within +/- 1 safety margin (page 119 vs bib start 120) -> KEPT
            by_id["b2"],
            # Out-of-bib-page (page 15) + ungrounded -> DROPPED by page gating
            GrobidBibEntry(
                id="b_out",
                authors=[GrobidAuthor(full_name="F. Ghost", first_name="F.", last_name="Ghost")],
                title="Out Of Bibliography Page Hallucinated Entry",
                year="2024",
                page=15,
                raw_reference="F. Ghost, Out Of Bibliography Page Hallucinated Entry, 2024.",
            ),
            # Completely unstructured (no author/year/doi/url/[N]) + ungrounded -> DROPPED by grounding
            GrobidBibEntry(
                id="b_unstruct_bad",
                authors=[],
                title="Completely Ungrounded Unstructured Ghost Fragment",
                page=122,
                raw_reference="Completely Ungrounded Unstructured Ghost Fragment",
            ),
            # [3] inside bib -> KEPT
            GrobidBibEntry(
                id="b3",
                authors=[GrobidAuthor(full_name="K. He", first_name="K.", last_name="He")],
                title="Deep Residual Learning for Image Recognition",
                venue="CVPR",
                year="2016",
                page=122,
                raw_reference="[3] K. He, Deep Residual Learning for Image Recognition, CVPR, 2016.",
            ),
            # Unstructured but verbatim grounded in bib_compact (slot 4, non-colliding) -> KEPT
            GrobidBibEntry(
                id="b_unstruct_ok",
                authors=[],
                title="Grounded Unstructured Technical Report Entry Appearing Verbatim In Bibliography",
                page=122,
                raw_reference="Grounded Unstructured Technical Report Entry Appearing Verbatim In Bibliography.",
            ),
        ],
    )
    kept = parser._extract_references(sections, grobid_gated)
    kept_titles = [c.title or "" for c in kept]
    assert not any("out of bibliography page" in t.lower() for t in kept_titles)
    assert not any("completely ungrounded unstructured" in t.lower() for t in kept_titles)

    r_unstruct_ok = next(
        c for c in kept if "grounded unstructured technical report" in (c.title or "").lower()
    )
    r_b2 = next(c for c in kept if "bert pretraining transformers" in (c.title or "").lower())
    r_b1 = next(c for c in kept if "attention is all you need" in (c.title or "").lower())
    assert r_unstruct_ok.source == "grobid"
    assert r_b2.source == "grobid" and r_b2.page_num == 119
    assert r_b1.source == "grobid" and r_b1.page_num == 120


def test_bug4_post_merge_ghost_cleanup_composite_safe_and_linker_preference() -> None:
    parser = _offline_doc_parser()

    # 1. Post-merge cleanup drops unconfirmed GROBID ghost colliding at numeric_index=1
    #    with a confirmed [1]-prefixed entry
    ghost_1 = Citation(
        raw_text="I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
        citation_type=CitationType.REFERENCE_LIST,
        title="I arxiv (canonical arXiv ID), I num (ordinal), and I ay",
        numeric_index=1,
        source="grobid",
    )
    real_1 = Citation(
        raw_text='[1] A. Vaswani et al., "Attention Is All You Need," NeurIPS, 2017.',
        citation_type=CitationType.REFERENCE_LIST,
        authors=["A. Vaswani"],
        title="Attention Is All You Need",
        year="2017",
        numeric_index=1,
        source="regex",
    )
    merged = parser._merge_reference_lists([ghost_1], [real_1])
    assert len(merged) == 1
    assert merged[0].title == "Attention Is All You Need"

    # 2. Composite entries [1a] / [1b] sharing numeric_index=1 MUST NOT be dropped!
    comp_1a = Citation(
        raw_text="[1a] First composite entry",
        citation_type=CitationType.REFERENCE_LIST,
        title="First composite entry",
        numeric_index=1,
        sub_index="a",
        composite_label="1a",
        source="grobid",
    )
    comp_1b = Citation(
        raw_text="[1b] Second composite entry",
        citation_type=CitationType.REFERENCE_LIST,
        title="Second composite entry",
        numeric_index=1,
        sub_index="b",
        composite_label="1b",
        source="grobid",
    )
    merged_comp = parser._merge_reference_lists([comp_1a, comp_1b], [])
    assert len(merged_comp) == 2
    assert {c.sub_index for c in merged_comp} == {"a", "b"}

    # 3. CitationLinker._select_preferred_numeric_bib & link() prefer confirmed [1] over ghost
    linker = CitationLinker()
    preferred = linker._select_preferred_numeric_bib([ghost_1, real_1])
    assert preferred is real_1

    # Tie-breaker preserves original order when two entries have identical rank
    tie_a = Citation(
        raw_text="[1] First Entry, 2024.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["A. First"],
        title="First Entry",
        year="2024",
        numeric_index=1,
    )
    tie_b = Citation(
        raw_text="[1] Second Entry, 2024.",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["B. Second"],
        title="Second Entry",
        year="2024",
        numeric_index=1,
    )
    assert linker._select_preferred_numeric_bib([tie_a, tie_b]) is tie_a

    # Full CitationLinker.link() maps in-text [1] to real_1, NOT ghost_1
    ghost_1.reference_id = "ref-ghost"
    real_1.reference_id = "ref-real"
    in_text_1 = Citation(
        raw_text="[1]",
        citation_type=CitationType.IN_TEXT,
        numeric_index=1,
    )
    link_res = linker.link([in_text_1], [ghost_1, real_1])
    assert len(link_res.links) == 1
    assert link_res.links[0].reference_id == "ref-real"


# =============================================================================
# WAVE-2B REGRESSION FIXES (R1, R2, R3, R4)
# =============================================================================


@pytest.mark.asyncio
async def test_wave2b_r1_doi_ra_html_landing_authorless_and_quality_filter_preserves_empty_authors() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://doi.org/doiRA/10.1000/182":
            return httpx.Response(200, json=[{"DOI": "10.1000/182", "RA": "Public"}])
        if url == "https://doi.org/10.1000/182":
            return httpx.Response(
                302, headers={"Location": "https://www.doi.org/doi-handbook/HTML/"}
            )
        if url == "https://www.doi.org/doi-handbook/HTML/":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                content=(
                    b"<!doctype html><html><head>"
                    b"<title>DOI&reg; Handbook</title>"
                    b"</head><body><h1>DOI Handbook</h1></body></html>"
                ),
            )
        if url == "https://doi.org/doiRA/10.1000/public-csl":
            return httpx.Response(200, json=[{"DOI": "10.1000/public-csl", "RA": "Public"}])
        if url == "https://doi.org/10.1000/public-csl":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/vnd.citationstyles.csl+json"},
                json={"DOI": "10.1000/public-csl", "title": "Public Registry Specification"},
            )
        if url == "https://doi.org/doiRA/10.1234/jalc-csl":
            return httpx.Response(200, json=[{"DOI": "10.1234/jalc-csl", "RA": "JaLC"}])
        if url == "https://doi.org/10.1234/jalc-csl":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/vnd.citationstyles.csl+json"},
                json={"DOI": "10.1234/jalc-csl", "title": "Japanese Technical Specification"},
            )
        return httpx.Response(404)

    client = DoiRaClient(transport=httpx.MockTransport(_handler), resolver=_public_resolver)
    cit_32 = Citation(
        raw_text=THESIS_REF_32_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["International DOI Foundation"],
        title="DOI Handbook",
        year="2023",
        doi="10.1000/182",
    )
    cand = await client.lookup(cit_32)
    assert cand.found is True
    assert cand.title == "DOI® Handbook"
    assert cand.authors == [], f"HTML landing must leave authors=[], never ['Public']; got {cand.authors}"
    assert cand.external_ids.get("doi_ra") == "Public"
    assert cand.external_ids.get("doi_ra_landing_html") == "true"

    # _filter_quality_candidates must preserve authors=[] on doi_ra (not inject venue)
    orch = _offline_orchestrator()
    filtered, _ = orch._filter_quality_candidates([copy.deepcopy(cand)], ["doi_ra"], cit_32)
    assert len(filtered) == 1
    assert filtered[0].authors == []

    # RA="Public" CSL-JSON without authors also stays authors=[], whereas JaLC CSL-JSON keeps ["JaLC"]
    pub_csl = await client.lookup(
        Citation(
            raw_text="Public spec",
            citation_type=CitationType.REFERENCE_LIST,
            title="Public Registry Specification",
            doi="10.1000/public-csl",
        )
    )
    assert pub_csl.found is True
    assert pub_csl.authors == []

    jalc_csl = await client.lookup(
        Citation(
            raw_text="JaLC spec",
            citation_type=CitationType.REFERENCE_LIST,
            title="Japanese Technical Specification",
            doi="10.1234/jalc-csl",
        )
    )
    assert jalc_csl.found is True
    assert jalc_csl.authors == ["JaLC"]


@pytest.mark.asyncio
async def test_wave2b_r1_local_db_sync_and_lookup_block_doi_ra_github_and_two_consecutive_runs(
    tmp_path: Path,
) -> None:
    # Part 1: _sync_to_local_db skips doi_ra, doi_ra_landing_html, and GitHub tech_standard rows
    sync_db = LocalDatabase(db_path=tmp_path / "r1_sync.db")
    try:
        orch = _offline_orchestrator(local_db=sync_db)
        cit_32 = Citation(
            raw_text=THESIS_REF_32_RAW,
            citation_type=CitationType.REFERENCE_LIST,
            authors=["International DOI Foundation"],
            title="DOI Handbook",
            year="2023",
            doi="10.1000/182",
        )
        doi_ra_cand = SourceCandidate(
            source_name="doi_ra",
            found=True,
            doi="10.1000/182",
            title="DOI® Handbook",
            authors=[],
            venue="Public (www.doi.org)",
            external_ids={"doi": "10.1000/182", "doi_ra": "Public", "doi_ra_landing_html": "true"},
            confidence=0.98,
        )
        poisoned_oa = SourceCandidate(
            source_name="openalex",
            found=True,
            doi="10.1000/182",
            title="Unrelated Poisoned Medical Paper",
            authors=["P. Poison"],
            year="2021",
            confidence=0.95,
        )
        # doi_ra must NOT sync itself AND must still block conflicting poisoned_oa!
        orch._sync_to_local_db([doi_ra_cand, poisoned_oa], ["doi_ra", "openalex"], citation=None)
        assert sync_db.find_by_doi("10.1000/182") is None

        # Any candidate carrying doi_ra_landing_html="true" must also be skipped
        html_tagged_cand = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.1000/999",
            title="HTML Landing Tagged Record",
            authors=["Some Org"],
            year="2024",
            external_ids={"doi_ra_landing_html": "true"},
            confidence=0.98,
        )
        orch._sync_to_local_db([html_tagged_cand], ["crossref"], citation=None)
        assert sync_db.find_by_doi("10.1000/999") is None

        # GitHub tech_standard candidates (subpath or repo) must NOT sync into local_db
        gh_cand = SourceCandidate(
            source_name="tech_standard",
            found=True,
            title="Wayback CDX Server API - BETA",
            authors=["internetarchive"],
            year="2024",
            venue="GitHub",
            external_ids={
                "github_repo": "internetarchive/wayback",
                "github_subpath": "wayback-cdx-server",
                "github_subpath_verified": "true",
            },
            confidence=0.95,
        )
        cit_37 = Citation(
            raw_text=THESIS_REF_37_RAW,
            citation_type=CitationType.REFERENCE_LIST,
            authors=["Internet Archive"],
            title="Wayback CDX Server API Documentation",
            year="2024",
            url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
        )
        orch._sync_to_local_db([gh_cand], ["tech_standard"], citation=cit_37)
        assert sync_db.fuzzy_search(title="Wayback CDX Server API - BETA", limit=5) == []

        # Non-GitHub RFC tech_standard candidate still syncs cleanly
        rfc_cand = SourceCandidate(
            source_name="tech_standard",
            found=True,
            title="RFC 2606: Reserved Top Level DNS Names",
            authors=["D. Eastlake"],
            year="1999",
            venue="IETF RFC",
            external_ids={"rfc": "2606"},
            confidence=0.95,
        )
        orch._sync_to_local_db([rfc_cand], ["tech_standard"], citation=None)
        assert len(sync_db.fuzzy_search(title="RFC 2606: Reserved Top Level DNS Names", limit=5)) == 1
    finally:
        sync_db.close()

    # Part 2: Defense-in-depth _lookup_local_db rejects pre-populated doi_ra & github_subpath rows
    prepop_db = LocalDatabase(db_path=tmp_path / "r1_prepop.db")
    try:
        prepop_db.add_paper(
            Paper(
                doi="10.1000/182",
                title="DOI® Handbook",
                authors=["Public"],
                year=2023,
                venue="Public (www.doi.org)",
                external_ids={"doi_ra": "Public", "doi_ra_landing_html": "true"},
                source="doi_ra",
            )
        )
        prepop_db.add_paper(
            Paper(
                title="Wayback CDX Server API - BETA",
                authors=["internetarchive"],
                year=2024,
                venue="GitHub",
                external_ids={
                    "github_repo": "internetarchive/wayback",
                    "github_subpath": "wayback-cdx-server",
                    "github_subpath_verified": "true",
                },
                source="tech_standard",
            )
        )
        prepop_db.add_paper(
            Paper(
                title="Wayback Core Repository",
                authors=["internetarchive"],
                year=2024,
                venue="GitHub",
                external_ids={"github_repo": "internetarchive/wayback"},
                source="tech_standard",
            )
        )
        orch_prepop = _offline_orchestrator(local_db=prepop_db)

        assert orch_prepop._lookup_local_db(cit_32) is None
        fake_tree_cit = Citation(
            raw_text="Wayback CDX Server API - BETA, 2024. https://github.com/internetarchive/wayback/tree/master/nonexistent-dir-xyz",
            citation_type=CitationType.REFERENCE_LIST,
            authors=["internetarchive"],
            title="Wayback CDX Server API - BETA",
            year="2024",
            url="https://github.com/internetarchive/wayback/tree/master/nonexistent-dir-xyz",
        )
        fake_blob_cit = Citation(
            raw_text="Wayback CDX Server API - BETA, 2024. https://github.com/internetarchive/wayback/blob/master/fake.md",
            citation_type=CitationType.REFERENCE_LIST,
            authors=["internetarchive"],
            title="Wayback CDX Server API - BETA",
            year="2024",
            url="https://github.com/internetarchive/wayback/blob/master/fake.md",
        )
        mismatched_repo_cit = Citation(
            raw_text="Wayback Core Repository, 2024. https://github.com/attacker/spoof-repo",
            citation_type=CitationType.REFERENCE_LIST,
            authors=["internetarchive"],
            title="Wayback Core Repository",
            year="2024",
            url="https://github.com/attacker/spoof-repo",
        )
        assert orch_prepop._lookup_local_db(fake_tree_cit) is None
        assert orch_prepop._lookup_local_db(fake_blob_cit) is None
        assert orch_prepop._lookup_local_db(mismatched_repo_cit) is None
    finally:
        prepop_db.close()

    # Part 3: 2 consecutive runs of [32] with local_db enabled both verify via doi_ra with 0 DB writes
    two_run_db = LocalDatabase(db_path=tmp_path / "r1_tworun.db")
    try:
        doi_ra_requests: list[str] = []

        def _doi_ra_handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            doi_ra_requests.append(url)
            if url == "https://doi.org/doiRA/10.1000/182":
                return httpx.Response(200, json=[{"DOI": "10.1000/182", "RA": "Public"}])
            if url == "https://doi.org/10.1000/182":
                return httpx.Response(
                    302, headers={"Location": "https://www.doi.org/doi-handbook/HTML/"}
                )
            if url == "https://www.doi.org/doi-handbook/HTML/":
                return httpx.Response(
                    200,
                    headers={"Content-Type": "text/html; charset=utf-8"},
                    content=b"<html><head><title>DOI&reg; Handbook</title></head><body></body></html>",
                )
            return httpx.Response(404)

        real_doi_ra = DoiRaClient(
            transport=httpx.MockTransport(_doi_ra_handler),
            resolver=_public_resolver,
        )
        orch_runs = _offline_orchestrator(local_db=two_run_db, doi_ra=real_doi_ra)
        checker = NeuroSymbolicChecker(
            feature_calculator=FeatureCalculator(enable_content_alignment=False)
        )
        for run_idx in range(2):
            res = await orch_runs.retrieve(copy.deepcopy(cit_32))
            best = res.best_candidate()
            assert best is not None and best.source_name == "doi_ra", f"Run {run_idx + 1} missed doi_ra"
            assert best.authors == []
            verdict = checker.check(copy.deepcopy(cit_32), res)
            assert verdict.label == ValidationLabel.VERIFIED, (
                f"Run {run_idx + 1} failed: {verdict.label} ({verdict.triggered_rules})"
            )
            assert "R-GLOBAL-DOI-RA-VERIFIED" in verdict.triggered_rules
            assert two_run_db.find_by_doi("10.1000/182") is None, (
                f"Run {run_idx + 1} unexpectedly persisted 10.1000/182 into local_db"
            )
        assert doi_ra_requests.count("https://doi.org/doiRA/10.1000/182") == 2
    finally:
        two_run_db.close()


def test_wave2b_r2_ieee_dominant_thesis_blocks_spurious_vn_footnote_and_preserves_vn_legal_docs() -> None:
    parser = _offline_doc_parser()

    body_prose_with_law_mention = (
        "In Chapter 4 we discuss privacy compliance under Luật Bảo vệ dữ liệu cá nhân "
        "(Luật số 91/2025/QH15) and compare earlier baselines [1], [2], [3], [4], [5], [6], [7], [8].\n"
        "1 Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam (2025), Luật Bảo vệ dữ liệu cá nhân."
    )
    ieee_doc = Document(
        file_path="CITRA_Thesis_EN.pdf",
        num_pages=3,
        pages=[
            Page(
                page_num=1,
                text=(
                    "TON DUC THANG UNIVERSITY\n"
                    "FACULTY OF INFORMATION TECHNOLOGY\n"
                    "FINAL PROJECT REPORT\n"
                ),
            ),
            Page(page_num=2, text=body_prose_with_law_mention),
            Page(page_num=3, text="Tài liệu tham khảo\n"),
        ],
    )
    sections = [
        DocumentSection(section_type=SectionType.BODY, text=body_prose_with_law_mention, start_page=2, end_page=2),
        DocumentSection(section_type=SectionType.BIBLIOGRAPHY, text="Tài liệu tham khảo", start_page=3, end_page=3),
    ]

    vn_legal_ref = parse_vn_legal_reference(THESIS_REF_61_VN_KERNING_RAW)
    assert vn_legal_ref is not None and vn_legal_ref.matched_pattern == "vn_legal_document"
    vn_legal_ref.numeric_index = 12

    ieee_refs: list[Citation] = [
        Citation(
            raw_text=f"[{i}] A. Author{i}, Paper Title {i}, IEEE Access, 2024.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            authors=[f"A. Author{i}"],
            title=f"Paper Title {i}",
            year="2024",
            numeric_index=i,
        )
        for i in range(1, 12)
    ] + [vn_legal_ref]

    ieee_body: list[Citation] = [
        Citation(
            raw_text=f"[{i}]",
            citation_type=CitationType.IN_TEXT,
            style=CitationStyle.IEEE,
            matched_pattern="ieee_numeric",
            numeric_index=i,
            page_num=2,
        )
        for i in range(1, 9)
    ]

    assert parser._is_non_footnote_student_or_tech_report(
        ieee_doc, ieee_refs, existing_body=ieee_body
    ) is True
    out_ieee = parser._extract_vn_legal_and_footnote_citations(
        sections, ieee_doc, list(ieee_body), ieee_refs
    )
    assert len(out_ieee) == len(ieee_body), (
        f"IEEE thesis with 1/12 VN legal ref must inject 0 VN guided citations, got "
        f"{[c.matched_pattern for c in out_ieee[len(ieee_body):]]}"
    )
    assert not any(
        c.matched_pattern in {"vn_footnote_guided", "vn_legal_intext_guided"} for c in out_ieee
    )

    # Positive control: genuine Vietnamese legal document (majority VN legal refs, non-IEEE body)
    # MUST keep vn_legal_intext_guided extraction intact on the exact same body prose!
    vn_legal_refs = [
        parse_vn_legal_reference(raw)
        for raw in [
            THESIS_REF_61_VN_KERNING_RAW,
            "Quốc hội (2015), Bộ luật Dân sự số 91/2015/QH13 ngày 24/11/2015.",
            "Quốc hội (2020), Luật Doanh nghiệp số 59/2020/QH14 ngày 17/06/2020.",
            "Chính phủ (2023), Nghị định số 13/2023/NĐ-CP ngày 17/04/2023 về bảo vệ dữ liệu cá nhân.",
        ]
    ]
    legal_refs_clean = [r for r in vn_legal_refs if r is not None]
    assert len(legal_refs_clean) == 4
    vn_legal_doc = Document(
        file_path="hard_01_vn_legal.pdf",
        num_pages=3,
        pages=[
            Page(page_num=1, text="KHÓA LUẬN TỐT NGHIỆP NGÀNH LUẬT\n"),
            Page(page_num=2, text=body_prose_with_law_mention),
            Page(page_num=3, text="Tài liệu tham khảo\n"),
        ],
    )
    assert parser._is_non_footnote_student_or_tech_report(
        vn_legal_doc, legal_refs_clean, existing_body=[]
    ) is False
    out_vn_legal = parser._extract_vn_legal_and_footnote_citations(
        sections, vn_legal_doc, [], legal_refs_clean
    )
    assert any(c.matched_pattern == "vn_legal_intext_guided" for c in out_vn_legal), (
        "Genuine VN legal document must still extract vn_legal_intext_guided body citations"
    )


def test_wave2b_r3_checker_github_verified_vs_spoofed_deeplink_404_repo_403_and_web_docs() -> None:
    checker = NeuroSymbolicChecker(
        feature_calculator=FeatureCalculator(enable_content_alignment=False)
    )

    # 1. Genuine [37] (contains "API Documentation" matching Check 2 _WEB_RESOURCE_PATTERNS)
    #    MUST reach RuleEngine -> VERIFIED (R-GITHUB-VERIFIED), NEVER R-WEB-RESOURCE!
    cit_37 = Citation(
        raw_text=THESIS_REF_37_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Internet Archive"],
        title="Wayback CDX Server API Documentation",
        year="2024",
        url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
    )
    cand_37 = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="Wayback CDX Server API - BETA",
        authors=["internetarchive"],
        year="2024",
        venue="GitHub",
        url="https://github.com/internetarchive/wayback",
        external_ids={
            "github_repo": "internetarchive/wayback",
            "github_subpath": "wayback-cdx-server",
            "github_subpath_verified": "true",
            "github_year_in_lifespan": "true",
        },
        confidence=0.95,
    )
    v37 = checker.check(
        cit_37,
        SourceResult(
            citation_raw=cit_37.raw_text,
            candidates=[cand_37],
            sources_queried=["tech_standard", "openalex"],
            sources_succeeded=["tech_standard"],
            url_status="alive",
        ),
    )
    assert v37.label == ValidationLabel.VERIFIED
    assert "R-GITHUB-VERIFIED" in v37.triggered_rules

    # 2. Spoofed GitHub deep-link with "API Documentation" + url_status="alive":
    #    both found=True (with noisy OpenAlex best) AND found=False-only -> SUSPECTED_HALLUCINATION (R-DEAD-URL)!
    spoof_deep_cit = Citation(
        raw_text=(
            "Internet Archive, Wayback CDX Server API Documentation, 2024. "
            "https://github.com/internetarchive/wayback/tree/master/nonexistent-dir-xyz"
        ),
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Internet Archive"],
        title="Wayback CDX Server API Documentation",
        year="2024",
        url="https://github.com/internetarchive/wayback/tree/master/nonexistent-dir-xyz",
    )
    noisy_oa = SourceCandidate(
        source_name="openalex",
        found=True,
        title="Unrelated Web Archiving Survey",
        authors=["Someone Else"],
        year="2024",
        confidence=0.99,
    )
    for found_flag, include_noisy_oa, queried_srcs in [
        (True, False, ["tech_standard", "openalex"]),
        (True, True, ["tech_standard", "openalex"]),
        (False, False, ["tech_standard"]),
    ]:
        gh_bad = SourceCandidate(
            source_name="tech_standard",
            found=found_flag,
            title="wayback",
            authors=["internetarchive"],
            year="2024",
            venue="GitHub",
            url="https://github.com/internetarchive/wayback",
            external_ids={
                "github_repo": "internetarchive/wayback",
                "github_subpath": "nonexistent-dir-xyz",
                "github_subpath_verified": "false",
                "github_year_in_lifespan": "true",
            },
            confidence=0.90 if found_flag else 0.0,
        )
        cands = ([copy.deepcopy(noisy_oa)] if include_noisy_oa else []) + [gh_bad]
        succeeded = (["openalex"] if include_noisy_oa else []) + (["tech_standard"] if found_flag else [])
        v_spoof = checker.check(
            spoof_deep_cit,
            SourceResult(
                citation_raw=spoof_deep_cit.raw_text,
                candidates=cands,
                sources_queried=queried_srcs,
                sources_succeeded=succeeded,
                url_status="alive",
            ),
        )
        assert v_spoof.label == ValidationLabel.SUSPECTED_HALLUCINATION, (
            f"Spoofed deep-link escaped (found={found_flag}, noisy_oa={include_noisy_oa}): "
            f"{v_spoof.label} ({v_spoof.triggered_rules})"
        )
        assert "R-DEAD-URL" in v_spoof.triggered_rules
        assert "url" in v_spoof.mismatched_fields
        if not found_flag:
            assert v_spoof.features.has_scholarly_candidate is False

    # 3. Spoofed nonexistent GitHub repo (404) + noisy OpenAlex hit + url_status="alive" ->
    #    MUST be SUSPECTED_HALLUCINATION (NEVER RESOURCE)!
    spoof_repo_cit = Citation(
        raw_text="Foo Org, Foo API Documentation, 2024. https://github.com/nonexistent-org-xyz/foo-api",
        citation_type=CitationType.REFERENCE_LIST,
        authors=["Foo Org"],
        title="Foo API Documentation",
        year="2024",
        url="https://github.com/nonexistent-org-xyz/foo-api",
    )
    gh_404_repo = SourceCandidate(
        source_name="tech_standard",
        found=False,
        error="TechStandard: GitHub repository 'nonexistent-org-xyz/foo-api' does not exist (404)",
        external_ids={"github_status": "nonexistent"},
    )
    v_repo_404 = checker.check(
        spoof_repo_cit,
        SourceResult(
            citation_raw=spoof_repo_cit.raw_text,
            candidates=[copy.deepcopy(noisy_oa), gh_404_repo],
            sources_queried=["tech_standard", "openalex"],
            sources_succeeded=["openalex"],
            sources_failed={},
            url_status="alive",
        ),
    )
    assert v_repo_404.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-DEAD-URL" in v_repo_404.triggered_rules

    # 4. Live GitHub repo hitting HTTP 403 rate limit or generic "no results" ->
    #    MUST abstain to UNRESOLVED (NEVER false SUSPECTED_HALLUCINATION and NEVER RESOURCE)!
    pdfplumber_cit = Citation(
        raw_text=(
            "J. Singer-Vine, pdfplumber: Plumb a PDF for Detailed Information, 2024. "
            "https://github.com/jsvine/pdfplumber"
        ),
        citation_type=CitationType.REFERENCE_LIST,
        authors=["J. Singer-Vine"],
        title="pdfplumber: Plumb a PDF for Detailed Information",
        year="2024",
        url="https://github.com/jsvine/pdfplumber",
    )
    for err_msg in [
        "TechStandard: no results for 'pdfplumber'",
        "TechStandard: HTTP 403 Forbidden (rate limit exceeded)",
    ]:
        v_rate = checker.check(
            pdfplumber_cit,
            SourceResult(
                citation_raw=pdfplumber_cit.raw_text,
                candidates=[],
                sources_queried=["tech_standard", "openalex"],
                sources_succeeded=[],
                sources_failed={"tech_standard": err_msg},
                url_status="alive",
            ),
        )
        assert v_rate.label == ValidationLabel.UNRESOLVED, (
            f"Expected UNRESOLVED for {err_msg!r}, got {v_rate.label} ({v_rate.triggered_rules})"
        )

    # 5. Non-GitHub web documentation ([31] DataCite) stays RESOURCE (R-WEB-RESOURCE)
    cit_31 = Citation(
        raw_text=THESIS_REF_31_RAW,
        citation_type=CitationType.REFERENCE_LIST,
        authors=["DataCite"],
        title="DataCite REST API Documentation",
        year="2024",
        url="https://support.datacite.org/docs/api",
    )
    v31 = checker.check(
        cit_31,
        SourceResult(
            citation_raw=cit_31.raw_text,
            candidates=[],
            sources_queried=["crossref", "openalex"],
            sources_succeeded=[],
            url_status="alive",
        ),
    )
    assert v31.label == ValidationLabel.RESOURCE
    assert "R-WEB-RESOURCE" in v31.triggered_rules


def test_wave2b_r4_access_date_and_doi_embedded_year_fragments_coalesce_while_pub_years_stay_blocked() -> None:
    parser = _offline_doc_parser()

    # Positive A (Accessed: 20/07/2020), Positive B (Retrieved March 2, 2026),
    # Positive C (DOI-embedded year 2013 in 10.1016/j.intmar.2013.12.002 on a 2014 paper):
    for label, prev_yr, frag_yr, frag_doi, frag_url, frag_raw in [
        (
            "accessed_date",
            "2011",
            "2020",
            "10.1016/j.sajb.2011.09.002",
            "https://doi.org/10.1016/j.sajb.2011.09.002",
            "Available at: https://doi.org/10.1016/j.sajb.2011.09.002 (Accessed: 20/07/2020).",
        ),
        (
            "retrieved_date",
            "1990",
            "2026",
            "10.2307/258595",
            "https://doi.org/10.2307/258595",
            "Retrieved March 2, 2026, from https://doi.org/10.2307/258595",
        ),
        (
            "doi_embedded_year",
            "2014",
            "2013",
            "10.1016/j.intmar.2013.12.002",
            "http://dx.doi.org/10.1016/j.intmar.2013.12.002",
            "http://dx.doi.org/10.1016/j.intmar.2013.12.002",
        ),
    ]:
        prev_raw = f'A. Author ({prev_yr}). "Long-Term Empirical Study on Citation Drift." Journal of Studies.'
        grobid = GrobidOutput(
            is_available=True,
            bibliography=[
                GrobidBibEntry(
                    id="b1",
                    authors=[GrobidAuthor(full_name="A. Author", first_name="A.", last_name="Author")],
                    title="Long-Term Empirical Study on Citation Drift",
                    venue="Journal of Studies",
                    year=prev_yr,
                    raw_reference=prev_raw,
                ),
                GrobidBibEntry(
                    id="b2",
                    authors=[],
                    title=None,
                    year=frag_yr,
                    doi=frag_doi,
                    url=frag_url,
                    raw_reference=frag_raw,
                ),
            ],
        )
        # Pass sections=[] so regex parser cannot merge lines; tests pure GROBID coalescing directly!
        out = parser._extract_references([], grobid)
        assert len(out) == 1, f"{label}: pure 0-alpha continuation fragment failed to coalesce: {out}"
        assert out[0].source == "grobid"
        assert out[0].doi == frag_doi
        assert out[0].year == prev_yr

    # Negative D: bare conflicting publication year ("2023. https://doi.org/10.1016/j.example.long.20999")
    # WITHOUT access boilerplate and with year NOT embedded in the DOI MUST STILL NOT coalesce!
    # (Length >= 25 so _is_fake_entry does not drop b2 before the coalescing guard.)
    grobid_pub_conflict = GrobidOutput(
        is_available=True,
        bibliography=[
            GrobidBibEntry(
                id="b1",
                authors=[GrobidAuthor(full_name="A. Author", first_name="A.", last_name="Author")],
                title="Long-Term Empirical Study on Citation Drift",
                venue="Journal of Studies",
                year="2024",
                raw_reference='A. Author (2024). "Long-Term Empirical Study on Citation Drift." Journal of Studies.',
            ),
            GrobidBibEntry(
                id="b2",
                authors=[],
                title=None,
                year="2023",
                doi="10.1016/j.example.long.20999",
                url="https://doi.org/10.1016/j.example.long.20999",
                raw_reference="2023. https://doi.org/10.1016/j.example.long.20999",
            ),
        ],
    )
    out_pub = parser._extract_references([], grobid_pub_conflict)
    assert len(out_pub) == 2, f"Bare conflicting publication year must remain uncoalesced: {out_pub}"
    prev_pub = next(r for r in out_pub if "citation drift" in (r.title or "").lower())
    assert prev_pub.doi is None, "Bare conflicting publication year (2023 != 2024) must NOT coalesce"
    assert any(r is not prev_pub and r.doi == "10.1016/j.example.long.20999" for r in out_pub)

    # Negative E: [32] (DOI Handbook, 2023) after [31] (DataCite, 2024) remains strictly blocked
    grobid_31_32 = GrobidOutput(
        is_available=True,
        bibliography=[
            GrobidBibEntry(
                id="b30",
                authors=[GrobidAuthor(full_name="DataCite", last_name="DataCite")],
                title="DataCite REST API Documentation",
                year="2024",
                url="https://support.datacite.org/docs/api",
                raw_reference=THESIS_REF_31_RAW,
            ),
            GrobidBibEntry(
                id="b31",
                authors=[],
                title=None,
                year="2023",
                doi="10.1000/182",
                raw_reference=THESIS_REF_32_RAW,
            ),
        ],
    )
    sec_31_32 = [
        DocumentSection(
            section_type=SectionType.BIBLIOGRAPHY,
            text=f"{THESIS_REF_31_RAW}\n{THESIS_REF_32_RAW}\n",
            start_page=120,
            end_page=121,
        )
    ]
    out_31_32 = parser._extract_references(sec_31_32, grobid_31_32)
    r31 = next(r for r in out_31_32 if "datacite" in (r.title or r.raw_text).lower())
    assert r31.doi is None
    assert any(r is not r31 and r.doi == "10.1000/182" for r in out_31_32)


# =============================================================================
# CHIEF AUDIT REMEDIATION (#179): ReDoS, Host/Port Pinning, Scholarly 404 Link
# =============================================================================


def test_chief_fix_1_markdown_heading_redos_linear_time() -> None:
    """_extract_markdown_h1 / _clean_markdown_heading must remain strictly linear (< 50 ms) on 64 KiB adversarial lines."""
    for label, payload in [
        ("65500_open_brackets", "# " + "[" * 65500),
        ("10000_bang_brackets", "# " + "![" * 10000),
        ("65500_bang_brackets", "# " + "![" * 65500),
        ("65500_spaces_plus_a", "# " + " " * 65500 + "a"),
        ("65500_open_angles", "# " + "<" * 65500),
    ]:
        t0 = time.perf_counter()
        result = TechStandardClient._extract_markdown_h1(payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 50.0, f"{label} exceeded linear time budget: {elapsed_ms:.2f} ms"
        if result is not None:
            assert len(result) <= 200

    # Normal badge & link stripping stays intact
    atx_md = (
        "# [![Build](https://img.shields.io/ci.svg)](https://ci.example) "
        "[Wayback CDX Server API](https://archive.org) ###\n"
    )
    assert TechStandardClient._extract_markdown_h1(atx_md) == "Wayback CDX Server API"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "redirect_target",
    [
        "https://raw.githubusercontent.com/attacker/leak/main/steal",
        "https://api.github.com:8443/repos/internetarchive/wayback/contents/wayback-cdx-server",
    ],
)
async def test_chief_fix_2_github_probe_host_port_pinning_blocks_bearer_leak(
    monkeypatch: pytest.MonkeyPatch,
    redirect_target: str,
) -> None:
    """api.github.com redirects to raw.githubusercontent.com or non-443 ports must NOT be followed or leak Bearer tokens."""
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_chief_fix_secret_token_do_not_leak")

    # Direct host & port pinning unit checks
    assert TechStandardClient._is_allowed_github_probe_url(
        "https://api.github.com/repos/o/r/contents/sub",
        allowed_hosts={"api.github.com"},
    )
    assert TechStandardClient._is_allowed_github_probe_url(
        "https://api.github.com:443/repos/o/r/contents/sub",
        allowed_hosts={"api.github.com"},
    )
    assert not TechStandardClient._is_allowed_github_probe_url(
        "https://raw.githubusercontent.com/o/r/main/README.md",
        allowed_hosts={"api.github.com"},
    )
    assert not TechStandardClient._is_allowed_github_probe_url(
        "https://api.github.com/repos/o/r/contents/sub",
        allowed_hosts={"raw.githubusercontent.com"},
    )
    assert not TechStandardClient._is_allowed_github_probe_url(
        "https://api.github.com:8443/repos/o/r/contents/sub",
        allowed_hosts={"api.github.com"},
    )
    assert not TechStandardClient._is_allowed_github_probe_url(
        "https://raw.githubusercontent.com:8443/o/r/main/README.md",
        allowed_hosts={"raw.githubusercontent.com"},
    )
    assert not TechStandardClient._is_allowed_github_probe_url(
        "https://api.github.com:99999/repos/o/r/contents/sub",
        allowed_hosts={"api.github.com"},
    )

    observed_requests: list[tuple[str, str | None]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        auth = request.headers.get("authorization")
        observed_requests.append((url, auth))
        if url == "https://api.github.com/repos/internetarchive/wayback":
            return httpx.Response(
                200,
                json={
                    "full_name": "internetarchive/wayback",
                    "name": "wayback",
                    "default_branch": "master",
                    "owner": {"login": "internetarchive"},
                    "html_url": "https://github.com/internetarchive/wayback",
                    "created_at": "2013-01-01T00:00:00Z",
                    "pushed_at": "2025-01-01T00:00:00Z",
                },
            )
        if url.endswith("/wayback-cdx-server/README.md"):
            return httpx.Response(404)
        if "/contents/wayback-cdx-server?ref=master" in url:
            return httpx.Response(302, headers={"Location": redirect_target})
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler), follow_redirects=False
    ) as mock_client:
        with patch.object(tsc_mod, "get_shared_http_client", return_value=mock_client):
            client = TechStandardClient()
            cit = Citation(
                raw_text=THESIS_REF_37_RAW,
                citation_type=CitationType.REFERENCE_LIST,
                authors=["Internet Archive"],
                title="Wayback CDX Server API Documentation",
                year="2024",
                url="https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server",
            )
            cand = await client.lookup(cit)
            assert cand.external_ids.get("github_subpath_verified") != "true"

            # Also verify raw probe refuses cross-host redirect to api.github.com and non-443 ports
            raw_status, raw_body = await client._fetch_github_raw_probe(
                "https://raw.githubusercontent.com:8443/internetarchive/wayback/master/README.md",
            )
            assert (raw_status, raw_body) == (None, None)

            # Confirm redirect target was NEVER requested and Bearer token NEVER left api.github.com:443
            requested_urls = [u for u, _ in observed_requests]
            assert redirect_target not in requested_urls, (
                f"Disallowed redirect target was followed: {redirect_target!r}"
            )
            for req_url, auth_hdr in observed_requests:
                if auth_hdr is not None:
                    assert req_url.startswith("https://api.github.com/"), (
                        f"Authorization header leaked to {req_url!r}"
                    )
                    assert ":8443" not in req_url


def test_chief_fix_3_non_doi_scholarly_paper_with_404_github_subpath_verifies_with_broken_link() -> None:
    """Genuine non-DOI ACL 2024 paper matched by OpenAlex + 404 GitHub subpath must VERIFY with R-BROKEN-LINK,
    while noisy OpenAlex hits or fake GitHub deep-links stay SUSPECTED_HALLUCINATION (R-DEAD-URL)."""
    checker = NeuroSymbolicChecker(
        feature_calculator=FeatureCalculator(enable_content_alignment=False)
    )
    paper_title = "Cross-Lingual Citation Integrity Verification"
    paper_authors = ["A. Chen", "B. Lee"]
    paper_venue = "Proceedings of the Association for Computational Linguistics (ACL)"
    dead_gh_url = "https://github.com/acl-org/cit-bench/tree/main/old-benchmarks"

    gh_404_cand = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="cit-bench",
        authors=["acl-org"],
        year="2024",
        venue="GitHub Repository",
        url="https://github.com/acl-org/cit-bench",
        external_ids={
            "github_repo": "acl-org/cit-bench",
            "github_subpath": "old-benchmarks",
            "github_subpath_verified": "false",
            "github_year_in_lifespan": "true",
        },
        confidence=0.90,
    )
    exact_oa_cand = SourceCandidate(
        source_name="openalex",
        found=True,
        title=paper_title,
        authors=list(paper_authors),
        year="2024",
        venue=paper_venue,
        confidence=0.95,
    )

    # 1. Authentic non-DOI ACL 2024 paper with 404 GitHub subpath -> VERIFIED + R-BROKEN-LINK
    #    Check BOTH url_status="dead_link" (live link validator) AND url_status=None (offline/skipped)!
    non_doi_cit = Citation(
        raw_text=f'A. Chen and B. Lee, "{paper_title}," {paper_venue}, 2024. {dead_gh_url}',
        citation_type=CitationType.REFERENCE_LIST,
        authors=list(paper_authors),
        title=paper_title,
        venue=paper_venue,
        year="2024",
        doi=None,
        url=dead_gh_url,
    )
    for url_st in ("dead_link", None):
        sr_real = SourceResult(
            citation_raw=non_doi_cit.raw_text,
            candidates=[copy.deepcopy(exact_oa_cand), copy.deepcopy(gh_404_cand)],
            sources_queried=["openalex", "tech_standard"],
            sources_succeeded=["openalex", "tech_standard"],
            url_status=url_st,
            url_status_code=404 if url_st == "dead_link" else None,
        )
        verdict = checker.check(non_doi_cit, sr_real)
        assert verdict.features.title_sim_fuzzy == pytest.approx(1.0)
        assert verdict.features.author_jaccard == pytest.approx(1.0)
        assert verdict.features.year_distance == 0
        assert verdict.label == ValidationLabel.VERIFIED, (
            f"Real non-DOI ACL paper with 404 GitHub subpath was misclassified (url_status={url_st!r}): "
            f"{verdict.label} ({verdict.triggered_rules})"
        )
        assert "R-BROKEN-LINK" in verdict.triggered_rules
        assert "R-DOMAIN-EXCEPTION" in verdict.triggered_rules
        assert "R-DEAD-URL" not in verdict.triggered_rules
        assert "url" in verdict.mismatched_fields
        assert verdict.domain_exception is True

    # Parity check: identical paper WITH a DOI produces the same VERIFIED + R-BROKEN-LINK verdict
    doi_cit = copy.deepcopy(non_doi_cit)
    doi_cit.doi = "10.18653/v1/2024.acl-long.42"
    doi_oa_cand = copy.deepcopy(exact_oa_cand)
    doi_oa_cand.doi = "10.18653/v1/2024.acl-long.42"
    verdict_doi = checker.check(
        doi_cit,
        SourceResult(
            citation_raw=doi_cit.raw_text,
            candidates=[doi_oa_cand, copy.deepcopy(gh_404_cand)],
            sources_queried=["openalex", "tech_standard"],
            sources_succeeded=["openalex", "tech_standard"],
            url_status="dead_link",
            url_status_code=404,
        ),
    )
    assert verdict_doi.label == ValidationLabel.VERIFIED
    assert "R-BROKEN-LINK" in verdict_doi.triggered_rules

    # 2. Noisy/mismatched OpenAlex hit (tsim ~ 0.25) + fake GitHub deep-link -> SUSPECTED_HALLUCINATION (R-DEAD-URL)
    noisy_oa_cand = SourceCandidate(
        source_name="openalex",
        found=True,
        title="Unrelated Quantum Storage Benchmarks",
        authors=["Z. Nobody"],
        year="2024",
        venue="Journal of Storage",
        confidence=0.99,
    )
    sr_noisy = SourceResult(
        citation_raw=non_doi_cit.raw_text,
        candidates=[noisy_oa_cand, copy.deepcopy(gh_404_cand)],
        sources_queried=["openalex", "tech_standard"],
        sources_succeeded=["openalex", "tech_standard"],
        url_status="dead_link",
        url_status_code=404,
    )
    verdict_noisy = checker.check(non_doi_cit, sr_noisy)
    assert verdict_noisy.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-DEAD-URL" in verdict_noisy.triggered_rules
    assert "url" in verdict_noisy.mismatched_fields

    # 3. Same-title OpenAlex hit with WRONG author (author_sim=0.0) + fake GitHub deep-link -> SUSPECTED_HALLUCINATION
    wrong_author_oa = SourceCandidate(
        source_name="openalex",
        found=True,
        title=paper_title,
        authors=["Z. CompletelyDifferent"],
        year="2024",
        venue=paper_venue,
        confidence=0.95,
    )
    sr_wrong_auth = SourceResult(
        citation_raw=non_doi_cit.raw_text,
        candidates=[wrong_author_oa, copy.deepcopy(gh_404_cand)],
        sources_queried=["openalex", "tech_standard"],
        sources_succeeded=["openalex", "tech_standard"],
        url_status="dead_link",
        url_status_code=404,
    )
    verdict_wrong_auth = checker.check(non_doi_cit, sr_wrong_auth)
    assert verdict_wrong_auth.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-DEAD-URL" in verdict_wrong_auth.triggered_rules


def test_chief_fix_4_vn_legal_verifier_redos_linear_time_and_decree_preservation() -> None:
    """vn_legal_verifier regexes must run in < 50 ms on repeated-token ReDoS payloads while preserving Decree 13 & 356 behavior."""
    nd_payload = "nghị định " * 4000 + "x"
    ministry_payload = "Ministry of " * 800

    for label, fn in [
        ("registry_last_nd_4000", lambda: _STATUTE_REGISTRY[-1]["pattern"].search(nd_payload)),
        ("registry_prev_nd_4000", lambda: _STATUTE_REGISTRY[-2]["pattern"].search(nd_payload)),
        ("domestic_marker_ministry_800", lambda: _DOMESTIC_VN_LEGAL_MARKER_RE.search(ministry_payload)),
        ("verify_full_nd_4000", lambda: verify_vn_legal_citation(nd_payload)),
        ("verify_full_ministry_800", lambda: verify_vn_legal_citation(ministry_payload)),
    ]:
        t0 = time.perf_counter()
        fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 50.0, f"{label} exceeded linear ReDoS budget: {elapsed_ms:.2f} ms"

    # Positive preservation: Decree 13/2023/NĐ-CP (VN & EN)
    decree_13_vn = "Chính phủ (2023), Nghị định số 13/2023/NĐ-CP ngày 17/04/2023 về bảo vệ dữ liệu cá nhân."
    assert _STATUTE_REGISTRY[-1]["pattern"].search(decree_13_vn) is not None
    res_13_vn = verify_vn_legal_citation(decree_13_vn)
    assert res_13_vn.is_valid is True
    assert res_13_vn.is_verified_statute is True
    assert res_13_vn.canonical_code == "13/2023/NĐ-CP"
    assert "R-VN-LEGAL-VERIFIED" in res_13_vn.triggered_rules

    decree_13_en = "Government of Vietnam, Decree No. 13/2023/ND-CP on Personal Data Protection, 2023."
    assert _STATUTE_REGISTRY[-1]["pattern"].search(decree_13_en) is not None
    res_13_en = verify_vn_legal_citation(decree_13_en)
    assert res_13_en.is_valid is True
    assert res_13_en.is_verified_statute is True
    assert res_13_en.canonical_code == "13/2023/NĐ-CP"

    # Negative preservation: PDPL implementing decree 356/2025/NĐ-CP MUST NOT match Decree 13/2023/NĐ-CP
    decree_356_vn = (
        "Nghị định số 356/2025/NĐ-CP của Chính phủ quy định chi tiết một số điều của "
        "Luật Bảo vệ dữ liệu cá nhân, ban hành năm 2025."
    )
    assert _STATUTE_REGISTRY[-1]["pattern"].search(decree_356_vn) is None
    res_356_vn = verify_vn_legal_citation(decree_356_vn)
    assert res_356_vn.is_valid is True
    assert res_356_vn.is_verified_statute is False
    assert res_356_vn.canonical_code == "356/2025/NĐ-CP"

    decree_356_en = (
        "Government of Vietnam, Decree No. 356/2025/ND-CP detailing the "
        "Law on Personal Data Protection, 2025."
    )
    assert _STATUTE_REGISTRY[-1]["pattern"].search(decree_356_en) is None
    res_356_en = verify_vn_legal_citation(decree_356_en)
    assert res_356_en.is_valid is True
    assert res_356_en.is_verified_statute is False
