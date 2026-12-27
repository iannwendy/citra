<h1 align="center">
  <a href="https://citra.io.vn/#film">
    <img src="./web/public/media/citra-film-v2/poster-1280.jpg" alt="CITRA — Explainable citation verification" width="100%">
  </a>
</h1>

<p align="center">
  <strong>Trace each citation back to its source.</strong><br>
  CITRA checks English and Vietnamese manuscripts and suggests citation fixes.
</p>

<p align="center">
  <a href="https://citra.io.vn/sandbox"><strong>Try a citation</strong></a> &nbsp;·&nbsp;
  <a href="https://citra.io.vn/#film">90-second demo</a> &nbsp;·&nbsp;
  <a href="#quickstart">Quickstart</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#evaluation">Evaluation</a> &nbsp;·&nbsp;
  <a href="./docs/README.md">Docs</a>
</p>

<p align="center">
  <a href="https://github.com/iannwendy/citra/actions/workflows/ci-cd.yml"><img alt="CI on main" src="https://img.shields.io/github/actions/workflow/status/iannwendy/citra/ci-cd.yml?branch=main&amp;label=CI&amp;labelColor=172f4a"></a>
  <a href="./pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-17618a?labelColor=172f4a"></a>
  <a href="./web/package.json"><img alt="React with TypeScript" src="https://img.shields.io/badge/React-TypeScript-17618a?labelColor=172f4a"></a>
  <a href="./LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/MIT-17618a"></a>
</p>

## A real paper with the wrong year

All 47 citations in the demo manuscript have [bibliography entries](./marketing/citra-promo/capture/demo/references.json). **Two still need review.** Reference [7] lists the BERT paper as a 2021 publication, but its DOI points to the 2019 paper. For reference [23], the search turns up no matching record.

<picture>
  <source media="(max-width: 600px)" srcset="./marketing/citra-promo/v5/captures/fix-detail.png">
  <img src="./marketing/citra-promo/v5/captures/fix.png" alt="CITRA compares reference 7 with OpenAlex and suggests a corrected APA entry for Devlin et al. (2019)." width="100%">
</picture>

**Try it without an account.** Paste this reference into the [guest sandbox](https://citra.io.vn/sandbox) and select **Check Citations Now**.

```text
Devlin, J., Chang, M., Lee, K., & Toutanova, K. (2021). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT. https://doi.org/10.18653/v1/N19-1423
```

Look for **Details Mismatch** and the suggested change **2021 → 2019**. Correct the year and check again. With the same source record available, CITRA now returns **Verified**.

<details>
<summary><strong>What happened to reference [23]?</strong></summary>

The manuscript cites Smith &amp; Nguyen (2024). The in-text citation links to a bibliography entry, but the lookup finds no supporting record. The reviewer can follow the search, check the DOI and ask the author for the original source.

<p align="center">
  <img src="./marketing/citra-promo/v5/captures/trace.png" alt="Verification trace for reference 23 showing the linked citation, OpenAlex search, comparison and manual review recommendation" width="580">
</p>

</details>

## Inside a report

- **Check the bibliography in both directions.** The [consistency check](./docs/screenshots/08-consistency-check.png) flags citations with missing or ambiguous references, duplicate entries and uncited works.
- **Inspect the evidence.** Compare authors, titles, years and identifiers [side by side](./docs/screenshots/06-reference-inspector.png). When an abstract is available, CITRA can surface a relevant sentence, even for a Vietnamese passage citing an English paper.
- **Review a correction.** Copy a [reformatted reference](./docs/screenshots/17-auto-remediation-bibtex.png) or export a revised DOCX with a change log. Report formats include JSON, CSV, PDF and DOCX, depending on the [account plan](./src/integrity_checker/billing/plans.py).
- **Compare submissions.** Instructors can [review recurring references across a class](./docs/architecture/TEACHER_SYSTEM.md), override individual findings and export a gradebook.

[![A citation and its verification steps in the evidence graph](./docs/screenshots/18-citation-evidence-graph.png)](./docs/screenshots/18-citation-evidence-graph.png)

> **A verified reference confirms a bibliographic match.** Reviewers still need to read the source to judge whether it supports the claim. Decisions about academic misconduct remain with instructors and reviewers.

## Quickstart

Install Git and Docker with Compose. The first build downloads GROBID, CPU PyTorch and the sentence encoders.

```bash
git clone --depth 1 https://github.com/iannwendy/citra.git
cd citra
cp .env.example .env
docker compose up -d --build
```

Try the [local sandbox](http://localhost:5173/sandbox) once the web server is ready. To check a whole manuscript, sign in to the [workspace](http://localhost:5173) with a demo account below. CITRA accepts PDF, DOCX, BibTeX and RIS files.

[API health](http://localhost:8000/api/health) · [Interactive API docs](http://localhost:8000/docs) · [GROBID health](http://localhost:8070/api/isalive) · [Compose services](./docker-compose.yml)

<details>
<summary><strong>Local demo accounts</strong></summary>

The [development environment](./.env.example) sets `DEMO_USERS_ENABLED=true`. The API [seeds these accounts](./src/integrity_checker/db/session.py) on startup.

| Email | Password |
| --- | --- |
| `user@example.com` | `user123` |
| `teacher@example.com` | `teacher123` |
| `admin@example.com` | `admin123` |

Keep these credentials local. For a new institutional deployment, use a fresh database, set `DEMO_USERS_ENABLED=false`, replace the example secrets and review the [production configuration](./docker-compose.prod.yml). FastAPI disables `/docs` when `APP_ENV=production`.

</details>

<details>
<summary><strong>Startup checks and data access</strong></summary>

Use `docker compose ps` to see which services are running and `docker compose logs -f api web grobid` to follow startup. Stop the stack with `docker compose down`.

The API mounts `./data` for uploads, SQLite databases and caches. Live verification can send reference metadata to external services and visit cited URLs. For a trial run, use a [generated sample](./scripts/gen_sample_essays.py) before working with confidential manuscripts.

</details>

### Check a reference through the API

The [guest endpoint](./src/integrity_checker/api/routes/essays.py) accepts up to three references and 1,500 characters per request. It requires no token.

```bash
curl -sS http://localhost:8000/api/essays/sandbox/public-verify \
  -H 'Content-Type: application/json' \
  -d '{
    "lang": "en",
    "references_text": "Devlin, J., Chang, M., Lee, K., & Toutanova, K. (2021). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT. https://doi.org/10.18653/v1/N19-1423"
  }'
```

When CITRA finds the BERT paper, `results[0]` includes the cited year and the year from the source record.

```json
{
  "label": "metadata_error",
  "cited_year": "2021",
  "matched_source": { "year": "2019" },
  "mismatched_fields": ["year"],
  "mapping_status": "not_applicable"
}
```

A pasted reference has no manuscript to link against, so `mapping_status` is `not_applicable`. Inspect `triggered_rules` and `reasoning` to see how CITRA reached its verdict.

<details>
<summary><strong>Authenticated manuscript workflow</strong></summary>

Send `username` and `password` as JSON to [`POST /api/auth/login`](./src/integrity_checker/api/routes/auth.py). Use the returned `token` in the `Authorization: Bearer <token>` header.

1. Upload the manuscript to `POST /api/essays` as the multipart field `file`.
2. Stream progress from `GET /api/essays/{id}/events` using server-sent events.
3. Fetch `GET /api/essays/{id}/report` as JSON or append `?format=pdf`, `?format=docx` or `?format=csv`.
4. Request a corrected Word document from `GET /api/essays/{id}/export-healed-docx`.

Authorized instructors and administrators can review a finding through `POST /api/essays/{id}/verdicts/{verdict_id}/override`. CITRA records the decision and recalculates the score.

[Report exports](./src/integrity_checker/api/routes/report.py) · [Verdict overrides](./src/integrity_checker/api/routes/verdicts.py) · [Classrooms](./src/integrity_checker/api/routes/teacher.py) · [Audit log](./src/integrity_checker/api/routes/audit.py)

</details>

## Architecture

CITRA runs two checks. **Citation linking** maps an in-text citation to a bibliography entry. **Source verification** compares that entry with independent records. A standalone bibliography only needs the second check.

[![CITRA architecture from parsing and linking through retrieval, matching, symbolic verification, scoring and reporting](./FinalReport_TDTU/picture/figures/fig4_1_architecture.png)](./FinalReport_TDTU/picture/figures/fig4_1_architecture.png)

The [neuro-symbolic checker](./src/integrity_checker/logic/neuro_symbolic_checker.py) uses Sentence-BERT to compare meaning and [69 symbolic rules](./src/integrity_checker/logic/rules.py) to select a verdict. A 16-feature logistic model and [Platt scaling](./src/integrity_checker/logic/calibration.py) calibrate confidence. The pipeline requires no LLM judge.

<details>
<summary><strong>Follow a reference through the code</strong></summary>

| Stage | Implementation |
| --- | --- |
| [Extract](./src/integrity_checker/extraction/) | GROBID and PyMuPDF recover text from PDFs. Dedicated parsers handle DOCX, BibTeX and RIS. [Style patterns](./src/integrity_checker/extraction/patterns/) cover 11 international styles and Vietnamese legal references. |
| [Link](./src/integrity_checker/linking/citation_linker.py) | The linker checks both directions and records [8 link statuses](./src/integrity_checker/linking/statuses.py) independently of the source verdict. |
| [Retrieve](./src/integrity_checker/retrieval/retrieval_orchestrator.py) | The orchestrator searches an optional SQLite FTS5 index and routes requests across 15+ services including Crossref, OpenAlex, DataCite, DBLP and arXiv. |
| [Compare](./src/integrity_checker/matching/) | RapidFuzz and sentence embeddings capture lexical and semantic similarity. The [Vietnamese–English bridge](./src/integrity_checker/matching/vn_en_academic_bridge.py) aligns bilingual terminology. |
| [Report](./src/integrity_checker/pipeline/integrity_pipeline.py) | [FastAPI](./src/integrity_checker/api/main.py) streams progress to the [React and TypeScript workspace](./web/src/). Each finding includes the reasoning behind it. |

</details>

<details>
<summary><strong>Five source verdicts and the Citation Integrity Score</strong></summary>

| API label | Review action |
| --- | --- |
| `verified` | Check the original passage before relying on the claim. |
| `metadata_error` | Inspect conflicting fields and review the suggested correction. |
| `resource` | Review the URL, standard or other resource in its own context. |
| `suspected_hallucination` | Inspect the search trace and request the original source. |
| `unresolved` | Retry later or search manually when evidence is insufficient or a registry is unavailable. |

The [Citation Integrity Score](./src/integrity_checker/logic/cis.py) summarizes a document on a 0–100 scale. Its default weights are 35% verified references, 25% metadata accuracy, 25% in-text consistency, 10% formatting consistency and 5% identifier validity. It measures citation quality only.

</details>

## Evaluation

**Why allow an `unresolved` verdict?** In a [500-reference study](./docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md), forcing a decision on uncertain cases produced 53 false flags for suspected fabrication. Allowing CITRA to abstain reduced that count to **4**. In a separate blind audit, false flags fell from **8 to 0**.

| Study | N | Acc. | Macro-F1 |
| --- | ---: | ---: | ---: |
| [Blind audit](./data/essays/end_to_end_live_100_final_blind.json) | 100 | **94.00%** | 0.9354 |
| [Live retrieval](./data/essays/end_to_end_live_500_benchmark.json) | 500 | **98.00%** | 0.9730 |
| [Controlled](./data/models/neuro_symbolic_benchmark_report.json) | 18,000 | **99.67%** | 0.9965 |
| [B5 baseline](./data/models/neuro_symbolic_benchmark_report.json) | 18,000 | 97.70% | 0.9763 |

The **live studies** measure five-class accuracy and macro-F1 on raw references. The 500-reference result comes from the final development round. The team ran the separate 100-reference audit once, after freezing the code. Registry coverage and availability can change the results of a new run.

The **controlled study** compares CITRA with a logistic regression baseline (B5) on the same four-label test set. The team split 120,000 papers by ID and normalized title before introducing errors. ACL Anthology supplied 98.42% of the source collection, which limits how well these results generalize to other fields.

<details>
<summary><strong>Calibration, stress tests and document extraction</strong></summary>

[![Controlled test split of 18,000 references. Neuro-symbolic accuracy 99.67%, expected calibration error 0.0405.](https://img.shields.io/badge/18k_test-99.67%25_Neuro--Symbolic_%C2%B7_0.0405_ECE-145678?style=flat)](./data/models/neuro_symbolic_benchmark_report.json)

- **Confidence calibration.** The team fitted Platt scaling on 18,000 validation examples (`a = 1.891263`, `b = 1.138599`). On the held-out split, expected calibration error fell from 0.2477 to **0.0405** and the Brier score fell from 0.0843 to **0.0067**.
- **Stress tests.** Across 2,400 constructed cases, CITRA reached **99.96%** accuracy and B5 reached **57.33%**. The Vietnamese legal subset reused 10 templates 40 times each. CITRA scored 100% and B5 scored 45.00% on that subset.
- **Offline reference checks.** The published [gold set](./data/essays/end_to_end_gold_benchmark.json) recorded 120/120 correct (ECE 0.0831, Brier 0.0202). The [adversarial set](./data/essays/adversarial_ground_truth.json) recorded 15/15 (ECE 0.0827, Brier 0.0134).
- **PDF extraction.** With GROBID disabled, PyMuPDF located the bibliography in **309 of 310 PDFs**. This measures section detection, a separate task from verifying individual references.
- **Score stability.** Varying the weights across 20 settings for 300 manuscripts yielded a mean Spearman rank correlation of **0.9987**.

</details>

[Thesis in English](./FinalReport_Releases/CITRA_Thesis_EN.pdf) · [Khóa luận tiếng Việt](./FinalReport_Releases/CITRA_Thesis_VN.pdf) · [Benchmark methodology](./docs/reports/BENCHMARK_120K_NEURO_SYMBOLIC_REPORT.md) · [Ablations](./data/models/core_pillar_ablation_report.json) · [Model weights](./data/models/neuro_symbolic_weights.json)

## Development

For native development, use Python 3.11+, Node.js 20, Make and Docker Compose. If you already started the full stack, run `docker compose down` first to free the API and web ports. From the repository root, prepare the Python environment, start GROBID and generate the sample PDFs.

```bash
make setup
docker compose up -d grobid
make sample
```

`make setup` creates `.venv`, installs CPU PyTorch and the development dependencies, and sets the repository’s Git hooks path to `.githooks`. Run `make api` and `make web` in separate terminals. For a CLI-only run, use the generated mixed-reference manuscript.

```bash
.venv/bin/essay-check data/essays/essay_02_mixed.pdf --output report.json
```

<details>
<summary><strong>Run the tests and offline evaluation</strong></summary>

```bash
make lint typecheck
make test
(cd web && npm ci && npm run lint && npm test && npm run build)
.venv/bin/python scripts/evaluation/run_ground_truth_evaluation.py --mode offline --no-local-db
```

The offline runner uses fixture responses for scholarly services. The first run may download model files. Inspect predictions, metrics and errors in `data/cache/evaluation/`. Local index contents and available encoders can affect confidence scores.

The [v3.100.1 thesis evaluation](./FinalReport_Releases/CITRA_Thesis_EN.pdf) documents 2,754 default pytest checks, 757 Vitest tests and 185 Playwright scenarios. See the [CI workflow](./.github/workflows/ci-cd.yml) for the checks that run on each pull request to `main` or `develop`.

</details>

<details>
<summary><strong>Build the optional ACL Anthology index</strong></summary>

```bash
.venv/bin/python scripts/build_local_db.py --acl-bibtex
.venv/bin/python scripts/build_local_db.py --stats
```

This downloads ACL Anthology BibTeX and builds `data/local_papers.db`. The original research database is excluded from Git. A fresh import can differ from the [published corpus](./data/models/neuro_symbolic_dataset_summary.json). See the [training script](./scripts/train_neuro_symbolic_model.py) for sampling, feature extraction and evaluation.

</details>

### Contributor resources

[Add a citation style](./docs/architecture/format_development_guide.md) · [Implement a retrieval client](./src/integrity_checker/retrieval/base.py) · [Inspect the evidence graph](./web/src/components/CitationGraph/) · [Test a guest request](./tests/test_public_guest_sandbox.py)

## Authors

CITRA is a graduation thesis at the **Faculty of Information Technology, Ton Duc Thang University**, Vietnam.

| Contributor | Work |
| --- | --- |
| **Nguyễn Bảo Minh** · `523H0054` | Extraction, bidirectional linking, federated retrieval and SSRF protection, pipeline and data models, exports, DOCX repair, Docker and GROBID on Google Compute Engine |
| **Trần Gia Thành** · `523H0096` | Bilingual matching, symbolic rules, logistic regression, Platt calibration, citation scoring, FastAPI, database, billing, OWASP hardening, React workspace and B6/B7 evaluations |
| **ThS. Võ Thị Kim Anh** | Thesis supervisor, Faculty of Information Technology |

<p align="center">
  <a href="https://citra.io.vn">CITRA</a> &nbsp;·&nbsp;
  <a href="https://github.com/iannwendy/citra/blob/main/pyproject.toml">Essay Integrity Checker v3.100.2</a> &nbsp;·&nbsp;
  <a href="./LICENSE">MIT License</a>
</p>
