"""Unit & regression tests for Round-2 generalizable systemic engineering fixes:
1. Harvard parser: comma-containing titles & hyphenated co-author surnames.
2. APA parser: lowercase software-maintainer author guard, quoted-title separation, U.S./U.K. rejoin.
3. MLA & AMA/Vancouver parsers: parenthesized DOIs in MLA & honorific/suffix ('Ed.') guard in AMA.
4. TechStandardClient & RetrievalOrchestrator: short package-name preservation & oversized NPM fallback.
5. VN Legal verifier: subordinate-instrument (Nghị định/Thông tư) parent-law guard & fabricated 'Bộ luật' guard.
6. SymbolicRules: generalized exact-DOI cross-domain venue conflict (with abbreviation/publisher guards),
   Hugging Face canonical URL verification, working-paper grey-literature priority, chimeric DOI catch,
   and authoritative IETF RFC 404 override under single-primary OpenAlex 429.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from integrity_checker.config import get_settings
from integrity_checker.extraction.patterns.ama import AMAFormat
from integrity_checker.extraction.patterns.apa import APAFormat
from integrity_checker.extraction.patterns.harvard import HarvardFormat
from integrity_checker.extraction.patterns.mla import MLAFormat
from integrity_checker.logic.rules import SymbolicRules, _is_non_journal_or_unindexed_source
from integrity_checker.logic.vn_legal_verifier import verify_vn_legal_citation
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import MatchFeatures, ValidationLabel
from integrity_checker.retrieval.retrieval_orchestrator import RetrievalOrchestrator
from integrity_checker.retrieval.tech_standard_client import TechStandardClient

# ---------------------------------------------------------------------------
# R2-1: Harvard Parser (Commas in Titles & Hyphenated Co-Author Surnames)
# ---------------------------------------------------------------------------


def test_r2_1_harvard_preserves_commas_in_title() -> None:
    raw = (
        "Shi, X., Yang, X., Cheng, P., Zhou, Y. and Liu, J., 2024. "
        "Enhancing multimodal translation: Achieving consistency among visual information, "
        "source language and target language. Neurocomputing, 14(2), pp.112-128. "
        "doi:10.1016/j.neucom.2024.129269."
    )
    cit = HarvardFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.matched_pattern == "harvard_article"
    assert cit.title == (
        "Enhancing multimodal translation: Achieving consistency among visual information, "
        "source language and target language"
    )
    assert cit.venue == "Neurocomputing"


def test_r2_1_harvard_accepts_hyphenated_coauthor_surnames() -> None:
    raw = (
        "Lefutso, D., Ogundeji, A. A., Danso-Abbeam, G. and Nyam, Y. S., 2024. "
        "Low-income households' willingness to pay for flood risk insurance in South Africa. "
        "Progress in Disaster Science, 14(2), pp.112-128. doi:10.1016/j.pdisas.2024.100403."
    )
    cit = HarvardFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.matched_pattern == "harvard_article"
    assert cit.title is not None
    assert cit.title.startswith("Low-income households")
    assert len(cit.authors) >= 3


# ---------------------------------------------------------------------------
# R2-2: APA Parser (Lowercase Package Maintainers, Quoted Titles, U.S. Rejoin)
# ---------------------------------------------------------------------------


def test_r2_2_apa_does_not_swap_lowercase_package_maintainer_with_quoted_title() -> None:
    raw = (
        'pandas Developers (2024). "pandas: Powerful data structures for data analysis, '
        'time series, and statistics." Python Package Index (PyPI). '
        "https://pypi.org/project/pandas/"
    )
    cit = APAFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.title is not None
    assert cit.title.startswith("pandas: Powerful data structures")
    assert cit.url == "https://pypi.org/project/pandas/"
    assert any("pandas" in str(a).lower() for a in cit.authors)


def test_r2_2_apa_rejoins_us_abbreviation_in_title() -> None:
    raw = (
        "[35] Kolade Seun Adeyemo, Akachukwu Obianuju Mbata (2024). "
        "Combating Counterfeit Drugs in the U.S. Pharmaceutical Supply Chain: "
        "The Potential of Blockchain and IoT. Econometrica, 14(2), 112-128. "
        "https://doi.org/10.62225/2583049x.2024.4.6.4103"
    )
    cit = APAFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.title is not None
    assert "U.S. Pharmaceutical Supply Chain" in cit.title
    assert cit.venue is not None
    assert "Econometrica" in cit.venue


# ---------------------------------------------------------------------------
# R2-3: MLA Parenthesized DOI & AMA 'Ed.' Author Suffix Guard
# ---------------------------------------------------------------------------


def test_r2_3_mla_extracts_venue_with_parenthesized_doi() -> None:
    raw = (
        'Moroz, Alla, and Serhiy Lyeonov. "Stimulating Financial-Fiscal Instruments of '
        'Supporting Development of Renewable Energy Sources." Physical Review Letters, '
        "vol. 14, no. 2, 2024, pp. 112-128. doi:10.61093/fmir.8(4).179-203.2024"
    )
    cit = MLAFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.matched_pattern == "mla_article"
    assert cit.venue == "Physical Review Letters"


def test_r2_3_ama_does_not_split_authors_at_ed_abbreviation() -> None:
    raw = (
        "3. Ed. TB. RFC 8259: The JavaScript Object Notation (JSON) Data Interchange Format. "
        "IETF RFC 8259. 2017;14(2):112-128. doi:10.17487/rfc8259"
    )
    cit = AMAFormat().parse_reference_entry(raw)
    assert cit is not None
    assert cit.title is not None
    assert cit.title.startswith("RFC 8259:")
    assert cit.doi == "10.17487/rfc8259"


# ---------------------------------------------------------------------------
# R2-4: Short Package Name Filter Exemption & Oversized NPM Packument Fallback
# ---------------------------------------------------------------------------


def test_r2_4_filter_quality_candidates_preserves_short_software_packages() -> None:
    orch = RetrievalOrchestrator(use_local_db=False, use_persistent_cache=False)
    cit = Citation(
        raw_text='Zod Maintainers (2024). "zod: TypeScript-first schema validation." npm Registry. https://www.npmjs.com/package/zod',
        title="zod: TypeScript-first schema validation",
        year="2024",
        url="https://www.npmjs.com/package/zod",
    )
    cand = SourceCandidate(
        source_name="tech_standard",
        found=True,
        title="zod",
        authors=["colinhacks"],
        year="2024",
        venue="npm Registry",
        url="https://www.npmjs.com/package/zod",
        external_ids={"npm_package": "zod"},
    )
    filtered, _succ = orch._filter_quality_candidates([cand], ["tech_standard"], cit)
    assert len(filtered) == 1
    assert filtered[0].title == "zod"


@pytest.mark.asyncio
async def test_r2_4_npm_oversized_packument_falls_back_to_latest_and_deps_dev() -> None:
    client = TechStandardClient()

    async def _fake_fetch(url: str, extra_headers=None, *, max_bytes=None):
        if "api.deps.dev/v3/systems/npm/packages/react" in url:
            client._last_status_code = 200
            return {
                "versions": [
                    {"publishedAt": "2013-05-29T00:00:00Z"},
                    {"publishedAt": "2024-12-05T00:00:00Z"},
                ]
            }
        if url.endswith("/react"):
            # Simulate oversized packument rejected by max_bytes (HTTP 200)
            client._last_status_code = 200
            return None
        if url.endswith("/react/latest"):
            client._last_status_code = 200
            return {
                "name": "react",
                "description": "React is a JavaScript library for building user interfaces.",
                "maintainers": [{"name": "react-bot"}],
            }
        return None

    client._fetch_json = AsyncMock(side_effect=_fake_fetch)  # type: ignore[method-assign]
    cit = Citation(
        raw_text='React Maintainers (2024). "react: React is a JavaScript library." npm Registry. https://www.npmjs.com/package/react',
        title="react: React is a JavaScript library",
        year="2024",
        url="https://www.npmjs.com/package/react",
    )
    cand = await client._lookup_npm("react", citation=cit)
    assert cand is not None
    assert cand.found is True
    assert cand.year == "2024"
    assert (cand.external_ids or {}).get("npm_package") == "react"


# ---------------------------------------------------------------------------
# R2-5: VN Legal Verifier (Implementing Decree Guard & Fabricated Bộ luật Guard)
# ---------------------------------------------------------------------------


def test_r2_5_vn_implementing_decree_not_flagged_against_parent_law() -> None:
    res1 = verify_vn_legal_citation(
        "[16] Chính phủ (2022), Nghị định số 53/2022/NĐ-CP ngày 15/08/2022 "
        "quy định chi tiết một số điều của Luật An ninh mạng.",
        extracted_year="2022",
    )
    assert res1.is_valid is True
    assert "R-VN-LEGAL-MISMATCH" not in res1.triggered_rules

    res2 = verify_vn_legal_citation(
        "Chính phủ. 2020. Nghị định số 145/2020/NĐ-CP ngày 14/12/2020 "
        "quy định chi tiết thi hành Bộ luật Lao động.",
        extracted_year="2020",
    )
    assert res2.is_valid is True
    assert "R-VN-LEGAL-MISMATCH" not in res2.triggered_rules


def test_r2_5_fabricated_bo_luat_triggers_fabricated_rule() -> None:
    res = verify_vn_legal_citation(
        "[44] Quốc hội (2023), Bộ luật Thương mại điện tử (Bộ luật số 22/2023/QH15) ngày 10/11/2023.",
        extracted_year="2023",
    )
    assert res.is_valid is False
    assert "R-VN-LEGAL-FABRICATED" in res.triggered_rules


# ---------------------------------------------------------------------------
# R2-6 & R2-7: Venue Swap, Abbreviations, Working Paper, HF URL, RFC 404
# ---------------------------------------------------------------------------


def test_r2_6_cross_domain_venue_conflict_catches_non_journal_word_venues_without_abbrev_fp() -> None:
    rules = SymbolicRules()
    # True cross-domain swaps (exact DOI verified)
    assert rules.check_explicit_venue_conflict(
        "The New England Journal of Medicine",
        "Knowledge-Based Systems",
        citation_doi="10.1016/j.knosys.2024.112830",
        doi_exact_match=True,
    ) is True
    assert rules.check_explicit_venue_conflict(
        "The Lancet Oncology",
        "Journal of Econometrics",
        citation_doi="10.1016/j.jeconom.2024.105936",
        doi_exact_match=True,
    ) is True
    assert rules.check_explicit_venue_conflict(
        "Nature Neuroscience",
        "International Review of Economics & Finance",
        citation_doi="10.1016/j.iref.2024.103747",
        doi_exact_match=True,
    ) is True

    # Must NEVER false-positive on abbreviations, acronyms, preprints, or publishers
    assert rules.check_explicit_venue_conflict(
        "Appl. Therm. Eng.",
        "Applied Thermal Engineering",
        citation_doi="10.1016/j.applthermaleng.2024.125301",
        doi_exact_match=True,
    ) is False
    assert rules.check_explicit_venue_conflict(
        "PNAS",
        "Proceedings of the National Academy of Sciences",
        citation_doi="10.1073/pnas.2400001121",
        doi_exact_match=True,
    ) is False
    assert rules.check_explicit_venue_conflict(
        "Elsevier",
        "Knowledge-Based Systems",
        citation_doi="10.1016/j.knosys.2024.112830",
        doi_exact_match=True,
    ) is False


def test_r2_7_working_paper_series_number_not_treated_as_journal() -> None:
    raw = (
        "Henrik S. Solberg (2022). Municipal housing supply elasticities under regional zoning reforms. "
        "Working Paper Series No. 2022-14, Nordic Center for Applied Urban Economics (unpublished manuscript)."
    )
    is_non_j, kind = _is_non_journal_or_unindexed_source(raw)
    assert is_non_j is True
    assert kind == "thesis_or_report"


def test_r2_7_huggingface_canonical_url_verifies_model() -> None:
    rules = SymbolicRules()
    cand = SourceCandidate(
        source_name="huggingface",
        found=True,
        title="FacebookAI/xlm-roberta-base: Unsupervised Cross-lingual Representation Learning",
        authors=["FacebookAI"],
        year="2022",
        venue="Hugging Face Hub",
        url="https://huggingface.co/FacebookAI/xlm-roberta-base",
        external_ids={"hf_id": "FacebookAI/xlm-roberta-base"},
    )
    src = SourceResult(
        citation_raw='FacebookAI (2023). "FacebookAI/xlm-roberta-base: Pretrained neural language model." Hugging Face Hub. https://huggingface.co/FacebookAI/xlm-roberta-base',
        candidates=[cand],
        sources_queried=["huggingface"],
        sources_succeeded=["huggingface"],
        sources_failed={},
    )
    feats = MatchFeatures(
        title_sim_fuzzy=0.64,
        title_sim_semantic=0.61,
        author_jaccard=0.55,
        year_distance=1,
        venue_sim=0.0,
        doi_exact_match=False,
        source_consensus=1,
    )
    out = rules.apply(
        features=feats,
        source=src,
        citation_url="https://huggingface.co/FacebookAI/xlm-roberta-base",
        citation_title="FacebookAI/xlm-roberta-base: Pretrained neural language model",
        citation_authors=["FacebookAI"],
        citation_year="2023",
    )
    assert out.label == ValidationLabel.VERIFIED
    assert "R-HF-VERIFIED" in out.triggered_rules


def test_r2_7_rfc_404_overrides_openalex_rate_limit_and_openalex_rate_is_4() -> None:
    assert get_settings().retrieval.rate_limits.openalex_per_sec <= 5.0

    rules = SymbolicRules()
    src = SourceResult(
        citation_raw='A. Lindqvist (2024). "RFC 99841: Autonomous Quantum Key Negotiation." IETF RFC 99841.',
        candidates=[],
        sources_queried=["tech_standard", "crossref", "openalex"],
        sources_succeeded=[],
        sources_failed={
            "tech_standard": "TechStandard: no results for 'RFC 99841'",
            "crossref": "Crossref: no title match (0.47) for 'RFC 99841'",
            "openalex": "circuit_open (24s remaining)",
        },
    )
    feats = MatchFeatures(
        title_sim_fuzzy=0.0,
        title_sim_semantic=0.0,
        author_jaccard=0.0,
        year_distance=999,
        venue_sim=0.0,
        doi_exact_match=False,
        source_consensus=0,
    )
    out = rules.apply(
        features=feats,
        source=src,
        citation_title="RFC 99841: Autonomous Quantum Key Negotiation",
        citation_authors=["A. Lindqvist"],
        citation_year="2024",
    )
    assert out.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-NO-SCHOLARLY-RECORD" in out.triggered_rules


def test_r2_8_crossref_healthy_plus_multi_registry_overrides_openalex_search_quota_429() -> None:
    rules = SymbolicRules()
    src = SourceResult(
        citation_raw='K. Lindqvist (2024). "Spectral quantization of sparse rotary embeddings." TACL, 12(1), 1-15.',
        candidates=[],
        sources_queried=["crossref", "openalex", "datacite", "doaj", "dblp"],
        sources_succeeded=[],
        sources_failed={
            "crossref": "Crossref: no title match (0.41) for 'Spectral quantization'",
            "openalex": "OpenAlex: search quota exhausted (429)",
            "datacite": "DataCite: no results for 'Spectral quantization'",
            "doaj": "DOAJ: no results for 'Spectral quantization'",
        },
    )
    feats = MatchFeatures(
        title_sim_fuzzy=0.0,
        title_sim_semantic=0.0,
        author_jaccard=0.0,
        year_distance=999,
        venue_sim=0.0,
        doi_exact_match=False,
        source_consensus=0,
    )
    out = rules.apply(
        features=feats,
        source=src,
        citation_title="Spectral quantization of sparse rotary embeddings",
        citation_authors=["K. Lindqvist"],
        citation_year="2024",
    )
    assert out.label == ValidationLabel.SUSPECTED_HALLUCINATION
    assert "R-NO-SCHOLARLY-RECORD" in out.triggered_rules


def test_r2_8_venue_swap_catches_multiword_canonical_journal_without_keyword() -> None:
    rules = SymbolicRules()
    assert rules.check_explicit_venue_conflict(
        "Physical Review Letters",
        "Financial Markets, Institutions and Risks",
        citation_doi="10.61093/fmir.8(4).179-203.2024",
        doi_exact_match=True,
    ) is True

