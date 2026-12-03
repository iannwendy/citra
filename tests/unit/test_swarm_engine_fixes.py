"""Regression tests for Stage A Backend Engine Core fixes.

Covers:
- [PROC-01] & [PROC-06]: BibTeX/RIS bibliography-only mode & uncited reference stance bypass
- [PROC-02]: Bracketed [Author, Year] extraction scoped cleanly from IEEE numeric filter
- [X-VERIFY-01]: TCVN3 false-positive prevention on English arXiv/math PDFs
- [SANDBOX-04]: Blank-line paragraph preservation & arXiv: ID protection in reference splitting
- [SANDBOX-06]: KNOWN_PAPERS multi-paper disambiguation (Llama 2 vs Llama 1) & bare arXiv/DOI handling
- [X-VERIFY-02]: Local-DB-only & canonical conference venue matching without false R-VENUE-MISMATCH
- [SANDBOX-08]: Claim contradiction / polarity inversion check on R-KNOWN-PAPER
- [SEC-11]: SSRF-pinned ACL Anthology fallback fetch with safe hop-by-hop redirect validation
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import fitz
import httpx
import pytest

from integrity_checker.extraction.citation_extractor import CitationExtractor
from integrity_checker.extraction.document_parser import DocumentParser
from integrity_checker.extraction.mupdf_parser import MuPdfParser
from integrity_checker.extraction.reference_parser import (
    ReferenceListParser,
    parse_bib_or_ris_content,
)
from integrity_checker.extraction.vn_encoding import VietnameseLegacyTranscoder
from integrity_checker.linking.statuses import CitationMappingStatus
from integrity_checker.logic.neuro_symbolic_checker import NeuroSymbolicChecker
from integrity_checker.logic.rules import (
    SymbolicRules,
    detect_claim_abstract_contradiction,
)
from integrity_checker.models.citation import Citation, CitationStyle, CitationType
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import MatchFeatures, ValidationLabel
from integrity_checker.retrieval.retrieval_orchestrator import RetrievalOrchestrator

# ============================================================================
# 1. [PROC-01] & [PROC-06] — BibTeX/RIS Bibliography-Only & Uncited Exemption
# ============================================================================


class TestBibliographyOnlyAndUncitedExemption:
    def test_bib_and_ris_parse_sets_bibliography_only_and_avoids_synthetic_prose(
        self, tmp_path: Path
    ) -> None:
        bib_text = r"""
@inproceedings{vaswani2017attention,
  title={Attention Is All You Need},
  author={Vaswani, Ashish and Shazeer, Noam and Parmar, Niki},
  booktitle={Advances in Neural Information Processing Systems},
  year={2017}
}
@inproceedings{devlin2019bert,
  title={BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding},
  author={Devlin, Jacob and Chang, Ming-Wei and Lee, Kenton and Toutanova, Kristina},
  booktitle={Proceedings of NAACL-HLT},
  year={2019},
  doi={10.18653/v1/N19-1423}
}
"""
        bib_cits = parse_bib_or_ris_content(bib_text, ".bib")
        assert len(bib_cits) == 4
        for c in bib_cits:
            assert getattr(c, "_context_source", "") == "bibliography_only"
            assert c.context is None

        bib_file = tmp_path / "refs.bib"
        bib_file.write_text(bib_text, encoding="utf-8")
        parsed = DocumentParser().parse(str(bib_file), use_service_manager=False)
        assert parsed.document.metadata.get("context_source") == "bibliography_only"
        assert parsed.document.metadata.get("bibliography_only") is True
        body_sections = [s for s in parsed.sections if s.section_type.value == "body"]
        assert body_sections and body_sections[0].text == ""
        assert "(Vaswani et al., 2017)\n(Devlin et al., 2019)" not in parsed.document.pages[0].text

    def test_six_entry_bib_verifies_five_of_five_valid_and_flags_fake(
        self, tmp_path: Path
    ) -> None:
        bib_content = r"""
@inproceedings{vaswani2017attention,
  title={Attention Is All You Need},
  author={Vaswani, Ashish and Shazeer, Noam and Parmar, Niki and Uszkoreit, Jakob and Jones, Llion and Gomez, Aidan N. and Kaiser, Lukasz and Polosukhin, Illia},
  booktitle={Advances in Neural Information Processing Systems},
  year={2017}
}
@inproceedings{devlin2019bert,
  title={BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding},
  author={Devlin, Jacob and Chang, Ming-Wei and Lee, Kenton and Toutanova, Kristina},
  booktitle={Proceedings of NAACL-HLT},
  year={2019},
  doi={10.18653/v1/N19-1423}
}
@inproceedings{kingma2015adam,
  title={Adam: A Method for Stochastic Optimization},
  author={Kingma, Diederik P. and Ba, Jimmy},
  booktitle={International Conference on Learning Representations},
  year={2015}
}
@inproceedings{krizhevsky2012imagenet,
  title={ImageNet Classification with Deep Convolutional Neural Networks},
  author={Krizhevsky, Alex and Sutskever, Ilya and Hinton, Geoffrey E.},
  booktitle={Advances in Neural Information Processing Systems},
  year={2012}
}
@inproceedings{he2016deep,
  title={Deep Residual Learning for Image Recognition},
  author={He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},
  booktitle={Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition},
  year={2016},
  doi={10.1109/CVPR.2016.90}
}
@article{sterling2025fake,
  title={Quantum Hyperdimensional Attention Graphs for Autonomous Financial Arbitrage},
  author={Sterling, Vance and Vance, Aurelia},
  journal={Journal of Nonexistent Deep Learning},
  year={2025},
  doi={10.9999/fake.2025.001}
}
"""
        bib_file = tmp_path / "six_entries.bib"
        bib_file.write_text(bib_content, encoding="utf-8")
        parsed = DocumentParser().parse(str(bib_file), use_service_manager=False)
        assert len(parsed.references) == 6

        checker = NeuroSymbolicChecker(enable_content_alignment=True, enable_calibration=False)
        synthetic_noise = "(Vaswani et al., 2017) (Devlin et al., 2019) (Kingma & Ba, 2015) (Krizhevsky et al., 2012)"

        verdicts = []
        for ref in parsed.references:
            src = SourceResult(
                citation_raw=ref.raw_text,
                candidates=[],
                sources_queried=["crossref"],
                sources_succeeded=[],
            )
            verdicts.append(
                checker.check(
                    ref,
                    src,
                    mapping_status=CitationMappingStatus.MATCHED,
                    citation_context=synthetic_noise,
                )
            )

        valid_verdicts = verdicts[:5]
        fake_verdict = verdicts[5]
        assert all(v.label == ValidationLabel.VERIFIED for v in valid_verdicts)
        assert all("R-CONTENT-MISMATCH" not in v.triggered_rules for v in valid_verdicts)
        assert all("R-VENUE-MISMATCH" not in v.triggered_rules for v in valid_verdicts)
        assert all(v.features.context_source == "bibliography_only" for v in valid_verdicts)
        assert fake_verdict.label == ValidationLabel.SUSPECTED_HALLUCINATION

    def test_rules_and_checker_bypass_content_mismatch_for_bibliography_only_and_uncited(
        self,
    ) -> None:
        rules = SymbolicRules()
        cand = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.1000/test.2022.100",
            title="Graph Neural Networks for Molecular Property Prediction",
            authors=["Alice Chen", "Bob Smith"],
            year="2022",
            venue="ICML",
            abstract=(
                "We propose a message-passing graph neural network architecture for molecular "
                "property prediction across quantum chemistry benchmarks."
            ),
            confidence=0.98,
        )
        src = SourceResult(
            citation_raw="Chen, A., & Smith, B. (2022). Graph Neural Networks for Molecular Property Prediction. ICML.",
            candidates=[
                cand,
                SourceCandidate(
                    source_name="openalex",
                    found=True,
                    doi=cand.doi,
                    title=cand.title,
                    authors=cand.authors,
                    year="2022",
                    venue="International Conference on Machine Learning",
                    abstract=cand.abstract,
                    confidence=0.97,
                ),
            ],
            sources_queried=["crossref", "openalex"],
            sources_succeeded=["crossref", "openalex"],
        )

        # Case 1: bibliography_only context_source bypasses R-CONTENT-MISMATCH in rules.apply()
        bib_feat = MatchFeatures(
            title_sim_fuzzy=1.0,
            title_sim_semantic=1.0,
            author_jaccard=1.0,
            year_distance=0,
            doi_exact_match=True,
            source_consensus=2,
            content_alignment_score=0.12,
            content_is_aligned=False,
            stance_label="contradiction_risk",
            context_source="bibliography_only",
            best_cited_sentence="(Chen & Smith, 2022) (Other, 2020)",
        )
        out_bib = rules.apply(
            bib_feat,
            src,
            mapping_status=CitationMappingStatus.MATCHED,
            citation_doi=cand.doi,
            citation_authors=["Chen, A.", "Smith, B."],
            citation_year=2022,
            citation_title=cand.title,
            citation_venue="ICML",
            citation_raw=src.citation_raw,
        )
        assert out_bib.label == ValidationLabel.VERIFIED
        assert "R-CONTENT-MISMATCH" not in out_bib.triggered_rules

        # Case 2: [PROC-06] UNCITED_REFERENCE never runs cross-lingual / stance penalties in checker
        uncited_cit = Citation(
            raw_text=src.citation_raw,
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Chen, A.", "Smith, B."],
            year="2022",
            title=cand.title,
            venue="ICML",
            doi=cand.doi,
            context="Giáo dục đại học tại Việt Nam đang chuyển đổi số mạnh mẽ trong thập kỷ qua.",
        )
        checker = NeuroSymbolicChecker(enable_content_alignment=True, enable_calibration=False)
        pre_uncited = MatchFeatures(
            title_sim_fuzzy=1.0,
            title_sim_semantic=1.0,
            author_jaccard=1.0,
            year_distance=0,
            doi_exact_match=True,
            source_consensus=2,
            content_alignment_score=0.55,
            content_is_aligned=True,
            stance_label="supported",
            cross_lingual_detected=True,
            context_source="implicit_body_discovery",
            best_cited_sentence="Giáo dục đại học tại Việt Nam đang chuyển đổi số mạnh mẽ.",
        )
        v_uncited = checker.check(
            uncited_cit,
            src,
            mapping_status=CitationMappingStatus.UNCITED_REFERENCE,
            citation_context=uncited_cit.context,
            precomputed_features=pre_uncited,
        )
        assert v_uncited.label == ValidationLabel.VERIFIED
        assert "R-CONTENT-MISMATCH" not in v_uncited.triggered_rules
        assert "R-CROSS-LINGUAL-ALIGNMENT" not in v_uncited.triggered_rules
        assert v_uncited.features.stance_label == ""
        assert v_uncited.features.content_alignment_score == 0.0


# ============================================================================
# 2. [PROC-02] — Bracketed [Author, Year] Extraction
# ============================================================================


class TestBracketedAuthorYearExtraction:
    def test_extracts_bracketed_author_year_while_filtering_bare_numeric_years(self) -> None:
        ext = CitationExtractor()
        prose = (
            "Recent surveys [Nguyen, 2099] and follow-ups [Nguyen, 2024] build directly "
            "on the Transformer [Vaswani et al., 2017] as well as [Smith & Doe, 2020a]. "
            "However, bare years [2024], [1999], array sizes [512], and scales [10k-50k] "
            "are not citations, while IEEE references [1] and [2, 3] remain valid."
        )
        extracted = ext.extract_from_text(prose)
        raws = [c.raw_text for c in extracted]

        assert "[Nguyen, 2099]" in raws
        assert "[Nguyen, 2024]" in raws
        assert "[Vaswani et al., 2017]" in raws
        assert "[Smith & Doe, 2020a]" in raws
        assert "[1]" in raws
        assert "[2, 3]" in raws
        assert "[2024]" not in raws
        assert "[1999]" not in raws
        assert "[512]" not in raws
        assert "[10k-50k]" not in raws


# ============================================================================
# 3. [X-VERIFY-01] — TCVN3 False-Positive Prevention on English arXiv PDFs
# ============================================================================


class TestTCVN3EnglishArxivFalsePositiveFix:
    @pytest.mark.parametrize(
        "english_math_line",
        [
            "3×3, 64   3×3, 128   3×3, 256   3×3, 512",
            "conv2_x  56×56  [3×3, 64; 3×3, 64] × 3  [1×1, 64; 3×3, 64; 1×1, 256] × 3",
            "FLOPs  1.8×109  3.6×109  3.8×109  7.6×109  11.3×109",
            "output size  112×112  56×56  28×28  14×14  7×7  1×1",
            "M×N  N×N  M×M",
            "µ = 0.1, µ = 0.2, µ = 0.3, µ = 0.4",
            "¶ 1  ¶ 2  ¶ 3  ¶ 4",
            "10 ÷ 2 = 5, 20 ÷ 4 = 5, 30 ÷ 6 = 5",
            "a¹ b¹ c¹ d¹",
        ],
    )
    def test_english_arxiv_math_lines_never_trigger_tcvn3(
        self, english_math_line: str
    ) -> None:
        decoded, detected = VietnameseLegacyTranscoder.normalize_legacy_vietnamese(
            english_math_line
        )
        assert detected is None
        assert decoded == english_math_line

    def test_mupdf_english_resnet_table_pdf_reports_no_legacy_encoding(
        self, tmp_path: Path
    ) -> None:
        pdf_path = tmp_path / "resnet_1512_03385_table1.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            (40, 72),
            "Deep Residual Learning for Image Recognition\n"
            "Table 1. Architectures for ImageNet.\n"
            "conv1  112×112  7×7, 64, stride 2\n"
            "conv2_x  56×56  3×3 max pool, stride 2  [3×3, 64] × 3\n"
            "conv3_x  28×28  [3×3, 128] × 4  [1×1, 128; 3×3, 128; 1×1, 512] × 4\n"
            "FLOPs  1.8×10^9  3.6×10^9  3.8×10^9  7.6×10^9  11.3×10^9\n",
            fontsize=10,
        )
        doc.save(str(pdf_path))
        doc.close()

        parsed = MuPdfParser().parse(pdf_path)
        assert parsed.metadata["legacy_encoding_detected"] is None
        assert parsed.metadata["legacy_encoding_pages_count"] == 0
        assert "3×3" in parsed.pages[0].text
        assert "1.8×10^9" in parsed.pages[0].text

    def test_genuine_tcvn3_still_decodes_and_preserves_embedded_math(self) -> None:
        raw = (
            "Tµi liÖu tham kh¶o\n"
            "[1] NguyÔn V¨n A (2020), M¹ng tÝch chËp 3×3 vµ Gi¸o tr×nh C¬ së d÷ liÖu."
        )
        decoded, detected = VietnameseLegacyTranscoder.normalize_legacy_vietnamese(raw)
        assert detected == "tcvn3"
        assert "Tài liệu tham khảo" in decoded
        assert "Nguyễn Văn A (2020), Mạng tích chập 3×3 và Giáo trình Cơ sở dữ liệu." in decoded


# ============================================================================
# 4. [SANDBOX-04] — Blank-Line Splitting & arXiv: ID Protection
# ============================================================================


class TestBlankLineSplittingAndArxivProtection:
    def test_preserves_blank_line_paragraphs_and_bare_arxiv_ids(self) -> None:
        rp = ReferenceListParser()
        mixed_batch = (
            "Vaswani, A., Shazeer, N., et al. (2017). Attention Is All You Need. "
            "https://arxiv.org/abs/1706.03762\n\n"
            "Touvron, H., Martin, L., Stone, K., et al. (2023). Llama 2: Open Foundation "
            "and Fine-Tuned Chat Models. arXiv:2307.09288.\n\n"
            "arXiv:1706.03762\n\n"
            "Quốc hội (2019). Luật Giáo dục số 43/2019/QH14.\n\n"
            "Quốc hội (2005). Bộ luật Dân sự số 33/2005/QH11.\n\n"
            "Quốc hội (2018). Bộ luật Dân sự số 91/2018/QH13."
        )
        entries = rp._split_entries(mixed_batch)
        assert len(entries) == 6
        assert entries[2] == "arXiv:1706.03762"
        assert "arXiv:2307.09288" in entries[1]
        assert "arXiv:1706.03762" not in entries[1]

        parsed = rp.parse_reference_section(mixed_batch)
        assert len(parsed) == 6
        assert parsed[2].doi == "10.48550/arXiv.1706.03762"
        assert parsed[2].title is None

    def test_two_block_llama2_and_bare_arxiv_never_merge(self) -> None:
        rp = ReferenceListParser()
        two_blocks = (
            "Touvron, H., Martin, L., Stone, K., et al. (2023). Llama 2: Open Foundation "
            "and Fine-Tuned Chat Models. arXiv:2307.09288.\n\n"
            "arXiv:1706.03762"
        )
        parsed = rp.parse_reference_section(two_blocks)
        assert len(parsed) == 2
        assert parsed[0].doi == "10.48550/arXiv.2307.09288"
        assert parsed[1].doi == "10.48550/arXiv.1706.03762"
        assert parsed[1].title is None

    def test_arxiv_ids_never_split_mid_id_by_year_regexes(self) -> None:
        rp = ReferenceListParser()
        single_nl = (
            "Vaswani, A., Shazeer, N. 2017. Attention Is All You Need. arXiv:1706.03762.\n"
            "Brown, T., Mann, B. 2020. Language Models are Few-Shot Learners. arXiv:2005.14165.\n"
            "Raffel, C., Shazeer, N. 2020. Exploring the Limits of Transfer Learning. arXiv:1910.10683.\n"
            "Devlin, J. 2019. BERT. arXiv:1810.04805."
        )
        entries = rp._split_entries(single_nl)
        assert len(entries) == 4
        assert "arXiv:1706.03762" in entries[0]
        assert "arXiv:2005.14165" in entries[1]
        assert "arXiv:1910.10683" in entries[2]
        assert "arXiv:1810.04805" in entries[3]

    def test_bare_doi_and_bare_arxiv_parse_without_title_corruption(self) -> None:
        rp = ReferenceListParser()
        c_doi = rp.parse_reference_section("10.18653/v1/N19-1423")
        assert len(c_doi) == 1
        assert c_doi[0].doi == "10.18653/v1/N19-1423"
        assert c_doi[0].title is None
        assert c_doi[0].numeric_index is None

        c_arxiv = rp.parse_reference_section("arXiv:1706.03762")
        assert len(c_arxiv) == 1
        assert c_arxiv[0].doi == "10.48550/arXiv.1706.03762"
        assert c_arxiv[0].title is None

    def test_blank_line_capitalized_non_apa_references_stay_split(self) -> None:
        """Capitalized title-first or institutional paragraphs separated by \\n\\n must
        never coalesce (prevents re.IGNORECASE on [a-z] merging unrelated entries),
        while genuine lowercase wraps and keyword continuations still coalesce."""
        rp = ReferenceListParser()

        # English title-first & institutional non-APA entries without early (Year)
        en_two = (
            "World Health Organization. Global status report on road safety. Geneva, 2021.\n\n"
            "Attention Is All You Need. Advances in Neural Information Processing Systems, 2017."
        )
        en_entries = rp._split_entries(en_two)
        assert len(en_entries) == 2
        assert en_entries[0].startswith("World Health Organization")
        assert en_entries[1].startswith("Attention Is All You Need")

        # Vietnamese uppercase institutional entries (including Đ U+0110)
        vn_two = (
            "Bộ Giáo dục và Đào tạo. Báo cáo tổng kết năm học 2022–2023. Hà Nội.\n\n"
            "Đại học Quốc gia TP.HCM. Báo cáo thường niên về chất lượng đào tạo, 2024."
        )
        vn_entries = rp._split_entries(vn_two)
        assert len(vn_entries) == 2
        assert vn_entries[0].startswith("Bộ Giáo dục")
        assert vn_entries[1].startswith("Đại học Quốc gia")

        # Genuine lowercase page-break wrap & bibliographic keyword continuation still merge
        wrapped = (
            "Smith, J. (2020). A comprehensive study of sequence models in modern\n\n"
            "natural language processing benchmarks. Journal of AI.\n\n"
            "Vol. 12, pp. 45-60.\n\n"
            "Jones, M. (2021). Graph neural networks for structured prediction. ICML 2021."
        )
        wrapped_entries = rp._split_entries(wrapped)
        assert len(wrapped_entries) == 2
        assert "natural language processing benchmarks" in wrapped_entries[0]
        assert "Vol. 12, pp. 45-60." in wrapped_entries[0]
        assert wrapped_entries[1].startswith("Jones, M.")

    def test_multipage_pdf_page_slabs_do_not_swallow_entries_or_merge_unpunctuated_refs(
        self,
    ) -> None:
        """Multi-page PDF bibliographies separated only by page-break \\n\\n must not be
        isolated page-by-page (which previously collapsed Thesis 185 p.3 losing PAM (2019)
        and merged Thesis 134 Bryman (2012) + Cao (2017) into a bogus title)."""
        rp = ReferenceListParser()

        # 1. Reproduces Thesis 185: dense URL-less page 1 + dense URL-bearing page 2 with
        # a two-URL entry (Commitment 2050) followed by PAM (2019) and SOL (2019).
        multipage_185 = (
            "Dyllick, T., & Hockerts, K. (2002). Beyond the business case for corporate sustainability.\n"
            "Business Strategy and the Environment, 11(2), pp. 130-141.\n"
            "Engert, S. & Baumgartner, J. (2016). Corporate sustainability strategy bridging the gap.\n"
            "Journal of Cleaner Production, 113, pp. 822-834.\n"
            "Flyvbjerg, B. (2006). Five misunderstandings about case-study research. Qualitative inquiry,\n"
            "12(2), 219-245.\n"
            "Galpin, T & Whittington, J. L. (2012). Sustainability leadership: from strategy to results.\n"
            "Journal of Business Strategy, 33(4), pp. 40-48.\n\n"
            "Accenture, 2013. The UN Global Compact-Accenture CEO Study on Sustainability 2013.\n"
            "Architects of a Better World. 13-1739 / 02-7088.\n"
            "Commitment 2050, 2016. The Finland we want by 2050. Commission on Sustainable Development,\n"
            "20.4.2016. Taken 22.2.2019. https://commitment2050.fi/ and\n"
            "https://kestavakehitys.fi/documents/2167391/FINAL_EN_rev.pdf\n"
            "PAM (2019). Palvelualojen ammattiliitto. Kiinteistöpalvelualan työehtosopimus.\n"
            "Palkkataulukot 1.2.2018 – 31.1.2020. Taken 25.2.2019. http://netpaper.lonnberg.fi/pam/tes\n"
            "SOL (2019). SOL official internet page. Taken 12.2.2019. https://www.sol.fi/en/\n"
            "Talouselämä (2018). Talouselämä 500 Suomen Suurimmat Yritykset. Erkka Felt. 21/2018. pp.\n"
            "38-60 & 93-96."
        )
        entries_185 = rp._split_entries(multipage_185)
        assert any(e.startswith("PAM (2019).") for e in entries_185)
        assert any(
            e.startswith("Dyllick, T., & Hockerts, K. (2002).")
            and "Business Strategy and the Environment" in e
            for e in entries_185
        )
        assert any(e.startswith("SOL (2019).") for e in entries_185)
        assert any(e.startswith("Talouselämä (2018).") for e in entries_185)

        # 2. Reproduces Thesis 134: unpunctuated year-ending entry (Bryman missing book title)
        # followed on the next line by Cao et al. (2017) in a URL-less page/section.
        unpunctuated_134 = (
            "Attaran, M., & Attaran, S. (2007). Collaborative supply chain management.\n"
            "Business Process Management Journal, 13(3), 390-404.\n"
            "Brundtland, G. H. (1987). Report of the World Commission on environment.\n"
            "United Nations.\n"
            "Bryman, A (2012), Oxford University Press, 2012\n"
            "Cao, H., Scudder, C., & Dickson, M. A. (2017). Sustainability of Apparel Supply Chain.\n"
            "Clothing and Textiles Research Journal, 35(2), 81–97.\n"
            "Carter, C. R., & Rogers, D. S. (2008). A framework of sustainable supply chain management.\n"
            "International Journal of Physical Distribution & Logistics Management, 38(5), 360-387."
        )
        parsed_134 = rp.parse_reference_section(unpunctuated_134)
        bryman_refs = [r for r in parsed_134 if "Bryman" in (r.raw_text or "")]
        cao_refs = [r for r in parsed_134 if "Cao" in (r.raw_text or "")]
        assert len(bryman_refs) == 1
        assert len(cao_refs) == 1
        assert "Cao" not in (bryman_refs[0].raw_text or "")
        assert not (bryman_refs[0].title and "Cao" in bryman_refs[0].title)
        assert "Sustainability of Apparel Supply Chain" in (cao_refs[0].title or "")

        # 3. Hybrid batch: multi-entry dense block + blank line + standalone bare arXiv ID
        hybrid_with_bare = f"{multipage_185}\n\narXiv:1706.03762"
        hybrid_entries = rp._split_entries(hybrid_with_bare)
        assert "arXiv:1706.03762" in hybrid_entries
        assert any(e.startswith("PAM (2019).") for e in hybrid_entries)


# ============================================================================
# 5. [SANDBOX-06] — KNOWN_PAPERS Multi-Paper Disambiguation & Bare ID Rules
# ============================================================================


class TestKnownPapersMultiPaperAndBareIdentifiers:
    def test_touvron_2023_llama2_does_not_collide_with_llama1(self) -> None:
        rp = ReferenceListParser()
        llama1 = rp.parse_reference_section(
            "Touvron, H., Lavril, T., Izacard, G., et al. (2023). LLaMA: Open and Efficient Foundation Language Models. arXiv:2302.13971."
        )[0]
        llama2 = rp.parse_reference_section(
            "Touvron, H., Martin, L., Stone, K., et al. (2023). Llama 2: Open Foundation and Fine-Tuned Chat Models. arXiv:2307.09288."
        )[0]

        ok1, info1 = RetrievalOrchestrator.is_known_paper(llama1)
        ok2, info2 = RetrievalOrchestrator.is_known_paper(llama2)
        assert ok1 and info1 is not None and "2302.13971" in str(info1["doi"])
        assert ok2 and info2 is not None and "2307.09288" in str(info2["doi"])
        assert "Llama 2" in str(info2["title"])

        checker = NeuroSymbolicChecker(enable_content_alignment=False, enable_calibration=False)
        empty_src = SourceResult(
            citation_raw=llama2.raw_text, candidates=[], sources_queried=["arxiv"], sources_succeeded=[]
        )
        v2 = checker.check(llama2, empty_src)
        assert v2.label == ValidationLabel.VERIFIED
        assert "R-DOI-CONFLICT" not in v2.triggered_rules
        assert "R-TITLE-MISMATCH" not in v2.triggered_rules

    def test_distinct_real_sibling_by_known_author_year_falls_through_to_live_candidate(
        self,
    ) -> None:
        """Even if a second paper by a KNOWN_PAPERS (author, year) is not hardcoded in
        `_KNOWN_PAPERS_EXTRA`, a live candidate matching its DOI & title must verify cleanly."""
        cit = Citation(
            raw_text=(
                "Vaswani, A., Shazeer, N., & Jones, L. (2017). Tensor2Tensor for Neural Machine "
                "Translation. arXiv:1803.07416."
            ),
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Vaswani, A.", "Shazeer, N.", "Jones, L."],
            year="2017",
            title="Tensor2Tensor for Neural Machine Translation",
            doi="10.48550/arXiv.1803.07416",
        )
        live_cand = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.48550/arXiv.1803.07416",
            title="Tensor2Tensor for Neural Machine Translation",
            authors=["Ashish Vaswani", "Noam Shazeer", "Llion Jones"],
            year="2017",
            confidence=0.98,
        )
        src = SourceResult(
            citation_raw=cit.raw_text,
            candidates=[live_cand],
            sources_queried=["crossref"],
            sources_succeeded=["crossref"],
        )
        checker = NeuroSymbolicChecker(enable_content_alignment=False, enable_calibration=False)
        verdict = checker.check(cit, src)
        assert verdict.label == ValidationLabel.VERIFIED
        assert "R-DOI-CONFLICT" not in verdict.triggered_rules

    def test_bare_arxiv_and_bare_doi_never_trigger_chimeric_hallucination(self) -> None:
        checker = NeuroSymbolicChecker(enable_content_alignment=False, enable_calibration=False)
        cand = SourceCandidate(
            source_name="arxiv",
            found=True,
            doi="10.48550/arXiv.1706.03762",
            title="Attention Is All You Need",
            authors=["Ashish Vaswani", "Noam Shazeer"],
            year="2017",
            confidence=0.98,
        )
        # Even if a caller passes title="arXiv:1706.03762" (legacy fallback shape)
        cit_bare_arxiv = Citation(
            raw_text="arXiv:1706.03762",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.UNKNOWN,
            title="arXiv:1706.03762",
            doi="10.48550/arXiv.1706.03762",
            authors=[],
        )
        src = SourceResult(
            citation_raw="arXiv:1706.03762",
            candidates=[cand],
            sources_queried=["arxiv"],
            sources_succeeded=["arxiv"],
        )
        v_arxiv = checker.check(cit_bare_arxiv, src)
        assert v_arxiv.label == ValidationLabel.VERIFIED
        assert "R-CHIMERIC-DOI-MISMATCH" not in v_arxiv.triggered_rules
        assert "R-BARE-IDENTIFIER-VERIFIED" in v_arxiv.triggered_rules

        # Bare DOI also verifies cleanly
        bert_cand = SourceCandidate(
            source_name="crossref",
            found=True,
            doi="10.18653/v1/n19-1423",
            title="BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
            authors=["Jacob Devlin", "Ming-Wei Chang", "Kenton Lee", "Kristina Toutanova"],
            year="2019",
            confidence=0.99,
        )
        cit_bare_doi = Citation(
            raw_text="10.18653/v1/N19-1423",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.UNKNOWN,
            title=None,
            doi="10.18653/v1/N19-1423",
            authors=[],
        )
        v_doi = checker.check(
            cit_bare_doi,
            SourceResult(
                citation_raw="10.18653/v1/N19-1423",
                candidates=[bert_cand],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            ),
        )
        assert v_doi.label == ValidationLabel.VERIFIED
        assert "R-CHIMERIC-DOI-MISMATCH" not in v_doi.triggered_rules

        # True chimeric citation (fake title spliced with real DOI) STILL gets flagged!
        cit_chimeric = Citation(
            raw_text="Fake, A. (2024). Quantum Banana Optimization in Agriculture. https://doi.org/10.18653/v1/N19-1423",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            title="Quantum Banana Optimization in Agriculture",
            authors=["Fake, A."],
            year="2024",
            doi="10.18653/v1/N19-1423",
        )
        v_chimeric = checker.check(
            cit_chimeric,
            SourceResult(
                citation_raw=cit_chimeric.raw_text,
                candidates=[bert_cand],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            ),
        )
        assert v_chimeric.label == ValidationLabel.SUSPECTED_HALLUCINATION
        assert "R-CHIMERIC-DOI-MISMATCH" in v_chimeric.triggered_rules


# ============================================================================
# 6. [X-VERIFY-02] — Local-DB-Only Canonical Venue Matching
# ============================================================================


class TestCanonicalVenueMatching:
    @pytest.mark.parametrize(
        ("cited_venue", "cand_venue"),
        [
            ("ICLR", "International Conference on Learning Representations"),
            ("ICLR", "3rd International Conference on Learning Representations, Conference Track Proceedings"),
            ("NeurIPS", "Advances in Neural Information Processing Systems 25 (NIPS 2012)"),
            ("NIPS", "Advances in Neural Information Processing Systems"),
            ("ICML", "Proceedings of the 37th International Conference on Machine Learning"),
            ("ACL", "Proceedings of the 58th Annual Meeting of the Association for Computational Linguistics"),
            ("EMNLP", "Proceedings of the 2020 Conference on Empirical Methods in Natural Language Processing"),
            ("CVPR", "2016 IEEE/CVF Conference on Computer Vision and Pattern Recognition"),
            ("CVPR", "Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition"),
        ],
    )
    def test_canonical_conference_acronyms_match_full_proceedings(
        self, cited_venue: str, cand_venue: str
    ) -> None:
        rules = SymbolicRules()
        assert (
            rules.check_explicit_venue_conflict(
                cited_venue,
                cand_venue,
                doi_exact_match=True,
                is_known_paper=True,
            )
            is False
        )

    def test_local_db_only_arxiv_seeded_venue_never_causes_false_venue_mismatch(self) -> None:
        rules = SymbolicRules()
        cand = SourceCandidate(
            source_name="local_db",
            found=True,
            doi="10.48550/arxiv.1412.6980",
            title="Adam: A Method for Stochastic Optimization",
            authors=["Diederik P. Kingma", "Jimmy Ba"],
            year="2014",
            venue="NeurIPS",
            confidence=0.95,
        )
        src = SourceResult(
            citation_raw="Kingma, D. P., & Ba, J. (2015). Adam: A Method for Stochastic Optimization. ICLR.",
            candidates=[cand],
            sources_queried=["local_db"],
            sources_succeeded=["local_db"],
        )
        feat = MatchFeatures(
            title_sim_fuzzy=1.0,
            title_sim_semantic=1.0,
            author_jaccard=1.0,
            year_distance=1,
            doi_exact_match=False,
            source_consensus=1,
            venue_sim=0.0,
        )
        outcome = rules.apply(
            feat,
            src,
            used_local_db=True,
            citation_authors=["Kingma, D. P.", "Ba, J."],
            citation_year=2015,
            citation_venue="ICLR",
            citation_title="Adam: A Method for Stochastic Optimization",
            citation_raw=src.citation_raw,
        )
        assert outcome.label == ValidationLabel.VERIFIED
        assert "R-VENUE-MISMATCH" not in outcome.triggered_rules

    def test_true_cross_conference_and_bogus_venue_conflicts_still_detected(self) -> None:
        rules = SymbolicRules()
        assert (
            rules.check_explicit_venue_conflict(
                "CVPR",
                "Annual Meeting of the Association for Computational Linguistics",
                doi_exact_match=True,
            )
            is True
        )
        assert (
            rules.check_explicit_venue_conflict(
                "Unknown Conference Proceedings",
                "Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition",
                doi_exact_match=True,
            )
            is True
        )


# ============================================================================
# 7. [SANDBOX-08] — Claim Contradiction Check on R-KNOWN-PAPER
# ============================================================================


class TestKnownPaperClaimContradictionCheck:
    def test_detect_claim_abstract_contradiction_unit(self) -> None:
        vaswani_abs = (
            "The dominant sequence transduction models are based on complex recurrent or convolutional "
            "neural networks that include an encoder and a decoder. We propose a new simple network "
            "architecture, the Transformer, based solely on attention mechanisms, dispensing with "
            "recurrence and convolutions entirely. Experiments on machine translation tasks show these "
            "models to be superior in quality while being more parallelizable and requiring significantly "
            "less time to train."
        )
        assert detect_claim_abstract_contradiction(
            "Recurrent LSTM and convolutional networks significantly outperform attention-only architectures and cannot be parallelized.",
            vaswani_abs,
            "Attention Is All You Need",
        ) is True
        assert detect_claim_abstract_contradiction(
            "LSTM models outperform Transformers in machine translation.",
            vaswani_abs,
            "Attention Is All You Need",
        ) is True
        assert detect_claim_abstract_contradiction(
            "Vaswani et al. (2017) proposed the Transformer based solely on attention mechanisms for superior machine translation.",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False
        assert detect_claim_abstract_contradiction(
            "Although Vaswani et al. (2017) dispensed with recurrence, later state-space models revisited recurrent formulations.",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False

    def test_valid_motivation_negations_about_baselines_never_trigger_contradiction(self) -> None:
        """Zero-false-accusation guarantee: negating a property of prior/baseline methods
        to motivate the cited paper must NEVER trigger contradiction_risk."""
        vaswani_abs = (
            "The dominant sequence transduction models are based on complex recurrent or convolutional "
            "neural networks that include an encoder and a decoder. We propose a new simple network "
            "architecture, the Transformer, based solely on attention mechanisms, dispensing with "
            "recurrence and convolutions entirely. Experiments on machine translation tasks show these "
            "models to be superior in quality while being more parallelizable, scalable, and requiring "
            "significantly less time to train."
        )
        resnet_abs = (
            "Deeper neural networks are more difficult to train. We present a residual learning "
            "framework to ease the training of networks that are substantially deeper than those used "
            "previously. Plain nets suffer from degradation and are harder to converge, whereas "
            "residual networks converge smoothly and generalize well across visual recognition tasks."
        )
        bert_abs = (
            "We introduce a new language representation model called BERT, which stands for "
            "Bidirectional Encoder Representations from Transformers. Unlike recent language "
            "representation models, BERT is designed to pre-train deep bidirectional representations "
            "that generalize effectively across a wide range of NLP tasks."
        )

        # Valid baseline-motivation sentences -> MUST be False
        assert detect_claim_abstract_contradiction(
            "Recurrent models cannot be parallelized across time steps, motivating the Transformer architecture (Vaswani et al., 2017).",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False
        assert detect_claim_abstract_contradiction(
            "Standard deep neural networks fail to converge when stacked too deeply, motivating residual connections (He et al., 2016).",
            resnet_abs,
            "Deep Residual Learning for Image Recognition",
        ) is False
        assert detect_claim_abstract_contradiction(
            "Existing approaches do not scale well to long sequences (Vaswani et al., 2017).",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False
        assert detect_claim_abstract_contradiction(
            "The Transformer addresses the limitation that recurrent networks cannot be parallelized (Vaswani et al., 2017).",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False
        assert detect_claim_abstract_contradiction(
            "Vaswani et al. (2017) note that sequential RNNs cannot be parallelized across time steps.",
            vaswani_abs,
            "Attention Is All You Need",
        ) is False

        # Genuine proposed-method property negation contradictions -> MUST be True
        assert detect_claim_abstract_contradiction(
            "The Transformer architecture cannot be parallelized during training (Vaswani et al., 2017).",
            vaswani_abs,
            "Attention Is All You Need",
        ) is True
        assert detect_claim_abstract_contradiction(
            "Residual networks (He et al., 2016) fail to converge when stacked deeply.",
            resnet_abs,
            "Deep Residual Learning for Image Recognition",
        ) is True
        assert detect_claim_abstract_contradiction(
            "The proposed model does not scale well to long sequences (Vaswani et al., 2017).",
            vaswani_abs,
            "Attention Is All You Need",
        ) is True
        assert detect_claim_abstract_contradiction(
            "BERT is not bidirectional and fails to generalize across downstream NLP tasks (Devlin et al., 2019).",
            bert_abs,
            "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
        ) is True

        # End-to-end NeuroSymbolicChecker check: motivation sentence stays VERIFIED
        checker = NeuroSymbolicChecker(enable_content_alignment=True, enable_calibration=False)
        vas_cit = Citation(
            raw_text="Vaswani, A., Shazeer, N., et al. (2017). Attention Is All You Need. NeurIPS 2017.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Vaswani, A.", "Shazeer, N."],
            year="2017",
            title="Attention Is All You Need",
            venue="NeurIPS 2017",
            doi="10.48550/arXiv.1706.03762",
        )
        src = SourceResult(
            citation_raw=vas_cit.raw_text,
            candidates=[],
            sources_queried=["crossref"],
            sources_succeeded=[],
        )
        v_motiv = checker.check(
            vas_cit,
            src,
            citation_context=(
                "Recurrent models cannot be parallelized across time steps, motivating the "
                "Transformer architecture (Vaswani et al., 2017)."
            ),
        )
        assert v_motiv.label == ValidationLabel.VERIFIED
        assert "R-CONTENT-MISMATCH" not in v_motiv.triggered_rules
        assert v_motiv.features.stance_label != "contradiction_risk"

    def test_known_paper_checker_surfaces_contradiction_instead_of_unconditional_verified(
        self,
    ) -> None:
        checker = NeuroSymbolicChecker(enable_content_alignment=True, enable_calibration=False)
        vas_cit = Citation(
            raw_text="Vaswani, A., Shazeer, N., et al. (2017). Attention Is All You Need. NeurIPS 2017.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Vaswani, A.", "Shazeer, N."],
            year="2017",
            title="Attention Is All You Need",
            venue="NeurIPS 2017",
            doi="10.48550/arXiv.1706.03762",
        )
        src = SourceResult(
            citation_raw=vas_cit.raw_text,
            candidates=[],
            sources_queried=["crossref"],
            sources_succeeded=[],
        )

        # Contradicting claim even with exact DOI -> METADATA_ERROR + R-CONTENT-MISMATCH
        v_contra = checker.check(
            vas_cit,
            src,
            citation_context=(
                "Vaswani et al. (2017) demonstrated that recurrent LSTM and convolutional networks "
                "significantly outperform attention-only architectures and cannot be parallelized."
            ),
        )
        assert v_contra.label == ValidationLabel.METADATA_ERROR
        assert "R-KNOWN-PAPER" in v_contra.triggered_rules
        assert "R-CONTENT-MISMATCH" in v_contra.triggered_rules
        assert "content" in v_contra.mismatched_fields
        assert v_contra.features.stance_label == "contradiction_risk"

        # Accurate supporting claim -> VERIFIED
        v_support = checker.check(
            vas_cit,
            src,
            citation_context=(
                "Vaswani et al. (2017) introduced the Transformer architecture based solely on "
                "attention mechanisms, improving parallelization and translation quality."
            ),
        )
        assert v_support.label == ValidationLabel.VERIFIED
        assert "R-CONTENT-MISMATCH" not in v_support.triggered_rules


# ============================================================================
# 8. [SEC-11] — SSRF-Pinned ACL Anthology Fallback Fetch
# ============================================================================


class TestACLAnthologySSRFPinnedFetch:
    @pytest.mark.asyncio
    async def test_acl_anthology_uses_ssrf_client_and_blocks_private_redirect(self) -> None:
        orch = RetrievalOrchestrator(local_db=None)
        orch.semantic_scholar = None
        orch.openalex = None
        orch.arxiv = None

        cit = Citation(
            raw_text="Devlin, J. (2019). BERT. ACL.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Devlin, J."],
            year="2019",
            title="BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
            doi="10.18653/v1/N19-1423",
        )
        candidates = [
            SourceCandidate(
                source_name="crossref",
                found=True,
                doi="10.18653/v1/N19-1423",
                title=cit.title,
                authors=["Jacob Devlin"],
                year="2019",
                abstract=None,
                confidence=0.98,
            )
        ]

        requested_urls: list[str] = []

        class _FakeStreamCtx:
            def __init__(self, url: str) -> None:
                self._url = url
                self.status_code = 302
                self.headers = {"location": "http://169.254.169.254/latest/meta-data/"}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_bytes(self):
                if False:
                    yield b""

        fake_client = MagicMock(spec=httpx.AsyncClient)

        def _fake_stream(method: str, url: str, **kwargs):
            requested_urls.append(url)
            return _FakeStreamCtx(url)

        fake_client.stream = _fake_stream

        with patch(
            "integrity_checker.retrieval.retrieval_orchestrator.get_shared_ssrf_http_client",
            return_value=fake_client,
        ) as mock_ssrf_getter:
            res = await orch._enrich_missing_abstract(cit, candidates, extra_clients=[])
            assert mock_ssrf_getter.called
            assert res is None
            assert requested_urls == ["https://aclanthology.org/N19-1423/"]

    @pytest.mark.asyncio
    async def test_acl_anthology_allows_safe_https_redirect_and_extracts_abstract(
        self,
    ) -> None:
        orch = RetrievalOrchestrator(local_db=None)
        orch.semantic_scholar = None
        orch.openalex = None
        orch.arxiv = None

        cit = Citation(
            raw_text="Devlin, J. (2019). BERT. ACL.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.APA,
            authors=["Devlin, J."],
            year="2019",
            title="BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
            doi="10.18653/v1/N19-1423",
        )
        candidates = [
            SourceCandidate(
                source_name="crossref",
                found=True,
                doi="10.18653/v1/N19-1423",
                title=cit.title,
                authors=["Jacob Devlin"],
                year="2019",
                abstract=None,
                confidence=0.98,
            )
        ]

        requested_urls: list[str] = []
        abstract_html = (
            b'<div class="card-body acl-abstract"><h5>Abstract</h5>'
            b"<span>We introduce a new language representation model called BERT for bidirectional NLP pre-training.</span>"
            b"</div>"
        )

        class _FakeStreamCtx:
            def __init__(self, url: str) -> None:
                if url.endswith("/N19-1423/"):
                    self.status_code = 301
                    self.headers = {"location": "https://aclanthology.org/N19-1423.html"}
                    self._body = b""
                else:
                    self.status_code = 200
                    self.headers = {}
                    self._body = abstract_html

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_bytes(self):
                if self._body:
                    yield self._body

        fake_client = MagicMock(spec=httpx.AsyncClient)
        fake_client.stream = lambda method, url, **kw: (
            requested_urls.append(url) or _FakeStreamCtx(url)
        )

        with patch(
            "integrity_checker.retrieval.retrieval_orchestrator.get_shared_ssrf_http_client",
            return_value=fake_client,
        ):
            res = await orch._enrich_missing_abstract(cit, candidates, extra_clients=[])
            assert res is not None
            assert "BERT for bidirectional NLP pre-training" in res
            assert requested_urls == [
                "https://aclanthology.org/N19-1423/",
                "https://aclanthology.org/N19-1423.html",
            ]
            assert candidates[0].abstract == res


# ============================================================================
# 9. Blank-line sub-split guard against DOI/URL-embedded years
# ============================================================================


class TestBlankLineDoiUrlYearSubSplit:
    def test_wrapped_apa_entries_with_year_in_doi_url_do_not_oversplit(self) -> None:
        bib = (
            "Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. "
            "Advances in Neural Information Processing Systems, 30(1), 5998-6008. "
            "https://doi.org/10.48550/arXiv.1706.03762\n\n"
            "Thorne, V., & Blackwood, E. (2022). Stochastic eigen-embeddings in non-abelian "
            "transformer manifolds.\n"
            "Journal of Quantum Computational Intelligence, 14(3), 201-219. "
            "https://doi.org/10.9999/jqci.2022.999999\n\n"
            "Doe, J., & Smith, J. (2023). Placeholder neural architectures for synthetic "
            "benchmark evaluation.\n"
            "International Journal of Testing Systems, 5(1), 10-25. "
            "https://doi.org/10.1234/fake.2023.0001\n\n"
            "Kowalski, M., & Vandenberg, L. (2021). Sub-Planckian attention kernels in "
            "relativistic sequence transduction.\n"
            "Journal of Hyperdimensional Computing Research, 8(4), 412-439. "
            "https://doi.org/10.5555/nonexistent.2021.88412"
        )
        parser = ReferenceListParser()
        refs = parser.parse_reference_section(bib)
        assert len(refs) == 4
        assert any("jqci.2022.999999" in r.raw_text and "Thorne" in r.raw_text for r in refs)
        assert any("fake.2023.0001" in r.raw_text and "Doe" in r.raw_text for r in refs)
        assert any("nonexistent.2021.88412" in r.raw_text and "Kowalski" in r.raw_text for r in refs)

    def test_wrapped_chicago_and_cse_entries_with_year_in_doi_do_not_oversplit(self) -> None:
        chicago_bib = (
            'Vaswani, Ashish, Noam Shazeer, and Niki Parmar. 2017. "Attention is all you need." '
            "Advances in Neural Information Processing Systems 30 (1): 5998-6008. "
            "doi:10.48550/arXiv.1706.03762.\n\n"
            'He, Kaiming, Xiangyu Zhang, and Shaoqing Ren. 2016. "Deep residual learning for '
            'image recognition."\n'
            "Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition "
            "1 (1): 770-778. doi:10.1109/CVPR.2016.90.\n\n"
            'LeCun, Yann, Yoshua Bengio, and Geoffrey Hinton. 2015. "Deep learning." '
            "Nature 521 (7553): 436-444. doi:10.1038/nature14539."
        )
        cse_bib = (
            "He K, Zhang X, Ren S. 2016. Deep residual learning for image recognition. "
            "Proc. IEEE Conf. Comput. Vis.\n"
            "Pattern Recognit.. 1(1):770-778. doi:10.1109/CVPR.2016.90.\n\n"
            "Thorne V, Blackwood E. 2022. Stochastic eigen-embeddings in non-abelian "
            "transformer manifolds. J.\n"
            "Quantum Comput. Intell.. 14(3):201-219. doi:10.9999/jqci.2022.999999.\n\n"
            "Doe J, Smith J. 2023. Placeholder neural architectures for synthetic benchmark "
            "evaluation. Int. J. Test.\n"
            "Syst.. 5(1):10-25. doi:10.1234/fake.2023.0001.\n\n"
            "Kowalski M, Vandenberg L. 2021. Sub-Planckian attention kernels in relativistic "
            "sequence transduction. J.\n"
            "Hyperdimens. Comput. Res.. 8(4):412-439. doi:10.5555/nonexistent.2021.88412."
        )
        parser = ReferenceListParser()
        chicago_refs = parser.parse_reference_section(chicago_bib)
        cse_refs = parser.parse_reference_section(cse_bib)

        assert len(chicago_refs) == 3
        assert any("CVPR.2016.90" in r.raw_text and "He, Kaiming" in r.raw_text for r in chicago_refs)
        assert len(cse_refs) == 4
        assert any("CVPR.2016.90" in r.raw_text and "He K" in r.raw_text for r in cse_refs)
        assert any("jqci.2022.999999" in r.raw_text and "Thorne V" in r.raw_text for r in cse_refs)
        assert any("fake.2023.0001" in r.raw_text and "Doe J" in r.raw_text for r in cse_refs)
        assert any("nonexistent.2021.88412" in r.raw_text and "Kowalski M" in r.raw_text for r in cse_refs)

    def test_mixed_blank_line_and_single_spaced_multi_ref_block_still_splits(self) -> None:
        bib = (
            "Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. "
            "Advances in Neural Information Processing Systems, 30, 5998-6008.\n"
            "Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2019). BERT: Pre-training "
            "of deep bidirectional transformers for language understanding. NAACL-HLT.\n\n"
            "arXiv:1706.03762\n\n"
            "https://example.org/benchmark/dataset-2024"
        )
        parser = ReferenceListParser()
        refs = parser.parse_reference_section(bib)
        assert len(refs) == 4
        assert any("Vaswani" in r.raw_text and "Devlin" not in r.raw_text for r in refs)
        assert any("Devlin" in r.raw_text and "Vaswani" not in r.raw_text for r in refs)
        assert any("arXiv:1706.03762" in r.raw_text for r in refs)
        assert any("https://example.org/benchmark/dataset-2024" in r.raw_text for r in refs)

    def test_wrapped_capitalized_url_or_doi_line_stays_attached_to_entry(self) -> None:
        anchor = (
            "Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. "
            "Advances in Neural Information Processing Systems, 30, 5998-6008."
        )
        parser = ReferenceListParser()
        for wrapped_tail in (
            "Http://example.org/papers/resnet.pdf",
            "HTTPS://example.org/papers/resnet.pdf",
            "Www.example.org/papers/resnet.pdf",
            "DOI: 10.1109/CVPR.2016.90",
        ):
            bib = (
                "He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for "
                f"image recognition.\n{wrapped_tail}\n\n{anchor}"
            )
            refs = parser.parse_reference_section(bib)
            assert len(refs) == 2, f"Oversplit wrapped tail {wrapped_tail!r}: {[r.raw_text for r in refs]}"
            assert any("He, K." in r.raw_text and wrapped_tail in r.raw_text for r in refs)

        # Consecutive standalone URLs and leading standalone URL + dated entry still split cleanly
        two_urls_bib = (
            "https://example.org/first-resource\n"
            "https://example.org/second-resource\n\n"
            f"{anchor}"
        )
        assert len(parser.parse_reference_section(two_urls_bib)) == 3

        url_then_entry_bib = (
            "https://example.org/first-resource\n"
            "Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2019). BERT: Pre-training "
            "of deep bidirectional transformers for language understanding. NAACL-HLT.\n\n"
            f"{anchor}"
        )
        assert len(parser.parse_reference_section(url_then_entry_bib)) == 3

    def test_wrapped_arxiv_2019_2020_and_schemeless_domain_do_not_oversplit(self) -> None:
        anchor = (
            "Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. "
            "Advances in Neural Information Processing Systems, 30, 5998-6008."
        )
        parser = ReferenceListParser()
        cases = [
            (
                "Raffel, C., Shazeer, N., Roberts, A., & Lee, K. (2020). Exploring the limits "
                "of transfer learning with a unified text-to-text transformer.\n"
                "Journal of Machine Learning Research, 21(140), 1-67. arXiv:1910.10683.",
                "arXiv:1910.10683",
            ),
            (
                "Brown, T., Mann, B., Ryder, N., & Subbiah, M. (2020). Language models are "
                "few-shot learners.\n"
                "Computing Research Repository, arXiv:2005.14165.",
                "arXiv:2005.14165",
            ),
            (
                "Dosovitskiy, A., Beyer, L., Kolesnikov, A., & Weissenborn, D. (2020). An "
                "image is worth 16x16 words.\n"
                "Technical Report arXiv:2010.11929.",
                "arXiv:2010.11929",
            ),
            (
                "Smith, J., & Doe, J. (2023). Scholarly document processing benchmarks.\n"
                "Proceedings of Workshop, aclanthology.org/2023.sdp-1.15/",
                "aclanthology.org/2023.sdp-1.15/",
            ),
            (
                "He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for "
                "image recognition.\n"
                "Proceedings of IEEE, dx.doi.org/10.1109/CVPR.2016.90.",
                "dx.doi.org/10.1109/CVPR.2016.90",
            ),
        ]
        for entry, marker in cases:
            refs = parser.parse_reference_section(f"{entry}\n\n{anchor}")
            assert len(refs) == 2, f"Oversplit for {marker!r}: {[r.raw_text for r in refs]}"
            assert any(marker in r.raw_text for r in refs), f"Dropped {marker!r}: {[r.raw_text for r in refs]}"




# ============================================================================
# 10. Hot-path regex hoisting & zero-cache-thrash parity tests
# ============================================================================


class TestHotPathRegexOptimizationsParity:
    def test_known_academic_author_pattern_parity(self) -> None:
        rules = SymbolicRules()

        class _AuthorObj:
            def __init__(self, last_name: str, first_name: str = "") -> None:
                self.last_name = last_name
                self.first_name = first_name

        # Positive: seminal authors (including hyphenated surnames) before year
        assert rules._is_known_academic_author_pattern(
            None, "2017", "Vaswani, A., & Shazeer, N. (2017). Attention Is All You Need."
        )
        assert rules._is_known_academic_author_pattern(
            None, "2014", "Goodfellow, I., Pouget-Abadie, J., Mirza, M. (2014). GANs."
        )
        assert rules._is_known_academic_author_pattern(
            None, "2014", "Warde-Farley, D. (2014). Generative adversarial nets."
        )
        # Positive: matched via structured/string citation_authors list
        assert rules._is_known_academic_author_pattern(
            ["Ashish Vaswani"], "2017", "Anonymous (2017). Title."
        )
        assert rules._is_known_academic_author_pattern(
            [_AuthorObj(last_name="Bengio")], "2015", "Anonymous (2015). Title."
        )
        # Negative: surname only appears AFTER publication year (in title)
        assert not rules._is_known_academic_author_pattern(
            ["John Smith"], "2022", "Smith, J. (2022). Extending Vaswani and Devlin transformers."
        )
        # Negative: partial-word match & generic surnames
        assert not rules._is_known_academic_author_pattern(
            ["John Kingman"], "2020", "Kingman, J., & Notvaswani, X. (2020). Study."
        )
        assert not rules._is_known_academic_author_pattern(
            ["Nguyen, T."], "2021", "Nguyen, T., & Smith, J. (2021). Generic paper."
        )

    def test_extract_venue_from_raw_parity(self) -> None:
        def _cit(raw: str) -> Citation:
            return Citation(
                raw_text=raw,
                citation_type=CitationType.REFERENCE_LIST,
                style=CitationStyle.APA,
            )

        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Vaswani et al.\n  (NIPS   2017) Attention is all you need.")
        ) == ("nips", "2017")
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Brown et al. NeurIPS 2020. Language Models are Few-Shot Learners.")
        ) == ("neurips", "2020")
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("LeCun et al. Deep learning. Nature, 2015.")
        ) == ("nature", "2015")
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("He et al. Deep residual learning. CVPR 2016.")
        ) == ("cvpr", "2016")
        # Workshop entries are skipped, but later valid conference patterns still match
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Smith et al. NIPS Workshop on Optimization.")
        ) == (None, None)
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Smith et al. NeurIPS workshop extended abstract.")
        ) == (None, None)
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Smith et al. NIPS Workshop; later in ICML 2021.")
        ) == ("icml", "2021")
        # Order priority (NeurIPS checked before ICML) & year bounds [1990, 2030]
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Cited in NeurIPS 2022 and ICML 2021.")
        ) == ("neurips", "2022")
        assert RetrievalOrchestrator._extract_venue_from_raw(
            _cit("Old paper in ICML 1985.")
        ) == (None, None)
        assert RetrievalOrchestrator._extract_venue_from_raw(_cit("")) == (None, None)

    def test_cross_lingual_concept_overlap_hyphenated_and_word_boundary_parity(self) -> None:
        import re

        from integrity_checker.matching.vn_en_academic_bridge import (
            _contains_word_prefix,
            compute_cross_lingual_concept_overlap,
        )

        # Leading \b parity on plain, hyphenated, and substring-only tokens
        prefix_cases = [
            ("self-attention mechanism in transformers", "self-attention", True),
            ("cross-lingual transfer learning for vietnamese", "cross-lingual", True),
            ("cross-lingual transfer learning", "lingual", True),
            ("nonattention mechanism", "attention", False),
            ("attention-based encoder", "attention", True),
            ("pretraining and fine-tuning", "fine-tuning", True),
            ("re-fine-tuning", "fine-tuning", True),
            ("myfine-tuning", "fine-tuning", False),
        ]
        for text, prefix, expected in prefix_cases:
            regex_expected = bool(re.search(rf"\b{re.escape(prefix)}", text))
            assert regex_expected is expected
            assert _contains_word_prefix(text, prefix) is regex_expected

        # VI -> EN overlap with hyphenated/multi-word concepts
        score_vi_en, pairs_vi_en = compute_cross_lingual_concept_overlap(
            "Nghiên cứu sử dụng mô hình học sâu và cơ chế tự chú ý để phát hiện ngôn từ thù ghét.",
            "Deep learning with self-attention mechanisms for hate speech detection.",
        )
        assert score_vi_en >= 0.55
        assert any("học sâu" in p for p in pairs_vi_en)

        # EN -> VI reverse direction overlap
        score_en_vi, pairs_en_vi = compute_cross_lingual_concept_overlap(
            "This study applies deep learning and neural network architectures to sentiment analysis.",
            "Nghiên cứu áp dụng học sâu và mạng nơ-ron cho bài toán phân tích cảm xúc.",
        )
        assert score_en_vi >= 0.55
        assert pairs_en_vi

    def test_find_text_span_exact_regex_parity_and_zero_compiles(self) -> None:
        import re
        import re._compiler

        from integrity_checker.pipeline.integrity_pipeline import IntegrityPipeline

        cases: list[tuple[str, list[str]]] = [
            ("Hello world", [""]),
            ("Hello world", ["   "]),
            ("Intro [1] and [2] end.", ["[2]"]),
            ("Case sensitive BERT vs bert.", ["bert"]),
            ("Case sensitive BERT vs bert.", ["MISSING", "BERT"]),
            ("Multi\n  line\t citation  Vaswani\n  et   al., 2017 here.", ["Vaswani et al., 2017"]),
            (
                "Smith wrote early. Later Smith\n  et al. (2020) confirmed it.",
                ["Smith et al. (2020)"],
            ),
            ("Leading spaces   alpha   beta   gamma.", ["  alpha  beta  "]),
            ("Repeated a  b and a b here.", ["a b"]),
            ("Special regex chars [12] (a+b)* $100.", ["[12] (a+b)* $100."]),
            ("Only start token present: alpha only.", ["alpha omega"]),
            ("End before start: omega ... alpha.", ["alpha omega"]),
        ]

        orig_compile = re._compiler.compile
        compile_calls = 0

        def _counting_compile(p: object, flags: int = 0) -> object:
            nonlocal compile_calls
            compile_calls += 1
            return orig_compile(p, flags)  # type: ignore[arg-type]

        for page_text, needles in cases:
            expected: tuple[int, int] | None = None
            for needle in needles:
                pat = re.compile(r"\s+".join(re.escape(part) for part in needle.split()))
                m = pat.search(page_text)
                if m:
                    expected = (m.start(), m.end() - m.start())
                    break

            re._compiler.compile = _counting_compile  # type: ignore[assignment]
            try:
                actual = IntegrityPipeline._find_text_span(page_text, needles)
            finally:
                re._compiler.compile = orig_compile

            assert actual == expected, f"Mismatch for needles={needles!r} on {page_text!r}"

        assert compile_calls == 0

    def test_contains_whole_word_and_vn_footnote_extraction_parity(self) -> None:
        import re

        from integrity_checker.extraction.base import Document, Page
        from integrity_checker.extraction.document_parser import _contains_whole_word
        from integrity_checker.extraction.section_segmenter import (
            DocumentSection,
            SectionType,
        )

        # Unicode/Vietnamese + ASCII whole-word parity vs re.search(rf"\b{re.escape(term)}\b", text)
        word_cases = [
            ("theo nguyễn văn an (2020), pháp luật dân sự", "nguyễn văn an"),
            ("theo nguyễn văn an (2020), pháp luật dân sự", "nguyễ"),
            ("theo nguyễnthanh và nguyễn (2020)", "nguyễn"),
            ("ban an quy định rõ (2021)", "an"),
            ("banan không khớp từ đơn", "an"),
            ("trần_minh không khớp trần", "trần"),
            ("nghiên cứu của phạm, 2019 về đất đai", "phạm"),
            ("chuẩn u.s. trong báo cáo", "u.s."),
            ("ngôn ngữ c++ phổ biến", "c++"),
            ("không tồn tại trong văn bản", "đặng"),
        ]
        for text, term in word_cases:
            expected = bool(re.search(rf"\b{re.escape(term)}\b", text))
            assert _contains_whole_word(text, term) is expected, (
                f"Parity mismatch for term={term!r} in {text!r}"
            )

        # End-to-end _extract_vn_legal_and_footnote_citations check
        dp = DocumentParser()
        doc = Document(
            file_path="vn_law_sample.pdf",
            num_pages=2,
            pages=[
                Page(
                    page_num=1,
                    text="Theo Nguyễn Văn An,\nquyền sở hữu trí tuệ được bảo hộ chặt chẽ.",
                ),
                Page(
                    page_num=2,
                    text="Tài liệu tham khảo\n1. Nguyễn Văn An (2020), Quyền sở hữu trí tuệ, Nxb. Chính trị quốc gia.",
                ),
            ],
        )
        sections = [
            DocumentSection(
                section_type=SectionType.BODY,
                start_page=1,
                end_page=1,
                text=doc.pages[0].text,
            ),
            DocumentSection(
                section_type=SectionType.BIBLIOGRAPHY,
                start_page=2,
                end_page=2,
                text=doc.pages[1].text,
            ),
        ]
        refs = [
            Citation(
                raw_text="1. Nguyễn Văn An (2020), Quyền sở hữu trí tuệ, Nxb. Chính trị quốc gia.",
                citation_type=CitationType.REFERENCE_LIST,
                style=CitationStyle.APA,
                authors=["Nguyễn Văn An"],
                year="2020",
                title="Quyền sở hữu trí tuệ",
                matched_pattern="vn_traditional_entry",
            )
        ]
        body_cits = dp._extract_vn_legal_and_footnote_citations(sections, doc, [], refs)
        assert len(body_cits) == 1
        assert body_cits[0].raw_text == "(Nguyễn Văn An, 2020)"
        assert body_cits[0].matched_pattern == "vn_footnote_guided"


