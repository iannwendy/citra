# CITRA

[![Python](https://img.shields.io/badge/Python-3.11%2B-374151?style=flat)](https://python.org)
[![Benchmark](https://img.shields.io/badge/Benchmark-99.67%25_Neuro--Symbolic_%C2%B7_0.0405_ECE-374151?style=flat)](./data/models/neuro_symbolic_benchmark_report.json)
[![License](https://img.shields.io/badge/License-MIT-374151?style=flat)](./LICENSE)
[![Live](https://img.shields.io/badge/Live-citra.io.vn-374151?style=flat)](https://citra.io.vn)

**CITRA** (*Essay Integrity Checker v3.100.1*) is an explainable neuro-symbolic citation and source verification platform for academic manuscripts, theses, and research papers, developed at the Faculty of Information Technology, Ton Duc Thang University (TDTU).

It parses PDF/DOCX/BibTeX/RIS manuscripts, cross-checks references across 15+ scholarly and technical registries, evaluates neural sentence-level alignment, and produces deterministic, calibrated verification traces without relying on an LLM judge.

> **Decision-Support Notice:** All outputs are decision-support signals for academic review. CITRA never automatically determines academic misconduct; final evaluation remains with qualified faculty.

---

## Core Capabilities

- **Multi-Format Parsing & 12 Citation Styles:** Hybrid GROBID `0.9.1` TEI-XML with PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, and BibTeX/RIS fallbacks. Supports 2-column reading-order reconstruction and 12 citation styles (IEEE, APA 7th, Vancouver, Harvard, MLA 9th, Chicago, ACM, Nature, ACS, AMA, CSE, and Vietnamese legal statutes).
- **Two-Layer Verification Model:** Strictly separates **Layer 1 (In-Text ↔ Bibliography Linking)** across 8 link statuses (`MATCHED`, `MISSING_REFERENCE`, `UNCITED_REFERENCE`, `IN_TEXT_MISMATCH`, `DUPLICATE_REFERENCE`, `AMBIGUOUS_MAPPING`, `STYLE_INCONSISTENT`, `UNRESOLVED`) from **Layer 2 (Reference Validation)** across 5 verdicts (`VERIFIED`, `METADATA_ERROR`, `RESOURCE`, `SUSPECTED_HALLUCINATION`, `UNRESOLVED`).
- **Federated Scholarly Retrieval:** Combines a local SQLite FTS5 index (`129,137` records / `82,887` abstracts) with domain-routed queries across Crossref, OpenAlex, DataCite, Global DOI RA, DOAJ, OpenAIRE/HAL, NCBI/bioRxiv, DBLP, arXiv, OpenLibrary, Europe PMC, Hugging Face, IETF RFC/PyPI, and Wikidata/OpenCitations, plus Retraction Watch checks and SSRF-safe HTTP/Wayback link validation.
- **Neuro-Symbolic Verification & Calibration:** Pairs Sentence-BERT (`all-MiniLM-L6-v2` + multilingual MiniLM ONNX INT8, including VI↔EN cross-lingual bridging, citation intent, and claim stance) with 16D feature matching, **68 deterministic symbolic rules** (16 priority groups), Multinomial Logistic Regression (`HybridMLScorer`), and logit-space Platt scaling (`PlattCalibrator`).
- **Remediation & Reporting:** One-click bibliography repair (APA 7th, IEEE, Harvard/TDTU, `.bib`, `.ris`), auto-healed `.docx` export, and full verification reports in JSON, CSV, PDF, DOCX, and class gradebook `.csv`/`.zip` formats.
- **Role-Based Workspace:** Student/Researcher workspace and live sandbox (`/dashboard`, `/sandbox`), Teacher classroom cohorts with cross-student shared-hallucination detection and human-in-the-loop verdict overrides (`/teacher/*`), and Admin telemetry, RBAC, and immutable audit logs (`/admin/*`).

---

## Architecture

```text
Manuscript (.pdf / .docx / .bib / .ris)
  │
  ├─► 1. Extraction       GROBID 0.9.1 TEI-XML + PyMuPDF / DOCX fallback + style detection
  ├─► 2. Layer 1 Linker   Bidirectional in-text ↔ bibliography mapping (8 link statuses)
  ├─► 3. Retrieval        Local FTS5 + 15+ federated APIs + Retraction Watch + HTTP/Wayback check
  ├─► 4. Neuro-Symbolic   Sentence-BERT (VI↔EN, intent, stance) + 16D ML + 68 symbolic rules + Platt scaling
  └─► 5. Verdict & CIS    5 canonical labels + composite Citation Integrity Score (0–100) + remediation
```

### Citation Integrity Score (CIS)

```text
CIS = 100 × (0.35·verified_ratio + 0.25·metadata_accuracy + 0.25·in_text_bib_consistency + 0.10·format_consistency + 0.05·identifier_validity)
```

Weight sensitivity analysis across 300 manuscripts × 20 simplex perturbations confirms ranking stability with mean Spearman ρ = `0.9987`.

---

## Evaluation Summary

| Benchmark Suite | Scope | Key Metrics |
| :--- | :--- | :--- |
| **120K Paper-Disjoint Benchmark** (`N = 18,000` held-out test) | 4 scholarly classes, `0%` paper/title overlap | **Neuro-Symbolic:** `99.67%` Acc, `0.9965` Macro-F1, `0.0405` ECE, `0.0067` Brier (Platt `a = 1.891263`, `b = 1.138599`)<br>**Pure ML `B5` baseline:** `97.70%` Acc, `0.9763` Macro-F1 |
| **OOD Hard-Guardrail Stress Suite** (`N = 2,400` from test split) | 6 symbolic guardrail categories (retracted, chimeric DOI, fake URL, regional DOI, HTTP 429, VN statutes) | **Neuro-Symbolic:** `99.96%` Acc (`100.00%` on VN statutes)<br>**Pure ML `B5`:** `57.33%` Acc (`45.00%` on VN statutes) |
| **Pure-Live 15+ API Benchmark** (`N = 500`, no cache/local DB) | 7 styles, 6 domains, 5 classes | `98.00%` Acc (`490/500`), `97.30%` Macro-F1, `0.0589` ECE, `0.0318` Brier |
| **Post-Freeze Blind Live Audit** (`N = 100`, run once) | Pure-live independent evaluation | `94.00%` Acc, `93.54%` Macro-F1, `0` false hallucinations |
| **Offline Gold E2E (`N = 120`) & Adversarial (`N = 15`)** | Full raw-reference pipeline, 5 classes | Gold: `100.00%` Acc (`0.0831` ECE, `0.0202` Brier)<br>Adversarial: `100.00%` Acc (`0.0827` ECE, `0.0134` Brier) |
| **310-PDF Multi-Style & VN Legal Corpus** | 220 real multi-style + 30 VN legal + 60 hard-case PDFs | `309/310` (`99.7%`) bibliography detection; `60/60` (`100.0%`) hard-case PDFs passed |

Full methodology, ablation tables, and statistical significance tests: [`docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md`](./docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md) · Raw JSON: [`data/models/neuro_symbolic_benchmark_report.json`](./data/models/neuro_symbolic_benchmark_report.json) · Weights: [`data/models/neuro_symbolic_weights.json`](./data/models/neuro_symbolic_weights.json).

---

## Tech Stack

| Layer | Stack |
| :--- | :--- |
| **Frontend (`web/`)** | React 18.3, TypeScript 5.9, Vite 5, Tailwind CSS 3.4, Radix UI |
| **Backend (`src/integrity_checker/`)** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 (SQLite WAL / PostgreSQL), JWT, Google OAuth2, SSE |
| **Extraction & NLP** | GROBID 0.9.1 (TEI-XML), PyMuPDF, `pdfplumber`, `python-docx`, `RapidFuzz`, `sentence-transformers`, ONNX Runtime INT8, `scikit-learn`, `scipy` |
| **Knowledge & Retrieval** | SQLite FTS5 (`129,137` records), Crossref, OpenAlex, DataCite, Global DOI RA, DOAJ, OpenAIRE/HAL, NCBI/bioRxiv, DBLP, arXiv, OpenLibrary, Europe PMC, Hugging Face, IETF RFC/PyPI, Wikidata/OpenCitations |
| **DevOps & QA** | Docker Compose, Ruff, Mypy, Pytest (`2,548` default tests), Vitest (`638` frontend tests), Playwright (`185` E2E tests) |

---

## Quick Start

### Docker Compose (Recommended)

Starts the full 3-service stack (`web` on `:5173`, `api` on `:8000`, `grobid` on `:8070`):

```bash
git clone https://github.com/iannwendy/citra.git
cd citra
cp .env.example .env
docker compose up -d --build
```

- Web UI: `http://localhost:5173`
- API Swagger UI (dev only): `http://localhost:8000/docs`
- GROBID health: `http://localhost:8070/api/isalive`

### Local Development

```bash
# Start GROBID via Docker
docker compose up -d grobid

# Set up Python environment (CPU PyTorch + dev & ONNX extras)
make setup

# Run backend API (:8000) and frontend dev server (:5173) in separate terminals
make api
make web
```

### Command-Line Interface

```bash
essay-check thesis.pdf --output reports/thesis_report.json
essay-check thesis.pdf --no-cache -v
```

### Local ACL Anthology FTS5 Index (Optional)

```bash
python scripts/build_local_db.py --acl-only --db-path data/local_papers.db
python scripts/build_local_db.py --stats
```

---

## Live Deployment & Demo Accounts

- **Application:** [https://citra.io.vn](https://citra.io.vn)
- **Health Endpoint:** [https://citra.io.vn/api/health](https://citra.io.vn/api/health)
- Interactive Swagger UI (`/docs`) is enabled only in local/development environments (`http://localhost:8000/docs`) and disabled when `APP_ENV=production`.

When `DEMO_USERS_ENABLED=true` (default for capstone evaluation; set `DEMO_USERS_ENABLED=false` for institutional production deployments), three accounts are seeded on startup:

| Role | Email | Password | Access Scope |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin@example.com` | `admin123` | Workspace, Teacher Classroom, Admin Control (`/admin/*`) |
| **Teacher** | `teacher@example.com` | `teacher123` | Workspace, Batch Upload, Classes (`/teacher/classes`), Pending Reviews (`/teacher/reviews`) |
| **Student** | `user@example.com` | `user123` | Verification Workspace (`/dashboard`), Live Sandbox (`/sandbox`), History (`/history`) |

---

## Key API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/auth/login` | Authenticate credentials and issue JWT (`POST /api/auth/google` for Google OAuth2) |
| `POST` | `/api/essays` | Upload and queue a `.pdf`, `.docx`, `.bib`, or `.ris` manuscript |
| `GET` | `/api/essays/{id}/events` | Real-time Server-Sent Events (SSE) verification progress stream |
| `GET` | `/api/essays/{id}/report` | Retrieve full two-layer report or export `?format=pdf\|docx\|csv\|json` |
| `GET` | `/api/essays/{id}/export-healed-docx` | Download auto-remediated `.docx` manuscript (`APA`, `IEEE`, `TDTU`) |
| `POST` | `/api/essays/{id}/verdicts/{verdict_id}/override` | Instructor/Admin verdict override with CIS recalculation and audit log |
| `GET/POST` | `/api/teacher/classes` | Manage classroom cohorts and export class gradebooks (`export.csv`, `export.zip`) |
| `GET` | `/api/audit/log` | Query immutable verdict-override and administrative audit logs |
| `GET` | `/api/system/health` | Admin system health telemetry (`GET /api/health` for public liveness) |

---

## Repository Structure

```text
essay-integrity-checker/
├── docker-compose.yml            # Local stack: web (:5173), api (:8000), grobid (:8070)
├── docker-compose.prod.yml       # Production Nginx + TLS + FastAPI + GROBID stack
├── Dockerfile                    # Python 3.11 + FastAPI + Sentence-BERT/ONNX backend image
├── pyproject.toml                # Python package metadata (v3.100.1), tooling & `essay-check` CLI
├── Makefile                      # Common setup, run, lint, typecheck & test shortcuts
├── src/integrity_checker/
│   ├── api/                      # FastAPI routers (auth, billing, essays, report, verdicts, teacher, admin)
│   ├── billing/                  # Plan quotas (Basic/Pro/Ultra), Stripe & VNPay HMAC-SHA512 verification
│   ├── database/                 # Local SQLite FTS5 scholarly store (`local_papers.db`)
│   ├── db/                       # SQLAlchemy 2.0 ORM (18 tables) & migrations `0001`–`0014`
│   ├── evaluation/               # Metrics, baselines (B0–B7), ablations & load benchmarks
│   ├── export/                   # JSON, CSV, PDF, DOCX, Auto-Healed DOCX & class ZIP exporters
│   ├── extraction/               # GROBID TEI-XML, PyMuPDF, DOCX, BibTeX/RIS & 12 citation style parsers
│   ├── linking/                  # Bidirectional in-text <-> bibliography CitationLinker (8 link statuses)
│   ├── logic/                    # NeuroSymbolicChecker, 68 symbolic rules, VNLegalVerifier, HybridMLScorer, PlattCalibrator, CISCalculator
│   ├── matching/                 # RapidFuzz, Sentence-BERT + Multilingual ONNX INT8, VI<->EN bridge, AuthorMatcher, VenueNormalizer
│   ├── pipeline/                 # End-to-end async IntegrityPipeline & SHA-256 report cache
│   ├── retrieval/                # 15+ federated scholarly/technical clients & SSRF-safe LinkValidator
│   └── worker.py                 # Background verification queue worker
├── web/                          # React 18 + TypeScript + Vite + Tailwind CSS SPA
├── scripts/                      # Local DB builders, 120K training/benchmark scripts & utilities
├── tests/                        # Backend unit & integration tests (2,548 default pytest checks)
└── docs/                         # Architecture specs, citation guides, benchmark reports & UI screenshots
```

---

## Testing & Verification

The test suite contains **3,371 default passing checks (3,380 total)**: `2,548` backend pytest checks (`2,557` total including live/optional suites), `638` frontend Vitest tests across 68 suites, and `185` Playwright E2E tests across 21 suites.

```bash
# Backend lint, typecheck, and test suite
.venv/bin/python -m ruff check src/ tests/ scripts/
.venv/bin/python -m mypy src/integrity_checker
.venv/bin/python -m pytest tests/ -q

# Frontend lint, typecheck, Vitest suite, and production build
cd web && npm run lint && npx tsc --noEmit && npx tsc -p tsconfig.e2e.json --noEmit && npx vitest run && npm run build

# Re-run the 120,000-sample Neuro-Symbolic benchmark
.venv/bin/python scripts/train_neuro_symbolic_model.py
```

---

## Documentation

- [`docs/README.md`](./docs/README.md) — Full documentation index (architecture, citation standards, reports, and UI screenshots in `docs/screenshots/`)
- [`CLAUDE.md`](./CLAUDE.md) — Developer and AI coding-assistant technical quick reference
- [`docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md`](./docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md) — 120K benchmark methodology, ablations, and statistical tests
- [`docs/architecture/TEACHER_SYSTEM.md`](./docs/architecture/TEACHER_SYSTEM.md) — RBAC, cohort management, and faculty verdict override workflow
- [`docs/architecture/format_development_guide.md`](./docs/architecture/format_development_guide.md) — Guide to adding new citation format patterns
- [`docs/reference/citation-styles.md`](./docs/reference/citation-styles.md) & [`docs/reference/tai_lieu_tham_khao_TDTU.md`](./docs/reference/tai_lieu_tham_khao_TDTU.md) — International citation styles and TDTU thesis formatting rules

---

## Contributors & License

Capstone Graduation Thesis — Faculty of Information Technology, Ton Duc Thang University (TDTU).

| Name | ID / Role | Contribution |
| :--- | :--- | :--- |
| Nguyễn Bảo Minh | `523H0054` | Co-Author — Neuro-symbolic pipeline, federated retrieval, full-stack engineering |
| Trần Gia Thành | `523H0096` | Co-Author — Citation extraction, ML calibration, benchmark evaluation, frontend IDE |
| ThS. Võ Thị Kim Anh | Advisor | Thesis Supervisor, Faculty of Information Technology, TDTU |

Licensed under the [MIT License](./LICENSE).
