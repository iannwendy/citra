# CITRA Film v3.2 — Solva Warm Editorial Launch Film (`CITRA v3.91.3`)

Programmatic 90-second launch film for **CITRA (`v3.91.3`)**, engineered with [Remotion](https://remotion.dev) at **true 120 fps (`10,800` frames · `90.0s`)** in the **Solva Warm Editorial** craft aesthetic (`80%+` archival ivory `#FAF8F3` paper world, strict semantic ink rule, zero neon or purple glow) for both the **Software Engineering Graduation Thesis Defense (Tôn Đức Thắng University)** and the official **`citra.io.vn`** landing page.

| Item | Specification |
| :--- | :--- |
| **Compositions** | `CitraPromo` (`1920×1080 @ 120fps`, scaled `1.333×` to `2560×1440`) · `CitraPoster` (`2560×1440` 1-frame still) · `CitraTeaser` (`1920×1080 @ 30fps`, seamless `4.0s` periodic loop) |
| **Masters** | `out/web_master_1440p120.mp4` (`2560×1440 @ 120fps`) · `out/poster.png` (`2560×1440`) · `out/teaser_1080p30.mp4` (`1920×1080 @ 30fps`) |
| **Web Delivery** | `web/public/media/citra-film-v2/` (16-asset hybrid `120fps` + `60fps` AV1 / HEVC / H.264 ladder + `4.0s` teaser loops + AVIF/WebP/JPG posters + toggleable `subtitles-vi.vtt` & `subtitles-en.vtt`) |
| **Audio Score** | Organic shared-room Python DSP soundtrack + foley (`48 kHz`, 24-bit stereo WAV → AAC `320 kbps`): damped felt Rhodes, Karplus-Strong marimba & harp, upright bass, and tactile desk foley in one wooden chamber IR (`-16.5 <= LUFS <= -12.5`, `<= -1.0 dBTP`) |
| **Typography** | `Sentient` (`300`/`400`) English display headlines (Latin-only safe) · `Plus Jakarta Sans` UI & Vietnamese cohort metadata · `Source Serif 4` bibliography prose · `JetBrains Mono` DOIs, rules & odometer telemetry |
| **Canonical Proof (`v3.91.3`)** | **`120,000`** benchmark samples (`18,000` held-out test) · **`99.67%`** Neuro-Symbolic accuracy · **`99.96%`** OOD guardrail vs **`57.33%`** Pure ML (`2,400` adversarial cases) · **`0`** false hallucinations (`6,480` verified support) · **`68`** rules · **`ECE = 0.0405`** |

---

## 5-Movement · 22-Beat Storyboard (`src/timeline.json`)

Every movement follows one unified thesis story — **`thesis_2026.pdf`** (`Minh Anh Nguyen · Ton Duc Thang University · 24 References`) tracking **`[1] Vaswani et al. (2017)`** (`VERIFIED`), **`[2] Devlin et al. (2018 -> 2019)`** (`YEAR DRIFT` → `NAACL-HLT 2019`), and **`[3] Kowalski, M. (2024)`** (`doi:10.9999/fake.2024` → `HALLUCINATION`).

### Movement I — The Quiet Crack (`00.0s – 08.6s`)
| Beat | Time | World | Choreography & Story |
| :---: | :--- | :---: | :--- |
| `1.1` | `00.0–03.2s` | Paper | Archival thesis bibliography sheet (`thesis_2026.pdf`), calm downward reading glide past `[1] Vaswani` and `[2] Devlin`. |
| `1.2` | `03.2–06.8s` | Paper | `1.45×` macro push onto `[3] Kowalski, M. (2024)`, explicit `0.45s` breath (`3.20–3.65s`), `12Hz` vermilion fountain-pen oval + strike (`3.60s`), cut-on headline `"Looks real. Doesn't exist."`, floating card lift. |
| `1.3` | `06.8–08.6s` | Botanical | Tactile page-turn onto sunlit `hero-bg.png` mat with unified `[Icon] CITRA` stamp decelerating cleanly before Movement II handoff. |

### Movement II — Ingest & Federated Verification (`08.6s – 25.6s`)
| Beat | Time | World | Choreography & Story |
| :---: | :--- | :---: | :--- |
| `2.1` | `08.6–13.0s` | Paper | Clean Solva upload workspace; curved Bezier cursor delivers `thesis_2026.pdf`, clicks (`11.2s`) → `morphRect` expands into parsed `24 References · 12 Styles + VN Legal`. |
| `2.2` | `13.0–17.5s` | Paper | Magnified `1.6×` Citation Queue populating via uneven `reactSec(i)` timing (`[1] Vaswani`, `[2] Devlin`, `[3] Kowalski`), ending in a `0.35s` horizontal whip-pan (`CardinalMotionBlur`). |
| `2.3` | `17.5–21.8s` | Paper | Federated Libraries matrix (`ACL Anthology 128K`, `Crossref`, `OpenAlex`, `arXiv`, `Retraction Watch`, `Wayback Machine`); `[1]` locks `VERIFIED`, `[2]` flags `YEAR DRIFT: 2018 → 2019`. |
| `2.4` | `21.8–25.6s` | Paper | Tight `1.85×` macro on `[3] Kowalski` (`0 / 15+ libraries`), `0.5s` stillness breath (`24.5–25.0s`), decisive vermilion `HALLUCINATION` stamp (`25.0s`), cursor click (`25.3s`) into Movement III. |

### Movement III — Explainable Forensic Proof (`25.6s – 48.0s`)
| Beat | Time | World | Choreography & Story |
| :---: | :--- | :---: | :--- |
| `3.1` | `25.6–30.2s` | Paper | Solva Split-Pane Forensic Debugger (`82% W`); left list locks `[3] Kowalski`, right inspector opens `Inspecting Reference [3]`. |
| `3.2` | `30.2–35.4s` | Paper | Isolated `1.8×` Forensic Reasoning panel (`10.9999` fake DOI prefix, `0 / 15+` indexes, `0.00` overlap, `R-FABRICATED-DOI`); cursor arcs to `[2] Devlin (2018)` tab and clicks (`34.8s`). |
| `3.3` | `35.4–40.6s` | Paper | Same container morphs (`morphRect`) into `[2] Devlin` Metadata Diff (`2018 → 2019`, `arXiv draft → NAACL-HLT 2019`, Crossref + ACL Anthology DOI). |
| `3.4` | `40.6–45.5s` | Paper | Editorial two-column Abstract Evidence Spread (`Thesis Sentence` vs `Source Abstract` with botanical mint highlight + `Supported Claim`). |
| `3.5` | `45.5–48.0s` | Paper | Compact 5-Stage Transparent Trace strip (`Parse → Search 15+ DBs → Semantic Match → 68 Rules → Calibrated Verdict`) + `"No black box."`, crisp `leave` exit into Beat 4.1. |

### Movement IV — One-Click Auto-Remediation (`48.0s – 63.5s`)
| Beat | Time | World | Choreography & Story |
| :---: | :--- | :---: | :--- |
| `4.1` | `48.0–50.0s` | Charcoal | Matte book-print charcoal `#181715` plate (`"Every verified source repaired. / Every fabricated one removed."`), hard cut at `50.0s`. |
| `4.2` | `50.0–54.4s` | Paper | Solva Auto-Remediation Studio (`APA 7th` active · `IEEE` · `Harvard · TDTU` · `BibTeX`); cursor clicks `Auto-Heal .DOCX` (`52.2s`, 2f press + 1f target depress). |
| `4.3` | `54.4–59.6s` | Paper | `1.85×` dual repair choreography: `[2] Devlin` repairs in place to `2019 · NAACL-HLT · doi:10.18653/v1/N19-1423`; `[3] Kowalski` receives `12Hz` vermilion strike + `Removed — Fabricated Source`. |
| `4.4` | `59.6–63.5s` | Paper | Both entries fold into `thesis_2026_healed.docx` (`23 Verified · 1 Repaired · 1 Fabricated Removed · Audit Log Included`) at `60.2s`, then morph into left-column root carry into Movement V. |

### Movement V — Cohort Scale, Honest Proof & Quiet Authority (`63.5s – 90.0s`)
| Beat | Time | World | Choreography & Story |
| :---: | :--- | :---: | :--- |
| `5.1` | `63.5–68.0s` | Paper | Carried `thesis_2026_healed.docx` docks into Solva Faculty Cohort (`Đồ án Tốt nghiệp CNTT 2026 · 42 Students · Cohort Avg CIS 91.4`), pushing smoothly into the Radar pane. |
| `5.2` | `68.0–73.0s` | Paper | Isolated `1.8×` Shared AI Hallucination Radar flagging `[3] Kowalski, M. (2024)` across `Minh N. · Linh T. · Huy P.` (`SHARED ACROSS 3 SUBMISSIONS`), exiting via `0.32s` cardinal whip. |
| `5.3` | `73.0–77.5s` | Paper | Live OOD Guardrail Stress Test (`2,400` cases): Pure ML `57.33%` vs CITRA `68` Rules `99.96%` (`<OdometerValue />`), plus `Retracted Papers` & `Fake / Placeholder URLs` (`0%` vs `100%`). |
| `5.4` | `77.5–81.2s` | Paper | Calm archival statement: `"120,000 papers audited. / 99.67% accuracy. Zero false accusations."` + `"15+ scholarly libraries · 128,000 local papers · 68 formal rules"`. |
| `5.5` | `81.2–86.0s` | Paper | Proof sheet contracts (`morphRect`) into solitary emerald `[✓]` `"Every claim traceable."` plaque over sunlit `pricing-floral.png` mat (`83.00s` pullback). |
| `5.6` | `86.0–90.0s` | Botanical | Unified `[Icon] CITRA` + `citra.io.vn` endcard overlaps smoothly across `85.94–86.34s` and clamps deterministically at `resolveAt = 88.75s` for an exact `1.25s` pixel-settled hold. |

---

## Compositions & Bilingual Captions

- **`CitraPromo`**: Main `90.0s @ 120fps` film (`out/web_master_1440p120.mp4`).
- **`CitraPoster`**: Dedicated `2560×1440` editorial still (`out/poster.png`) with an unobstructed center band (`y: 35%–63%`) reserved for `CitraFilm.tsx`'s Play pill overlay.
- **`CitraTeaser`**: Seamless `4.0s @ 30fps` (`120` frames) periodic loop (`out/teaser_1080p30.mp4`, zero audio) featuring dual counter-scrolling registry and citation strips with `grainOpacity={0}` so `frame[0]` and `frame[119]` wrap seamlessly.
- **Toggleable WebVTT Subtitles**: `web/public/media/citra-film-v2/subtitles-vi.vtt` and `subtitles-en.vtt` ship as `<track kind="subtitles">` in `CitraFilm.tsx` (`Tiếng Việt` default when `lang="vi"`, off by default when `lang="en"`), zero hardcoded subtitle burn-ins in the video stream.

---

## Commands: Test, Audio, Render, Audit & Encode

```bash
cd marketing/citra-promo

# 1) Unit tests & strict TypeScript check
npm test && npx tsc --noEmit

# 2) Synthesize deterministic 90.0s 48kHz 24-bit stereo soundtrack + foley (plus DSP tests)
../../.venv/bin/pytest audio/test_make_music.py -v
npm run music

# 3) Render dedicated poster, periodic teaser, and 1440p120 production master
npm run render:poster
npm run render:teaser
npm run render:web-master

# Optional quick 30fps draft + QA oracle
npm run render:draft30 && npm run audit

# 4) Run automated Quality Oracle (Gates G0, G2, G3, TEASER_LOOP) on the 1440p120 master
npm run audit:master

# 5) Encode 16-asset hybrid 120fps/60fps web delivery ladder to web/public/media/citra-film-v2/
npm run encode:web
```
