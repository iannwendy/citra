# CITRA Film v4 — "Looks Real." · Keynote Product Film on Real UI

**Status:** Approved by owner 2026-11-30 · **Date:** 2026-11-30 · **Replaces:** v3.2 Solva Editorial film (shipped 2026-11-29, rejected by owner)

**Owner decisions (2026-11-30):**
- Music: **"Infographic Technology" by The_Mountain** (Pixabay #167600, Pixabay Content License, 1:38) — https://pixabay.com/music/modern-classical-infographic-technology-167600/
- Language: **captured UI and on-screen type in English** (Sentient has no Vietnamese diacritics; international keynote feel); Vietnamese WebVTT captions default-on for the `vi` site, English captions selectable. Vietnamese proper nouns inside the real UI (student names, class "Đồ án Tốt nghiệp CNTT 2026") stay as real data.

## 1. Intent & Why

The 90-second film on citra.io.vn (and in the TDTU thesis defense) must make a first-time viewer **feel** the problem in the first 5 seconds and **see the real product** solve it. v3.2 failed as cinema even though it passed every technical gate:

| v3.2 failure (owner-confirmed) | Root cause | v4 rule |
|---|---|---|
| Slideshow — ~25/30 shots are one white card centered on cream void | One framing, no shot sizes, static camera | Alternate **dark keynote stage ↔ real UI**; every UI shot uses a different camera move; never 2 consecutive shots with the same framing |
| Tiny text, too much reading | 22 info-dense beats, DOIs and rule codes everywhere | Type beats: **≤ 6 words, ≥ 96 px**. UI shots: camera pushes in until the one thing that matters is ≥ 40 px |
| Fake UI | Hand-built mockups | **Every UI pixel comes from the real running CITRA app** (Playwright capture). Zero mockups |
| Cheap music | numpy-synthesized Rhodes | Real royalty-free track (owner approves from 3 candidates). Cuts snap to its beat grid |
| No story, no emotion | No stakes, no tension arc | 3-act arc: **tension (dark) → reveal (light, product) → proof & confidence (dark → light)** |
| Process failure | Critics graded checklists, nobody judged it as a film | Director gate: controller watches the draft as a viewer + a fresh "first-time viewer" critic judges hook, clarity, emotion |

## 2. Goals / Non-Goals / Anti-Goals

**Goals**
- Apple-keynote feel: confident, premium, minimal, rhythmic. Big type on a dark stage, real product floating in space with real depth and camera motion.
- Real CITRA UI from a clean, curated demo dataset that tells ONE story: a thesis whose reference list contains one AI-fabricated citation.
- Understandable on mute; WebVTT captions (vi default when `lang=vi`, en selectable) regenerated for v4.
- Ships through the existing web delivery (same 16 files + 2 `.vtt` in `web/public/media/citra-film-v2/`, same `CitraFilm.tsx` player).

**Non-goals**
- No voice-over. No live-action footage of people. No new web player features.
- Not explaining every feature (batch, admin, billing, cross-lingual are out).

**Anti-goals (failure even if technically correct)**
- A UI shot that is a full browser page shrunk to fit the frame with unreadable text.
- Any dev artifact on screen: `race.pdf`, `Administrator`, `admin@example.com`, `ULTRA · Unlimited`, test filenames, failed jobs, `Credit Refunded`, real users' names/emails.
- Synthesized music, stock "corporate ukulele", epic trailer drums.
- Cream-void centered card as the default composition.
- Claims not backed by `data/models/neuro_symbolic_benchmark_report.json`.

## 3. Approaches (decided)

| | Approach | Trade-off | Decision |
|---|---|---|---|
| **A** | Real UI captures (high-DPR) composed in Remotion as a keynote: dark stage type, floating 3D UI, macro push-ins, beat-synced cuts | Most authentic and cinematic; most work (≈ 4–6 h) | **Chosen by owner** |
| B | Single Screen-Studio-style screen recording with auto-zoom + captions | Fast and authentic, but reads as a tutorial | Rejected |
| C | Re-captured stills with Ken Burns / 3D | Cheap; UI never moves → slideshow again | Rejected (repeats v3 failure) |

Owner decisions: real screen capture of CITRA (A) · **90 s** keynote product demo · music = royalty-free track found by builder, **owner approves** before the edit is locked.

## 4. Story & Shot List (90.0 s)

Timings are targets; final cut points snap to the approved track's beat/bar grid (± 0.25 s). Stage colors: **Night** `#0D0D0B` with ivory type `#F4F1EA`; **Day** = real UI on `#F3F1EC` with soft vignette. Display type: Sentient (existing `public/fonts`). Accent vermilion `#C8372D`, verified green `#1F6B4E`.

### Act I — "Looks real." (0.0 – 17.0 s) · Night · music intro, sparse

| # | Time | Shot | Camera / motion | On-screen type |
|---|---|---|---|---|
| 1 | 0.0–3.5 | Black → a real thesis reference page (rendered from the demo PDF) emerges from darkness, extreme close-up on serif reference lines | Slow lateral drift right-to-left, shallow depth-of-field blur on edges | — |
| 2 | 3.5–6.5 | Night stage | Type fades in word-by-word on beat | **"47 references."** |
| 3 | 6.5–10.0 | Macro on reference `[23] Smith, J. & Nguyen, T. (2024)…` from the same page; its DOI subtly glows vermilion | Push-in 1.0→1.6× toward the DOI | **"This one looks real."** (overlay, lower third, 96 px) |
| 4 | 10.0–13.5 | Night stage, hard cut on downbeat | Type scale-in 0.96→1.0 | **"It was never published."** (vermilion "never") |
| 5 | 13.5–17.0 | Night stage | Two lines, second on beat | **"Generated by AI."** / **"Cited with confidence."** |

### Act II — The product (17.0 – 66.0 s) · Day · music builds, first drop at shot 9

| # | Time | Shot (real screen) | Camera / motion | Type |
|---|---|---|---|---|
| 6 | 17.0–21.0 | CITRA logo + wordmark reveal on Day stage | Light bloom from center, logo settles | **"CITRA."** then **"Every citation, verified."** |
| 7 | 21.0–27.0 | **New Check** page (`/upload`): demo PDF dragged onto the drop zone, *Start Check* clicked | UI window floats in 3D (rotateY 10°→0°), then push into drop zone | — |
| 8 | 27.0–34.0 | **Processing** page (`/verification/processing/:id`): real live stages ticking, libraries being queried | Slow push-in to the library/stage list (≥ 40 px text) | **"15+ scholarly libraries."** (small kicker, top-left) |
| 9 | 34.0–42.0 | **Report** (`/verification/report/:id`): Citation Score ring animates; filter *Issues*; click reference [23] | Wide → snap-zoom (whip, 0.3 s) to the selected reference card | — |
| 10 | 42.0–49.0 | Reference [23] detail: *not found in any library* / hallucination verdict, field comparison with empty published record | Macro on verdict badge + summary sentence, slow 3D tilt | **"Not found. Anywhere."** (Night interstitial 1.2 s or overlay — builder's call) |
| 11 | 49.0–55.0 | Explainability: **Logic Trace** / rule evidence view for [23] | Vertical camera pan down the trace steps | **"Every verdict explained."** |
| 12 | 55.0–61.0 | **Fix & Format Citations**: year-drift reference repaired, fabricated one flagged for removal, formatted output | Split: before → after wipe in one window | **"Fixed in one click."** |
| 13 | 61.0–66.0 | **Teacher view** (`/teacher/classes/:id`): class "Đồ án Tốt nghiệp CNTT 2026", submissions list, the same fabricated reference flagged across submissions | Window slides in from right, push to the flagged row | **"For every class."** |

### Act III — Proof & confidence (66.0 – 90.0 s) · Night → Day · music peak then resolve

| # | Time | Shot | Camera / motion | Type |
|---|---|---|---|---|
| 14 | 66.0–70.0 | Night | Number counts up, locks on beat | **"120,000"** / *citations benchmarked* |
| 15 | 70.0–74.0 | Night | same | **"99.67%"** / *accuracy on 18,000 held-out citations* |
| 16 | 74.0–78.0 | Night | same | **"0"** / *genuine citations falsely flagged as fabricated (6,480 tested)* — builder may shorten, but must keep the meaning "zero false hallucination flags", never "zero errors" |
| 17 | 78.0–84.0 | Montage: 6 real-UI cuts on 8th/quarter notes (report ring, verified badges, trace, fix, class, quick check) | Each cut a different move (push, pull, tilt, pan) | — |
| 18 | 84.0–90.0 | Day stage: CITRA logo + `citra.io.vn`, settles by 88.6 s, holds to 90.0 s with music tail | Gentle settle, then static hold ≥ 1.2 s | **"CITRA"** · `citra.io.vn` |

All numbers come from `data/models/neuro_symbolic_benchmark_report.json`: `dataset_summary.total_samples` = 120,000 (benchmark size), accuracy 0.9967 measured on the 18,000-sample test split, and 0 of the 6,480 verified test citations predicted as hallucination (4 were flagged `metadata_error`, so the claim is strictly "zero false hallucination flags"). *(Controller's call after builder check: wording made exact because examiners at the defense can verify it.)* "47 references" and "[23] Smith & Nguyen (2024)" must match the demo PDF actually used.

## 5. Real-UI Capture (how it is made)

- **Isolated demo environment:** run the real stack locally (`uvicorn integrity_checker.api.main:app`, `vite`) against a **fresh demo database** (e.g. `DATABASE_URL=sqlite:///./data/film_demo.db`, gitignored) — never the owner's `data/app.db`.
- **Demo identities:** student account with a believable Vietnamese name (e.g. *Nguyễn Minh Anh*, plan badge hidden or a non-dev plan), teacher account for shot 13, class *Đồ án Tốt nghiệp CNTT 2026* with 3 students who submit. No `admin@example.com`, no "Administrator".
- **Demo thesis:** one realistic thesis PDF (`thesis_2026_nguyen_minh_anh.pdf`) with 47 references: mostly real, verifiable papers; one year/venue drift (e.g. Devlin et al. 2018 → NAACL 2019); one **fabricated** reference with an unregistered DOI prefix (`10.9999/...`). It must be processed by the **real pipeline**, and the report must actually show the fabricated reference flagged. If the real pipeline does not produce the needed verdict, adjust the demo data — never fake the UI.
- **Capture:** Playwright Chromium, viewport 1440×900, `deviceScaleFactor: 2` (≥ 2880×1800) so 1.6–2× push-ins stay crisp. Live UI motion (drag, progress ticking, score ring, panel transitions) is captured as real frame sequences (CDP screencast or screenshot sequence at ≥ 30 fps, PNG). Static states may be single high-res stills, but all camera motion is done in Remotion.
- **External services (controller's call):** free public scholarly APIs (Crossref, OpenAlex, arXiv, Semantic Scholar, Retraction Watch, Wayback, etc.) may be queried live; **paid fallbacks are disabled** in the demo environment (unset `SERPER_API_KEY` / `SERPAPI_API_KEY`) so reruns cost nothing. Verified references are chosen so they resolve through free sources/local ACL corpus; capture the run whose verdicts match the story, and keep the demo DB so reruns aren't needed.
- **Dark stage texture (controller's call):** Night stage is never pure black (faint grain/vignette) so `audit_film.py` G2 blank check stays meaningful.
- **Clean-up allowed:** hiding browser chrome, cropping, masking out the dev-only sidebar footer (plan badge/user block) by crop. **Not allowed:** editing UI text or drawing UI elements.

## 6. Composition & Craft Rules

- Remotion 4 in `marketing/citra-promo`, new composition replacing the v3 movements (v3 files deleted after v4 ships). `CitraPromo` stays 1920×1080 @ 120 fps, 10,800 frames (web ladder and `CitraFilm.tsx` contract unchanged). Rendered master 2560×1440.
- UI window: rounded 14 px, soft large shadow, floats on Day stage; no fake macOS traffic lights.
- Camera vocabulary: push-in, pull-out, lateral drift, 3D tilt (≤ 12°), whip-snap (≤ 0.35 s with directional motion blur), vertical pan. Every UI shot ≥ 1 move; no static UI hold > 1.5 s.
- Type beats: ≤ 6 words, Sentient ≥ 96 px (numbers ≥ 220 px), centered or left-third, max 2 lines.
- Cuts land on beats; Act boundaries land on bar lines; the first drop lands on shot 9.
- `CitraPoster` and `CitraTeaser` regenerated from v4 material (poster = shot 3/10 keyframe with clear center for the Play pill; teaser = 4 s seamless loop of real UI drift).

## 7. Audio

- Music: one royalty-free track (Pixabay Content License or CC0 preferred; CC-BY only with attribution added to README), ≥ 90 s or cleanly editable to exactly 90.0 s with a natural ending. **Owner picks from 3 candidates before the edit is locked.**
- Order of work (controller's call): owner picks the track together with approving this doc; capture and rough assembly start immediately, and all timings are snapped to the picked track. If the owner later swaps the track, the builder re-snaps timings (no re-capture). Free licenses only (Pixabay / CC0 / CC-BY with attribution); no paid tracks. If all candidates are rejected, the scout finds 3 more before the edit is locked.
- Edit music to 90.0 s (cuts on bar lines, crossfades), loudness −14 ±1 LUFS integrated, true peak ≤ −1 dBTP.
- Light sound design only: soft UI clicks on real clicks, one low hit on "never published". No synthesized score; `audio/make_music.py` retired.

## 8. Quality Gates

1. Existing automated oracle `scripts/audit_film.py` (G0 duration/audio/LUFS, G2 blank/freeze, G3 end hold, teaser loop) must pass on draft and master.
2. **Director gate (new, mandatory before master render):** controller reviews a 1-per-second contact sheet + full-res frames of the 30 fps draft as a viewer; plus a fresh "first-time viewer" critic answers: *What is this product? What problem? Which moment did you feel something? Where did you get bored or confused?* Any "bored/confused" moment is fixed before master render.
3. Readability: every type beat ≥ 96 px; key UI focus text ≥ 40 px at 1080p.
4. Dev-artifact scan: no forbidden strings visible (list in §2).
5. Web: `CitraFilm.test.tsx` + `wave1_2_3_remediation.test.tsx` green, `npm run build` green; VTT regenerated for v4 timings.

## 9. Constraints

- Work in a git worktree; commits use `chore(...)`/`docs(...)`/`test(...)` only (repo post-commit hook bumps the version on `feat`/`fix` and rewrites thesis `.tex` files). Explicit staging only.
- Never touch the owner's uncommitted thesis files in the main checkout.
- Deliver through the same `web/public/media/citra-film-v2/` file names (16 media + 2 `.vtt`), each media file < 90 MiB.
- Deploy only after owner approves the final film (no autonomous production deploy this round).

## 10. Left to the Builder

- Exact demo reference list content (within §5 rules), exact capture method for live motion, shot-10 interstitial vs overlay, exact easing curves, montage shot choice in #17, poster frame choice, sound-design placement, precise beat-snapped timings.
