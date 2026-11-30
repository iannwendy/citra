"""Unit & regression tests for the 5 generalizable live-accuracy engineering fixes:
1. Agency-first bare-year Vietnamese legal parser (Chicago/Harvard formats).
2. DOI-conflict title disambiguation (colliding real DOI typo vs. chimeric DOI).
3. Canonical software/package registry URL priority (PyPI/NPM/GitHub/HF vs. companion paper).
4. Vietnamese cross-order author conflict & middle-name 'Văn' particle guard.
5. Authoritative Handle `doi_ra` non-existence rule under single-primary Crossref 429
   + Crossref polite rate limit (6.0 req/s).
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from integrity_checker.config import get_settings
from integrity_checker.extraction.patterns.apa import parse_vn_legal_reference
from integrity_checker.logic.rules import SymbolicRules
from integrity_checker.matching.author_matcher import author_match_score
from integrity_checker.matching.features import FeatureCalculator
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import ValidationLabel
from integrity_checker.retrieval.retrieval_orchestrator import RetrievalOrchestrator

# ---------------------------------------------------------------------------
# Fix #1: Vietnamese Legal Agency-First Bare-Year Parser (Chicago / Harvard)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_text", "exp_year", "exp_agency"),
    [
        (
            "Quốc hội. 2023. Luật Giao dịch điện tử (Luật số 20/2023/QH15) ngày 22/06/2023.",
            "2023",
            "Quốc hội",
        ),
        (
            "Quốc hội, 2018. Luật An ninh mạng (Luật số 24/2018/QH14) ngày 12/06/2018.",
            "2018",
            "Quốc hội",
        ),
        (
            "Chính phủ. 2023. Nghị định số 13/2023/NĐ-CP ngày 17/04/2023 về bảo vệ dữ liệu cá nhân.",
            "2023",
            "Chính phủ",
        ),
        (
            "Bộ Tài chính, 2014. Thông tư số 200/2014/TT-BTC ngày 22/12/2014 hướng dẫn chế độ kế toán doanh nghiệp.",
            "2014",
            "Bộ Tài chính",
        ),
    ],
)
def test_fix1_vn_legal_agency_first_bare_year_chicago_harvard(
    raw_text: str,
    exp_year: str,
    exp_agency: str,
) -> None:
    cit = parse_vn_legal_reference(raw_text)
    assert cit is not None, f"Failed to parse VN legal citation: {raw_text}"
    assert cit.matched_pattern == "vn_legal_document"
    assert cit.year == exp_year
    assert cit.venue == exp_agency


def test_fix1_vn_legal_bare_year_does_not_false_positive_on_academic_paper() -> None:
    non_legal = "Quốc hội. 2023. Phân tích kinh tế vĩ mô Việt Nam. Tạp chí Kinh tế và Phát triển, số 310."
    assert parse_vn_legal_reference(non_legal) is None


# ---------------------------------------------------------------------------
# Fix #2: DOI-Conflict Title Disambiguation (Colliding DOI Typo vs. Chimeric)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fix2_colliding_doi_typo_triggers_title_disambiguation_and_metadata_error() -> None:
    cit = Citation(
        raw_text=(
            'Chetty, Raj, Nathaniel Hendren, Patrick Kline, and Emmanuel Saez. 2014. '
            '"Where Is the Land of Opportunity? The Geography of Intergenerational Mobility in the United States." '
            'The Quarterly Journal of Economics 129 (4): 1553-1623. https://doi.org/10.1093/qje/qju029.'
        ),
        title="Where Is the Land of Opportunity? The Geography of Intergenerational Mobility in the United States",
        authors=["Raj Chetty", "Nathaniel Hendren", "Patrick Kline", "Emmanuel Saez"],
        year="2014",
        venue="The Quarterly Journal of Economics",
        doi="10.1093/qje/qju029",
    )
    wrong_doi_paper = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.1093/qje/qju029",
        title="Patents and Cumulative Innovation: Causal Evidence from the Courts",
        authors=["Alberto Galasso", "Mark Schankerman"],
        year="2015",
        venue="The Quarterly Journal of Economics",
        confidence=1.0,
    )
    true_title_paper = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.1093/qje/qju022",
        title="Where is the Land of Opportunity? The Geography of Intergenerational Mobility in the United States",
        authors=["Raj Chetty", "Nathaniel Hendren", "Patrick Kline", "Emmanuel Saez"],
        year="2014",
        venue="The Quarterly Journal of Economics",
        confidence=0.98,
    )

    async def _oa_lookup(c: Citation) -> SourceCandidate:
        if c.doi == "10.1093/qje/qju029":
            return wrong_doi_paper
        return true_title_paper

    oa_mock = AsyncMock()
    oa_mock.name = "openalex"
    oa_mock.lookup = AsyncMock(side_effect=_oa_lookup)

    cr_mock = AsyncMock()
    cr_mock.name = "crossref"
    cr_mock.lookup = AsyncMock(
        return_value=SourceCandidate(source_name="crossref", found=False, error="Crossref: no results")
    )

    orch = RetrievalOrchestrator(
        crossref=cr_mock,
        openalex=oa_mock,
        use_local_db=False,
        use_persistent_cache=False,
        enable_link_validation=False,
    )
    # Enable full multi-tier orchestrator behavior (not 6-core explicit mode)
    orch._six_core_only_explicit_mode = False
    orch._plan_retrieval_tiers = lambda _c: ([oa_mock], [])  # type: ignore[method-assign]

    src = await orch.retrieve(cit, allow_serpapi=False)
    calc = FeatureCalculator(enable_content_alignment=False)
    feat = calc.compute(cit, src)
    assert src.best_candidate() is not None
    assert src.best_candidate().doi == "10.1093/qje/qju022"
    assert getattr(feat, "has_doi_conflict", False) is True

    rules = SymbolicRules()
    outcome = rules.apply(
        features=feat,
        source=src,
        citation_raw=cit.raw_text,
        citation_doi=cit.doi,
        citation_authors=cit.authors,
        citation_year=cit.year,
        citation_venue=cit.venue,
    )
    assert outcome.label == ValidationLabel.METADATA_ERROR
    assert "R-DOI-CONFLICT" in outcome.triggered_rules


def test_fix2_true_chimeric_doi_still_flagged_as_hallucination() -> None:
    cit = Citation(
        raw_text='K. Lindqvist (2024). "Quantum Holographic Citation Synthesis." Nature. https://doi.org/10.1038/s41586-021-03819-2',
        title="Quantum Holographic Citation Synthesis",
        authors=["K. Lindqvist"],
        year="2024",
        venue="Nature",
        doi="10.1038/s41586-021-03819-2",
    )
    chimeric_cand = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.1038/s41586-021-03819-2",
        title="Highly accurate protein structure prediction with AlphaFold",
        authors=["John Jumper", "Demis Hassabis"],
        year="2021",
        venue="Nature",
        confidence=1.0,
    )
    src = SourceResult(
        citation_raw=cit.raw_text,
        candidates=[chimeric_cand],
        sources_queried=["openalex"],
        sources_succeeded=["openalex"],
    )
    calc = FeatureCalculator(enable_content_alignment=False)
    feat = calc.compute(cit, src)
    outcome = SymbolicRules().apply(
        features=feat,
        source=src,
        citation_raw=cit.raw_text,
        citation_doi=cit.doi,
        citation_authors=cit.authors,
        citation_year=cit.year,
        citation_venue=cit.venue,
    )
    assert outcome.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-CHIMERIC-DOI-MISMATCH" in outcome.triggered_rules


# ---------------------------------------------------------------------------
# Fix #3: Canonical Software/Package Registry URL Priority (PyPI vs. JMLR)
# ---------------------------------------------------------------------------


def test_fix3_pypi_url_priority_over_older_companion_journal_paper() -> None:
    cit = Citation(
        raw_text=(
            'Pedregosa, Fabian, Gael Varoquaux, and Alexandre Gramfort. 2024. '
            '"scikit-learn: Machine Learning in Python." Python Package Index (PyPI). '
            'https://pypi.org/project/scikit-learn/.'
        ),
        title="scikit-learn: Machine Learning in Python",
        authors=["Fabian Pedregosa", "Gael Varoquaux", "Alexandre Gramfort"],
        year="2024",
        venue="Python Package Index (PyPI)",
        url="https://pypi.org/project/scikit-learn/",
    )
    oa_paper = SourceCandidate(
        source_name="openalex",
        found=True,
        doi="10.5555/1953048.2078195",
        title="Scikit-learn: Machine Learning in Python",
        authors=["Fabian Pedregosa", "Gael Varoquaux", "Alexandre Gramfort"],
        year="2011",
        venue="Journal of Machine Learning Research",
        confidence=1.0,
    )
    pypi_pkg = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="scikit-learn: A set of python modules for machine learning and data mining",
        authors=["scikit-learn developers"],
        year="2024",
        venue="Python Package Index (PyPI)",
        url="https://pypi.org/project/scikit-learn/",
        external_ids={"pypi_package": "scikit-learn"},
        confidence=0.95,
    )
    src = SourceResult(
        citation_raw=cit.raw_text,
        candidates=[oa_paper, pypi_pkg],
        sources_queried=["tech_standard", "openalex"],
        sources_succeeded=["tech_standard", "openalex"],
    )
    calc = FeatureCalculator(enable_content_alignment=False)
    feat = calc.compute(cit, src)
    assert src.best_candidate() is pypi_pkg

    outcome = SymbolicRules().apply(
        features=feat,
        source=src,
        citation_raw=cit.raw_text,
        citation_url=cit.url,
        citation_authors=cit.authors,
        citation_year=cit.year,
        citation_venue=cit.venue,
    )
    assert outcome.label == ValidationLabel.VERIFIED
    assert "R-PACKAGE-VERIFIED" in outcome.triggered_rules


# ---------------------------------------------------------------------------
# Fix #4: Vietnamese Cross-Order Author Conflict & Particle Guard
# ---------------------------------------------------------------------------


def test_fix4_vietnamese_cross_order_given_surname_collision_returns_zero() -> None:
    assert author_match_score(["Nguyễn Văn Minh", "Trần Thị Thu Hà"], ["Hà Minh Trí"]) == 0.0
    assert author_match_score(["Nguyễn Văn Minh", "Trần Thị Thu Hà"], ["HUỲNH QUANG MINH"]) == 0.0
    assert author_match_score(["Thomas Hall"], ["Hall Taylor"]) == 0.0
    # Valid Vietnamese matches still succeed cleanly
    assert author_match_score(["Nguyễn Văn Minh"], ["Nguyễn Văn Minh"]) == 1.0
    assert author_match_score(["Nguyễn Văn Minh"], ["Nguyễn Minh"]) == 1.0
    assert author_match_score(["Nguyễn Bảo Minh"], ["Minh, Nguyen Bao"]) == 1.0
    assert author_match_score(["Wei, G."], ["Wei Guodong"]) == 1.0


# ---------------------------------------------------------------------------
# Fix #5: Authoritative Handle `doi_ra` Non-Existence & Crossref Polite Rate
# ---------------------------------------------------------------------------


def test_fix5_handle_confirmed_nonexistent_doi_overrides_crossref_circuit_open() -> None:
    cit = Citation(
        raw_text=(
            'Bergstrom, L. E., & Ndiaye, M. (2024). Sovereign green bond yield premia and central bank '
            'climate collateral haircuts across emerging markets. The Journal of Finance, 79(4), 2411-2452. '
            'https://doi.org/10.1111/jofi.99841'
        ),
        title="Sovereign green bond yield premia and central bank climate collateral haircuts across emerging markets",
        authors=["L. E. Bergstrom", "M. Ndiaye"],
        year="2024",
        venue="The Journal of Finance",
        doi="10.1111/jofi.99841",
    )
    src = SourceResult(
        citation_raw=cit.raw_text,
        candidates=[],
        sources_queried=["crossref", "openalex", "datacite", "doaj", "doi_ra"],
        sources_succeeded=[],
        sources_failed={
            "crossref": "circuit_open (12s remaining)",
            "openalex": "OpenAlex: no title match (0.44) for 'Sovereign green bond'",
            "datacite": "DataCite: no results for 'Sovereign green bond'",
            "doaj": "DOAJ: no results for 'Sovereign green bond'",
            "doi_ra": "DOI RA: no results for DOI '10.1111/jofi.99841' (DOI does not exist)",
        },
        api_exhausted=False,
    )
    calc = FeatureCalculator(enable_content_alignment=False)
    feat = calc.compute(cit, src)
    outcome = SymbolicRules().apply(
        features=feat,
        source=src,
        citation_raw=cit.raw_text,
        citation_doi=cit.doi,
        citation_authors=cit.authors,
        citation_year=cit.year,
        citation_venue=cit.venue,
        api_exhausted=False,
    )
    assert outcome.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-NONEXISTENT-DOI" in outcome.triggered_rules


def test_fix5_crossref_polite_rate_limit_configured() -> None:
    settings = get_settings()
    assert 2.0 <= settings.retrieval.rate_limits.crossref_per_sec <= 3.0
