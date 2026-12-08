# CITRA film v4 — demo environment (real pipeline, real UI)

This folder builds the curated demo data that the v4 keynote film captures from
the **real running CITRA app**. Nothing here fakes UI or verdicts: the thesis PDFs
are processed by the real pipeline (GROBID + free scholarly APIs), and the
verdicts in the demo DB are exactly what the pipeline produced.

| File | Purpose |
|---|---|
| `references.json` | 47 references: 45 real & verifiable, 1 year drift (#7), 1 fabricated (#23) |
| `build_demo_thesis.py` | Renders the TDTU thesis PDF (+ 2 classmate PDFs) with honest citation contexts |
| `seed_demo.py` | `init`: fresh demo DB via the app's own `init_db()` + `Repository`; `upload`: real `POST /api/essays` uploads |
| `verify_demo.py` | Asserts the story from the live API and prints the verdict table |
| `test_demo_data.py` | Shape tests for the reference list and the generated PDF |

## The story the data tells

- **Thesis:** *Transformer-based Automatic Essay Feedback* — Nguyễn Minh Anh, TDTU,
  14 pages, **47 references**, numeric `[n]` citations.
- **[23] Smith, J., & Nguyen, T. (2024)…** `https://doi.org/10.9999/jecai.2024.0317` — fabricated
  (DOI prefix `10.9999/` is unregistered; title exists nowhere). Real verdict:
  `suspected_hallucination` (`R-FABRICATED-DOI`).
- **[7] Devlin et al. (2021)** with the NAACL 2019 DOI — year drift. Real verdict:
  `metadata_error`, mismatched field `year`. (Citing BERT as *2018 arXiv* is a
  legitimate citation of the preprint and the pipeline correctly verifies it, so the
  drift uses 2021.)
- The other 45 references are real papers that resolve via Crossref / OpenAlex /
  arXiv / the local ACL corpus → `verified`.
- Classmates **Trần Linh** (19 refs) and **Phạm Huy** (21 refs) submitted to the same
  class, and both copied the same fabricated Smith & Nguyen reference → flagged in
  the teacher's class view.

## Demo identities (local demo DB only)

Written to `/Users/iannwendy/Desktop/DATN/citra-film-demo/demo_ids.json`.

| Role | Name | Login (email) | Password | Plan |
|---|---|---|---|---|
| Student | Nguyễn Minh Anh | `minhanh.nguyen@student.tdtu.edu.vn` | `MinhAnh#Thesis2026` | Pro |
| Student | Trần Linh | `linh.tran@student.tdtu.edu.vn` | `Classmate#Thesis2026` | Pro |
| Student | Phạm Huy | `huy.pham@student.tdtu.edu.vn` | `Classmate#Thesis2026` | Pro |
| Teacher | TS. Lê Hoàng Nam | `nam.lehoang@tdtu.edu.vn` | `LeHoangNam#TDTU2026` | Pro |

Class: **Đồ án Tốt nghiệp CNTT 2026** (all three students). Institution: Ton Duc Thang
University. Plan **Pro** is used because Basic caps at 30 citations / 15 pages and has
no deep inspector; Pro renders as `PRO · n / 50 checks` in the sidebar (no
`ULTRA` / `Unlimited`). There are no `admin` / `example.com` users in this DB (the
default demo-user seeding only runs for the main `data/app.db`).

## Demo directory layout

`/Users/iannwendy/Desktop/DATN/citra-film-demo/`

```
film_demo.db                     # the demo DB (never the owner's data/app.db)
thesis_2026_nguyen_minh_anh.pdf  # + thesis_2026_tran_linh.pdf, thesis_2026_pham_huy.pdf
demo_ids.json  seed_state.json
local_papers.db                  # private COPY of the main checkout's ACL corpus
uploads/                         # persisted uploads (<essay_id>.pdf) used by page previews
cache/                           # CACHE_DIR (GROBID TEI cache etc.)
logs/                            # API logs, verify_demo output
film_demo.golden.db              # backup of the verified run (+ uploads.golden.tgz)
```

If a capture session adds essays (e.g. a live upload for shots 7–8), restore the
verified state with the API stopped:

```zsh
cd /Users/iannwendy/Desktop/DATN/citra-film-demo
rm -f film_demo.db-wal film_demo.db-shm && cp film_demo.golden.db film_demo.db
rm -rf uploads/* && tar xzf uploads.golden.tgz
```

The worktree reaches the demo dir through two **gitignored, never-staged** symlinks
(the app hard-codes these paths relative to the project root):

```zsh
cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4
ln -s /Users/iannwendy/Desktop/DATN/citra-film-demo/local_papers.db data/local_papers.db
ln -s /Users/iannwendy/Desktop/DATN/citra-film-demo/uploads        data/essays/uploads
```

## Restart the stack for capture (Task 2)

**1. GROBID** (OrbStack provides Docker on this Mac; the existing compose container is reused):

```zsh
orbctl start            # or open -a OrbStack
docker start essay-check-grobid
curl -s http://localhost:8070/api/isalive   # -> true
```

**2. API against the demo DB** (cwd = worktree; `PYTHONPATH` forces the worktree's
code over the venv's editable install; paid Scholar fallbacks disabled):

```zsh
cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4
export $(grep -E '^(CONTACT_EMAIL|OPENALEX_API_KEY)=' /Users/iannwendy/Desktop/DATN/essay-integrity-checker/.env | xargs)
export PYTHONPATH=$PWD/src
export DATABASE_URL=sqlite:////Users/iannwendy/Desktop/DATN/citra-film-demo/film_demo.db
export SERPER_API_KEY= SERPAPI_API_KEY=
export CACHE_DIR=/Users/iannwendy/Desktop/DATN/citra-film-demo/cache
export APP_ENV=development
export JWT_SECRET=citra-film-demo-local-only-secret-2026
export FRONTEND_URL=http://localhost:5173
.venv/bin/uvicorn integrity_checker.api.main:app --host 127.0.0.1 --port 8000
```

(`CONTACT_EMAIL` / `OPENALEX_API_KEY` are only the free polite-pool settings; the
worktree has no `.env`, so no paid keys are loaded.)

**3. Web** (Vite proxies `/api` to `127.0.0.1:8000`):

```zsh
cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4/web
npm run dev        # http://localhost:5173
```

**4. Sanity check:**

```zsh
cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4
.venv/bin/python marketing/citra-promo/capture/demo/verify_demo.py   # exit 0 = story intact
```

The report for the student is at `/verification/report/<essay_id>` and the class at
`/teacher/classes/<class_id>` (ids in `demo_ids.json`).

## Rebuilding from scratch (only if the data must change)

```zsh
cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4
.venv/bin/pytest marketing/citra-promo/capture/demo/test_demo_data.py -v
.venv/bin/python marketing/citra-promo/capture/demo/seed_demo.py init --force   # wipes film_demo.db + uploads/
# start GROBID + API as above, then:
.venv/bin/python marketing/citra-promo/capture/demo/seed_demo.py upload
.venv/bin/python marketing/citra-promo/capture/demo/verify_demo.py
```

Never edit verdicts in the DB. If a verdict does not match the story, change
`references.json` (swap the reference) and rebuild.
