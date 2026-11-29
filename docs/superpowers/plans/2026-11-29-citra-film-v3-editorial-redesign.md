# CITRA 90-Second Flagship Film v3.2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Completely replace the 90-second flagship product film on `citra.io.vn` with an agency-grade **Solva Warm Editorial** launch film (`v3.2`, 20 causal shots, zero AI-slop, canonical `v3.91.3` metrics), a dedicated Play-pill-safe `CitraPoster`, a seamless 4.0s periodic `CitraTeaser`, an organic Python-DSP acoustic score, and native toggleable Vietnamese/English WebVTT subtitles.

**Architecture:** All video compositions live in Remotion 4 inside `marketing/citra-promo/` (`CitraPromo` at `1920×1080 @ 120fps` scaled `1.333×` to `2560×1440` master, `CitraPoster` 1f, `CitraTeaser` 120f @ 30fps). A shared root carry layer in `Video.tsx` preserves continuous carried objects across all 5 movements (`thesis_2026.pdf`, `[2] Devlin`, `[3] Kowalski`, `thesis_2026_healed.docx`, `[✓]`). Before spending ~35 min on the final `1440p120` master render, a fast `1080p30` draft (`--every-nth-frame=4`) passes automated `scripts/audit_film.py` gates (G0/G2/G3/LUFS) plus a fresh independent visual critic Gauntlet.

**Tech Stack:** Remotion 4 (`@remotion/cli`, `@remotion/google-fonts`, `@remotion/paths`), React 18, TypeScript 7, Node built-in test runner (`node --test`), Python 3.11 (`numpy`, `scipy`, `Pillow`, `pytest`), FFmpeg (`libsvtav1`, `libx265`, `libx264`, `aac_at`, `ebur128`), Vitest (`web/`).

**Spec:** `docs/superpowers/specs/2026-11-29-citra-film-v3-editorial-redesign-design.md` (v3.2 — Approved)

## Global Constraints
- Runtime & framerate contract: `CitraPromo` is exact `90.0s` (`10,800` frames at `120 fps`); `audio/soundtrack.wav` is exact `4,320,000` frames (`48 kHz`, 24-bit stereo, peak `∈ [0.70, 0.92]`, every 15s window `RMS > 0.015`, final 100ms tail `< 0.01 RMS`, `-16.5 <= LUFS <= -12.5`).
- Anti-slop bans: ZERO top PowerPoint header bars, corner HUDs, counters (`01 / ...`), bottom badge strips, pinned subtitle pills inside video pixels, neon obsidian glows, purple modal chrome, laser beams, RGB glitches, click ripple rings, 3D-tilted flat UI cards, centered stat walls, or cliché slogans (`"Not just X. Y."`, `"Flagged in seconds"`).
- Typography safety: `Sentient` renders Latin-only English display headlines (enforced by `isSentientSafe()`); all Vietnamese strings (`Đồ án Tốt nghiệp CNTT 2026`, WebVTT cues) use `Plus Jakarta Sans` / `Source Serif 4` / native `<track>`.
- Legibility & hold gates: Focal proof UI text `>= 28px` at 1080p (`>= 30px` target); max unbroken camera framing `<= 5.5s`; resolved closing hold `0.6s–1.4s` (`1.25s` target, Gate G3); never apply `will-change` to scaled camera layers.
- Web delivery contract: Output exact 16 media files (`9` film variants + `2` teaser variants + `5` responsive posters, every file `> 10,000` bytes) + `2` WebVTT files (`subtitles-vi.vtt`, `subtitles-en.vtt`) into `web/public/media/citra-film-v2/`.
- Git discipline: Explicit file-path staging only (`git add <exact-paths>`), atomic conventional commits; NEVER touch unrelated modified thesis files (`FinalReport_TDTU/`, `FinalReport_TDTU_VN/`, `poster_citra/`).

## Review Focus
1. **Center Play-pill occlusion on Poster & Teaser (`CitraFilm.tsx`):** `CitraFilmPlayer` overlays a dark rounded pill (`~240×72px` at 1080p) dead center (`y: 42%–58%`) inside `<SolvaPainterlyFrame>`. Both `CitraPoster` and `CitraTeaser` must keep `y: 36%–62%` optically calm and free of primary text/logos, verified via an automated composite preview in `audit_film.py`.
2. **`poster-1280.avif` 10 KB floor (`CitraFilm.test.tsx:107`):** Ultra-minimal ivory graphics compress aggressively in AVIF; `CitraPoster` must carry real archival paper grain + lower-third forensic bibliography detail so `poster-1280.avif` exceeds `10,000` bytes without artificial bloat.
3. **Draft `--fps 30` slow-motion trap:** Remotion renders must NEVER use `--fps 30` on a hardcoded 10,800-frame composition; all drafts MUST use `--every-nth-frame=4 --image-format=jpeg` (2,700 frames at 30fps = exact `90.0s` with synced audio).
4. **Seam continuity across `<Sequence>` boundaries:** Carried objects (`[2] Devlin`, `[3] Kowalski`, `thesis_2026_healed.docx`, `[✓]`) must animate via root-level `frame` math or continuous carry wrappers so no 1-frame flash, blank frame, or jump occurs at beat seams (`6.8s`, `8.6s`, `25.6s`, `48.0s`, `63.5s`, `73.0s`, `86.0s`).
5. **Scholarly & `v3.91.3` factual fidelity:** `[3] Kowalski (2024)` must NEVER be marked repaired (always struck out / removed as fabricated and surfaced across 3 students in the 42-student cohort); `[2] Devlin (2018 → 2019)` is the entry legitimately auto-repaired; OOD guardrail labels cite only real `neuro_symbolic_benchmark_report.json` B5 failure categories (`Retracted Papers`, `Fake / Placeholder URLs`).

---

### Task 1: Foundation — `timeline.json`, `theme.ts`, `motionKit.ts`, `sceneData.ts` & Unit Tests

**Files:**
- Modify: `marketing/citra-promo/src/timeline.json`
- Modify: `marketing/citra-promo/src/theme.ts`
- Create: `marketing/citra-promo/src/components/motionKit.ts`
- Delete: `marketing/citra-promo/src/components/motion.ts` (superseded by `motionKit.ts`)
- Modify: `marketing/citra-promo/src/scenes/sceneData.ts`
- Modify: `marketing/citra-promo/src/__tests__/motion-and-timeline.test.ts`
- Modify: `marketing/citra-promo/src/__tests__/scene-copy.test.ts`

**Interfaces:**
- Produces in `src/timeline.json`: `{ fps: 120, durationSec: 90, beats: BeatDef[], foley: FoleyCues }` where `BeatDef = { id, movement, start, end, world }`.
- Produces in `src/theme.ts`: `FPS`, `sec(s)`, `C` (Solva Warm Editorial v3.2 palette — zero neon/purple), `F` (`display`, `sans`, `mono`, `serif`).
- Produces in `src/components/motionKit.ts`:
  - `CURVES`: `{ land, heavy, whip, leave, snap }` (`[number, number, number, number]`)
  - `cubicBezier(x1, y1, x2, y2, u): number`
  - `easeRole(role: keyof typeof CURVES, u: number): number`
  - `dur(px: number, weight?: 0.7 | 1.0 | 1.35): number`
  - `reactSec(index: number): number` (returns `[0, 4, 9, 15, 22, 30]` / 30 seconds)
  - `progress(t: number, start: number, duration: number, role?: keyof typeof CURVES): number`
  - `quadBezier2D(p0, p1, p2, u): { x: number; y: number; angleDeg: number }`
  - `cursorPressScale(t: number, clickTimes: readonly number[]): { cursorScale: number; targetScale: number; pressedIdx: number }`
  - `morphRect(from: Rect, to: Rect, u: number): Rect`
  - `isSentientSafe(text: string): boolean` & `assertSentientSafe(text: string): void`
  - `sec(seconds: number, fps?: number): number`, `clamp`, `clamp01`, `lerp`
- Produces in `src/scenes/sceneData.ts`: `THESIS_DOC`, `CITATIONS` (`[1] Vaswani`, `[2] Devlin 2018→2019`, `[3] Kowalski 2024`), `FEDERATED_LIBRARIES`, `AUTO_HEAL_DIFFS`, `COHORT_DATA` (42 students, `Đồ án Tốt nghiệp CNTT 2026`, `Minh N. · Linh T. · Huy P.`), `OOD_GUARDRAIL_CASES` (`Retracted Papers`, `Fake / Placeholder URLs`), `CANONICAL_METRICS` (`v3.91.3`), `HEADLINES_EN` (all English display strings).

- [ ] **Step 1: Write failing tests in `motion-and-timeline.test.ts` and `scene-copy.test.ts`**
  Update both test files to assert:
  - `timeline.json`: `fps === 120`, `durationSec === 90`, `beats.length === 20`, strictly contiguous from `0` to `90`, every beat duration `> 0 && <= 5.5` (enforcing the anti-fatigue ceiling), final beat `5.6` ends at `90.0` with hold `1.25s <= 1.4s`, shot-length variance `maxDur / minDur >= 2.5`.
  - `motionKit.ts`: exact endpoint clamping on all 5 `CURVES`, `dur(400, 1.35) > dur(120, 0.7)`, `reactSec` strictly accelerating gaps `[0, 4, 9, 15, 22, 30] / 30`, `cursorPressScale` produces `cursorScale <= 0.86` at `t = click + 0.03s` and delayed `targetScale <= 0.97` 1 frame (30fps equiv = `0.033s`) later, `isSentientSafe` rejects Vietnamese diacritics and accepts English/em-dash/punctuation.
  - `sceneData.ts`: every headline in `HEADLINES_EN` passes `isSentientSafe` and contains zero banned clichés (`/not just|don't just|unlock|flagged in seconds|the future of/i`); `[2] Devlin` has action `'repair'` (`2018 → 2019`); `[3] Kowalski` has action `'remove'` and appears in `COHORT_DATA.sharedHallucination`; `COHORT_DATA.enrolledStudents === 42`; `CANONICAL_METRICS` matches `120000`, `99.67`, `99.96`, `57.33`, `0`, `6480`, `68`, `0.0405`; `OOD_GUARDRAIL_CASES` includes `'Retracted Papers'` and `'Fake / Placeholder URLs'`.

- [ ] **Step 2: Run tests to verify failure**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test`
  Expected: FAIL (missing `motionKit.ts`, stale `timeline.json` & `sceneData.ts`).

- [ ] **Step 3: Implement `timeline.json`, `theme.ts`, `motionKit.ts`, `sceneData.ts` (and remove obsolete `motion.ts`)**
  Implement the 20 exact beat intervals from Spec §4, Solva Warm Editorial palette (`#FAF8F3`, `#FFFDF9`, `#1C1B18`, `#181715`, `#2E624A`, `#B83227`, `#B36B14`, `#636058`), pure cubic-bezier solver (Newton-Raphson / binary search to `1e-6`), and canonical `v3.91.3` story data.

- [ ] **Step 4: Run unit tests to verify PASS**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test`
  Expected: PASS (all tests green).

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    docs/superpowers/specs/2026-11-29-citra-film-v3-editorial-redesign-design.md \
    docs/superpowers/plans/2026-11-29-citra-film-v3-editorial-redesign.md \
    marketing/citra-promo/src/timeline.json \
    marketing/citra-promo/src/theme.ts \
    marketing/citra-promo/src/components/motionKit.ts \
    marketing/citra-promo/src/components/motion.ts \
    marketing/citra-promo/src/scenes/sceneData.ts \
    marketing/citra-promo/src/__tests__/motion-and-timeline.test.ts \
    marketing/citra-promo/src/__tests__/scene-copy.test.ts
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): add v3.2 editorial timeline, MotionKit curves, and v3.91.3 story data"
  ```

---

### Task 2: Shared-Room Organic Acoustic Score & Foley (`audio/make_music.py`)

**Files:**
- Modify: `marketing/citra-promo/audio/make_music.py`
- Modify: `marketing/citra-promo/audio/test_make_music.py`
- Generated Output: `marketing/citra-promo/public/audio/soundtrack.wav`

**Interfaces:**
- Consumes: `marketing/citra-promo/src/timeline.json` (`durationSec`, `beats`, `foley`).
- Produces: `marketing/citra-promo/public/audio/soundtrack.wav` (exact `48_000 Hz`, 24-bit stereo, `4_320_000` frames).

- [ ] **Step 1: Extend `audio/test_make_music.py` with loudness & silence-dip verification**
  Keep existing assertions (`48kHz`, 2ch, 24-bit, `4_320_000` frames, `peak ∈ [0.70, 0.92]`, every 15s window `RMS > 0.015`, final 100ms `tail_rms < 0.01`) and add:
  - `test_soundtrack_respects_designed_silence_before_hallucination_and_no_harsh_clipping()`: verifies integrated RMS corresponds to comfortable editorial loudness (`-22 dBFS <= overall_rms_db <= -11 dBFS`), zero consecutive sample clipping (`abs >= 0.98`), and audible dynamic contrast between the `24.5–25.0s` breath (`rms_breath < 0.65 * rms_post_hit`) and the `25.0–25.6s` `HALLUCINATION` lock.

- [ ] **Step 2: Run audio test to see failure on stale v2 wav**
  Run: `/Users/iannwendy/Desktop/DATN/essay-integrity-checker/.venv/bin/pytest /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo/audio/test_make_music.py -v`
  Expected: FAIL on new dynamic breath test (old v2 audio has no 24.5s breath).

- [ ] **Step 3: Rewrite `audio/make_music.py` with DSP-honest warm Rhodes, Karplus-Strong wooden marimba/harp, upright bass pluck & shared wooden chamber foley**
  - Zero sawtooth oscillators, zero bowed-string emulation, zero laser sweeps.
  - Shared `IR_CHAMBER` stereo wooden-room convolution reverb (1.9s warm damped decay, subtle early reflections).
  - Progression in D Major / B Minor (`Dmaj9 → Bm9 → Gmaj7 → A6/9`) shaped dynamically across Movements I–V with explicit `−12 dB` ducked breaths at `3.2–3.65s` and `24.5–25.0s`, stripping cleanly to solo Rhodes from `85.5s` to a natural acoustic decay finishing before `89.9s`.
  - Max 5–7 crisp, realistic foley events locked to `timeline.json`: fountain-pen paper scratch (`3.6s`), parchment lifts, muted physical clicks (`11.2s`, `25.3s`, `34.8s`, `52.2s`), deep damped felt thud (`25.0s`), warm marimba resolution (`60.2s`).
  - Run generator: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && ../../.venv/bin/python audio/make_music.py`.

- [ ] **Step 4: Run audio tests + FFmpeg `ebur128` check**
  Run:
  ```bash
  /Users/iannwendy/Desktop/DATN/essay-integrity-checker/.venv/bin/pytest /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo/audio/test_make_music.py -v
  ffmpeg -hide_banner -i /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo/public/audio/soundtrack.wav -af ebur128=peak=true -f null - 2>&1 | tail -n 12
  ```
  Expected: pytest PASS; integrated loudness `-16.5 <= I <= -12.5 LUFS`, true peak `<= -1.0 dBTP`.

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/audio/make_music.py \
    marketing/citra-promo/audio/test_make_music.py
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): compose organic felt-Rhodes, marimba, and chamber foley score"
  ```

---

### Task 3: Shared Editorial Primitives (`src/components/EditorialPrimitives.tsx`)

**Files:**
- Create: `marketing/citra-promo/src/components/EditorialPrimitives.tsx`
- Delete obsolete v2 components: `marketing/citra-promo/src/components/backdrops.tsx`, `CinemaBrowser.tsx`, `transitions.tsx`, `typography.tsx`

**Interfaces:**
- Consumes: `theme.ts` (`C`, `F`, `FPS`), `motionKit.ts`.
- Produces in `EditorialPrimitives.tsx`:
  - `PaperWorld`: Archival `#FAF8F3` directional desk-lit paper surface with optional `24Hz` organic grain (respects `--props='{"grain":false}'`).
  - `BotanicalMat`: Restrained painterly frame (`hero-bg.png` or `pricing-floral.png`) with generous ivory outer mat and gentle `1.2%` parallax drift.
  - `EditorialCursor`: Root-layer macOS pointer (`~50px` tall, never scaled by camera), curved Bezier travel with velocity lean, 2f press squash, ZERO click ripple rings.
  - `FountainPenRedline`: `@remotion/paths`-driven 12fps-quantized organic SVG hand-drawn vermilion oval circle + strikethrough stroke.
  - `EditorialHeadline`: Whole-word crisp arrival / tracking-settle / cut-on *Sentient* display typography (validates `assertSentientSafe`, zero soft fade-up-24px default, zero caret typing).
  - `OdometerValue`: Fixed-width vertical-clip stepped numeric readout (zero horizontal jitter).
  - `SolvaCard`: Elevated `#FFFDF9` surface with `1px` crisp warm border and 3-layer charcoal contact shadow (zero purple chrome, zero `will-change`).
  - `CardinalMotionBlur`: Optional axis-aligned SVG `<feGaussianBlur stdDeviation="bx by">` wrapper for rapid cardinal whip transitions only.

- [ ] **Step 1: Add component math unit test to `motion-and-timeline.test.ts`**
  Add pure helper tests verifying 12fps frame quantization (`quantizeClock(t, 12)` steps cleanly every `1/12s` and clamps in `[0, 1]`) and `OdometerValue` slot parsing (`parseOdometerTokens('99.96%')` separates numeric slots from fixed `.` / `%` punctuation).

- [ ] **Step 2: Run `npm test` to confirm failure**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test`
  Expected: FAIL (`quantizeClock` / `parseOdometerTokens` not yet exported).

- [ ] **Step 3: Export pure helpers in `motionKit.ts` and implement `EditorialPrimitives.tsx`**
  Write clean, zero-slop Solva editorial primitives strictly matching `docs/screenshots/01-landing-light.png`'s material restraint. Keep deleting obsolete files until Task 6 when `Video.tsx` stops importing them (or replace imports cleanly in Task 6 so `tsc --noEmit` stays valid at every commit).

- [ ] **Step 4: Run `npm test`**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test`
  Expected: PASS.

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/src/components/motionKit.ts \
    marketing/citra-promo/src/components/EditorialPrimitives.tsx \
    marketing/citra-promo/src/__tests__/motion-and-timeline.test.ts
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): build Solva EditorialPrimitives, cursor, and 12fps redline components"
  ```

---

### Task 4: Movements I & II (`00.0s – 25.6s`) — Opening Crack, Brand Stamp, Upload & Federated Check

**Files:**
- Create: `marketing/citra-promo/src/scenes/Movement1Opening.tsx`
- Create: `marketing/citra-promo/src/scenes/Movement2Verification.tsx`

**Interfaces:**
- Consumes: `theme.ts`, `motionKit.ts`, `EditorialPrimitives.tsx`, `sceneData.ts`.
- Produces:
  - `Movement1Opening: React.FC` (covers global `0.0s–8.6s`: Beats `1.1`, `1.2`, `1.3`)
  - `Movement2Verification: React.FC` (covers global `8.6s–25.6s`: Beats `2.1`, `2.2`, `2.3`, `2.4`)

- [ ] **Step 1: Implement `Movement1Opening.tsx`**
  - Beat `1.1` (`0.0–3.2s`): Warm archival thesis page (`thesis_2026.pdf`) filling `72% W` on `<PaperWorld />`; `[1] Vaswani`, `[2] Devlin (2018)`, `[3] Kowalski (2024)` in `Source Serif 4`; gentle downward reading focus.
  - Beat `1.2` (`3.2–6.8s`): `1.45×` macro push on `[3] Kowalski` (`text >= 32px`), `0.45s` breath → `<FountainPenRedline />` (12fps vermilion oval around `doi:10.9999/fake.2024` + strikethrough) → crisp cut-on `<EditorialHeadline>` **"Looks real. Doesn't exist."** → citation card `[3]` elevates with warm shadow lift.
  - Beat `1.3` (`6.8–8.6s`): Crisp `1.8s` brand stamp over `<BotanicalMat src="brand/hero-bg.png" />` — CITRA emblem decelerating from `1.6×` beside `CITRA`; seamless camera push into Movement II at `8.3–8.6s`.

- [ ] **Step 2: Implement `Movement2Verification.tsx`**
  - Beat `2.1` (`8.6–13.0s`): Clean Solva upload card (`74% W`) on `<PaperWorld />`; curved `<EditorialCursor />` carries `thesis_2026.pdf`, clicks (`11.2s`, 2f squash, no ring) → `morphRect` expands into live parsed list (`24 References · 12 Styles + VN Legal`).
  - Beat `2.2` (`13.0–17.5s`): `1.6×` magnified Citation Queue (`[1] Vaswani`, `[2] Devlin (2018)`, `[3] Kowalski (2024)`) populating via `reactSec(i)`. Cardinal whip-pan (`0.35s`) into Federated Libraries.
  - Beat `2.3` (`17.5–21.8s`): Crisp Swiss Editorial Federated Stream (`ACL Anthology 128K`, `Crossref`, `OpenAlex`, `arXiv`, `Retraction Watch`, `Wayback Machine`) resolving rapidly (`0.4–0.6s` beats); `[1] Vaswani` locks emerald `VERIFIED`; `[2] Devlin` flags ochre `YEAR DRIFT: 2018 → 2019`.
  - Beat `2.4` (`21.8–25.6s`): Tight `1.85×` macro on `[3] Kowalski` (`0 / 15+ libraries`), `0.5s` stillness breath (`24.5–25.0s`), crisp vermilion `HALLUCINATION` stamp (`25.0s`), cursor clicks `[3]` at `25.3s`.

- [ ] **Step 3: Type-check both scenes**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npx tsc --noEmit`
  Expected: PASS (0 TS errors).

- [ ] **Step 4: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/src/scenes/Movement1Opening.tsx \
    marketing/citra-promo/src/scenes/Movement2Verification.tsx
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): implement Movement 1 opening redline and Movement 2 federated verification"
  ```

---

### Task 5: Movements III & IV (`25.6s – 63.5s`) — Forensic Proof & One-Click Auto-Remediation

**Files:**
- Create: `marketing/citra-promo/src/scenes/Movement3Forensic.tsx`
- Create: `marketing/citra-promo/src/scenes/Movement4AutoHeal.tsx`

**Interfaces:**
- Consumes: `theme.ts`, `motionKit.ts`, `EditorialPrimitives.tsx`, `sceneData.ts`.
- Produces:
  - `Movement3Forensic: React.FC` (covers global `25.6s–48.0s`: Beats `3.1`–`3.5`)
  - `Movement4AutoHeal: React.FC` (covers global `48.0s–63.5s`: Beats `4.1`–`4.4`)

- [ ] **Step 1: Implement `Movement3Forensic.tsx`**
  - Beat `3.1` (`25.6–30.2s`): Clean pixel-faithful Solva Split-Pane Debugger (`82% W`, `thesis_2026.pdf · CIS 84.0% · 24 refs`, zero purple/dev bugs); cursor highlights `[3] Kowalski` on left pane.
  - Beat `3.2` (`30.2–35.4s`): `1.8×` isolated Forensic Reasoning panel (`text >= 32px`): `Fabricated DOI prefix (10.9999)` · `0 / 15+ scholarly indexes` · `Title & Author overlap: 0.00` + `R-FABRICATED-DOI` guardrail chip; cursor glides up and clicks `[2] Devlin (2018)` at `34.8s`.
  - Beat `3.3` (`35.4–40.6s`): Same panel morphs (`morphRect`) into `[2] Devlin` Metadata Diff (`Year: 2018 → 2019`, `Venue: arXiv draft → NAACL-HLT 2019`, canonical Crossref + ACL DOI confirmed).
  - Beat `3.4` (`40.6–45.5s`): Editorial two-column Abstract Evidence Spread (`Thesis Sentence` left vs `Devlin et al. 2019 Abstract` right with soft botanical mint evidence highlight + `Supported Claim`).
  - Beat `3.5` (`45.5–48.0s`): Compact 5-Stage Transparent Trace strip (`Parse → Search 15+ DBs → Semantic Match → 68 Rules → Calibrated Verdict`), accelerating exit at `47.65s`.

- [ ] **Step 2: Implement `Movement4AutoHeal.tsx`**
  - Beat `4.1` (`48.0–50.0s`): Matte book-print charcoal `#181715` plate (zero glow/grid), crisp *Sentient* line: **"Every verified source repaired. / Every fabricated one removed."**
  - Beat `4.2` (`50.0–54.4s`): Warm ivory Solva Auto-Remediation Studio (`80% W`, zero purple modal!): `APA 7th` / `IEEE` / `Harvard · TDTU` / `BibTeX` tabs, Row #1 `[2] Devlin → Auto-Repair`, Row #2 `[3] Kowalski → Remove Fabricated`. Cursor glides to **`Auto-Heal .DOCX`** and clicks (`52.2s`, 2f squash + button depress).
  - Beat `4.3` (`54.4–59.6s`): `1.85×` isolated dual repair diff (`text >= 30px`): `[2] Devlin` smoothly flips `2018` → emerald `2019 · NAACL-HLT · doi:10.18653/v1/N19-1423`; `[3] Kowalski` receives vermilion strikethrough + `Removed — Fabricated Source` (100% scholarly accuracy!).
  - Beat `4.4` (`59.6–63.5s`): Both rows fold (`morphRect`) into tactile `thesis_2026_healed.docx` artifact card (`23 Verified · 1 Repaired · 1 Fabricated Removed · Audit Log Included`), beginning clean shrink (`1.0 → 0.42`) at `63.0s` into Movement V.

- [ ] **Step 3: Type-check**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npx tsc --noEmit`
  Expected: PASS.

- [ ] **Step 4: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/src/scenes/Movement3Forensic.tsx \
    marketing/citra-promo/src/scenes/Movement4AutoHeal.tsx
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): implement Movement 3 forensic inspector and Movement 4 dual auto-heal"
  ```

---

### Task 6: Movement V (`63.5s – 90.0s`), `CitraPoster`, `CitraTeaser`, Root `Video.tsx` & Legacy Cleanup

**Files:**
- Create: `marketing/citra-promo/src/scenes/Movement5CohortProofClose.tsx`
- Create: `marketing/citra-promo/src/scenes/CitraPoster.tsx`
- Create: `marketing/citra-promo/src/scenes/CitraTeaser.tsx`
- Modify: `marketing/citra-promo/src/Video.tsx`
- Modify: `marketing/citra-promo/src/Root.tsx`
- Delete obsolete v2 files: `src/scenes/Act1HookReveal.tsx`, `Act2Architecture.tsx`, `Act3Inspection.tsx`, `Act4Ecosystem.tsx`, `Act5ProofFinale.tsx`, `src/components/backdrops.tsx`, `CinemaBrowser.tsx`, `transitions.tsx`, `typography.tsx`

**Interfaces:**
- Produces in `Root.tsx`:
  - `<Composition id="CitraPromo" width={1920} height={1080} fps={120} durationInFrames={10800} />`
  - `<Composition id="CitraPoster" width={1920} height={1080} fps={30} durationInFrames={1} />`
  - `<Composition id="CitraTeaser" width={1920} height={1080} fps={30} durationInFrames={120} />`

- [ ] **Step 1: Implement `Movement5CohortProofClose.tsx`**
  - Beat `5.1` (`63.5–68.0s`): Carried `thesis_2026_healed.docx` card lands cleanly inside realistic Solva Faculty Cohort (`Đồ án Tốt nghiệp CNTT 2026` · `42 Students · 42 Submissions · Cohort Avg CIS 91.4`).
  - Beat `5.2` (`68.0–73.0s`): `1.8×` isolated **Shared AI Hallucination Radar** (`text >= 30px`) showing exact `[3] Kowalski, M. (2024)` flagged with **`SHARED ACROSS 3 SUBMISSIONS`** (`Minh N. · Linh T. · Huy P.`).
  - Beat `5.3` (`73.0–77.5s`): Live OOD Guardrail Stress Comparison on `#FAF8F3` featuring verified `v3.91.3` categories (**`Retracted Papers`** & **`Fake / Placeholder URLs`**): Pure ML rail settles `57.33%` vs CITRA `68 Rules` rail locks `99.96%` via `<OdometerValue />`.
  - Beat `5.4` (`77.5–81.2s`): Single calm editorial statement on generous archival ivory: **"120,000 papers audited. / 99.67% accuracy. Zero false accusations."** (`15+ scholarly libraries · 128,000 local papers · 68 formal rules`).
  - Beat `5.5` (`81.2–86.0s`): Checked proof folds cleanly into solitary emerald `[✓]` bracket, pulling back onto sunlit `pricing-floral.png` mat.
  - Beat `5.6` (`86.0–90.0s`): CITRA mark arrives decelerating from `1.6×` (`86.0–87.6s`), `CITRA` + `citra.io.vn` settle cleanly (strictly 2 visual groups, zero footer clutter), resolving at **`88.75s`** for an exact **`1.25s` hold** (`88.75–90.0s`, Gate G3 PASS).

- [ ] **Step 2: Implement `CitraPoster.tsx` and `CitraTeaser.tsx`**
  - `CitraPoster`: Archival `#FAF8F3` paper with subtle organic texture + soft edge botanical accent (NO double border inside `SolvaPainterlyFrame`); **upper third (`y: 11%–28%`)** holds CITRA mark + *"Verify every citation. Trace every source."*; **dead center (`y: 35%–63%`)** stays completely unobstructed for the dark Play pill; **lower third (`y: 66%–89%`)** shows the iconic archival thesis card with vermilion-circled `[3] Kowalski, M. (2024)` + `0 / 15+ scholarly libraries · Fabricated DOI`.
  - `CitraTeaser` (`120f @ 30fps = 4.0s`): Mathematically periodic `sin(2π·p)` / cyclic scroll loop (`frame 0 === frame 120`) displaying gentle scholarly verification bars & subtle cursor motion strictly in the upper (`y < 33%`) and lower (`y > 66%`) editorial bands, keeping center calm behind the Play pill.

- [ ] **Step 3: Wire `Video.tsx` (with shared root carry layer) and `Root.tsx`, delete obsolete v2 files**
  Ensure `Video.tsx` renders the shared continuous carry transitions cleanly across movement boundaries and mounts `<Audio src={staticFile('audio/soundtrack.wav')} />`.

- [ ] **Step 4: Run `npm test && npx tsc --noEmit`**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test && npx tsc --noEmit`
  Expected: PASS (0 TS errors, all timeline & copy tests green).

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/src/scenes/Movement5CohortProofClose.tsx \
    marketing/citra-promo/src/scenes/CitraPoster.tsx \
    marketing/citra-promo/src/scenes/CitraTeaser.tsx \
    marketing/citra-promo/src/Video.tsx \
    marketing/citra-promo/src/Root.tsx \
    marketing/citra-promo/src/scenes/Act1HookReveal.tsx \
    marketing/citra-promo/src/scenes/Act2Architecture.tsx \
    marketing/citra-promo/src/scenes/Act3Inspection.tsx \
    marketing/citra-promo/src/scenes/Act4Ecosystem.tsx \
    marketing/citra-promo/src/scenes/Act5ProofFinale.tsx \
    marketing/citra-promo/src/components/backdrops.tsx \
    marketing/citra-promo/src/components/CinemaBrowser.tsx \
    marketing/citra-promo/src/components/transitions.tsx \
    marketing/citra-promo/src/components/typography.tsx
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): add Movement 5, CitraPoster, CitraTeaser, root carry layer, and remove legacy v2 scenes"
  ```

---

### Task 7: Automated Quality Oracle (`scripts/audit_film.py`), 30fps Draft & Fresh Visual Critic Gauntlet

**Files:**
- Create: `marketing/citra-promo/scripts/audit_film.py`
- Modify (if needed during Gauntlet fix rounds): `marketing/citra-promo/src/scenes/*`

**Interfaces:**
- Produces CLI: `../../.venv/bin/python scripts/audit_film.py --video out/draft_1080p30.mp4 --poster out/poster.png --teaser out/teaser_1080p30.mp4 --out out/qa`
- Outputs: `out/qa/report.json` (G0/G2/G3/LUFS/teaser-loop-diff), `out/qa/contact_sheet_20.jpg`, `out/qa/poster_with_play_pill.jpg`, `out/qa/teaser_loop_strip.jpg`, `out/qa/seam_strips.jpg`.

- [ ] **Step 1: Implement `scripts/audit_film.py` using stdlib + `numpy` + `Pillow` + `ffmpeg`/`ffprobe` (zero `cv2`)**
  - Pipes 320×180 grayscale frames from `ffmpeg` to `numpy` for fast frame-diff G2 (blank run `<= 3f`, unintended freeze `<= 2.0s`) and G3 (end hold backward from `90.0s` inside `0.6s–1.4s`).
  - Parses `ffmpeg -af ebur128=peak=true` for integrated LUFS (`-16.5..-12.5`) and true peak (`<= -1.0 dBTP`).
  - Composites a faithful `CitraFilm.tsx` dark circular Play pill (`Watch the film · 1:30 · sound on`) dead center onto `out/poster.png` → `out/qa/poster_with_play_pill.jpg`.
  - Compares `CitraTeaser` frame 0 vs frame 119 (`MAD < 2.0`) to guarantee mathematical seamless looping.
  - Generates 20-beat contact sheet + `±0.15s` transition strips across seams (`6.8s`, `8.6s`, `25.6s`, `48.0s`, `63.5s`, `73.0s`, `86.0s`).

- [ ] **Step 2: Render fast `1080p30` draft + `CitraPoster` + `CitraTeaser` and run `audit_film.py`**
  ```bash
  cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo
  npx remotion still CitraPoster out/poster.png --scale=1.3333333333333333 --props='{"grain":false}'
  npx remotion render CitraTeaser out/teaser_1080p30.mp4 --codec=h264 --crf=18 --image-format=jpeg --jpeg-quality=92 --props='{"grain":false}'
  npx remotion render CitraPromo out/draft_1080p30.mp4 --every-nth-frame=4 --codec=h264 --crf=18 --image-format=jpeg --jpeg-quality=90 --audio-codec=aac --audio-bitrate=192k --props='{"grain":false}'
  ../../.venv/bin/python scripts/audit_film.py --video out/draft_1080p30.mp4 --poster out/poster.png --teaser out/teaser_1080p30.mp4 --out out/qa
  ```
  Expected: `audit_film.py` prints `G0: PASS`, `G2: PASS`, `G3: PASS`, `TEASER_LOOP: PASS`.

- [ ] **Step 3: Fresh Independent Visual & Editing Critic Gauntlet**
  Dispatch a **fresh independent critic subagent** inspecting ONLY `out/qa/contact_sheet_20.jpg`, `out/qa/poster_with_play_pill.jpg`, `out/qa/teaser_loop_strip.jpg`, `out/qa/seam_strips.jpg`, and `out/qa/report.json` against G1 (`>= 28px`), G4 (one hero/frame), G5 (zero page chrome), Play-pill clearance, mute clarity, and agency craft bar.
  - Fix every Severity 1/2 visual or pacing defect, re-render the fast 30fps draft, and re-verify with a fresh verification critic until **`SHIP`**.

- [ ] **Step 4: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/scripts/audit_film.py \
    marketing/citra-promo/src/
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "test(citra-promo): add automated G0-G3 film audit oracle and apply Gauntlet polish"
  ```

---

### Task 8: Toggleable Bilingual WebVTT Captions + `CitraFilm.tsx` Integration

**Files:**
- Create: `web/public/media/citra-film-v2/subtitles-vi.vtt`
- Create: `web/public/media/citra-film-v2/subtitles-en.vtt`
- Modify: `web/src/components/landing/CitraFilm.tsx:448-464`
- Modify: `web/src/components/landing/CitraFilm.test.tsx`

**Interfaces:**
- Consumes: `FILM_MEDIA_BASE` (`/media/citra-film-v2`), `lang: 'vi' | 'en'`.
- Produces: Native HTML5 `<track kind="subtitles" />` inside `<video>` (`subtitles-vi.vtt` with `default={lang === 'vi'}`, `subtitles-en.vtt` selectable anytime).

- [ ] **Step 1: Add failing tests in `web/src/components/landing/CitraFilm.test.tsx`**
  - Assert that when playing in `lang="vi"`, `<video>` mounts both `<track src="/media/citra-film-v2/subtitles-vi.vtt" srcLang="vi" default />` and `<track src="/media/citra-film-v2/subtitles-en.vtt" srcLang="en" />`.
  - Assert that in `lang="en"`, the Vietnamese track is NOT `default` (keeping the English playback clean unless toggled on).
  - Assert both `.vtt` files exist on disk, begin with `WEBVTT`, and have valid non-overlapping cue timestamps within `00:00.000`–`01:30.000`.

- [ ] **Step 2: Run Vitest to verify failure**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/web && npx vitest run src/components/landing/CitraFilm.test.tsx`
  Expected: FAIL (missing `<track>` elements and `.vtt` files).

- [ ] **Step 3: Author concise, cinema-paced `subtitles-vi.vtt` and `subtitles-en.vtt` locked to the 20 beats, and mount `<track>` inside `CitraFilm.tsx`**
  Ensure every Vietnamese cue is concise (<= 2 short lines, natural academic Vietnamese for TDTU defense) and matches the exact timestamps in `timeline.json`.

- [ ] **Step 4: Run Vitest to confirm PASS**
  Run: `cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/web && npx vitest run src/components/landing/CitraFilm.test.tsx src/__tests__/wave1_2_3_remediation.test.tsx`
  Expected: PASS.

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    web/public/media/citra-film-v2/subtitles-vi.vtt \
    web/public/media/citra-film-v2/subtitles-en.vtt \
    web/src/components/landing/CitraFilm.tsx \
    web/src/components/landing/CitraFilm.test.tsx
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(web): add toggleable Vietnamese and English WebVTT subtitle tracks to CitraFilm"
  ```

---

### Task 9: Final `1440p120` Master Render, `encode_web.sh`, Docs & End-to-End Verification

**Files:**
- Modify: `marketing/citra-promo/scripts/encode_web.sh`
- Modify: `marketing/citra-promo/package.json`
- Modify: `marketing/citra-promo/README.md`
- Regenerate: `web/public/media/citra-film-v2/*.mp4`, `*.avif`, `*.webp`, `*.jpg`

- [ ] **Step 1: Update `scripts/encode_web.sh` & `package.json` (`v3.0.0`)**
  - Update `encode_web.sh` to consume `out/web_master_1440p120.mp4` (9 film ladder tiers), `out/teaser_1080p30.mp4` (encoded to `teaser-1080p.av1.mp4` + `teaser-1080p.h264.mp4` with exact seamless loop), and `out/poster.png` (encoded to `poster-{2560,1280}.{avif,webp}` + `poster-1280.jpg`, verifying every file `> 10,000` bytes).
  - Add `render:draft30`, `render:poster`, `render:teaser`, and `audit` scripts in `marketing/citra-promo/package.json`.

- [ ] **Step 2: Render final `1440p120` master + encode full 16-asset web ladder**
  ```bash
  cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo
  npm run render:poster
  npm run render:teaser
  npm run render:web-master
  npm run encode:web
  ```
  *(Note: `1440p120` render + multi-codec AV1/HEVC/H.264 encode takes ~30–35 minutes on Apple Silicon; run after Task 7 Gauntlet signs off `SHIP`.)*

- [ ] **Step 3: Update `marketing/citra-promo/README.md` for v3.2 / CITRA `v3.91.3`**

- [ ] **Step 4: Run complete verification suite (fresh output, zero skipped checks)**
  ```bash
  cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo && npm test && npx tsc --noEmit
  /Users/iannwendy/Desktop/DATN/essay-integrity-checker/.venv/bin/pytest /Users/iannwendy/Desktop/DATN/essay-integrity-checker/marketing/citra-promo/audio/test_make_music.py -v
  cd /Users/iannwendy/Desktop/DATN/essay-integrity-checker/web && npx vitest run src/components/landing/CitraFilm.test.tsx src/__tests__/wave1_2_3_remediation.test.tsx
  ```
  Expected: 100% PASS across promo tests, TypeScript check, Python audio tests, and frontend media/VTT/player contract tests.

- [ ] **Step 5: Atomic commit**
  ```bash
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker add \
    marketing/citra-promo/scripts/encode_web.sh \
    marketing/citra-promo/package.json \
    marketing/citra-promo/README.md \
    web/public/media/citra-film-v2/
  git -C /Users/iannwendy/Desktop/DATN/essay-integrity-checker commit -m "feat(citra-promo): render and ship v3.2 Solva Editorial 120fps film, poster, and teaser"
  ```
