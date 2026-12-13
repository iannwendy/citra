# CLAUDE.md — CITRA (`SourceLogic`) · Essay Integrity Checker

## Purpose

Engineering reference and architectural guide for AI coding assistants and contributors working on **CITRA (`SourceLogic` — Essay Integrity Checker)**.

## Project Overview

**CITRA (`SourceLogic`)** is an explainable **Neuro-Symbolic Citation & Source Integrity Verification Platform** for academic manuscripts, theses, and research papers.

- **Version:** v3.100.1 (15+ Scholarly & Technical APIs, Multilingual ONNX INT8, 120K Zero-Shortcut Benchmark, 2.4K OOD Guardrail Proof, Core-Pillar Ablations B6/B7, 18 ORM Tables / Migrations `0001`–`0014`, OWASP Top 10:2025 Hardening — 2026-12-13)
- **Unit, Integration & E2E Tests:** `3,371 default passing (3,380 total): 2,548 backend pytest (2,557 total, incl. +66 backend OWASP & +27 live-accuracy regressions) · 638 frontend Vitest (68 files, incl. +25 frontend OWASP) · 185 Playwright E2E (21 suites), 0 failed`
- **Role-Based Web Workspace:** Student / Researcher (`Workspace`), Teacher (`Classroom`), Administrator (`Control`)
- **Decision-Support Principle:** All outputs are strictly decision-support signals for academic reviewers; the system never automatically concludes academic misconduct.

## Repository Architecture

```text
essay-integrity-checker/
├── src/integrity_checker/
│   ├── api/                  # FastAPI backend routes (auth, billing, essays, report, verdicts, teacher, users, audit, system, cache, export, health)
│   ├── billing/              # Plan quotas (Basic/Pro/Ultra), Stripe & VNPay HMAC-SHA512 payment verification
│   ├── config.py             # Centralized Pydantic settings (YAML + environment variables)
│   ├── database/             # Local SQLite + FTS5 paper knowledge base (128K+ ACL & scholarly papers)
│   ├── db/                   # Application database (SQLAlchemy 2.0 + SQLite WAL / PostgreSQL: 18 ORM tables, SHA-256 checksummed migrations 0001–0014)
│   ├── evaluation/           # Metrics, Baselines (B0–B7), Core-Pillar Ablations, EvaluationReport & Chapter-5 Performance/Load Benchmarks
│   ├── export/               # Multi-format report exporters (JSON, CSV, PDF, DOCX, Auto-Healed DOCX, Class CSV/ZIP)
│   ├── extraction/           # Hybrid parsing (GROBID 0.9.1 TEI XML + PyMuPDF + TCVN3/VNI + DOCX/BibTeX/RIS + 12 styles)
│   ├── linking/              # Bidirectional in-text <-> bibliography CitationLinker (8 link statuses)
│   ├── logging.py            # Structured application logging configuration
│   ├── logic/                # NeuroSymbolicChecker, SymbolicRules (68 R-* rules across 16 groups), VNLegalVerifier, HybridMLScorer, PlattCalibrator, CISCalculator
│   ├── matching/             # RapidFuzz lexical, Sentence-BERT + Multilingual MiniLM ONNX INT8, VI<->EN Bridge, AuthorMatcher, VenueNormalizer
│   ├── models/               # Pydantic & dataclass domain models
│   ├── pipeline/             # IntegrityPipeline end-to-end async orchestrator & report cache
│   ├── retrieval/            # Domain-routed 15+ scholarly/technical APIs + SSRF-safe HTML/Wayback LinkValidator
│   └── worker.py             # Standalone background verification worker process
├── web/                      # React 18.3 + TypeScript 5.9 + Vite + Tailwind CSS v3.4 frontend (638 Vitest tests / 68 files, 185 Playwright E2E / 21 suites)
├── scripts/                  # Corpus ingestion, 120K Neuro-Symbolic training, B6/B7 ablations, NFR benchmarks & maintenance utilities
├── configs/                  # YAML configurations (config.yaml, config.example.yaml, config.docker.yaml)
├── FinalReport_TDTU/         # English TDTU graduation thesis (thesis.tex / thesis.pdf / thesis.docx — follow FinalReport_TDTU/AGENTS.md)
├── FinalReport_TDTU_VN/      # Vietnamese TDTU graduation thesis (thesis.tex / thesis.pdf / thesis.docx — follow FinalReport_TDTU_VN/AGENTS.md)
├── docs/                     # Categorized docs (architecture/, reference/, reports/, plans/, superpowers/, screenshots/) — see docs/README.md
└── tests/                    # 2,548 default passing unit & integration tests (2,557-test suite incl. +66 backend OWASP & +27 live-accuracy checks; +25 frontend OWASP = 91 total)
```

## Two-Layer Orthogonal Output Model

### Layer 1: Citation <-> Reference Linking (`CitationMappingStatus`)
- `MATCHED` — In-text citation linked to a bibliography entry
- `MISSING_REFERENCE` — In-text citation has no matching bibliography entry
- `UNCITED_REFERENCE` — Bibliography entry is never cited in the body text
- `IN_TEXT_MISMATCH` — Linked but author/year metadata diverges between body and bibliography
- `DUPLICATE_REFERENCE` — Duplicate entries in the reference list
- `AMBIGUOUS_MAPPING` — Multiple candidate references match the same in-text citation
- `STYLE_INCONSISTENT` — Citation formatting deviates from the document's dominant style
- `UNRESOLVED` — Neutral fallback when bibliographic metadata is insufficient to resolve mapping

### Layer 2: Scholarly Source Verification (`ValidationLabel`)
| Label | Badge Color | Meaning |
| :--- | :--- | :--- |
| `VERIFIED` | Emerald (`#10B981`) | Confirmed across scholarly databases with matching metadata |
| `METADATA_ERROR` | Amber (`#F59E0B`) | Work exists, but cited year, author, venue, or title has discrepancies |
| `SUSPECTED_HALLUCINATION` | Red (`#EF4444`) | Fabricated DOI/URL, non-existent work across all scholarly indices, or severe content mismatch |
| `UNRESOLVED` | Slate (`#64748B`) | Insufficient evidence to verify or refute (abstention zone) |
| `RESOURCE` | Violet (`#8B5CF6`) | Non-article web/API documentation, software repositories, or legal statutes |

## Smart Multi-Source Retrieval Tiering (15+ Scholarly & Technical APIs)

`RetrievalOrchestrator` routes citations by domain signals and identifier availability across four tiers:
1. **Pre-Screening & Tier 0 (Instant Local):** `citation_cache` singleflight lookup, bare-URL / Vietnamese Legal Statute (`VNLegalVerifier`) routing, 101-work Seminal Papers Registry, and SQLite FTS5 Local Database (`data/local_papers.db`, `129,137` records / `82,887` abstracts).
2. **Tier 1 (Core Parallel APIs + Domain Promotion):**
   - **Core defaults:** **Crossref REST API** (DOI resolution & Retraction Watch `update-to`/`is-retracted-by`) and **OpenAlex REST API** (broad scholarly graph & inverted-index abstracts).
   - **Domain-promoted into Tier 1 on identifier/domain cues:** **DataCite** (`10.5281/zenodo.*`, Figshare, Dryad, OSF, arXiv DOIs), **arXiv Atom API**, **DBLP**, **Europe PMC**, **DOAJ**, **OpenAIRE/HAL**, **TechStandardClient** (IETF Datatracker RFC, PyPI, NPM, GitHub), and **HuggingFaceClient** (models/datasets/Daily Papers).
3. **Tier 2 (Domain Specialists & Post-Tier Fallback Sequence):**
   - **Specialist fallback pool:** **DBLP**, **Europe PMC**, **DOAJ**, **OpenAIRE/HAL**, **OpenLibrary + Google Books**, and **NCBI Entrez + bioRxiv/medRxiv**.
   - **Ordered post-tier fallbacks:** (i) **Global DOI RA & Content Negotiation (`DoiRaClient`)** whenever a cited DOI lacks an exact-DOI candidate after Tiers 1–2 (JaLC, CNKI, mEDRA, KISTI, Airiti); (ii) serialized **Stage 2.5 arXiv Atom API**; (iii) **Wikidata & OpenCitations (`WikidataOpenCitationsClient`)**.
4. **Tier 3 (Optional Opt-In Web Fallback):** **Google Scholar Fallback Router (`GoogleScholarFallbackClient` / `SerpApiClient`)** via Serper.dev (`SERPER_API_KEY`) with circuit-breaker failover to SerpApi (`SERPAPI_API_KEY`) — disabled by default unless credentials are supplied.
5. **Cross-Source Abstract Enrichment (`_enrich_missing_abstract`):** Queries up to the top 3 prioritized adapters from the 9-source enrichment pool (`OpenAlex`, `DataCite`, `Europe PMC`, `NCBI/bioRxiv`, `DOAJ`, `OpenAIRE/HAL`, `Hugging Face`, `arXiv`, `OpenLibrary/Google Books`).
6. **Active Link, DOI & Wayback Machine Validator (`LinkValidator`) + Retraction Guard (`R-RETRACTED-PAPER`):** Pinned-IP SSRF-safe HTTP/HTML checks (`SafeHtmlMetaVerifier`) with Internet Archive Wayback CDX fallback (`LinkStatus.ARCHIVED_ALIVE`) and automatic retraction downgrading (`METADATA_ERROR`).

## Deep Neural Semantic & Evidence Layer (`SemanticMatcher` & `MatchFeatures`)

1. **Sentence-Level Evidence Extraction:** De-hyphenates PDF context, isolates the focal cited sentence (`best_cited_sentence`), encodes each sentence of `source_abstract` with `Sentence-BERT (all-MiniLM-L6-v2)`, and applies max+mean pooling (`best_evidence_sentence`, `best_evidence_score`, `title_context_sim`, `abstract_context_sim`).
2. **Citation Intent Classification:** Classifies citation context into `background`, `methodology`, or `result_comparison` (SciCite / ACL-ARC taxonomy).
3. **Claim Stance & Polarity Verification:** Detects `supported`, `partially_supported`, `neutral`, or `contradiction_risk` between manuscript claims and source abstract evidence.
4. **Cross-Lingual Semantic Bridging (`VI ↔ EN`):** Detects Vietnamese academic contexts citing English literature (`cross_lingual_detected`) and bridges domain terminology.
5. **Multi-Occurrence & Implicit Body Passage Discovery:** Aggregates alignment across all in-text occurrences (`occurrence_alignments`) and discovers implicit body passages for uncited bibliography entries (`context_source = "implicit_body_discovery"`).

## Common Commands

```bash
# Lint & static type check backend, tests, and scripts (0 errors required)
.venv/bin/python -m ruff check src/ tests/ scripts/
.venv/bin/python -m mypy src/integrity_checker

# Run full backend unit & integration test suite (2,548 default passed / 2,557 total)
.venv/bin/python -m pytest tests/ -q

# Run frontend ESLint, TypeScript check, Vitest suite (638 tests / 68 files), and production build
cd web && npm run lint && npx tsc --noEmit && npx tsc -p tsconfig.e2e.json --noEmit && npx vitest run && npm run build

# Run pipeline on a manuscript (.pdf / .docx / .bib / .ris)
.venv/bin/python -m integrity_checker.pipeline.integrity_pipeline thesis.pdf --output reports/thesis.json

# Verify compiled EN & VN TDTU graduation thesis PDFs (13pt body, 12pt tables & italic captions, IEEE refs)
.venv/bin/python scripts/verify_thesis_pdf.py

# Launch full Docker stack (GROBID :8070 + FastAPI :8000 + React Web :5173)
docker compose up -d --build
```
