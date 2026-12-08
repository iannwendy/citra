# CITRA Film v4 — "Looks Real." Keynote on Real UI · Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the rejected v3.2 film with a 90 s Apple-keynote product film built from real CITRA UI captures, cut to the owner-approved Pixabay track, delivered through the existing `web/public/media/citra-film-v2/` files.

**Architecture:** A curated demo dataset runs through the real CITRA stack (main checkout code, isolated demo DB); Playwright captures DPR-2 stills and frame sequences of real screens; a beat grid from the approved track drives an 18-shot Remotion timeline composed from a small set of keynote primitives (Night/Day stage, floating 3D window with camera, kinetic type, counter); existing `audit_film.py` + a new director gate verify the draft before the 1440p120 master and web encode.

**Tech Stack:** Remotion 4 (React 18, TS), Playwright 1.62 Chromium, Python 3.11 venv (numpy, scipy, Pillow, reportlab/fpdf if present), ffmpeg/ffprobe, FastAPI + Vite (existing CITRA app), Node test runner, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-30-citra-film-v4-keynote-real-ui-design.md` (approved 2026-11-30).

## Global Constraints

- Worktree: `/Users/iannwendy/Desktop/DATN/essay-integrity-checker-film-v4`, branch `feat/citra-film-v4-keynote`. `.venv`, `marketing/citra-promo/node_modules`, `web/node_modules` are symlinks — never stage them.
- Commit prefixes **only** `chore(...)`, `test(...)`, `docs(...)`, `style(...)` (post-commit hook bumps version + rewrites thesis `.tex` on `feat`/`fix`). Explicit `git add <paths>` only.
- Never touch `/Users/iannwendy/Desktop/DATN/essay-integrity-checker` working-tree files except running the app from it read-only; never use or modify its `data/app.db`.
- Demo environment lives outside both repos: `/Users/iannwendy/Desktop/DATN/citra-film-demo/` (DB, demo PDFs, uploads, logs).
- Every UI pixel in the film comes from the real app. Allowed: crop, mask dev-only sidebar footer by crop, blur/vignette. Forbidden: editing UI text, drawing UI elements.
- Forbidden on-screen strings: `race.pdf`, `Administrator`, `admin@example.com`, `ULTRA`, `Unlimited`, `Credit Refunded`, `Failed`, `example.com`, any email address, `localhost`.
- On-screen type: English, Sentient, ≤ 6 words per beat, ≥ 96 px (numbers ≥ 220 px) at 1920×1080. Key UI focus text ≥ 40 px after camera scale.
- Stats copy exactly (spec §4): `120,000` / *citations benchmarked*; `99.67%` / *accuracy on 18,000 held-out citations*; `0` / meaning "zero genuine citations falsely flagged as fabricated (6,480 tested)".
- `CitraPromo` = 1920×1080 @ 120 fps, 10,800 frames; master rendered at 2560×1440. `CitraPoster` 1 frame; `CitraTeaser` 120 frames @ 30 fps, seamless loop.
- Music: `Infographic Technology` — The_Mountain, Pixabay #167600, edited to exactly 90.000 s, −14 ±1 LUFS, true peak ≤ −1.0 dBTP. Paid scholarly fallbacks disabled in demo env (`SERPER_API_KEY=`, `SERPAPI_API_KEY=`).
- Night stage `#0D0D0B` with faint grain (never pure black); Day stage `#F3F1EC`; accents vermilion `#C8372D`, green `#1F6B4E`, type ivory `#F4F1EA`.
- Large binaries (frame sequences, music source, renders) are gitignored; scripts, manifests, timeline and tests are committed.

## Review Focus

1. **Real pipeline does not flag the fabricated reference** (or flags a genuine one) → demo verification script must fail loudly, not capture a misleading report. Pinned in Task 1 (`verify_demo.py` asserts exact verdicts).
2. **Dev artifacts leak into captures** (sidebar user block, plan badge, other essays in lists) → capture script scans visible DOM text for forbidden strings and aborts. Pinned in Task 2.
3. **Beat-snapped cuts drift off the 90.0 s total / overlap** → timeline test asserts contiguity, total 90.0 s, every cut within ±0.25 s of a beat. Pinned in Task 4.
4. **Camera push-ins on DPR-2 captures go soft at 1440p** → primitive caps effective scale so source px ≥ output px. Pinned in Task 4 (`maxCrispScale` test).
5. **Trailing hold / audio tail mismatch on the master** (silence or cut-off music at 90 s) → music edit test asserts fade ending in last 2 s and RMS of final 100 ms < −50 dBFS; `audit_film.py` G0/G3 on master. Pinned in Tasks 3 and 8.

---

### Task 1: Demo environment, demo thesis & real pipeline run

**Files:**
- Create: `marketing/citra-promo/capture/demo/build_demo_thesis.py`
- Create: `marketing/citra-promo/capture/demo/references.json`
- Create: `marketing/citra-promo/capture/demo/seed_demo.py`
- Create: `marketing/citra-promo/capture/demo/verify_demo.py`
- Create: `marketing/citra-promo/capture/demo/README.md`
- Test: `marketing/citra-promo/capture/demo/test_demo_data.py`

**Interfaces:**
- Produces: `/Users/iannwendy/Desktop/DATN/citra-film-demo/film_demo.db`; `/Users/iannwendy/Desktop/DATN/citra-film-demo/thesis_2026_nguyen_minh_anh.pdf` (+ 2 classmate PDFs); `/Users/iannwendy/Desktop/DATN/citra-film-demo/demo_ids.json` = `{"student_email","student_password","teacher_email","teacher_password","essay_id","class_id","fabricated_ref_index":23,"drift_ref_index":<int>}`.
- `references.json`: list of 47 objects `{index, kind: "verified"|"drift"|"fabricated", apa: str}`; exactly one `fabricated` at index 23 (`Smith, J., & Nguyen, T. (2024)…`, DOI prefix `10.9999/`), exactly one `drift` (Devlin et al. cited as 2018 arXiv, real 2019 NAACL).

- [ ] **Step 1: Write failing test `test_demo_data.py`**
  - `test_reference_list_shape`: 47 entries, indices 1..47, exactly one `fabricated` with index 23 and `"10.9999/"` in apa, exactly one `drift` containing `"Devlin"` and `"2018"`.
  - `test_pdf_contains_references`: build PDF to a tmp path, extract text with PyMuPDF (`fitz`), assert `"References"` present and `"[23]"` + `"10.9999/"` present, page count between 8 and 30.
- [ ] **Step 2:** Run `../../../.venv/bin/pytest marketing/citra-promo/capture/demo/test_demo_data.py -v` from worktree root → FAIL (modules missing).
- [ ] **Step 3: Implement `references.json` + `build_demo_thesis.py`** — `build(out_path: Path, refs: list[dict], author: str, title: str) -> Path`. Realistic undergraduate thesis (TDTU, CS, topic "Transformer-based Automatic Essay Feedback"), ~10–14 pages of plausible body text citing refs with `[n]`, then a References section in IEEE style. Verified refs must be real papers resolvable via Crossref/OpenAlex/arXiv or the local ACL corpus (prefer well-known ACL/NeurIPS papers with DOIs). Use whatever PDF lib the venv has (check `fitz` insert_text / reportlab); no new heavy deps.
- [ ] **Step 4:** Run the test → PASS.
- [ ] **Step 5: Implement `seed_demo.py`** — creates demo dir, fresh DB via the app's own init/migrations with `DATABASE_URL=sqlite:////Users/iannwendy/Desktop/DATN/citra-film-demo/film_demo.db`, creates student *Nguyễn Minh Anh* (`minhanh.nguyen@student.tdtu.edu.vn`), two classmates (*Trần Linh*, *Phạm Huy*), teacher *TS. Lê Hoàng Nam*, class *Đồ án Tốt nghiệp CNTT 2026* with all 3 students; uses the app's own models/services (read `src/integrity_checker` for user/class creation helpers) — no raw SQL for business tables unless no helper exists. Plan tier: the most neutral non-dev plan that shows no "ULTRA/Unlimited" badge.
- [ ] **Step 6: Run the real pipeline.** Start API from the **main checkout code** with demo env: `DATABASE_URL=… SERPER_API_KEY= SERPAPI_API_KEY= …/.venv/bin/uvicorn integrity_checker.api.main:app --port 8000` (cwd = main checkout; uploads/cache paths pointed into the demo dir via env/config if supported). Start GROBID if possible (`open -a Docker`, then `docker compose up -d grobid` from main checkout); if Docker cannot start, use the configured non-GROBID parser and note it. Upload the 3 PDFs through the real API as each student, submitting to the class.
- [ ] **Step 7: Implement `verify_demo.py`** — queries the API for `essay_id`, exits non-zero unless: ref 23 verdict label is hallucination/fabricated class; drift ref has a metadata/year issue; ≥ 40 of the remaining refs are verified; classmates' submissions also contain ref 23 flagged. Prints a table. If it fails, adjust `references.json` (swap unverifiable refs) and rerun Steps 3–7 — never edit DB verdicts.
- [ ] **Step 8:** Run `verify_demo.py` → exit 0; write `demo_ids.json`; document exact start commands in `capture/demo/README.md`.
- [ ] **Step 9: Commit** `chore(citra-promo): add curated demo thesis and real-pipeline demo environment for film v4` (stage the 6 files above only).

### Task 2: Real-UI capture

**Files:**
- Create: `marketing/citra-promo/capture/capture_v4.mjs`
- Create: `marketing/citra-promo/capture/forbidden.mjs`
- Create: `marketing/citra-promo/capture/capture_v4.test.mjs`
- Modify: `marketing/citra-promo/.gitignore` (add `public/v4/`)
- Output (gitignored): `marketing/citra-promo/public/v4/<shotId>/…` + committed `marketing/citra-promo/src/v4/captures.json`

**Interfaces:**
- Consumes: `demo_ids.json` (Task 1), running stack on `localhost:8000` / `localhost:5173`.
- Produces: `src/v4/captures.json` = `{ [captureId]: { kind: "still"|"sequence", path: string /* relative to public/ */, frames?: number, fps?: number, width: number, height: number, focus: Record<string, {x:number,y:number,w:number,h:number}> } }` (coordinates in source pixels; `focus` rects mark what the camera pushes into, e.g. `ref23Card`, `verdictBadge`, `scoreRing`, `libraryList`, `dropZone`, `fixDiff`, `flaggedRow`). Capture IDs: `pdfRefPage`, `upload`, `uploadDrop`, `processing`, `reportOverview`, `reportIssues`, `ref23Detail`, `logicTrace`, `fixFormat`, `teacherClass`, `quickCheck`.
- `forbidden.mjs` exports `findForbidden(text: string): string[]` using the Global Constraints list.

- [ ] **Step 1: Write failing `capture_v4.test.mjs`** (node:test): `findForbidden("Administrator ULTRA")` → `["Administrator","ULTRA"]`; `findForbidden("Nguyễn Minh Anh · thesis_2026_nguyen_minh_anh.pdf")` → `[]`; `findForbidden("mail me at a@b.com")` includes an email match.
- [ ] **Step 2:** `node --test capture/capture_v4.test.mjs` → FAIL.
- [ ] **Step 3: Implement `forbidden.mjs`**; run test → PASS.
- [ ] **Step 4: Implement `capture_v4.mjs`** — Chromium, viewport 1440×900, `deviceScaleFactor: 2`, `locale: 'en-US'`, light theme, i18n `en`. Before every capture: read `document.body.innerText` of the visible viewport region, call `findForbidden`; abort with the offending strings if non-empty (crop the sidebar footer region out first if it is the only source — record the crop in `captures.json`). Sequences (upload drag, processing live ticking, score ring, panel open, fix modal) captured via CDP `Page.startScreencast` (`format: 'png'`, `everyNthFrame: 1`) or timed `page.screenshot` loop at ≥ 30 fps equivalent; store as `public/v4/<id>/f%04d.png`. `pdfRefPage`: render the demo PDF's References page with PyMuPDF at 300 dpi to `public/v4/pdfRefPage/page.png` (record `ref23` focus rect from text search).
- [ ] **Step 5:** Run capture; write `src/v4/captures.json`; verify every `path` exists and each still ≥ 2880 px wide.
- [ ] **Step 6:** Build a review grid (`ffmpeg … xstack`) of first/last frame of every capture to `out/v4-captures-grid.jpg` and visually confirm zero dev artifacts and correct story states (ref 23 flagged, drift repaired in fix view, teacher row flagged).
- [ ] **Step 7: Commit** `chore(citra-promo): capture real CITRA UI stills and sequences for film v4` (capture scripts, test, `.gitignore`, `src/v4/captures.json`).

### Task 3: Music edit to 90.0 s + beat grid

**Files:**
- Create: `marketing/citra-promo/audio/edit_music_v4.py`
- Create: `marketing/citra-promo/audio/test_edit_music_v4.py`
- Output: `public/audio/music_v4.wav` (gitignored), committed `src/v4/beatgrid.json`
- Source: download `https://cdn.pixabay.com/download/audio/2023/09/21/audio_d63a7ae107.mp3?filename=the_mountain-infographic-technology-167600.mp3` to `audio/source/infographic_technology_167600.mp3` (gitignore `audio/source/`).

**Interfaces:**
- Produces: `src/v4/beatgrid.json` = `{ bpm: number, beats: number[] /* seconds in edited 90 s file */, bars: number[], sections: { intro: [s,e], build: [s,e], drop: number, breakdown: [s,e], lift: [s,e], outro: [s,e] } }`; `public/audio/music_v4.wav` 48 kHz stereo 24-bit, exactly 4,320,000 samples.

- [ ] **Step 1: Write failing tests:** `test_duration_exact` (4,320,000 samples @ 48 kHz); `test_loudness` (ffmpeg ebur128 I in [−15, −13], true peak ≤ −1.0); `test_natural_ending` (RMS of last 100 ms < −50 dBFS and RMS 88–89 s > RMS 89.9–90 s); `test_beatgrid_shape` (beats strictly increasing, within [0, 90], median spacing matches 60/bpm ±3%, `drop` within [30, 40] s so it can land on shot 9 at ~34 s).
- [ ] **Step 2:** `.venv/bin/pytest marketing/citra-promo/audio/test_edit_music_v4.py -v` → FAIL.
- [ ] **Step 3: Implement `edit_music_v4.py`** — decode with ffmpeg to float; estimate BPM/beat phase via onset-strength autocorrelation (numpy/scipy); cut 98.04 s → 90.000 s by removing whole bars from the sustain section (`0:32–1:08` in source) with ≤ 30 ms equal-power crossfades at bar boundaries, keeping the source's natural resolve as the ending; place the first big peak (~0:20–0:32 source build) so `drop` lands in [30, 40] s of the edit (if the source build peaks earlier, prepend/extend the quiet intro by repeating intro bars); normalize to −14 LUFS with a true-peak-safe limiter; write wav + beatgrid.
- [ ] **Step 4:** Run tests → PASS. Listen-check proxy: print section timestamps.
- [ ] **Step 4b: Sound design assets** — `public/audio/sfx_click.wav` (soft UI click, ≤ 40 ms, −30 dBFS peak) and `public/audio/sfx_low_hit.wav` (one low sub hit, ≤ 1.2 s decay); short synthesized transients are acceptable for SFX (not music). Task 5 mounts them on real clicks (shots 7, 9) and on "never published" (shot 4).
- [ ] **Step 5: Commit** `chore(citra-promo): edit approved Pixabay track to 90s and derive beat grid for film v4`.

### Task 4: Keynote primitives + beat-snapped v4 timeline

**Files:**
- Create: `marketing/citra-promo/src/v4/timeline.v4.json`
- Create: `marketing/citra-promo/src/v4/primitives/Stage.tsx`
- Create: `marketing/citra-promo/src/v4/primitives/FloatingWindow.tsx`
- Create: `marketing/citra-promo/src/v4/primitives/KineticType.tsx`
- Create: `marketing/citra-promo/src/v4/primitives/Counter.tsx`
- Create: `marketing/citra-promo/src/v4/primitives/FrameSequence.tsx`
- Create: `marketing/citra-promo/src/v4/camera.ts`
- Create: `marketing/citra-promo/src/v4/copy.ts`
- Test: `marketing/citra-promo/src/__tests__/v4-timeline.test.ts`, `marketing/citra-promo/src/__tests__/v4-camera.test.ts`

**Interfaces:**
- Consumes: `src/v4/beatgrid.json`, `src/v4/captures.json`, `data/models/neuro_symbolic_benchmark_report.json` (read in test via `../../../../data/models/…`).
- Produces:
  - `timeline.v4.json` = `{ fps: 120, durationSec: 90, shots: Array<{ id: number /*1..18*/, act: 1|2|3, start: number, end: number, stage: "night"|"day", capture?: string, type?: string[] }> }` matching spec §4 shot list.
  - `copy.ts`: `export const COPY: Record<number, string[]>` (on-screen type per shot id, exact spec strings) and `export const STATS = { benchmark: 120000, accuracy: '99.67%', heldOut: 18000, verifiedTested: 6480, falseHallucinationFlags: 0 }`.
  - `camera.ts`: `type CameraKey = { t: number; focus: string | 'full'; scale: number; rotX?: number; rotY?: number; x?: number; y?: number }`; `cameraAt(keys: CameraKey[], t: number, ease?: (u:number)=>number): Required<Omit<CameraKey,'focus'|'t'>> & { focus: string | 'full' }`; `maxCrispScale(sourceW: number, outW: number, windowFrac: number): number` = `sourceW / (outW * windowFrac)`.
  - `<Stage variant="night"|"day" grain?: number>`; `<FloatingWindow capture={id} keys={CameraKey[]} tSec={number} widthFrac={number} />` (rounded 14 px, layered soft shadow, perspective 1800 px; resolves `focus` rects from `captures.json` and centers them); `<KineticType lines={string[]} tSec start emphasis?: {word:string,color:string} />` (word-by-word reveal on beats, Sentient); `<Counter value={number|string} label={string} tSec start lockAt={number} />`; `<FrameSequence capture={id} tSec start playbackRate?={number} />` (maps time to `f%04d.png` via `staticFile`, holds last frame).
- [ ] **Step 1: Write failing `v4-timeline.test.ts`:** 18 shots, ids 1..18 in order, contiguous (`shots[i].end === shots[i+1].start`), first start 0, last end 90; every internal cut within 0.25 s of a `beatgrid.beats` entry; act boundaries within 0.25 s of a `bars` entry; shot 9 start within 0.25 s of `sections.drop`; every `COPY` line ≤ 6 words; `STATS` equal report values (`dataset_summary.total_samples === 120000`, `round(accuracy*10000)/100 === 99.67`, verified support 6480, hallucination predictions among verified = 0); no two consecutive day shots with identical capture; shot 18 `end - lastMotion ≥ 1.2` is asserted later in Task 6.
- [ ] **Step 2: Write failing `v4-camera.test.ts`:** `cameraAt` returns first key before start, last key after end, monotonic interpolation between; `maxCrispScale(2880, 2560, 0.8) ≈ 1.406`; asserting `FloatingWindow`'s exported `clampScale(scale, max)` never exceeds max.
- [ ] **Step 3:** `npm test` → FAIL.
- [ ] **Step 4: Implement** `copy.ts`, `camera.ts`, primitives, and `timeline.v4.json` (shot starts from spec §4 snapped to nearest beat; Act I→II at the bar nearest 17 s, II→III nearest 66 s).
- [ ] **Step 5:** `npm test && npx tsc --noEmit` → PASS.
- [ ] **Step 6: Commit** `chore(citra-promo): add keynote primitives and beat-snapped film v4 timeline`.

### Task 5: Compose the 18 shots, swap Root, regenerate Poster/Teaser, retire v3

**Files:**
- Create: `marketing/citra-promo/src/v4/ActOne.tsx`, `src/v4/ActTwo.tsx`, `src/v4/ActThree.tsx`, `src/v4/FilmV4.tsx`, `src/v4/PosterV4.tsx`, `src/v4/TeaserV4.tsx`
- Modify: `marketing/citra-promo/src/Root.tsx`, `marketing/citra-promo/src/Video.tsx`
- Delete: `src/scenes/*` (v3 movements, CitraPoster, CitraTeaser, sceneData.ts), `src/components/EditorialPrimitives.tsx`, `src/timeline.json` (replace imports), v3-only tests in `src/__tests__/` (`motion-and-timeline.test.ts`, `scene-copy.test.ts`) — keep `motionKit.ts` only if still imported; `audio/make_music.py` + `audio/test_make_music.py` retired.
- Test: `marketing/citra-promo/src/__tests__/v4-root.test.ts`

**Interfaces:**
- Consumes: everything from Tasks 2–4.
- Produces: `CitraPromo` (1920×1080, 120 fps, 10,800 f) rendering `FilmV4` + `<Audio src={staticFile('audio/music_v4.wav')} />`; `CitraPoster` (1 f) from `PosterV4`; `CitraTeaser` (120 f @ 30 fps) from `TeaserV4`. Each Act component takes `{ tSec: number }`.
- [ ] **Step 1: Write failing `v4-root.test.ts`:** imports `timeline.v4.json` + Root module metadata (export a `COMPOSITIONS` array from `Root.tsx` with `{id,width,height,fps,durationInFrames}`) and asserts the three IDs/sizes above; asserts no file under `src/` imports `scenes/` or `EditorialPrimitives`.
- [ ] **Step 2:** `npm test` → FAIL.
- [ ] **Step 3: Implement Acts** per spec §4/§6 using primitives only: Act I shots 1–5 (Night; shot 1 and 3 use `pdfRefPage` with lateral drift then push to `ref23`), Act II 6–13 (Day; logo bloom; each UI shot a different camera move from the spec table; shot 9 whip-snap on the drop; shot 10 Night interstitial or overlay "Not found. Anywhere."), Act III 14–18 (Counters lock on beats; montage cuts on beats; end card settles by 88.6 s and is static to 90.0 s). Poster: shot 10 verdict keyframe with center band y 35–63 % clear; Teaser: 4 s seamless loop (`sin(2πp)` drift on `reportOverview`, frame 0 ≡ frame 120).
- [ ] **Step 4:** `npm test && npx tsc --noEmit` → PASS; `npx remotion still CitraPromo out/v4-still-%d.png --frame=<each shot midpoint>` for 6 sample shots renders without error.
- [ ] **Step 5: Commit** `chore(citra-promo): compose film v4 acts, poster and teaser; retire v3 movements and synthesized score`.

### Task 6: Draft render, automated audit & director gate

**Files:**
- Modify (only if fixes needed): files from Tasks 4–5
- Modify: `marketing/citra-promo/scripts/audit_film.py` (add `--seams` override reading shot boundaries from `src/v4/timeline.v4.json`; contact sheet = one tile per shot midpoint)

- [ ] **Step 1:** Render draft: `npx remotion render CitraPromo out/draft_1080p30.mp4 --every-nth-frame=4 --codec=h264 --crf=18 --image-format=jpeg --jpeg-quality=90 --audio-codec=aac --audio-bitrate=192k` plus `render:poster`, `render:teaser`.
- [ ] **Step 2:** `../../.venv/bin/python scripts/audit_film.py --video out/draft_1080p30.mp4 --poster out/poster.png --teaser out/teaser_1080p30.mp4 --out out/qa` → all PASS (G0, G2 blank ≤ 3 f / freeze ≤ 2.0 s, G3 hold 0.6–1.4 s, TEASER_LOOP).
- [ ] **Step 3:** Produce `out/qa/sheet_1s.jpg` (one frame per second, 10×9 grid) for the director gate.
- [ ] **Step 4 (controller-run gate):** controller reviews `sheet_1s.jpg` + full-res frames; dispatches a fresh first-time-viewer critic with only the draft frames. Every "bored/confused/fake-looking/unreadable" finding is fixed and the draft re-rendered until the critic answers the product, the problem and an emotional moment correctly with no boredom points.
- [ ] **Step 5: Commit** `test(citra-promo): audit film v4 draft and apply director-gate fixes`.

### Task 7: WebVTT captions for v4

**Files:**
- Modify: `web/public/media/citra-film-v2/subtitles-vi.vtt`, `web/public/media/citra-film-v2/subtitles-en.vtt`
- Modify: `web/src/components/landing/CitraFilm.test.tsx` (only cue-count/timing bounds if they assume v3 timings)

**Interfaces:**
- Consumes: `timeline.v4.json` final shot times + `COPY`.
- [ ] **Step 1:** Update test expectations first if needed (cues ≥ 12, non-overlapping, within 0–90 s, ≤ 2 lines, ≤ 46 chars/line, no bare `&`, last cue ends ≤ 88.6 s); run `cd web && npx vitest run src/components/landing/CitraFilm.test.tsx` → FAIL against old VTT if timing-coupled, else proceed.
- [ ] **Step 2:** Author cues aligned to v4 shots: English = on-screen type + one short plain line of what the UI shows; Vietnamese = natural academic Vietnamese (comma decimals `99,67%`, dot thousands `120.000`), same meaning, including the exact stats wording.
- [ ] **Step 3:** `cd web && npx vitest run src/components/landing/CitraFilm.test.tsx src/__tests__/wave1_2_3_remediation.test.tsx` → PASS.
- [ ] **Step 4: Commit** `chore(web): re-author bilingual WebVTT captions for film v4`.

### Task 8: Master render, web encode, docs, full verification

**Files:**
- Modify: `marketing/citra-promo/package.json` (`version` `4.0.0`; scripts `capture:v4`, `music:v4`; drop `music`), `marketing/citra-promo/README.md` (v4 story, capture/demo instructions, music credit line even though not required), `marketing/citra-promo/scripts/encode_web.sh` (unchanged unless paths differ)
- Regenerate: the 16 media files in `web/public/media/citra-film-v2/`

- [ ] **Step 1:** `npm run render:poster && npm run render:teaser && npm run render:web-master` (10,800 f @ 2560×1440; long — notify timeout 2400 s).
- [ ] **Step 2:** `npm run audit:master` → `overall_pass: true`, `audio_duration_checked: true`, audio ≈ 90.0 s.
- [ ] **Step 3:** `npm run encode:web` → 16 files, each 10 KB < size < 90 MiB, `.vtt` preserved.
- [ ] **Step 4:** Full suite: `marketing/citra-promo`: `npm test && npx tsc --noEmit`; `.venv/bin/pytest marketing/citra-promo/audio/test_edit_music_v4.py marketing/citra-promo/capture/demo/test_demo_data.py -v`; `web`: `npx vitest run src/components/landing/CitraFilm.test.tsx src/__tests__/wave1_2_3_remediation.test.tsx && npm run build`; `.venv/bin/pytest tests/unit/test_se_audit_devops_configs_and_docs.py -v`.
- [ ] **Step 5: Commit** `chore(citra-promo): render and ship film v4 master, poster, teaser and web ladder`.
- [ ] **Step 6:** Stop. Owner reviews the final film (`out/web_master_1440p120.mp4`) before any merge/deploy.
