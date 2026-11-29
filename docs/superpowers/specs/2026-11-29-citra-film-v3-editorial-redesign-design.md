# CITRA 90-Second Flagship Film v3.2 — Agency-Grade Editorial Craft & Causal Choreography Design

- **Date:** 2026-11-29 (v3.2 — post-3-expert adversarial review: Creative Director, Cinematographer/Editor, Remotion Builder)
- **Project:** CITRA (*Essay Integrity Checker `v3.91.3`*) — Tôn Đức Thắng University Capstone & `citra.io.vn`
- **Target Module:** `marketing/citra-promo/` → Web delivery in `web/public/media/citra-film-v2/`
- **Status:** Approved by user (Python DSP organic audio + native toggleable WebVTT `subtitles-vi.vtt` / `subtitles-en.vtt` tracks in `CitraFilm.tsx`)

---

## 1. Intent, Diagnosis & Why v3.2 Rejects Both v2 and Draft v3.1

### Diagnosis of Current Web Film (`v2.0.0` / `v3.75.2`)
Inspecting 9 keyframes of `CITRA_Promo_1080p120.mp4` beside live `citra.io.vn` (`01-landing-light.png`) exposed why v2 reads as "AI-generated":
1. **Slide-deck pagination:** 10/13 scenes share an identical PowerPoint header bar (eyebrow + English title + bordered Vietnamese box + bottom badge pills).
2. **Aesthetic whiplash:** Dark obsidian stages with glowing neon green/purple auroras, laser scanners, RGB glitches, and sci-fi node graphs clash violently with CITRA's calm, sunlit **Solva Warm Editorial** site (`#FAF8F3`, *Sentient* serif, restrained botanical art).
3. **Stale metrics & synthetic audio:** Hardcodes `v3.75.2` metrics (`98.58%`, `R01–R30`, `2,205+` tests) and a flat 120 BPM sawtooth/laser synth loop.

### Critical Traps Caught by Our 3-Expert Adversarial Review (and Fixed in v3.2)
After studying six elite open-source motion-craft systems (`Tejashmakwana/motionmaxxing`, `feitangyuan/onetake`, `AbubakrChan/product-launch-motion`, `echris6/motion-video-kit`, `hughminhphan/motion-kit`, `heygen-com/hyperframes`) and submitting draft v3.1 to **three independent ruthless critics** (Agency Creative Director, Cinematographer/Editor/Sound Designer, and Remotion Technical Architect), v3.2 eliminates every hidden failure mode before implementation:
1. **Banned raw dev QA PNGs (`report-halluc.png`, `report-autofix.png`, `teacher-class.png`):** Actual inspection revealed dev fixtures that destroy luxury credibility — mid-word broken filename `benchmark_16_sources_full_sh / owcase.pdf`, lowercase `kowalski M.`, loud dark-purple modal banner, leaked Vietnamese `SỬA:RETRACTED` tags in an English UI, the retracted Lancet fraud paper (`Mehra 2020`) falsely tagged green `✓ Auto-Repaired`, and `Enrolled Students: 1 (user)` next to `SHARED ACROSS 3 SUBMISSIONS`. **Fix:** 100% spotless, pixel-faithful Solva Editorial React/SVG UI components styled directly after `01-landing-light.png` (zero purple chrome, zero dev leaks, razor-sharp 4K vector legibility, zero PNG→vector seam jumps).
2. **Fixed scholarly logic (Two Contrasting Citations from One Thesis):** You cannot "Auto-Repair" a fabricated paper (`Kowalski 2024`) into a verified emerald citation. **Fix:** Track **one spotless manuscript (`thesis_2026.pdf`, 24 references)** carrying **two contrasting threads** end-to-end:
   - **`[2] Devlin et al. (2018)`** (real paper with year/venue drift) → **legitimately repaired in 1 click** to canonical emerald APA 7th / IEEE (`NAACL 2019`, real DOI) and saved to `Auto-Healed .DOCX`.
   - **`[3] Kowalski, M. (2024)`** (fabricated AI hallucination, `doi:10.9999/fake.2024`) → circled in vermilion ink → flagged `0 / 15+ libraries · Fabricated DOI` → **removed as fabricated** during Auto-Heal → **resurfaces identically across 3 classmates** in a realistic 42-student Thesis Cohort Radar (`Minh · Linh · Huy`).
3. **Eliminated CS acronym soup & disguised stat wall:** Stripped `GROBID TEI-XML`, `16D Features`, `Platt ECE 0.0405`, `B5`, `12ms/48ms/61ms`, and 8-number benchmark dumps from the screen. Every on-screen claim is plain, scholarly, and provably grounded in `v3.91.3`'s real benchmark categories (`Retracted Papers`: 0% Pure ML vs 100% CITRA; `Fake/Placeholder URLs`: 0% vs 100%; `120,000` audited papers · `99.67%` accuracy · `99.96%` OOD · `0` false accusations).
4. **Solved 90s silent fatigue:** Capped every unbroken framing at **`<= 5.5s`** (replacing v3.1's five 10.5–11.5s marathon slabs), trimmed opening brand reveal to `1.8s` so the real product enters at **`8.6s`**, deleted cliché `"Flagged in seconds. Repaired in one click."` copy, and shaped an accelerating Act III climax (`4.5s → 3.5s → 2.6s → 1.8s → lock`).
5. **Solved `CitraFilm.tsx` Play-Pill Collision, Seamless Teaser Loop & 10 KB AVIF Floor:** `CitraFilm.tsx` centers a dark Play pill directly over the poster and teaser inside `<SolvaPainterlyFrame>`. v3.2 adds two dedicated Remotion compositions:
   - **`CitraPoster`** (1 frame): Upper-third CITRA brand mark + **open dead-center safe zone for the dark Play pill** + lower-third iconic archival bibliography with vermilion hand-circled `[3] Kowalski · Fabricated DOI` (guaranteed `> 15 KB` AVIF, zero double floral borders).
   - **`CitraTeaser`** (4.0s @ 30fps, exact periodic loop `frame 0 === frame 120`): Calm, center-safe continuous verification motion along top/bottom editorial bands so `<video loop>` never stutters.
6. **Restrained Botanical Art (No Canva Wallpaper Spam):** `80%+` of runtime rests on serene `#FAF8F3` warm archival paper with subtle directional desk light; painterly botanical plates (`hero-bg.png`, `pricing-floral.png`) appear strictly for two museum-framed breath moments (Opening Stamp & Endcard).
7. **Honest Acoustic Audio (Zero Cheesy Python Bowed Cello):** Dropped synthetic bowed strings. Built around **DSP-honest warm Rhodes / felt electric piano + Karplus-Strong wooden marimba/harp plucks + clean resonant upright bass pluck + recorded-grade organic paper/pen/click foley** in one shared wooden chamber room IR (with optional `FluidSynth` + CC0 Salamander Grand Piano SF2 upgrade path if desired).
8. **Remotion Engineering Rigor:** Fast 30fps Gauntlet drafts via `--every-nth-frame=4 --image-format=jpeg` (exact `90.0s` + synced audio, avoiding `--fps 30` slow-motion trap); shared root carry layer in `Video.tsx` so carried objects never pop across `<Sequence>` boundaries; axis-aligned SVG motion blur strictly on rapid cardinal whip moves (zero expensive multi-sample blur at 120fps); zero `cv2` dependency in `audit_film.py`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Ship a **90.0-second (`10,800` frames @ `120 fps`)** flagship product film (`CitraPromo`) + dedicated **`CitraPoster`** + dedicated 4.0s seamless-loop **`CitraTeaser`** matching `citra.io.vn`'s exact Solva Warm Editorial elegance.
- Pass every **Motion-Craft Anti-Slop Gate (G0–G5)** plus a **fresh independent pixel-critic Gauntlet** before the final `1440p120` master render.
- Maintain **100% drop-in compatibility** with `web/public/media/citra-film-v2/`, `CitraFilm.tsx`, `CitraFilm.test.tsx`, `wave1_2_3_remediation.test.tsx`, and `audio/test_make_music.py`.
- Keep every metric 100% faithful to `v3.91.3` (`data/models/neuro_symbolic_benchmark_report.json`).

### Non-Goals
- Modifying CITRA's backend (`src/`), app routes, or `CitraFilm.tsx`'s video variant ladder API (only adding native HTML5 `<track kind="subtitles" />` elements for `subtitles-vi.vtt` and `subtitles-en.vtt` so viewers can toggle Vietnamese/English captions naturally without dirtying the rendered MP4 frames).
- Using external paid stock footage, voiceover narration, or migrating off Remotion 4.

### Anti-Goals (Hard FAIL — Delete, Never Justify)
- Any top slide header bar, corner HUD, scene counter (`01 / ...`), tracked-caps kicker, bottom pill strip, or pinned persistent subtitle bar repeating across 3+ shots (Gate G5, N8).
- Any purple modal chrome, dark neon obsidian glow, sweeping laser, RGB glitch, 3D-tilted UI card, click ripple ring, or pasted circular magnifying glass.
- Any unbroken static camera framing exceeding `5.5s`, or any unintentional frozen stretch `> 2.0s`.
- Any centered big-number stat slide (N7), cliché SaaS copy (`"Not just X. Y."`, `"Flagged in seconds"`), or web-footer endcard held past `1.4s` (Gate G3).
- Any raw dev QA screenshot showing broken filenames, test labels, or contradictory citation IDs.

---

## 3. Visual System, Motion Grammar & Audio Architecture

### 3.1 Palette & Surface Restraint (80% Archival Paper · 20% Botanical Accents)
- **Primary World (`80%+` of frames):** `#FAF8F3` warm archival paper with subtle directional upper-left desk key light (`#FFFDF9` → `#F4EFE4`, luma gradient `> 6%` so it reads as physical paper, never a flat swatch).
- **Elevated UI Surfaces:** `#FFFDF9`, crisp `1px solid rgba(28, 27, 24, 0.09)`, warm charcoal multi-layer contact shadow (`rgba(28, 27, 24, 0.05 / 0.14 / 0.10)`). Zero purple gradients anywhere.
- **Botanical Art (strictly 2 moments):** `hero-bg.png` (Opening Brand Stamp, `6.8–8.6s`) and `pricing-floral.png` (Closing Endcard, `86.0–90.0s`) mounted cleanly with generous ivory margins.
- **One Editorial Contrast Plate (`48.0–50.0s`, `2.0s`):** Matte book-print charcoal `#181715` with `#FAF8F3` *Sentient* typography — zero glow, zero grid.
- **Strict Semantic Ink Rule (K1):** Neutral charcoal `#1C1B18` and muted slate `#636058` carry 90% of ink; **Vermilion `#B83227`** strictly marks fabricated/hallucinated entries; **Warm Ochre `#B36B14`** strictly marks metadata drift or retracted papers; **Botanical Forest `#2E624A`** strictly marks verified/repaired truth.

### 3.2 Typography & Legibility (`theme.ts`)
- **`Sentient` (English display headlines ONLY, enforced by `isSentientSafe()`):** 64–92px (`6–8.5% H`), weight `300–400`, tracking `-0.03em`, max 2–6 words per beat. Never caret-typed; never paired with italic sans gimmicks.
- **`Source Serif 4`:** Real thesis bibliography prose and side-by-side abstract evidence quotes.
- **`Plus Jakarta Sans` & `JetBrains Mono`:** Clean UI controls, scholarly index names, and minimal rule identifiers inside authentic UI surfaces (Vietnamese diacritics supported cleanly for authentic cohort naming e.g. `Đồ án Tốt nghiệp CNTT 2026`).
- **Legibility Floor (Gate G1):** Every focal UI proof panel renders at **`1.6–2.0×` editorial scale** with primary readable copy **`>= 30px`** (`>= 28px` hard floor at 1080p) and fills `60–82%` of usable width.

### 3.3 Hand-Keyed Motion Library (`src/components/motionKit.ts`)
Pure deterministic `f(t)` primitives at `120 fps` (zero `will-change` on scaled wrappers):
- **Role-specific cubic-beziers:** `land (0.16, 1, 0.3, 1)`, `heavy (0.22, 1, 0.36, 1)`, `whip (0.76, 0, 0.24, 1)`, `leave (0.55, 0, 1, 0.45)`, `snap (0.08, 0.96, 0.2, 1)`.
- **Distance & mass duration:** `dur(px, weight)` scales move duration naturally to pixel distance and visual weight (`0.7` chip, `1.0` panel, `1.35` full stage).
- **Uneven reactive cascades:** `react(i)` = `[0, 4, 9, 15, 22, 30]` base 30fps frames (`×4` at 120fps) — never uniform staggers.
- **Asymmetric exits:** Exits run `0.60–0.65×` faster than entrances and accelerate out (`leave`), overlapping incoming arrivals by `2–3` frames (`8–12f` @ 120fps) so zero blank frames appear (Gate G2).
- **Physical Cursor (`<EditorialCursor />`):** Mounted on root top layer (immune to camera zoom, U12), `~50px` tall (`4.6% H`), curved Bezier travel with slight velocity lean (`±5°`), `6–10f` (`50–83ms`) pre-click park, **2f press squash (`scale 0.84` @ 30fps equiv = 8f @ 120fps) + target depress (`scale 0.96`) 1f later with crisp color lock — ZERO click ripple rings**.
- **Shared Root Carry Layer (`Video.tsx`):** Persistent carried containers (`[2] Devlin`, `[3] Kowalski`, `.DOCX` artifact, `[✓]` mark) live on a continuous root coordinate layer across act seams — guaranteeing sub-pixel continuity with zero `<Sequence>` mount pops.
- **Motion Blur Policy:** Native `120 fps` keeps smooth motion crisp; axis-aligned SVG `<feGaussianBlur stdDeviation="bx 0">` applies selectively ONLY during fast cardinal horizontal/vertical container whips (`>80 px/frame` @ 30fps equiv).

### 3.4 Shared-Room Acoustic Score & Foley (`audio/make_music.py`)
100% deterministic **48 kHz · 24-bit Stereo · exact `90.0s` (`4,320,000` samples)**, sharing ONE warm wooden chamber impulse response (`IR_CHAMBER`), verified by `audio/test_make_music.py` (`peak ∈ [0.74, 0.88]`, every 15s window `RMS > 0.022`, final 100ms fade `tail_rms < 0.008`, integrated loudness `-15.0 ± 1.5 LUFS`):
- **Default Zero-Dependency Palette (DSP-Honest Timbres — Zero Synthetic Cello):**
  - **Warm Felt Rhodes / Electric Piano:** Additive/FM damped hammer attack + warm bell tine + soft low-pass harmonic decay in **D Major / B Minor** (`Dmaj9 → Bm9 → Gmaj7 → A6/9`).
  - **Karplus-Strong Wooden Marimba / Soft Harp Plucks:** Organic physical-string plucked counter-melody providing forward motion through Act II without repetitive synth loops.
  - **Warm Resonant Upright Bass Pluck:** Clean fundamental + damped 2nd harmonic anchoring bar downbeats gently.
  - **Tactile Shared-Room Foley (sparingly placed — max 5 hero accents):** Fountain-pen paper scratch (`3.6s`), soft parchment lift (`6.8s`), muted trackpad clicks (`11.2s`, `27.8s`, `52.2s`), single low harmonic thud on `HALLUCINATION` lock (`25.0s`), soft warm marimba resolution chord on `Auto-Healed .DOCX` (`60.2s`).
- **Dynamic Silence & Ducking (S1–S5):** Explicit `0.45s` `−12 dB` musical drop right before `[3] Kowalski`'s vermilion circle (`3.2–3.65s`) and right before the `HALLUCINATION` stamp (`24.5–25.0s`); arrangement strips to solo Rhodes/felt piano from `85.5s` to a natural acoustic decay ending by `89.9s`.
- *(Optional User Upgrade: if user approves installing `fluidsynth` + a CC0 Salamander Grand Piano SF2, `make_music.py` can swap the Rhodes voice for real sampled grand piano while keeping identical timing & foley.)*

---

## 4. 90-Second Causal Beat Sheet (20 Crisp Shots · Max Unbroken Hold `<= 5.5s` · 100% Continuity)

> **One Thesis Throughout:** `thesis_2026.pdf` (24 references) carrying **three consistent citations**:
> - `[1] Vaswani et al. (2017)` — *Attention Is All You Need* (`VERIFIED`)
> - `[2] Devlin et al. (2018)` — *BERT* (wrong year `2018` → should be `2019` · `METADATA_ERROR` → **Auto-Repaired**)
> - `[3] Kowalski, M. (2024)` — *Quantum Hyper-Transformer for Autonomous Essay Grading*, `doi:10.9999/fake.2024` (`HALLUCINATION` → **Struck Out** → **Resurfaces across 3 classmates in Cohort Radar**)

### Movement I — The Quiet Crack (`00.0s – 08.6s`, `8.6s`)
| Beat | Time (Dur) | Framing & Surface | Action & Visual Causality | Seam Out |
| :--- | :--- | :--- | :--- | :--- |
| **1.1** | `00.0–03.2s` (`3.2s`) | Archival paper `#FAF8F3`, wide thesis bibliography (`72% W`) | Real references `[1] Vaswani`, `[2] Devlin (2018)`, `[3] Kowalski (2024)` sit calmly in `Source Serif 4`. Camera glides down from `[1]` to `[3]`. | Camera locks on `[3]`. |
| **1.2** | `03.2–06.8s` (`3.6s`) | Tight macro on `[3] Kowalski` (`80% W`) | `0.45s` quiet breath → **12fps-clock vermilion fountain-pen SVG stroke** circles `doi:10.9999/fake.2024` and strikes the bogus title. Crisp cut-on *Sentient* line above: **"Looks real. Doesn't exist."** | `[3]` lifts cleanly off the paper as a floating editorial card. |
| **1.3** | `06.8–08.6s` (`1.8s`) | Restrained `hero-bg.png` botanical frame | Fast, confident brand stamp: CITRA emblem arrives decelerating from `1.6×` beside `CITRA` (no sluggish 6s stall!). | Camera pushes straight through the lifted citation into the live app. |

### Movement II — Ingest & Federated Verification (`08.6s – 25.6s`, `17.0s`)
| Beat | Time (Dur) | Framing & Surface | Action & Visual Causality | Seam Out |
| :--- | :--- | :--- | :--- | :--- |
| **2.1** | `08.6–13.0s` (`4.4s`) | Solva Ivory workspace (`74% W`, clean minimal chrome matching `01-landing-light.png`) | `<EditorialCursor />` glides along curved Bezier carrying `thesis_2026.pdf`, parks `8f`, clicks (`11.2s`, 2f squash, no ring) → dropzone morphs (`morphRect`) into live extracted bibliography (`24 References · 12 Styles + VN Legal`). | Card expands right into Verification Queue (`one shape`). |
| **2.2** | `13.0–17.5s` (`4.5s`) | Magnified `1.6×` Citation Queue (`text >= 30px`) | `[1] Vaswani`, `[2] Devlin (2018)`, `[3] Kowalski (2024)` populate via uneven `react(i)` offsets. Camera tracks right into the live Library Waterfall panel. | Horizontal whip-pan (`0.35s`, cardinal blur) into Federated Libraries. |
| **2.3** | `17.5–21.8s` (`4.3s`) | Crisp Swiss Editorial Federated Stream (`76% W`, ivory + charcoal) | Fast kinetic verification pulses (`0.4–0.6s` beats): `ACL Anthology (128K)` ✓, `Crossref` ✓, `OpenAlex` ✓, `arXiv` ✓, `Retraction Watch` ✓, `Wayback Machine` ✓ — `[1] Vaswani` locks emerald **`VERIFIED`**; `[2] Devlin` flags ochre **`YEAR DRIFT: 2018 → 2019`**. | Focus tightens onto `[3] Kowalski` row. |
| **2.4** | `21.8–25.6s` (`3.8s`) | Tight macro on `[3] Kowalski` row (`1.85×`) | Every scholarly library returns `No match` (`0 / 15+ libraries`) → **`0.5s` silence drop (`24.5–25.0s`)** → vermilion **`HALLUCINATION`** verdict stamps cleanly into place (`25.0s`). | Cursor clicks `[3]` (`25.3s`) → rebound cut opens Forensic Inspector. |

### Movement III — Explainable Forensic Proof (`25.6s – 48.0s`, `22.4s`)
| Beat | Time (Dur) | Framing & Surface | Action & Visual Causality | Seam Out |
| :--- | :--- | :--- | :--- | :--- |
| **3.1** | `25.6–30.2s` (`4.6s`) | Clean Solva Split-Pane Debugger (`82% W`, zero purple/dev bugs) | Establishes the full CITRA Debugger workspace (`thesis_2026.pdf · CIS 84.0% · 24 refs`). Cursor selects `[3] Kowalski` on left pane; right pane snaps to `Inspecting Reference [3]`. | Smooth `1.8×` camera push into right Reasoning pane. |
| **3.2** | `30.2–35.4s` (`5.2s`) | Isolated `1.8×` Forensic Reasoning panel (`text >= 32px`) | Live plain-English Neuro-Symbolic verdict renders cleanly: **`Fabricated DOI prefix (10.9999)` · `0 / 15+ scholarly indexes` · `Title & Author overlap: 0.00`**. Symbolic guardrail chip **`R-FABRICATED-DOI`** locks cleanly (no acronym clutter). | Cursor glides up to **`[2] Devlin (2018)`** (`34.8s`) and clicks. |
| **3.3** | `35.4–40.6s` (`5.2s`) | Same container morphs (`morphRect`) to Metadata Diff for `[2] Devlin` | Side-by-side clean table highlights exact discrepancies: Year `2018` (ochre) → **`2019`** (forest), Venue `arXiv draft` → **`NAACL-HLT 2019`**, canonical DOI confirmed via Crossref + ACL Anthology. | Container widens smoothly into Abstract Evidence Alignment. |
| **3.4** | `40.6–45.5s` (`4.9s`) | Clean Editorial Two-Column Evidence Spread (`#FAF8F3`) | Left: **Thesis Sentence** quoting `[2]`. Right: **Source Abstract** from `Devlin et al. (2019)` with the exact matching evidence sentence highlighted in soft botanical mint + clean **`Supported Claim`** badge. | Pulls back briefly to show the 5-step Transparent Trace strip. |
| **3.5** | `45.5–48.0s` (`2.5s`) | Compact horizontal 5-Stage Trace strip (`76% W`) | Five calm steps illuminate sequentially (`Parse → Search 15+ DBs → Semantic Match → 68 Rules → Calibrated Verdict`), reinforcing *"No black box."* | Hard cut on peak motion into matte charcoal plate. |

### Movement IV — One-Click Auto-Remediation (`48.0s – 63.5s`, `15.5s`)
| Beat | Time (Dur) | Framing & Surface | Action & Visual Causality | Seam Out |
| :--- | :--- | :--- | :--- | :--- |
| **4.1** | `48.0–50.0s` (`2.0s`) | Matte book-print charcoal `#181715` (zero glow/grid) | Clean two-line *Sentient* editorial beat (zero cliché slogan): **"Every verified source repaired. / Every fabricated one removed."** | Hard cut on beat into Solva Auto-Remediation Studio. |
| **4.2** | `50.0–54.4s` (`4.4s`) | Solva Auto-Remediation Studio (`80% W`, warm ivory — NO purple modal!) | Format selector (`APA 7th` active · `IEEE` · `Harvard / TDTU` · `BibTeX`). Two clear action rows for our exact two citations: `#1 [2] Devlin (2018) → Auto-Repair` and `#2 [3] Kowalski (2024) → Remove Fabricated`. Cursor glides to **`Auto-Heal .DOCX`** and clicks (`52.2s`). | Click rebound isolates the dual repair choreography (`1.85×`). |
| **4.3** | `54.4–59.6s` (`5.2s`) | Isolated `1.85×` Live Repair Diff (`text >= 30px`) | **Scholarly truth performed:** On `[2] Devlin`, `2018` flips cleanly in place (fixed left anchor) into emerald **`2019 · NAACL-HLT · doi:10.18653/v1/N19-1423`**. Simultaneously below, `[3] Kowalski (2024)` receives a crisp vermilion strikethrough and **`Removed — Fabricated Source`** tag. | Both rows fold smoothly (`morphRect`) into a tactile `.DOCX` manuscript card. |
| **4.4** | `59.6–63.5s` (`3.9s`) | Clean ivory stage (`68% W`) | Tactile **`thesis_2026_healed.docx`** artifact card resolves with emerald seal (`23 Verified · 1 Repaired · 1 Fabricated Removed · Audit Log Included`). | Artifact card shrinks (`1.0 → 0.42`) and carries straight into Faculty Cohort. |

### Movement V — Cohort Scale, Honest Proof & Quiet Authority (`63.5s – 90.0s`, `26.5s` — Accelerating Climax!)
| Beat | Time (Dur) | Framing & Surface | Action & Visual Causality | Seam Out |
| :--- | :--- | :--- | :--- | :--- |
| **5.1** | `63.5–68.0s` (`4.5s`) | Solva Faculty Cohort Workspace (`82% W`, warm ivory) | Carried `.DOCX` card lands inside **`Đồ án Tốt nghiệp CNTT 2026`** (**`42 Students · 42 Submissions · Cohort Avg CIS 91.4`** — realistic cohort, zero dev bugs!). | Camera pushes directly into the Shared Hallucination Radar pane. |
| **5.2** | `68.0–73.0s` (`5.0s`) | Isolated `1.8×` **Shared AI Hallucination Radar** (`text >= 30px`) | **Story payoff:** Our exact fabricated paper **`[3] Kowalski, M. (2024)`** illuminates with vermilion badge **`SHARED ACROSS 3 SUBMISSIONS`** (`Minh N. · Linh T. · Huy P.`), proving cross-student AI hallucination detection instantly on mute. | Crisp `0.3s` cardinal push into Live Guardrail Proof. |
| **5.3** | `73.0–77.5s` (`4.5s`) | Pure archival ivory `#FAF8F3` — Live Guardrail Stress Test (`78% W`) | Two clean real-world OOD failure cases from CITRA's actual stress test (**`Retracted Papers`** & **`Fake / Placeholder URLs`**) compare side by side: Pure ML slips (`57.33%` muted slate rail) while CITRA's **68 deterministic rules** hold **`99.96%`** (forest emerald rail). | Tightens to single clean editorial proof beat. |
| **5.4** | `77.5–81.2s` (`3.7s`) | Pure archival ivory `#FAF8F3` (massive calm negative space) | One restrained editorial typography statement (NOT a 4-column stat wall): **"120,000 papers audited. / 99.67% accuracy. Zero false accusations."** (quiet single subline: `15+ scholarly libraries · 128,000 local papers · 68 formal rules`). | Crisp optical transition into closing botanical world. |
| **5.5** | `81.2–86.0s` (`4.8s`) | Serene horizontal sweep of thesis proof closing cleanly into single emerald verified mark `[✓]` (`3.2s` → `1.6s` contraction) | The checked manuscript folds cleanly back into the solitary emerald `[✓]` bracket, pulling back smoothly onto the sunlit `pricing-floral.png` warm ivory canvas. | `[✓]` contracts into CITRA mark arrival. |
| **5.6** | `86.0–90.0s` (`4.0s`) | `pricing-floral.png` gentle mat over `#FAF8F3` | CITRA mark arrives decelerating from `1.6×` (`86.0–87.6s`), `CITRA` and `citra.io.vn` settle cleanly beside/below (strictly **2 visual groups** — zero tagline/CTA button/colophon footer clutter!). Lands at **`88.75s`** → **1.25s resolved hold** (`88.75–90.0s`, Gate G3 PASS) as solo felt piano fades naturally to silence. | End (`10,800` frames). |

---

## 5. Dedicated Web Poster & Seamless 4s Teaser Compositions

To prevent `CitraFilm.tsx`'s centered dark Play pill (`Watch the film · 1:30`) from colliding with artwork or causing teaser loop jump-cuts:
1. **`CitraPoster` (`Root.tsx`, 1 frame, rendered at `2560×1440` → `poster-{2560,1280}.{avif,webp,jpg}`):**
   - Ground: Warm archival `#FAF8F3` paper with delicate organic texture & subtle botanical edge whisper (NO full inner floral frame, since `CitraFilm.tsx` already wraps the player in `<SolvaPainterlyFrame paintingSrc="/solva/usecase-2-bg.webp">`!).
   - **Upper third (`y: 12%–30%`):** Crisp `CITRA` emblem + editorial headline *"Verify every citation. Trace every source."*
   - **Dead center (`y: 36%–62%`):** Intentionally clean breathing space framed around the dark circular Play pill.
   - **Lower third (`y: 66%–88%`):** Iconic forensic manuscript card showing `[3] Kowalski, M. (2024)` circled in vermilion ink beside `0 / 15+ scholarly libraries · Fabricated DOI` — visually magnetic and guarantees `poster-1280.avif > 15 KB` (safely clearing `CitraFilm.test.tsx`'s `10,000`-byte check).
2. **`CitraTeaser` (`Root.tsx`, `120` frames @ `30 fps` = `4.0s`, rendered to `teaser-1080p.{av1,h264}.mp4`):**
   - **Mathematically periodic loop (`state(0) === state(4.0)`):** Subtle archival manuscript lines gently scroll/pulse with emerald `VERIFIED` and vermilion `HALLUCINATION` checks along the upper and lower visual thirds while dead center stays serene behind the Play pill — zero loop stutter!

---

## 6. Automated Quality Oracle & Independent Critic Gauntlet

1. **Automated Unit & Audio Tests:**
   - `cd marketing/citra-promo && npm test && npx tsc --noEmit` (asserts exact `90.0s @ 120fps`, 20 contiguous beats with max unbroken framing `<= 5.5s`, Sentient glyph safety, canonical `v3.91.3` metrics `120,000 / 99.67% / 99.96% / 57.33% / 0 / 68`, and `CitraPoster` / `CitraTeaser` registration).
   - `pytest marketing/citra-promo/audio/test_make_music.py` (`4,320,000` samples, 48kHz 24-bit stereo, peak `[0.70, 0.92]`, every 15s window `RMS > 0.015`, final 100ms tail `< 0.01`).
2. **Fast 30fps Moving Draft + Automated Oracle (`scripts/audit_film.py`):**
   - Render draft using **`npx remotion render CitraPromo out/draft_1080p30.mp4 --every-nth-frame=4 --image-format=jpeg --jpeg-quality=90`** (exact `90.0s @ 30fps` with synced audio in ~4–5 minutes).
   - `audit_film.py` (stdlib + `numpy` + `scipy` + `PIL` + `ffmpeg`/`ffprobe` rawvideo pipe — zero `cv2`):
     - **G0:** Decodes cleanly, `duration ∈ [89.9, 90.1]s`, audio present, integrated loudness `-16.5 <= LUFS <= -12.5`, true peak `<= -1.0 dBTP`.
     - **G2:** No flat blank stretch `> 3 frames` (`luma std < 1.5`); no unintended static freeze `> 2.0s` (`luma MAD < 0.08`).
     - **G3:** Resolved end hold (`luma MAD < 0.15` backward from `90.0s`) strictly within `0.6s–1.4s`; final shot `<= 10%` of runtime.
     - Generates a **20-frame full-film contact sheet**, **poster + Play-pill composite preview**, **teaser loop start/mid/end strip**, and **dense `±0.15s` transition strips** across major seams (`6.8s`, `8.6s`, `25.6s`, `48.0s`, `63.5s`, `73.0s`, `86.0s`).
3. **Fresh Independent Critic Gauntlet (Visual + Editorial Pixel Review):**
   - Spawn fresh critic subagent(s) inspecting ONLY the rendered draft sheets, Play-pill composite, transition strips, and `audit_film.py` numbers (zero builder rationalizations!) checking **G1 (`>= 28px` legibility)**, **G4 (one hero per frame)**, **G5 (zero page chrome)**, thumbnail readability, and mute clarity.
   - Fix all severity-1/2 defects, re-render 30fps draft, and pass verification critic (`SHIP`) BEFORE spending ~35 min on the final `1440p120` master + web ladder encode.
4. **Master Render, Web Ladder & CI Verification:**
   - Render `CitraPromo` (`1440p120` master), `CitraPoster` (`2560×1440` PNG), and `CitraTeaser` (`1080p30` 4s loop).
   - Run updated `scripts/encode_web.sh` → exact 16 files in `web/public/media/citra-film-v2/`.
   - Run `cd web && npx vitest run src/components/landing/CitraFilm.test.tsx src/__tests__/wave1_2_3_remediation.test.tsx`.

---

## 7. File Impact Summary & Builder Discretion

### Files Modified / Created
- `marketing/citra-promo/src/Root.tsx` — Register `CitraPromo` (`90s @ 120fps`), `CitraPoster` (`1f @ 1920×1080`, rendered at `1.333×`), and `CitraTeaser` (`4s @ 30fps`).
- `marketing/citra-promo/src/timeline.json` — 20-beat causal schedule (`90.0s`, `120 fps`, max shot `<= 5.5s`) + organic foley cues.
- `marketing/citra-promo/src/theme.ts` — Solva Warm Editorial v3.2 palette & typography tokens (zero neon, zero purple).
- `marketing/citra-promo/src/components/motionKit.ts` — Role-specific cubic-beziers, `dur()`, `react()`, Bezier cursor math, `isSentientSafe()`.
- `marketing/citra-promo/src/components/EditorialPrimitives.tsx` — `<PaperWorld />`, `<BotanicalFrame />`, `<EditorialCursor />`, `<MorphCard />`, `<FountainPenRedline />`.
- `marketing/citra-promo/src/scenes/sceneData.ts` — Unified `thesis_2026.pdf` story data (`[1] Vaswani`, `[2] Devlin 2018→2019`, `[3] Kowalski 2024`), 42-student cohort data, verified `v3.91.3` metrics & real OOD categories (`Retracted Papers`, `Fake/Placeholder URLs`).
- `marketing/citra-promo/src/scenes/Movement1Opening.tsx`, `Movement2Verification.tsx`, `Movement3Forensic.tsx`, `Movement4AutoHeal.tsx`, `Movement5CohortProofClose.tsx`, `CitraPoster.tsx`, `CitraTeaser.tsx` — Replacing legacy `Act1..5` and obsolete neon/loupe components.
- `marketing/citra-promo/src/Video.tsx` — Root carry layer + 5-movement continuous timeline + `<Audio src={staticFile('audio/soundtrack.wav')} />`.
- `marketing/citra-promo/audio/make_music.py` — Shared-room warm felt Rhodes + wooden marimba/harp + upright bass pluck + organic foley score.
- `marketing/citra-promo/scripts/audit_film.py` — Automated G0/G2/G3/LUFS/contact-sheet/Play-pill-composite oracle.
- `marketing/citra-promo/scripts/encode_web.sh` — Encodes `CitraPromo` master + `CitraTeaser` + `CitraPoster` into exact 16 files in `web/public/media/citra-film-v2/`.
- `marketing/citra-promo/src/__tests__/motion-and-timeline.test.ts`, `scene-copy.test.ts`, `README.md`.

### Left to the Builder
- Exact Bezier control points for cursor arcs, 12fps SVG redline stroke path coordinates, and micro-timing sub-frame polish within each beat.
- Musical voicing, harmonic inversions, velocity humanization, and chamber reverb wet/dry mix inside `audio/make_music.py` (or optional FluidSynth SF2 integration if user opts in).
- Exact color-contrast calibration and Play-pill clearance geometry verified visually in the Gauntlet contact-sheet & composite pass.
