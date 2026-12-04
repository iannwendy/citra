---
title: "CITRA: Automated Essay Grading and Source Hallucination Detection via Neuro-Symbolic Logic Checker"
authors: "Nguyen Bao Minh¹, Tran Gia Thanh¹, Advised by M.Sc. Vo Thi Kim Anh¹"
institutes: "¹Ton Duc Thang University — Faculty of Information Technology"
venue: "TDTU Graduation Project 2026"
paper_url: ""
code_url: "https://github.com/iannwendy/citra"
title_audio_script: "Welcome to CITRA, an explainable neuro-symbolic platform for automated citation integrity verification and source hallucination detection, developed as a Software Engineering Graduation Project at Ton Duc Thang University."
---

## Problem
**Necessary:** Generative LLMs routinely fabricate plausible-looking academic citations pointing to non-existent papers, retracted articles, chimeric DOIs, or corrupted bibliographic metadata, while existing plagiarism and AI-text detectors inspect only surface prose without querying authoritative scholarly registries.
**Additional:** Conversely, pure string-similarity or black-box ML matchers fail on discrete provenance rules—such as retracted papers, RFC 2606 fake URLs, and Vietnamese statutory authority mismatches—and misclassify transient HTTP 429 API outages as academic fraud.
**Audio script:** Large language models make academic writing faster, yet they frequently hallucinate realistic citations that point to nonexistent papers, retracted articles, or mismatched DOIs. Existing plagiarism and AI-text detectors look only at writing style without checking external bibliographic databases, while pure machine-learning matchers miss discrete provenance violations and mistake rate-limit errors for fabricated sources.

## Motivation
**Necessary:** High-stakes academic grading demands zero false accusations against honest students: an integrity checker must ground every verdict in external bibliographic evidence, separate active refutation from network-induced abstention, and expose an auditable rule trace for instructor oversight.
**Additional:** Prior stylistic detectors are easily evaded by paraphrasing and yield opaque probabilities, whereas single-source lookup tools miss multi-style theses, regional DOIs, and Vietnamese legal statutes. Grounding verification in multi-registry provenance plus calibrated uncertainty resolves both failure modes.
**Audio script:** In university grading, falsely accusing an honest student of hallucination is unacceptable. Stylistic AI detectors can be bypassed by paraphrasing and never verify whether cited papers actually exist. A trustworthy checker must verify citations against real registries, abstain cleanly when APIs hit rate limits, and present transparent evidence that instructors can audit.

## Contribution
**Necessary:** We design and deploy CITRA (v3.90.7), an eight-layer neuro-symbolic verification platform supporting 12 citation styles, a 129,137-paper SQLite FTS5 index plus 15 scholarly registries, 68 priority-ordered symbolic rules, 16D multinomial logistic scoring with Platt calibration, and a five-component Citation Integrity Score (CIS).
**Additional:** We release a 120,000-citation paper-disjoint benchmark (15 sub-taxonomies), a 2,400-citation out-of-distribution guardrail stress suite, and end-to-end verification across 310 multi-style academic and Vietnamese legal PDFs plus 2,898+ automated software tests.
**Audio script:** Our graduation project contributes CITRA, a full-stack eight-layer verification platform integrating twelve citation styles, a local index of over 129,000 papers, fifteen live scholarly APIs, sixty-eight symbolic provenance rules, and Platt-calibrated machine learning. We also evaluate it rigorously on 120,000 paper-disjoint citations, 2,400 out-of-distribution stress cases, and 310 real manuscripts.

## Method
**Necessary:** CITRA parses PDF/DOCX/BibTeX/RIS manuscripts via GROBID 0.9.1 with a 2-column PyMuPDF fallback, links in-text citations to references via a 7-method bidirectional waterfall across 12 styles, and queries a 129,137-paper FTS5 index alongside 15 live APIs (Crossref, OpenAlex, Semantic Scholar, arXiv, PubMed, DBLP, Retraction Watch, Wayback, and VN legal checks).
**Additional:** Dual-encoder matching extracts 16 lexical, metadata, SBERT sentence-pooled, and ONNX INT8 VI↔EN cross-lingual features. Sixty-eight priority symbolic rules produce an auditable verdict $y_{\text{sym}}$ blended with 16D Multinomial Logistic Regression ($C=0.25$, $\alpha=0.72$ or $0.90$ on strong guardrails), followed by logit-space Platt calibration ($a=1.891, b=1.139$), selective abstention in $[0.40, 0.60]$ or on HTTP 429, and five-component CIS rubric grading with one-click repaired `.docx` export.
**Key equation:** `$p_{\text{blend}} = \alpha C_{\text{sym}} + (1 - \alpha) P_{\text{ML}}(y_{\text{sym}} \mid \mathbf{x}), \quad P_{\text{cal}} = \operatorname{clip}\!\left(\sigma\!\left(a \ln\frac{\tilde{p}}{1-\tilde{p}} + b\right), 0.01, 0.99\right)$` and `$\text{CIS} = 100 \times (0.35 s_{\text{ver}} + 0.25 s_{\text{meta}} + 0.25 s_{\text{link}} + 0.10 s_{\text{fmt}} + 0.05 s_{\text{id}})$`
**Audio script:** CITRA operates as an eight-layer pipeline. It extracts references from PDF, Word, BibTeX, or RIS files across twelve citation styles, links in-text mentions through a seven-method waterfall, and queries a local FTS5 database alongside fifteen external registries. A matching layer computes sixteen lexical and bilingual semantic features, which feed both sixty-eight priority symbolic rules and a logistic regression scorer. Finally, logit-space Platt calibration aligns predicted confidence with empirical accuracy, while provenance rules abstain on rate limits or borderline scores and compute a five-part Citation Integrity Score.

## Dataset / Benchmark
**Necessary:** Evaluated on a 120,000-citation paper-disjoint benchmark (84K train / 18K val / 18K test across 15 sub-taxonomies, zero title overlap), a 2,400-citation OOD guardrail suite (6 categories × 400), and 310 real multi-style & Vietnamese legal PDFs.
**Additional:** System reliability is further validated across an 841-PDF parser regression suite, 50-user concurrent deadline burst tests, and 2,410+ pytest backend tests, 488 Vitest frontend tests, and 20 Playwright E2E suites (0 failures).
**Audio script:** We evaluated CITRA across three main benchmarks: a 120,000-citation paper-disjoint dataset split into 84,000 training, 18,000 validation, and 18,000 test citations; a 2,400-citation out-of-distribution stress suite covering retracted papers, chimeric DOIs, fake URLs, rate limits, and Vietnamese law mismatches; and 310 real multi-style academic and legal PDFs.

## Key Result
**Necessary:** On the 18,000-citation held-out test set, CITRA achieves 99.67% accuracy and 99.65% Macro-F1—cutting errors by 85.7% over pure 16D ML (`B5`: 97.70%, Holm–Bonferroni McNemar $p = 1.66 \times 10^{-73}$)—with zero false hallucination accusations across 6,480 genuine citations (0.00%) and 100.00% recall on unresolved cases.
**Additional:** On the 2,400-citation OOD stress suite, symbolic guardrails lift accuracy from 57.33% (`B5`) and 4.17% (`B4`) to 99.96% ($p = 4.89 \times 10^{-224}$), hitting 100% on retracted papers, fake URLs, HTTP 429 abstention, and VN statutory mismatches. Warm-cache FTS5+TEI cuts end-to-end article verification from 9.41 s to 484.8 ms (19.41× faster; 688.72× retrieval speedup), and 50/50 concurrent uploads succeed.
**Audio script:** On the 18,000-citation paper-disjoint test set, CITRA reaches 99.67 percent accuracy and 99.65 percent Macro-F1, cutting classification errors by 85.7 percent relative to the strongest machine-learning baseline with zero false hallucination accusations across 6,480 genuine citations. On the 2,400-sample out-of-distribution stress test, symbolic guardrails boost accuracy from 57.33 percent to 99.96 percent, while warm caching accelerates verification by over nineteen times.

## Ablation Study
**Necessary:** Removing symbolic rules (`B5` pure 16D MLR) drops ID accuracy from 99.67% to 97.70% and collapses OOD accuracy from 99.96% to 57.33% (0% on retracted papers and fake URLs); removing calibration leaves ECE at 0.2477 vs. 0.0405 with Platt scaling (−83.6%, Brier 0.0843 → 0.0067).
**Additional:** Single-signal baselines perform far worse: exact DOI matching (`B0`) reaches only 26.24% accuracy, single Crossref (`B1`) 58.31%, SBERT threshold (`B3`) 66.93%, linear heuristic (`B4`) 80.53%, and RapidFuzz + AuthorJaccard (`B2`) 82.84%. Selective accuracy climbs to 99.74% at 95% coverage while preserving 87.92% non-abstention coverage.
**Audio script:** Ablation experiments confirm that both symbolic rules and probability calibration are essential. Removing symbolic guardrails collapses out-of-distribution accuracy from 99.96 percent down to 57.33 percent, failing completely on retracted papers and fake URLs. Adding Platt calibration reduces expected calibration error by 83.6 percent from 0.2477 to 0.0405 and cuts Brier score by 92.1 percent without losing coverage.

## Headline Numbers
**Necessary:** 99.67% held-out ID accuracy (99.65% Macro-F1, −85.7% errors vs. ML); 99.96% OOD guardrail accuracy (vs. 57.33% pure ML); 0 / 6,480 false hallucination accusations (0.00%); 0.0405 ECE (−83.6% via Platt scaling, 19.41× warm-cache speedup).
**Additional:** 100% bibliography detection on 60-PDF 12-style diagnostic and 30-PDF VN legal corpora (46.4% → 96.9% legal link match); 484.8 ms warm-cache article latency (688.72× retrieval speedup); 50/50 concurrent burst SLA pass.
**Audio script:** The four headline takeaways are 99.67 percent in-distribution accuracy with an 85.7 percent error reduction, 99.96 percent out-of-distribution guardrail accuracy, zero false hallucination accusations across 6,480 genuine references, and an 83.6 percent drop in expected calibration error down to 0.0405.

## Takeaway
**Necessary:** Combining priority-ordered symbolic provenance rules with calibrated neural matching delivers auditable, zero-false-accusation citation verification ready for real-world academic grading and editorial review.
**Additional:** By separating verified refutation from API-induced abstention and exporting repaired manuscripts alongside bilingual rule traces, CITRA turns automated citation auditing into a transparent, instructor-controlled workflow.
**Audio script:** In short, combining priority-ordered symbolic provenance rules with Platt-calibrated neural matching delivers reliable, auditable, zero-false-accusation citation verification ready for real university grading and peer review.
