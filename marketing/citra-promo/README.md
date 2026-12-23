# CITRA landing film v5

The 90-second film follows two citations in a demo thesis. CITRA matches 47 in-text citations, checks the sources, and shows how to correct the year for [7] and review an unconfirmed DOI for [23]. The film then shows the verification details, classroom review, report export and Quick Check for a single citation.

The renderer samples the animation at 120 fps and produces 10,800 frames at 2560 × 1440. The original instrumental and sound effects run at 48 kHz stereo. The standalone MP4 includes selectable Vietnamese and English subtitles. The website loads separate WebVTT files from `web/public/media/citra-film-v2` and uses the v5 asset version for cache invalidation.

## Rebuild

Run from `marketing/citra-promo` with uv, FFmpeg and ffprobe available. The web encodes use libx264, libx265 and libsvtav1.

```sh
npm run setup:v5
npm run render:v5
npm run audit:master
npm run encode:web
npm run audit:web
npm run render:1080p120
```

- The master is `out/v5/CITRA_90s_1440p120.mp4`. After web encoding, `npm run render:1080p120` combines the smaller H.264 stream with both subtitle tracks in `out/v5/CITRA_90s_1080p120.mp4`. Review `out/v5/frames.jpg` and `out/v5/poster.png` before encoding.
- `v5/film.py` contains the edit points and scene choreography. `v5/art.py` uses the project’s Sentient and Inter fonts, logo and paintings. The crops in `v5/captures` come from the demo application captures described below. No running application is needed to render.
- `v5/score.py` generates the instrumental, clicks and paper sounds from scratch. The old music credit below applies only to v4.
- To revise one scene, run `out/v5/env/bin/python v5/render.py render --only 30` with its start time, then `out/v5/env/bin/python v5/render.py join`. Edit both WebVTT files before joining if the timing changes.
- `npm run encode:web` replaces the ten full-length web streams, two silent four-second loops and five posters. The player prefers smooth 120 fps playback, with 60 fps fallbacks for slower devices or connections.

---

<details>
<summary>Archived Remotion production notes for v4</summary>

# CITRA Film v4 — Keynote Launch Film ("Looks Real.")

Programmatic 90-second keynote product film for **CITRA**, built with [Remotion](https://remotion.dev) at **true 120 fps (`10,800` frames · `90.0 s`)** using **100% real-UI captures** from the live CITRA application and real verification pipeline (GROBID + free scholarly APIs + local ACL corpus). Designed for both the **Software Engineering Graduation Thesis Defense (Ton Duc Thang University)** and the official **`citra.io.vn`** landing page.

| Item | Specification |
| :--- | :--- |
| **Compositions** | `CitraPromo` (`1920×1080 @ 120fps`, scaled `1.333×` to `2560×1440`) · `CitraPoster` (`2560×1440` 1-frame still) · `CitraTeaser` (`1920×1080 @ 30fps`, `120` frames / `4.0 s` seamless loop) |
| **Masters** | `out/web_master_1440p120.mp4` (`2560×1440 @ 120fps`) · `out/poster.png` (`2560×1440`) · `out/teaser_1080p30.mp4` (`1920×1080 @ 30fps`) |
| **Web Delivery** | `web/public/media/citra-film-v2/` (16-asset hybrid `120fps` + `60fps` AV1 / HEVC / H.264 ladder + `4.0 s` teaser loops + AVIF/WebP/JPG posters + toggleable `subtitles-vi.vtt` & `subtitles-en.vtt`) |
| **Stages & Palette** | Night stage `#0D0D0B` with subtle 24 Hz grain · Day stage `#F3F1EC` · Ivory `#F4F1EA` · Ink `#1C1B18` · Vermilion `#C8372D` · Green `#1F6B4E` |
| **Typography** | `Sentient` (`300`/`400`) English keynote display headlines · `Plus Jakarta Sans` UI captures & labels |
| **Music & SFX** | **Infographic Technology — The_Mountain (Pixabay #167600, Pixabay Content License)** edited to `90.000 s` (`48 kHz` 24-bit stereo `public/audio/music_v4.wav`, `115 BPM`, `−14 ±1 LUFS`, true peak `≤ −1.0 dBTP`) + minimal tactile clicks (`sfx_click.wav`) & single sub hit (`sfx_low_hit.wav`) |
| **Canonical Proof** | **`120,000`** citations benchmarked · **`99.67%`** accuracy on **`18,000`** held-out citations · **`0`** false hallucination flags (**`6,480`** tested) |

---

## 3-Act · 18-Shot Storyboard (`src/v4/timeline.v4.json`)

The film follows one unified thesis case — *Transformer-based Automatic Essay Feedback* (**Nguyễn Minh Anh · Ton Duc Thang University · 14 pages · 47 references**), tracking **`[7] Devlin et al. (2021)`** (real `metadata_error` year drift → `2019`) and fabricated **`[23] Smith, J., & Nguyen, T. (2024)`** (`doi:10.9999/jecai.2024.0317` → `suspected_hallucination` / `R-FABRICATED-DOI`), plus classmates **Trần Linh** and **Phạm Huy** in **Đồ án Tốt nghiệp CNTT 2026**.

### Act I — "Looks real." (`00.00 s – 16.72 s` · Night · Music Intro)
| Shot | Time | Stage | Source / Copy | Choreography & Story |
| :---: | :--- | :---: | :--- | :--- |
| `1` | `00.00–03.68 s` | Night | `pdfRefPage` | 300 dpi demo thesis reference page emerging from darkness with shallow depth-of-field drift across `[16]–[18]`. |
| `2` | `03.68–06.29 s` | Night | `"47 references."` | Keynote type establish (`156 px` Sentient). |
| `3` | `06.29–09.94 s` | Night | `pdfRefPage` · `"This one looks real."` | Macro push onto `[23]` as the fabricated `10.9999` DOI ink glows vermilion. |
| `4` | `09.94–13.59 s` | Night | `"It was never published."` | Scale-in reveal with vermilion emphasis on `"never"` and single low sub hit (`sfx_low_hit.wav`). |
| `5` | `13.59–16.72 s` | Night | `"Generated by AI."` / `"Cited with confidence."` | Two-beat left-aligned thesis hook before the Night → Day transition. |

### Act II — The Product (`16.72 s – 66.81 s` · Day · Build & First Drop on Shot 9)
| Shot | Time | Stage | Source / Copy | Choreography & Story |
| :---: | :--- | :---: | :--- | :--- |
| `6` | `16.72–20.90 s` | Day | `"CITRA."` / `"Every citation, verified."` | Crisp Night → Day lockup (`[Icon] CITRA`) and subhead on Day stage `#F3F1EC`. |
| `7` | `20.90–27.16 s` | Day | `uploadDrop` | Live upload workspace (`Wide → Drop Zone Macro → Wide Start Check click`) retimed so drop & click land on beat (`sfx_click.wav`). |
| `8` | `27.16–33.42 s` | Day | `processing` · `"15+ scholarly libraries."` | Keynote beat into live verification pipeline progression (`Wide → Step 05 scholarly libraries macro`). |
| `9` | `33.42–41.77 s` | Day | `reportIssues` / `reportOverview` | Music drop on `reportOverview` → `Issues` filter click (`sfx_click.wav`) → rapid whip-snap macro onto flagged `[23]` card. |
| `10` | `41.77–49.07 s` | Day / Night | `ref23Detail` · `"Not found. Anywhere."` | 3-beat Night interstitial (`"Anywhere"` in vermilion) → Day macro on `[23]` details with vermilion sweep across the `10.9999` DOI comparison. |
| `11` | `49.07–54.81 s` | Day | `logicTrace` · `"Every verdict explained."` | Keynote beat into the Logic Trace panel showing Final Result and `R-FABRICATED-DOI`. |
| `12` | `54.81–61.07 s` | Day | `fixFormat` · `"Fixed in one click."` | Keynote beat into Fix & Format dialog (`[7] Devlin et al.` `2021 → 2019` repair). |
| `13` | `61.07–66.81 s` | Day | `teacherClass` · `"For every class."` | Keynote beat into Teacher Class view (`Đồ án Tốt nghiệp CNTT 2026`), highlighting `[23]` shared across 3 submissions. |

### Act III — Proof & Confidence (`66.81 s – 90.00 s` · Night → Day · Breakdown, Lift & Outro)
| Shot | Time | Stage | Source / Copy | Choreography & Story |
| :---: | :--- | :---: | :--- | :--- |
| `14` | `66.81–69.94 s` | Night | `"120,000"` / `"citations benchmarked"` | Beat-locked odometer counter (`300 px`). |
| `15` | `69.94–74.11 s` | Night | `"99.67%"` / `"accuracy on 18,000 held-out citations"` | Beat-locked odometer accuracy proof (`300 px`). |
| `16` | `74.11–77.77 s` | Night | `"0"` / `"false hallucination flags (6,480 tested)"` | Solitary ivory zero (`440 px`) with false-positive guardrail proof. |
| `17` | `77.77–84.03 s` | Day | `MONTAGE` (6 real captures) | Six beat-locked macro cuts (`uploadDrop`, `processing`, `reportIssues`, `logicTrace`, `fixFormat`, `teacherClass`), each with a distinct camera move. |
| `18` | `84.03–90.00 s` | Day | `"CITRA"` / `"citra.io.vn"` | Brand lockup + domain settling cleanly and clamping deterministically at `resolveAt = 88.72 s` (`~1.28 s` pixel-static end hold). |

---

## Demo Environment & Real-UI Capture

Every UI pixel in v4 comes directly from the running CITRA frontend + FastAPI backend + GROBID container against an isolated demo database outside the repository (`/Users/iannwendy/Desktop/DATN/citra-film-demo/`). **Nothing is mocked or manually drawn on top of UI screenshots** — only crop insets (hiding the dev-only sidebar footer), camera moves, shallow depth-of-field blur, and subtle optical highlight sweeps are applied.

- See [**`capture/demo/README.md`**](capture/demo/README.md) for complete instructions on starting GROBID + API + Vite against `film_demo.db`, verifying the story (`verify_demo.py`), rebuilding from `references.json`, and restoring `film_demo.golden.db` after live captures.
- Real-UI captures are saved at `1440×900 @2x` (`2880×1800`) into `public/v4/` and indexed in `src/v4/captures.json` (plus `pdfRefPage` rendered from the demo thesis PDF via PyMuPDF at 300 dpi):

```bash
cd marketing/citra-promo

# Capture all non-live UI stills and sequences (stack running on :8000 / :5173)
npm run capture:v4

# Capture live upload + processing sequences (restore golden DB afterwards; see capture/demo/README.md)
node capture/capture_v4.mjs --live

# Verify capture integrity, dimensions, focus rects & build out/v4-captures-grid.jpg
node capture/verify_v4.mjs

# Unit test the forbidden-string guard (capture/forbidden.mjs)
node --test capture/capture_v4.test.mjs
```

---

## Compositions & Bilingual Captions

- **`CitraPromo`** (`src/Video.tsx` → `src/v4/FilmV4.tsx`): Main `90.0 s @ 120 fps` film (`out/web_master_1440p120.mp4`, `2560×1440`), ignoring legacy v3 `grain` input props by design.
- **`CitraPoster`** (`src/v4/PosterV4.tsx`): Dedicated `2560×1440` still (`out/poster.png`) built from Shot 10 (`ref23Detail` + `"Not found. Anywhere."`) with an unobstructed center band (`y: 35%–63%`) for `CitraFilm.tsx`'s Play pill overlay.
- **`CitraTeaser`** (`src/v4/TeaserV4.tsx`): Seamless `4.0 s @ 30 fps` (`120` frames) periodic loop (`out/teaser_1080p30.mp4`, zero audio) featuring a periodic optical spotlight across the `[23]` entry and `10.9999` DOI above a calm center corridor (`grain={0}`).
- **Toggleable WebVTT Subtitles**: `web/public/media/citra-film-v2/subtitles-vi.vtt` and `subtitles-en.vtt` are preserved across web encodes and mounted as `<track kind="subtitles">` in `CitraFilm.tsx`.

---

## Commands: Test, Audio, Render, Audit & Encode

```bash
cd marketing/citra-promo

# 1) TypeScript check, v4 film contract tests, and capture guard tests
npm test && npx tsc --noEmit

# 2) Edit Pixabay #167600 track to 90.000 s, derive 115 BPM beatgrid, generate SFX & run audio/demo/audit tests
npm run music:v4
../../.venv/bin/pytest audio/test_edit_music_v4.py capture/demo/test_demo_data.py scripts/test_audit_film.py -v

# 3) Render poster, seamless teaser loop, and 1440p120 production master
npm run render:poster:v4
npm run render:teaser:v4
npm run render:web-master:v4

# Optional quick 30fps draft + QA oracle
npm run render:draft30 && npm run audit

# 4) Run automated Quality Oracle (Gates G0, G2, G3, TEASER_LOOP) on the 1440p120 master
npm run audit:master:v4

```

---

## Director-Gate QA Process

Every candidate cut goes through a two-stage verification loop before shipping:

1. **Automated Quality Oracle (`scripts/audit_film.py`)**:
   - **Gate `G0`**: Verifies video + audio streams, `89.9–90.1 s` total duration, audio/video duration sync (`|audio_dur - video_dur| <= 0.5 s` when `fps >= 60`), EBU R128 loudness (`-16.5 <= LUFS <= -12.5`), and true peak (`<= -1.0 dBTP`).
   - **Gate `G2`**: Checks all frames for blank stretches (`<= 3` frames with `luma_std < 1.5`) and checks pre-hold frames (`t < resolveAt - 0.1 s` at 30 Hz stride) for unintended freezes (`<= 2.0 s`).
   - **Gate `G3`**: Verifies the pixel-settled end hold (`1.2–1.4 s` for v4 shots; `0.6–1.4 s` legacy) and final shot duration (`<= 10%` of film duration).
   - **Gate `TEASER_LOOP`**: Verifies `3.9–4.1 s` duration, seamless loop boundary (`MAD(f0, f_last) < 2.0`), and calm center Play-pill band (`spatial_std < 12.0`).
   - Emits `report.json` plus `contact_sheet_20.jpg`, `sheet_1s.jpg`, `seam_strips.jpg`, `poster_with_play_pill.jpg`, and `teaser_loop_strip.jpg` into `out/qa/` (draft) or `out/qa-master/` (master).
2. **Independent Director-Gate Visual Critique**: Inspects the rendered draft (`contact_sheet_20.jpg`, `seam_strips.jpg`, `poster_with_play_pill.jpg`, `teaser_loop_strip.jpg`) for framing discipline (wide margins vs full-bleed macro), shallow-DoF subject padding (`>= 48 px`), typography hierarchy, beat-locked cut seams, Play-pill clearance, and end-card settle hold before locking the cut for the 1440p120 master render.
3. **Web Encode Spot-Check**: Extracts verification frames from `web/public/media/citra-film-v2/film-1080p.h264.mp4` (`5 s`, `12 s`, `35 s`, `46 s`, `70 s`, `87 s`) to inspect visual framing, color, and sharpness after transcoding.

---

## Music Credit

> **Infographic Technology — The_Mountain (Pixabay #167600, Pixabay Content License)**

</details>
