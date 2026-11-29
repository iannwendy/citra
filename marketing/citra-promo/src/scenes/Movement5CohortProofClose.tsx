import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import timeline from '../timeline.json';
import { C, F } from '../theme';
import {
  type Rect,
  clamp01,
  lerp,
  morphRect,
  progress,
  reactSec,
} from '../components/motionKit';
import {
  BotanicalMat,
  CardinalMotionBlur,
  EditorialHeadline,
  OdometerValue,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import {
  CANONICAL_METRICS,
  CITATIONS,
  COHORT_DATA,
  HEADLINES_EN,
  OOD_GUARDRAIL_CASES,
  THESIS_DOC,
} from './sceneData';
import type { MovementProps } from './Movement1Opening';

type BeatDef = (typeof timeline.beats)[number];

function getBeat(id: string): BeatDef {
  const beat = timeline.beats.find((b) => b.id === id);
  if (!beat) {
    throw new Error(`Missing beat "${id}" in timeline.json`);
  }
  return beat;
}

const BEAT_5_1 = getBeat('5.1');
const BEAT_5_2 = getBeat('5.2');
const BEAT_5_3 = getBeat('5.3');
const BEAT_5_4 = getBeat('5.4');
const BEAT_5_5 = getBeat('5.5');
const BEAT_5_6 = getBeat('5.6');

const RESOLVE_AT_SEC = (BEAT_5_6 as BeatDef & { resolveAt?: number }).resolveAt ?? 88.75;

// Beat 5.1 Solva Faculty Cohort Workspace (`82% W` = 1574px)
const COHORT_WORKSPACE_RECT: Rect = { x: 173, y: 130, w: 1574, h: 820 };

/**
 * Exact screen coordinates of Row #1 (`thesis_2026_healed.docx`) inside Beat 5.1's Cohort table.
 * Shared with `Video.tsx`'s Root Carry Layer (`HEALED_CARRY_FROM` -> `COHORT_ROW1_RECT`).
 */
export const COHORT_ROW1_RECT: Rect = { x: 203, y: 362, w: 814, h: 148 };

// Beat 5.5 Serene Proof Sheet -> Commanding Emerald `[✓]` + "Every claim traceable." Resolution Plaque
const PROOF_SHEET_RECT: Rect = { x: 340, y: 300, w: 1240, h: 480 };
const EMERALD_SEAL_RECT: Rect = { x: 420, y: 345, w: 1080, h: 390 };

const COHORT_EXTRA_SUBMISSIONS: ReadonlyArray<{
  id: string;
  filename: string;
  student: string;
  summary: string;
  cis: string;
  tone: 'ochre' | 'forest';
}> = [
  {
    id: 'linh',
    filename: 'nlp_grading_linh_t.pdf',
    student: 'Linh Tran',
    summary: '1 Flagged Source',
    cis: '78.5',
    tone: 'ochre',
  },
  {
    id: 'huy',
    filename: 'thesis_draft_huy_p.pdf',
    student: 'Huy Pham',
    summary: '1 Flagged Source',
    cis: '76.0',
    tone: 'ochre',
  },
];

const RADAR_STUDENT_CHIPS = [
  {
    name: COHORT_DATA.sharedHallucination.students[0],
    filename: THESIS_DOC.filename,
    refMatch: 'Ref [3] · Identical Fake DOI',
  },
  {
    name: COHORT_DATA.sharedHallucination.students[1],
    filename: 'nlp_grading_linh_t.pdf',
    refMatch: 'Ref [7] · Identical Fake DOI',
  },
  {
    name: COHORT_DATA.sharedHallucination.students[2],
    filename: 'thesis_draft_huy_p.pdf',
    refMatch: 'Ref [11] · Identical Fake DOI',
  },
] as const;

const SCALE_STATEMENT_TEXT = `${HEADLINES_EN.scaleHeadline}\n${HEADLINES_EN.scaleProof}`;

/**
 * Movement V — Cohort Scale, Honest Proof & Quiet Authority (`63.5s – 90.0s`).
 * Beat 5.1 (`63.5–68.0s`): Carried `thesis_2026_healed.docx` lands inside Solva Faculty Cohort
 *                         (`Đồ án Tốt nghiệp CNTT 2026 · 42 Students · 42 Submissions · Cohort Avg CIS 91.4`),
 *                         pushing smoothly into the Shared Hallucination Radar pane.
 * Beat 5.2 (`68.0–73.0s`): Isolated `1.8×` Shared AI Hallucination Radar (`>= 30px`) flagging
 *                         `[3] Kowalski, M. (2024)` with `SHARED ACROSS 3 SUBMISSIONS` across
 *                         `Minh N. · Linh T. · Huy P.` via uneven `reactSec(i)` steps.
 * Beat 5.3 (`73.0–77.5s`): Live OOD Guardrail Stress Comparison on `#FAF8F3` (`Retracted Papers` &
 *                         `Fake / Placeholder URLs`): Pure ML `57.33%` vs CITRA 68 Rules `99.96%`
 *                         via `<OdometerValue />`.
 * Beat 5.4 (`77.5–81.2s`): Single calm editorial statement (`"120,000 papers audited. / 99.67% accuracy. Zero false accusations."`)
 *                         + quiet subline with continuous subtle optical push.
 * Beat 5.5 (`81.2–86.0s`): Proof sheet contracts smoothly (`morphRect`) into solitary emerald `[✓]`,
 *                         pulling back onto sunlit `pricing-floral.png` over `#FAF8F3`.
 * Beat 5.6 (`86.0–90.0s`): CITRA mark arrives decelerating from `1.6×` (`86.0–87.55s`), `CITRA` and
 *                         `citra.io.vn` settle cleanly (strictly 2 visual groups, zero footer clutter),
 *                         clamping EVERY animation at `88.75s` for an exact `1.25s` hold (Gate G3 PASS).
 */
export const Movement5CohortProofClose: React.FC<MovementProps> = ({ tSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = tSec ?? frame / fps;

  // Cleanly inactive outside Movement V + seam entry headroom
  if (t < BEAT_5_1.start - 0.15 || t > BEAT_5_6.end + 0.05) {
    return null;
  }

  const timeOffset = t - frame / fps;

  // Clamp subtle PaperWorld key-light shift strictly at `88.75s` (`RESOLVE_AT_SEC`) for Gate G3 hold
  const keyLightU = clamp01((t - BEAT_5_1.start) / (RESOLVE_AT_SEC - BEAT_5_1.start));
  const lightX = lerp(-2, 4, keyLightU);
  const lightY = lerp(0, 3, keyLightU);

  // Entry fade from Movement IV (`63.48 -> 63.68s`, below the left-column root carry `.DOCX` card)
  const movementEnterAlpha = t < BEAT_5_1.start - 0.02 ? 0 : progress(t, BEAT_5_1.start - 0.02, 0.20, 'land');

  // --- Beat 5.1: Solva Faculty Cohort (`63.5s – 68.0s`) ---
  const showBeat51 = t <= BEAT_5_2.start + 0.26;
  const cohortSettleScale = lerp(0.96, 1.0, progress(t, BEAT_5_1.start - 0.02, 0.30, 'land'));
  const cohortReadDriftU = clamp01(
    (t - (BEAT_5_1.start + 0.45)) / (BEAT_5_2.start - 1.55 - (BEAT_5_1.start + 0.45)),
  );
  const cohortDriftY = lerp(5, -5, cohortReadDriftU);
  const cohortPushU = progress(t, BEAT_5_2.start - 1.55, 1.65, 'heavy'); // 66.45 -> 68.10s push into Radar pane
  const cohortPushScale = lerp(1.0, 1.24, cohortPushU);
  const cohortPushX = lerp(0, -250, cohortPushU);
  const cohortOpacity =
    t < BEAT_5_2.start - 0.35 ? 1 : 1 - progress(t, BEAT_5_2.start - 0.35, 0.48, 'leave');

  // Carried Row #1 docks cleanly underneath the root carry card (`63.80 -> 63.94s`);
  // right Radar pane fades in cleanly right as Row #1 lands (`63.65 -> 63.95s`).
  const row1DockOpacity = clamp01((t - (BEAT_5_1.start + 0.30)) / 0.14);
  const row1ConfirmPulse = progress(t, BEAT_5_1.start + 0.48, 0.42, 'snap');
  const radarPaneEnterU = progress(t, BEAT_5_1.start + 0.15, 0.30, 'land');
  const cohortRadarPreviewU = progress(t, BEAT_5_1.start + 1.55, 0.52, 'snap');

  // --- Beat 5.2: 1.8x Isolated Shared AI Hallucination Radar (`68.0s – 73.0s`) ---
  const whip52to53Start = BEAT_5_2.end - 0.32; // 72.68s
  const whip52to53End = BEAT_5_2.end; // 73.00s
  const showBeat52 = t >= BEAT_5_2.start - 0.16 && t <= whip52to53End + 0.06;
  const radarEnterU = progress(t, BEAT_5_2.start - 0.12, 0.40, 'land');
  const radarEnterScale = lerp(0.88, 1.0, radarEnterU);
  const radarDriftU = clamp01(
    (t - (BEAT_5_2.start + 0.25)) / (whip52to53Start - (BEAT_5_2.start + 0.25)),
  );
  const radarDriftScale = lerp(0.988, 1.018, radarDriftU);
  const radarDriftY = lerp(6, -6, radarDriftU);
  const whip52to53U = progress(t, whip52to53Start, 0.32, 'whip');
  const isWhipping52to53 = t >= whip52to53Start && t <= whip52to53End;
  const whipBlur52to53 = isWhipping52to53 ? Math.sin(Math.PI * whip52to53U) * 26 : 0;

  const radarTranslateX = -whip52to53U * 1960;
  const radarOpacity = clamp01(radarEnterU) * (1 - clamp01((whip52to53U - 0.84) / 0.16));

  const sharedBadgeU = progress(t, BEAT_5_2.start + 0.55, 0.30, 'snap'); // 68.55s
  const sharedBadgeActive = t >= BEAT_5_2.start + 0.55;
  const radarFooterU = progress(t, BEAT_5_2.start + 3.40, 0.42, 'land'); // 71.40s

  // --- Beat 5.3: Live OOD Guardrail Stress Test (`73.0s – 77.5s`) ---
  const showBeat53 = t >= whip52to53Start && t <= BEAT_5_3.end + 0.22;
  const stressEnterTranslateX = (1 - whip52to53U) * 1960;
  const stressEnterOpacity = t < whip52to53Start ? 0 : clamp01(whip52to53U / 0.20);
  const stressExitU = progress(t, BEAT_5_3.end - 0.34, 0.38, 'leave');
  const stressDriftU = clamp01(
    (t - (BEAT_5_3.start + 0.35)) / (BEAT_5_3.end - 0.35 - (BEAT_5_3.start + 0.35)),
  );
  const stressScale = lerp(0.99, 1.016, stressDriftU) * lerp(1.0, 0.94, stressExitU);
  const stressDriftY = lerp(5, -5, stressDriftU);
  const stressOpacity = stressEnterOpacity * (1 - stressExitU);

  const mlRailFillU = progress(t, BEAT_5_3.start + 0.25, 0.95, 'heavy'); // 73.25 -> 74.20s
  const citraRailFillU = progress(t, BEAT_5_3.start + 1.00, 1.05, 'land'); // 74.00 -> 75.05s
  const mlOdoProgress = clamp01((t - (BEAT_5_3.start + 0.25)) / 0.95);
  const citraOdoProgress = clamp01((t - (BEAT_5_3.start + 1.00)) / 1.05);

  // --- Beat 5.4: Single Calm Editorial Statement (`77.5s – 81.2s`) ---
  const showBeat54 = t >= BEAT_5_4.start - 0.14 && t <= BEAT_5_4.end + 0.16;
  const beat54EnterU = progress(t, BEAT_5_4.start - 0.10, 0.26, 'land');
  const beat54ExitU = progress(t, BEAT_5_4.end - 0.34, 0.36, 'leave');
  const beat54SpanU = clamp01((t - BEAT_5_4.start) / (BEAT_5_4.end - BEAT_5_4.start));
  const beat54DriftScale = lerp(0.986, 1.014, beat54SpanU);
  const beat54DriftY = lerp(6, -6, beat54SpanU);
  const beat54Opacity = beat54EnterU * (1 - beat54ExitU);

  const beat54RuleU = progress(t, BEAT_5_4.start + 1.32, 0.62, 'land'); // 78.82 -> 79.44s
  const beat54SublineU = progress(t, BEAT_5_4.start + 1.52, 0.55, 'land'); // 79.02 -> 79.57s

  // --- Beat 5.5: Proof Sheet -> Commanding Emerald `[✓]` + "Every claim traceable." -> Botanical Mat ---
  const showProofSheet = t >= BEAT_5_5.start - 0.10 && t <= BEAT_5_6.start + 0.22;
  const proofEnterU = progress(t, BEAT_5_5.start - 0.08, 0.34, 'land');
  const proofSweepX = lerp(56, 0, progress(t, BEAT_5_5.start - 0.04, 1.65, 'heavy'));

  // Fold proof sheet (`82.85 -> 83.95s`) into commanding emerald seal + "Every claim traceable." plaque
  const foldToSealU = progress(t, BEAT_5_5.start + 1.65, 1.10, 'land');
  const activeProofRect = morphRect(PROOF_SHEET_RECT, EMERALD_SEAL_RECT, foldToSealU);
  const proofListAlpha = 1 - clamp01((foldToSealU - 0.08) / 0.36);
  const emeraldBracketAlpha = clamp01((foldToSealU - 0.42) / 0.42);

  // Pull back onto sunlit `pricing-floral.png` mat (`83.00s -> 84.15s`) so 84.18s shines over botanical mat
  const pullbackStart = BEAT_5_5.start + 1.80; // 83.00s
  const pullbackEnterU = progress(t, pullbackStart, 1.15, 'land');
  const pullbackScale = lerp(1.06, 1.0, pullbackEnterU);

  // Continuous gentle optical push across Beat 5.5 seal (`83.5 -> 85.75s`), overlapping Beat 5.6 (`85.82 -> 86.14s`)
  const sealExitU = progress(t, BEAT_5_6.start - 0.18, 0.32, 'whip');
  const sealDriftU = clamp01((t - (BEAT_5_5.start + 2.30)) / (BEAT_5_6.start - 0.25 - (BEAT_5_5.start + 2.30)));
  const sealBreathScale = lerp(0.985, 1.015, sealDriftU) * lerp(1.0, 0.78, sealExitU);
  const sealDriftY = lerp(5, -5, sealDriftU);
  const sealTotalOpacity = proofEnterU * (1 - sealExitU);

  // --- Shared Sunlit Botanical World across Beat 5.5 Pullback & Beat 5.6 Endcard (`83.00s – 90.0s`) ---
  // Every dynamic curve is STRICTLY clamped at `RESOLVE_AT_SEC` (`88.75s`) so `88.75–90.0s`
  // measures as an exact `1.25s` pixel-settled hold (Gate G3 PASS).
  const endcardEnterStart = BEAT_5_6.start - 0.06; // 85.94s -> 86.34s unified arrival overlapping Beat 5.5 exit
  const endcardEnterDur = 0.40;
  const showBotanicalEndWorld = t >= pullbackStart;
  const botanicalDriftProgress = clamp01((t - pullbackStart) / (RESOLVE_AT_SEC - pullbackStart));
  const veilLiftU = clamp01((t - endcardEnterStart) / (RESOLVE_AT_SEC - endcardEnterStart));
  const botanicalVeilOpacity = lerp(0.28, 0.14, veilLiftU);

  // --- Beat 5.6: Unified CITRA Mark + Domain Arrival (`85.94s – 88.75s`) + Hold (`88.75s – 90.0s`) ---
  const showEndcardLockup = t >= endcardEnterStart;
  const plaqueEnterU = progress(t, endcardEnterStart, endcardEnterDur, 'land');
  const plaqueScale = lerp(0.96, 1.0, plaqueEnterU);

  // Unified `[CITRA Icon] CITRA` lockup arrives right with the card (`85.94 -> 86.34s`, zero empty frosted shell)
  const logoDecelU = progress(t, endcardEnterStart, 1.45, 'land');
  const lockupScale = lerp(1.32, 1.0, logoDecelU);
  const lockupOpacity = plaqueEnterU;

  const wordmarkU = progress(t, endcardEnterStart, 1.35, 'land');
  const wordmarkTracking = lerp(0.015, -0.025, wordmarkU);

  // Visual Group 2 (`citra.io.vn`) emerges right with the card (`85.94 -> 86.34s`) and settles smoothly up to `RESOLVE_AT_SEC` (`88.75s`)
  const domainSpan = Math.max(0.1, RESOLVE_AT_SEC - endcardEnterStart); // 85.94 -> 88.75s
  const domainLinearU = clamp01((t - endcardEnterStart) / domainSpan);
  const domainEase = 1 - Math.pow(1 - domainLinearU, 1.45);
  const domainOpacity = plaqueEnterU;
  const domainTranslateY = lerp(8, 0, domainEase);
  const domainTracking = lerp(0.045, 0.015, domainEase);
  const group1CenterOffsetY = lerp(8, 0, domainEase);

  const kowalski = CITATIONS[2];
  const vaswani = CITATIONS[0];
  const devlin = CITATIONS[1];

  return (
    <AbsoluteFill style={{ opacity: movementEnterAlpha, overflow: 'hidden' }}>
      <PaperWorld keyLightShiftX={lightX} keyLightShiftY={lightY}>
        {/* Beat 5.1: Solva Faculty Cohort Workspace (`Đồ án Tốt nghiệp CNTT 2026`) */}
        {showBeat51 && cohortOpacity > 0.005 && (
          <div
            style={{
              position: 'absolute',
              left: COHORT_WORKSPACE_RECT.x,
              top: COHORT_WORKSPACE_RECT.y,
              width: COHORT_WORKSPACE_RECT.w,
              height: COHORT_WORKSPACE_RECT.h,
              opacity: cohortOpacity,
              transform: `translate3d(${cohortPushX.toFixed(2)}px, ${cohortDriftY.toFixed(2)}px, 0) scale(${(
                cohortSettleScale * cohortPushScale
              ).toFixed(4)})`,
              transformOrigin: '74% 52%',
            }}
          >
            <SolvaCard
              radius={24}
              elevation="lg"
              style={{
                width: '100%',
                height: '100%',
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {/* Clean Solva Faculty Cohort Top Bar */}
              <div
                style={{
                  height: 76,
                  padding: '0 36px',
                  borderBottom: `1px solid ${C.line}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  flexShrink: 0,
                  boxSizing: 'border-box',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <Img
                    src={staticFile('brand/citra-logo.png')}
                    style={{ width: 28, height: 28, objectFit: 'contain' }}
                  />
                  <span
                    style={{
                      fontFamily: F.display,
                      fontSize: 23,
                      fontWeight: 400,
                      letterSpacing: '-0.02em',
                      color: C.ink,
                    }}
                  >
                    {HEADLINES_EN.brandMark}
                  </span>
                  <span style={{ color: C.lineStrong, fontSize: 20 }}>·</span>
                  <span
                    style={{
                      fontFamily: F.sans,
                      fontSize: 19,
                      fontWeight: 500,
                      color: C.muted,
                    }}
                  >
                    Faculty Cohort
                  </span>
                </div>

                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 17,
                    fontWeight: 600,
                    color: C.inkSoft,
                    backgroundColor: C.sand,
                    border: `1px solid ${C.line}`,
                    padding: '8px 18px',
                    borderRadius: 10,
                  }}
                >
                  {COHORT_DATA.summaryLine}
                </div>
              </div>

              {/* Cohort Title Strip (`94px` exact height matching `COHORT_ROW1_RECT.y`) */}
              <div
                style={{
                  height: 94,
                  padding: '0 36px',
                  borderBottom: `1px solid ${C.line}`,
                  backgroundColor: C.ivory,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  flexShrink: 0,
                  boxSizing: 'border-box',
                }}
              >
                <div>
                  <div
                    style={{
                      fontFamily: F.sans,
                      fontSize: 31,
                      fontWeight: 700,
                      color: C.ink,
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {COHORT_DATA.courseName}
                  </div>
                  <div
                    style={{
                      fontFamily: F.sans,
                      fontSize: 17,
                      color: C.muted,
                      marginTop: 2,
                    }}
                  >
                    Capstone Integrity Cohort · Automated Citation Audit
                  </div>
                </div>

                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 19,
                    fontWeight: 700,
                    color: C.forest,
                    backgroundColor: C.mint,
                    border: '1px solid rgba(46, 98, 74, 0.30)',
                    padding: '9px 20px',
                    borderRadius: 10,
                  }}
                >
                  Cohort Avg CIS {COHORT_DATA.avgCis.toFixed(1)}
                </div>
              </div>

              {/* Two-Column Cohort Body */}
              <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
                {/* Left Column: Cohort Submissions (874px wide; inner padding 24px 30px -> Row 1 y=362) */}
                <div
                  style={{
                    width: 874,
                    borderRight: `1px solid ${C.lineStrong}`,
                    padding: '24px 30px',
                    backgroundColor: C.paper,
                    display: 'flex',
                    flexDirection: 'column',
                    boxSizing: 'border-box',
                  }}
                >
                  <div
                    style={{
                      height: 24,
                      marginBottom: 14,
                      fontFamily: F.mono,
                      fontSize: 16,
                      fontWeight: 600,
                      color: C.muted,
                      letterSpacing: '0.03em',
                      display: 'flex',
                      alignItems: 'center',
                    }}
                  >
                    SUBMISSIONS · 42 OF 42 AUDITED
                  </div>

                  {/* Row #1 (`COHORT_ROW1_RECT` target for carried `thesis_2026_healed.docx`) */}
                  <div
                    style={{
                      height: COHORT_ROW1_RECT.h,
                      opacity: row1DockOpacity,
                      backgroundColor: '#F4F9F6',
                      border: `1.5px solid rgba(46, 98, 74, ${lerp(0.26, 0.56, row1ConfirmPulse).toFixed(3)})`,
                      borderRadius: 14,
                      padding: '22px 26px',
                      boxSizing: 'border-box',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 18,
                      marginBottom: 20,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 27,
                          fontWeight: 700,
                          color: C.ink,
                        }}
                      >
                        {THESIS_DOC.healedFilename}
                      </div>
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 22,
                          color: C.muted,
                          marginTop: 8,
                        }}
                      >
                        {THESIS_DOC.author} · 23 Verified · 1 Repaired · 1 Removed
                      </div>
                    </div>

                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 21,
                        fontWeight: 700,
                        color: C.forest,
                        backgroundColor: C.mint,
                        padding: '9px 18px',
                        borderRadius: 10,
                        flexShrink: 0,
                      }}
                    >
                      CIS 94.2 · HEALED
                    </div>
                  </div>

                  {/* Rows #2..#3 populate unevenly via `reactSec(idx)` (3 airy rows matching Beat 5.2 Radar) */}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                    {COHORT_EXTRA_SUBMISSIONS.map((sub, idx) => {
                      const subU = progress(
                        t,
                        BEAT_5_1.start + 0.55 + reactSec(idx),
                        0.30,
                        'land',
                      );
                      const isForest = sub.tone === 'forest';
                      return (
                        <div
                          key={sub.id}
                          style={{
                            height: 148,
                            opacity: subU,
                            transform: `translate3d(0, ${((1 - subU) * 12).toFixed(2)}px, 0)`,
                            backgroundColor: C.ivory,
                            border: `1px solid ${C.line}`,
                            borderRadius: 14,
                            padding: '22px 26px',
                            boxSizing: 'border-box',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            gap: 18,
                          }}
                        >
                          <div style={{ minWidth: 0 }}>
                            <div
                              style={{
                                fontFamily: F.mono,
                                fontSize: 26,
                                fontWeight: 600,
                                color: C.ink,
                              }}
                            >
                              {sub.filename}
                            </div>
                            <div
                              style={{
                                fontFamily: F.sans,
                                fontSize: 22,
                                color: C.muted,
                                marginTop: 8,
                              }}
                            >
                              {sub.student} · {sub.summary}
                            </div>
                          </div>

                          <div
                            style={{
                              fontFamily: F.mono,
                              fontSize: 21,
                              fontWeight: 700,
                              color: isForest ? C.forest : C.ochre,
                              backgroundColor: isForest ? C.mint : C.ochreSoft,
                              padding: '9px 18px',
                              borderRadius: 10,
                              flexShrink: 0,
                            }}
                          >
                            CIS {sub.cis}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Right Column: Shared Hallucination Radar Preview (fades in cleanly after Row #1 lands) */}
                <div
                  style={{
                    flex: 1,
                    backgroundColor: C.ivory,
                    padding: '24px 32px',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    boxSizing: 'border-box',
                    opacity: radarPaneEnterU,
                  }}
                >
                  <div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 16,
                        fontWeight: 600,
                        color: C.muted,
                        letterSpacing: '0.03em',
                      }}
                    >
                      SHARED HALLUCINATION RADAR
                    </div>

                    <div
                      style={{
                        marginTop: 18,
                        backgroundColor: '#FDF7F6',
                        border: `1.5px solid rgba(184, 50, 39, ${lerp(0.18, 0.44, cohortRadarPreviewU).toFixed(3)})`,
                        borderRadius: 16,
                        padding: '24px 26px',
                        opacity: clamp01(0.45 + 0.55 * cohortRadarPreviewU),
                      }}
                    >
                      <div
                        style={{
                          display: 'inline-block',
                          fontFamily: F.mono,
                          fontSize: 17,
                          fontWeight: 700,
                          color: C.vermilion,
                          backgroundColor: C.vermilionSoft,
                          border: '1px solid rgba(184, 50, 39, 0.35)',
                          padding: '6px 14px',
                          borderRadius: 8,
                          transform: `scale(${lerp(1.12, 1.0, cohortRadarPreviewU).toFixed(4)})`,
                          transformOrigin: '0% 50%',
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.badge}
                      </div>

                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 29,
                          fontWeight: 700,
                          color: C.ink,
                          marginTop: 18,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.shortLabel}
                      </div>

                      <div
                        style={{
                          fontFamily: F.serif,
                          fontSize: 21,
                          lineHeight: 1.4,
                          color: C.inkSoft,
                          marginTop: 8,
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.title}
                      </div>

                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 19,
                          color: C.vermilion,
                          marginTop: 14,
                        }}
                      >
                        doi:{COHORT_DATA.sharedHallucination.doi}
                      </div>

                      <div
                        style={{
                          marginTop: 22,
                          paddingTop: 18,
                          borderTop: '1px solid rgba(184, 50, 39, 0.18)',
                          fontFamily: F.sans,
                          fontSize: 22,
                          fontWeight: 600,
                          color: C.ink,
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.studentsDisplay}
                      </div>
                    </div>
                  </div>

                  <div
                    style={{
                      fontFamily: F.sans,
                      fontSize: 20,
                      color: C.muted,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      paddingTop: 16,
                      borderTop: `1px solid ${C.line}`,
                    }}
                  >
                    <span>Cluster Match · 3 / 42 Theses</span>
                    <span style={{ fontFamily: F.mono, fontWeight: 700, color: C.vermilion }}>
                      Inspect Cluster →
                    </span>
                  </div>
                </div>
              </div>
            </SolvaCard>
          </div>
        )}

        {/* Beats 5.2 -> 5.3 share CardinalMotionBlur ONLY during the crisp 0.32s cardinal whip */}
        {(showBeat52 || showBeat53) && (
          <CardinalMotionBlur bx={whipBlur52to53} by={0}>
            {/* Beat 5.2: Isolated 1.8x Shared AI Hallucination Radar (`text >= 30px`) */}
            {showBeat52 && radarOpacity > 0.005 && (
              <AbsoluteFill
                style={{
                  alignItems: 'center',
                  justifyContent: 'center',
                  opacity: radarOpacity,
                  transform: `translate3d(${radarTranslateX.toFixed(2)}px, ${radarDriftY.toFixed(2)}px, 0) scale(${(
                    radarEnterScale * radarDriftScale
                  ).toFixed(4)})`,
                  transformOrigin: '50% 50%',
                }}
              >
                <SolvaCard
                  radius={24}
                  elevation="lg"
                  padding="38px 48px"
                  style={{
                    width: 1520,
                    border: `1.5px solid ${
                      sharedBadgeActive ? 'rgba(184, 50, 39, 0.38)' : C.lineStrong
                    }`,
                  }}
                >
                  {/* Header */}
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      justifyContent: 'space-between',
                      paddingBottom: 20,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 32,
                        fontWeight: 700,
                        color: C.ink,
                        letterSpacing: '-0.02em',
                      }}
                    >
                      Shared AI Hallucination Radar
                    </div>
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 24,
                        fontWeight: 500,
                        color: C.muted,
                      }}
                    >
                      {COHORT_DATA.courseName} · {COHORT_DATA.submissions} Submissions
                    </div>
                  </div>

                  {/* Hero Flagged Entry: `[3] Kowalski, M. (2024)` */}
                  <div
                    style={{
                      marginTop: 26,
                      backgroundColor: '#FDF7F6',
                      border: '1.5px solid rgba(184, 50, 39, 0.32)',
                      borderRadius: 18,
                      padding: '28px 34px',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 24,
                      }}
                    >
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 40,
                          fontWeight: 700,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.shortLabel}
                      </div>

                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 25,
                          fontWeight: 700,
                          letterSpacing: '0.04em',
                          color: C.vermilion,
                          backgroundColor: C.vermilionSoft,
                          border: `2px solid ${C.vermilion}`,
                          borderRadius: 10,
                          padding: '10px 24px',
                          opacity: sharedBadgeActive ? clamp01(sharedBadgeU / 0.35) : 0.2,
                          transform: `scale(${lerp(1.18, 1.0, sharedBadgeU).toFixed(4)})`,
                          transformOrigin: '50% 50%',
                          flexShrink: 0,
                        }}
                      >
                        {COHORT_DATA.sharedHallucination.badge}
                      </div>
                    </div>

                    <div
                      style={{
                        fontFamily: F.serif,
                        fontSize: 31,
                        lineHeight: 1.36,
                        color: C.inkSoft,
                        marginTop: 12,
                      }}
                    >
                      {COHORT_DATA.sharedHallucination.title}
                    </div>

                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 24,
                        fontWeight: 600,
                        color: C.vermilion,
                        marginTop: 10,
                      }}
                    >
                      doi:{COHORT_DATA.sharedHallucination.doi} · {kowalski.dbConsensus} · {kowalski.guardrailRule}
                    </div>
                  </div>

                  {/* Three Classmate Chips resolving unevenly via `reactSec(i)` */}
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr 1fr',
                      gap: 22,
                      marginTop: 24,
                    }}
                  >
                    {RADAR_STUDENT_CHIPS.map((chip, idx) => {
                      const cardU = progress(
                        t,
                        BEAT_5_2.start + 1.15 + reactSec(idx),
                        0.38,
                        'land',
                      );
                      const chipLockAt = BEAT_5_2.start + 2.10 + reactSec(idx) * 2.2;
                      const chipLocked = t >= chipLockAt;
                      const chipLockU = progress(t, chipLockAt, 0.30, 'snap');

                      return (
                        <div
                          key={chip.name}
                          style={{
                            opacity: cardU,
                            transform: `translate3d(0, ${((1 - cardU) * 16).toFixed(2)}px, 0)`,
                            backgroundColor: chipLocked ? '#FDF7F6' : C.ivory,
                            border: `1.5px solid ${
                              chipLocked ? 'rgba(184, 50, 39, 0.42)' : C.lineStrong
                            }`,
                            borderRadius: 16,
                            padding: '24px 26px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 10,
                          }}
                        >
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'space-between',
                            }}
                          >
                            <span
                              style={{
                                fontFamily: F.sans,
                                fontSize: 32,
                                fontWeight: 700,
                                color: C.ink,
                                letterSpacing: '-0.02em',
                              }}
                            >
                              {chip.name}
                            </span>
                            <span
                              style={{
                                width: 12,
                                height: 12,
                                borderRadius: 999,
                                backgroundColor: chipLocked ? C.vermilion : C.faint,
                                transform: `scale(${lerp(1.5, 1.0, chipLockU).toFixed(3)})`,
                              }}
                            />
                          </div>

                          <div
                            style={{
                              fontFamily: F.mono,
                              fontSize: 21,
                              color: C.muted,
                            }}
                          >
                            {chip.filename}
                          </div>

                          <div
                            style={{
                              marginTop: 8,
                              fontFamily: F.mono,
                              fontSize: 19,
                              fontWeight: 700,
                              color: chipLocked ? C.vermilion : C.muted,
                              backgroundColor: chipLocked ? C.vermilionSoft : C.sand,
                              border: `1px solid ${
                                chipLocked ? 'rgba(184, 50, 39, 0.34)' : C.line
                              }`,
                              borderRadius: 10,
                              padding: '9px 14px',
                              whiteSpace: 'nowrap',
                              transform: `scale(${lerp(1.06, 1.0, chipLockU).toFixed(4)})`,
                              transformOrigin: '0% 50%',
                            }}
                          >
                            {chipLocked ? chip.refMatch : 'Cross-checking DOI...'}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Radar Consensus Footer */}
                  <div
                    style={{
                      marginTop: 24,
                      paddingTop: 18,
                      borderTop: `1px solid ${C.line}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      opacity: radarFooterU,
                      transform: `translate3d(0, ${((1 - radarFooterU) * 8).toFixed(2)}px, 0)`,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: F.sans,
                        fontSize: 24,
                        fontWeight: 600,
                        color: C.inkSoft,
                      }}
                    >
                      Identical fabricated citation flagged across 3 independent student drafts
                    </span>
                    <span
                      style={{
                        fontFamily: F.mono,
                        fontSize: 22,
                        fontWeight: 700,
                        color: C.vermilion,
                      }}
                    >
                      Cross-Cohort Match
                    </span>
                  </div>
                </SolvaCard>
              </AbsoluteFill>
            )}

            {/* Beat 5.3: Live OOD Guardrail Stress Comparison on `#FAF8F3` (`78% W`) */}
            {showBeat53 && stressOpacity > 0.005 && (
              <AbsoluteFill
                style={{
                  alignItems: 'center',
                  justifyContent: 'center',
                  opacity: stressOpacity,
                  transform: `translate3d(${stressEnterTranslateX.toFixed(2)}px, ${stressDriftY.toFixed(2)}px, 0) scale(${stressScale.toFixed(4)})`,
                  transformOrigin: '50% 50%',
                }}
              >
                <div style={{ width: 1496 }}>
                  {/* Crisp Swiss Header */}
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      justifyContent: 'space-between',
                      paddingBottom: 22,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 36,
                        fontWeight: 700,
                        color: C.ink,
                        letterSpacing: '-0.025em',
                      }}
                    >
                      Out-of-Distribution Guardrail Stress Test
                    </div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 22,
                        fontWeight: 500,
                        color: C.muted,
                      }}
                    >
                      {CANONICAL_METRICS.oodTotalSamples.toLocaleString('en-US')} Adversarial Cases
                    </div>
                  </div>

                  {/* Primary OOD Comparison Rails (`Pure ML 57.33%` vs `CITRA 68 Rules 99.96%`) */}
                  <SolvaCard
                    radius={22}
                    elevation="lg"
                    padding="36px 46px"
                    style={{
                      marginTop: 26,
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 30,
                    }}
                  >
                    {/* Pure ML Rail */}
                    <div>
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'baseline',
                          justifyContent: 'space-between',
                          marginBottom: 14,
                        }}
                      >
                        <span
                          style={{
                            fontFamily: F.sans,
                            fontSize: 31,
                            fontWeight: 600,
                            color: C.muted,
                          }}
                        >
                          Pure ML Classifier
                        </span>
                        <OdometerValue
                          value={`${CANONICAL_METRICS.pureMlOodAcc.toFixed(2)}%`}
                          progress={mlOdoProgress}
                          fontSize={52}
                          fontWeight={600}
                          color={C.muted}
                        />
                      </div>

                      <div
                        style={{
                          width: '100%',
                          height: 22,
                          borderRadius: 999,
                          backgroundColor: C.sand,
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            width: `${(CANONICAL_METRICS.pureMlOodAcc * mlRailFillU).toFixed(2)}%`,
                            height: '100%',
                            backgroundColor: C.faint,
                            borderRadius: 999,
                          }}
                        />
                      </div>
                    </div>

                    {/* CITRA 68 Rules Rail */}
                    <div>
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'baseline',
                          justifyContent: 'space-between',
                          marginBottom: 14,
                        }}
                      >
                        <span
                          style={{
                            fontFamily: F.sans,
                            fontSize: 32,
                            fontWeight: 700,
                            color: C.ink,
                          }}
                        >
                          CITRA · {CANONICAL_METRICS.symbolicRules} Rules
                        </span>
                        <OdometerValue
                          value={`${CANONICAL_METRICS.oodAcc.toFixed(2)}%`}
                          progress={citraOdoProgress}
                          fontSize={56}
                          fontWeight={700}
                          color={C.forest}
                        />
                      </div>

                      <div
                        style={{
                          width: '100%',
                          height: 22,
                          borderRadius: 999,
                          backgroundColor: C.mint,
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            width: `${(CANONICAL_METRICS.oodAcc * citraRailFillU).toFixed(2)}%`,
                            height: '100%',
                            backgroundColor: C.forest,
                            borderRadius: 999,
                          }}
                        />
                      </div>
                    </div>
                  </SolvaCard>

                  {/* Two Real v3.91.3 Stress Categories (`Retracted Papers` & `Fake / Placeholder URLs`) */}
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr',
                      gap: 26,
                      marginTop: 26,
                    }}
                  >
                    {OOD_GUARDRAIL_CASES.map((item, idx) => {
                      const catEnterU = progress(
                        t,
                        BEAT_5_3.start + 1.95 + reactSec(idx),
                        0.36,
                        'land',
                      );
                      const catFillU = progress(
                        t,
                        BEAT_5_3.start + 2.20 + idx * 0.25,
                        0.85,
                        'land',
                      );

                      return (
                        <SolvaCard
                          key={item.id}
                          radius={20}
                          elevation="md"
                          padding="30px 36px"
                          style={{
                            opacity: catEnterU,
                            transform: `translate3d(0, ${((1 - catEnterU) * 14).toFixed(2)}px, 0)`,
                          }}
                        >
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'baseline',
                              justifyContent: 'space-between',
                              gap: 16,
                              marginBottom: 20,
                            }}
                          >
                            <span
                              style={{
                                fontFamily: F.sans,
                                fontSize: 32,
                                fontWeight: 700,
                                color: C.ink,
                                letterSpacing: '-0.02em',
                              }}
                            >
                              {item.category}
                            </span>
                            <span
                              style={{
                                fontFamily: F.mono,
                                fontSize: 19,
                                fontWeight: 600,
                                color: C.muted,
                              }}
                            >
                              {item.ruleCode}
                            </span>
                          </div>

                          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                            <div
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                              }}
                            >
                              <span style={{ fontFamily: F.sans, fontSize: 24, color: C.muted }}>
                                Pure ML
                              </span>
                              <span
                                style={{
                                  fontFamily: F.mono,
                                  fontSize: 30,
                                  fontWeight: 600,
                                  color: C.muted,
                                }}
                              >
                                {item.pureMlAcc}%
                              </span>
                            </div>

                            <div
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                              }}
                            >
                              <span
                                style={{
                                  fontFamily: F.sans,
                                  fontSize: 25,
                                  fontWeight: 700,
                                  color: C.ink,
                                }}
                              >
                                CITRA · {CANONICAL_METRICS.symbolicRules} Rules
                              </span>
                              <span
                                style={{
                                  fontFamily: F.mono,
                                  fontSize: 32,
                                  fontWeight: 700,
                                  color: C.forest,
                                }}
                              >
                                {Math.round(item.citraAcc * catFillU)}%
                              </span>
                            </div>

                            <div
                              style={{
                                width: '100%',
                                height: 10,
                                borderRadius: 999,
                                backgroundColor: C.mint,
                                overflow: 'hidden',
                              }}
                            >
                              <div
                                style={{
                                  width: `${(item.citraAcc * catFillU).toFixed(2)}%`,
                                  height: '100%',
                                  backgroundColor: C.forest,
                                  borderRadius: 999,
                                }}
                              />
                            </div>
                          </div>
                        </SolvaCard>
                      );
                    })}
                  </div>
                </div>
              </AbsoluteFill>
            )}
          </CardinalMotionBlur>
        )}

        {/* Beat 5.4: Single Calm Editorial Statement on Generous Archival Ivory (`77.5s – 81.2s`) */}
        {showBeat54 && beat54Opacity > 0.005 && (
          <AbsoluteFill
            style={{
              alignItems: 'center',
              justifyContent: 'center',
              padding: '0 140px',
              opacity: beat54Opacity,
              transform: `translate3d(0, ${beat54DriftY.toFixed(2)}px, 0) scale(${beat54DriftScale.toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
              <EditorialHeadline
                text={SCALE_STATEMENT_TEXT}
                mode="words"
                startSec={BEAT_5_4.start + 0.08 - timeOffset}
                fontSize={62}
                weight={300}
                color={C.ink}
                align="center"
                lineHeight={1.25}
                maxWidth={1620}
              />

              <div
                style={{
                  width: Math.round(132 * beat54RuleU),
                  height: 2,
                  backgroundColor: C.forest,
                  opacity: 0.72 * beat54RuleU,
                  marginTop: 36,
                  marginBottom: 28,
                }}
              />

              <div
                style={{
                  fontFamily: F.mono,
                  fontSize: 25,
                  fontWeight: 500,
                  color: C.muted,
                  letterSpacing: '0.01em',
                  opacity: beat54SublineU,
                  transform: `translate3d(0, ${((1 - beat54SublineU) * 14).toFixed(2)}px, 0)`,
                  textAlign: 'center',
                }}
              >
                {HEADLINES_EN.scaleSubline}
              </div>
            </div>
          </AbsoluteFill>
        )}

        {/* Shared Botanical Mat (`pricing-floral.png`) rising in Beat 5.5 Pullback (`84.60s`) and settling cleanly at `88.75s` */}
        {showBotanicalEndWorld && (
          <AbsoluteFill
            style={{
              opacity: pullbackEnterU,
              transform: `scale(${pullbackScale.toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <BotanicalMat
              painting="pricing-floral.png"
              matPadding={56}
              radius={24}
              driftDir={-1}
              driftProgress={botanicalDriftProgress}
              veilOpacity={botanicalVeilOpacity}
              outerBackground={C.ivory}
            >
              {/* Beat 5.6: Strictly 2 Visual Groups — (1) Emblem + `CITRA`, (2) `citra.io.vn` */}
              {showEndcardLockup && (
                <AbsoluteFill
                  style={{
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <SolvaCard
                    radius={26}
                    padding="52px 84px"
                    elevation="lg"
                    style={{
                      backgroundColor: 'rgba(255, 253, 249, 0.95)',
                      opacity: plaqueEnterU,
                      transform: `scale(${plaqueScale.toFixed(4)})`,
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      gap: 22,
                    }}
                  >
                    {/* Visual Group 1: Unified CITRA emblem + wordmark (arrive together) */}
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 28,
                        opacity: lockupOpacity,
                        transform: `translate3d(0, ${group1CenterOffsetY.toFixed(2)}px, 0) scale(${lockupScale.toFixed(4)})`,
                        transformOrigin: '50% 50%',
                      }}
                    >
                      <div
                        style={{
                          width: 96,
                          height: 96,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        <Img
                          src={staticFile('brand/citra-logo.png')}
                          style={{
                            width: 96,
                            height: 96,
                            objectFit: 'contain',
                            display: 'block',
                          }}
                        />
                      </div>

                      <div
                        style={{
                          fontFamily: F.display,
                          fontSize: 88,
                          fontWeight: 400,
                          lineHeight: 1,
                          letterSpacing: `${wordmarkTracking.toFixed(4)}em`,
                          color: C.ink,
                        }}
                      >
                        {HEADLINES_EN.brandMark}
                      </div>
                    </div>

                    {/* Visual Group 2: Calm `citra.io.vn` domain (zero tagline/CTA/footer clutter) */}
                    <div
                      style={{
                        fontFamily: F.display,
                        fontSize: 34,
                        fontWeight: 300,
                        lineHeight: 1.1,
                        letterSpacing: `${domainTracking.toFixed(4)}em`,
                        color: C.inkSoft,
                        opacity: domainOpacity,
                        transform: `translate3d(0, ${domainTranslateY.toFixed(2)}px, 0)`,
                      }}
                    >
                      {HEADLINES_EN.closingDomain}
                    </div>
                  </SolvaCard>
                </AbsoluteFill>
              )}
            </BotanicalMat>
          </AbsoluteFill>
        )}

        {/* Beat 5.5: Serene Proof Sheet -> Commanding Emerald `[✓]` + "Every claim traceable." Plaque (`81.2s – 86.0s`) */}
        {showProofSheet && sealTotalOpacity > 0.005 && (
          <div
            style={{
              position: 'absolute',
              left: activeProofRect.x,
              top: activeProofRect.y,
              width: activeProofRect.w,
              height: activeProofRect.h,
              opacity: sealTotalOpacity,
              transform: `translate3d(${(proofSweepX * (1 - foldToSealU)).toFixed(2)}px, ${sealDriftY.toFixed(2)}px, 0) scale(${sealBreathScale.toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <SolvaCard
              radius={lerp(24, 28, foldToSealU)}
              elevation="lg"
              style={{
                width: '100%',
                height: '100%',
                overflow: 'hidden',
                position: 'relative',
                backgroundColor: foldToSealU > 0.45 ? 'rgba(255, 253, 249, 0.96)' : C.paper,
                border: `1.5px solid ${
                  foldToSealU > 0.45 ? 'rgba(31, 107, 78, 0.36)' : C.lineStrong
                }`,
              }}
            >
              {/* Checked Bibliography Proof Summary */}
              {proofListAlpha > 0.01 && (
                <div
                  style={{
                    position: 'absolute',
                    inset: 0,
                    padding: '38px 48px',
                    boxSizing: 'border-box',
                    opacity: proofListAlpha,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      paddingBottom: 20,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: F.mono,
                        fontSize: 28,
                        fontWeight: 700,
                        color: C.ink,
                      }}
                    >
                      {THESIS_DOC.healedFilename}
                    </span>
                    <span
                      style={{
                        fontFamily: F.mono,
                        fontSize: 21,
                        fontWeight: 700,
                        color: C.forest,
                        backgroundColor: C.mint,
                        padding: '8px 18px',
                        borderRadius: 10,
                      }}
                    >
                      VERIFIED ARCHIVE
                    </span>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                    {[
                      {
                        label: vaswani.shortLabel,
                        status: 'Verified · Canonical DOI',
                        tone: 'forest' as const,
                      },
                      {
                        label: `${devlin.refNumber} Devlin et al. (${devlin.repairedYear})`,
                        status: `Repaired · ${devlin.repairedVenue}`,
                        tone: 'forest' as const,
                      },
                      {
                        label: kowalski.shortLabel,
                        status: 'Removed · Fabricated',
                        tone: 'muted' as const,
                      },
                    ].map((row, idx) => {
                      const rowU = progress(
                        t,
                        BEAT_5_5.start + 0.18 + reactSec(idx),
                        0.32,
                        'land',
                      );
                      const isRemoved = row.tone === 'muted';
                      return (
                        <div
                          key={row.label}
                          style={{
                            opacity: rowU,
                            transform: `translate3d(${((1 - rowU) * 18).toFixed(2)}px, 0, 0)`,
                            backgroundColor: isRemoved ? C.ivory : '#F5FAF7',
                            border: `1px solid ${
                              isRemoved ? C.line : 'rgba(46, 98, 74, 0.28)'
                            }`,
                            borderRadius: 14,
                            padding: '18px 26px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                          }}
                        >
                          <span
                            style={{
                              fontFamily: F.sans,
                              fontSize: 29,
                              fontWeight: 600,
                              color: isRemoved ? C.muted : C.ink,
                              textDecoration: isRemoved ? 'line-through' : 'none',
                            }}
                          >
                            {row.label}
                          </span>
                          <span
                            style={{
                              fontFamily: F.mono,
                              fontSize: 21,
                              fontWeight: 700,
                              color: isRemoved ? C.vermilion : C.forest,
                            }}
                          >
                            {row.status}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Commanding Emerald `[✓]` Seal + "Every claim traceable." Resolution Lockup */}
              {emeraldBracketAlpha > 0.01 && (
                <div
                  style={{
                    position: 'absolute',
                    inset: 0,
                    padding: '40px 56px',
                    boxSizing: 'border-box',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 24,
                    opacity: emeraldBracketAlpha,
                  }}
                >
                  <div
                    style={{
                      width: 124,
                      height: 124,
                      borderRadius: 26,
                      backgroundColor: '#EAF4EE',
                      border: '1.5px solid rgba(31, 107, 78, 0.34)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <EmeraldBracketMark />
                  </div>

                  <EditorialHeadline
                    text={HEADLINES_EN.traceableHeadline}
                    mode="cut"
                    startSec={-1}
                    fontSize={60}
                    weight={300}
                    color={C.ink}
                    align="center"
                  />

                  <div
                    style={{
                      fontFamily: F.mono,
                      fontSize: 22,
                      fontWeight: 600,
                      color: '#1F6B4E',
                      letterSpacing: '0.02em',
                    }}
                  >
                    24 References Verified · Zero Unverified Claims
                  </div>
                </div>
              )}
            </SolvaCard>
          </div>
        )}
      </PaperWorld>
    </AbsoluteFill>
  );
};

const EmeraldBracketMark: React.FC = () => (
  <svg width="108" height="108" viewBox="0 0 96 96" fill="none" aria-hidden="true">
    {/* Left archival bracket `[` */}
    <path
      d="M28 18H16V78H28"
      stroke="#1F6B4E"
      strokeWidth="5.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    {/* Right archival bracket `]` */}
    <path
      d="M68 18H80V78H68"
      stroke="#1F6B4E"
      strokeWidth="5.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    {/* Crisp botanical forest check `✓` */}
    <path
      d="M31 50L43 62L66 36"
      stroke="#1F6B4E"
      strokeWidth="6.0"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);
