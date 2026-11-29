import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import timeline from '../timeline.json';
import { C, F } from '../theme';
import {
  type Point2D,
  type Rect,
  clamp01,
  cursorPressScale,
  lerp,
  morphRect,
  progress,
  reactSec,
} from '../components/motionKit';
import {
  EditorialCursor,
  EditorialHeadline,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import { CITATIONS, FIVE_STAGE_TRACE, HEADLINES_EN, THESIS_DOC } from './sceneData';
import type { MovementProps } from './Movement1Opening';

type BeatDef = (typeof timeline.beats)[number];

function getBeat(id: string): BeatDef {
  const beat = timeline.beats.find((b) => b.id === id);
  if (!beat) {
    throw new Error(`Missing beat "${id}" in timeline.json`);
  }
  return beat;
}

const BEAT_3_1 = getBeat('3.1');
const BEAT_3_2 = getBeat('3.2');
const BEAT_3_3 = getBeat('3.3');
const BEAT_3_4 = getBeat('3.4');
const BEAT_3_5 = getBeat('3.5');

const CLICK_SWITCH_DEVLIN = timeline.foley.clicks[2]; // 34.8s

// Split-Pane Debugger (`82% W` = 1574px)
const SPLIT_RECT: Rect = { x: 173, y: 130, w: 1574, h: 820 };

// Isolated 1.8x Forensic Reasoning (`1460 x 780`), morphs smoothly into Diff (`1440 x 800`),
// then widens into Abstract Evidence Spread (`1640 x 780`), then contracts into Trace Strip.
const REASONING_RECT: Rect = { x: 230, y: 150, w: 1460, h: 780 };
const DIFF_RECT: Rect = { x: 240, y: 140, w: 1440, h: 800 };
const SPREAD_RECT: Rect = { x: 140, y: 150, w: 1640, h: 780 };
const TRACE_RECT: Rect = { x: 230, y: 440, w: 1460, h: 280 };

// Beat 3.1 cursor glides calmly onto [3] Kowalski on left pane (hover focus, fades out cleanly once parked)
const BEAT_3_1_CURSOR_SEG = {
  from: { x: 1360, y: 760 } satisfies Point2D,
  via: { x: 860, y: 690 } satisfies Point2D,
  to: { x: 460, y: 636 } satisfies Point2D,
  startSec: BEAT_3_1.start + 0.25, // 25.85s
  durationSec: 1.30, // settles at 27.15s
  role: 'land' as const,
};

// Beat 3.2 cursor arcs cleanly around right margin to `[2] Devlin (2018)` selector tab (x=960, y=216)
const DEVLIN_TAB_TARGET: Point2D = { x: 960, y: 216 };
const BEAT_3_2_CURSOR_SEG = {
  from: { x: 1580, y: 760 } satisfies Point2D,
  via: { x: 1580, y: 340 } satisfies Point2D,
  to: DEVLIN_TAB_TARGET,
  startSec: BEAT_3_2.start + 3.45, // 33.65s (stays clear of 33.42s hero text frame)
  durationSec: 0.90, // arrives at 34.55s, parks 0.25s before 34.80s click
  role: 'land' as const,
};

/**
 * Movement III — Explainable Forensic Proof (`25.6s – 48.0s`).
 * Beat 3.1 (`25.6–30.2s`): Clean Solva Split-Pane Debugger (`82% W`, zero purple/dev bugs);
 *                         left pane highlights `[3] Kowalski`, right pane opens `Inspecting Reference [3]`.
 * Beat 3.2 (`30.2–35.4s`): Isolated `1.8×` Forensic Reasoning panel (`>= 32px`): fabricated DOI prefix,
 *                         `0 / 15+ scholarly indexes`, `Title & Author overlap: 0.00`, `R-FABRICATED-DOI`;
 *                         cursor glides to `[2] Devlin (2018)` tab and clicks at `34.8s`.
 * Beat 3.3 (`35.4–40.6s`): Same container morphs (`morphRect`) into `[2] Devlin` Metadata Diff
 *                         (`2018 → 2019`, `arXiv draft → NAACL-HLT 2019`, Crossref + ACL Anthology DOI).
 * Beat 3.4 (`40.6–45.5s`): Editorial two-column Abstract Evidence Spread (`Thesis Sentence` left vs
 *                         `Source Abstract` right with botanical mint evidence highlight + `Supported Claim`).
 * Beat 3.5 (`45.5–48.0s`): Compact 5-Stage Transparent Trace strip (`76% W`) + `"No black box."`,
 *                         accelerating `leave` exit at `47.65–48.0s` into Beat 4.1's hard cut.
 */
export const Movement3Forensic: React.FC<MovementProps> = ({ tSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = tSec ?? frame / fps;

  // Hard cut out at 48.0s into Movement IV charcoal plate; optical cross-cut entry at 25.56s
  if (t < BEAT_3_1.start - 0.04 || t >= BEAT_3_5.end) {
    return null;
  }

  const headlineTimeOffset = t - frame / fps;

  // Entry from Movement II click rebound (`25.56–25.70s`)
  const movementEnterAlpha = progress(t, BEAT_3_1.start - 0.04, 0.14, 'land');
  const splitSettleScale = lerp(0.96, 1.0, progress(t, BEAT_3_1.start - 0.04, 0.24, 'land'));

  const pressState = cursorPressScale(t, [CLICK_SWITCH_DEVLIN]);
  const devlinTabPressScale = pressState.pressedIdx === 0 ? pressState.targetScale : 1;

  // Subtle key-light drift across `#FAF8F3` paper world
  const movementSpan = BEAT_3_5.end - BEAT_3_1.start;
  const lightX = lerp(-2, 5, clamp01((t - BEAT_3_1.start) / movementSpan));
  const lightY = lerp(0, 3, clamp01((t - BEAT_3_1.start) / movementSpan));

  // --- Beat 3.1 Selection Causality, Continuous Drift & 3.1 -> 3.2 Camera Push Transition ---
  const showSplitPane = t <= BEAT_3_2.start + 0.32;
  const kowalskiSelectU = progress(t, BEAT_3_1.start + 0.04, 0.30, 'land'); // 25.64 -> 25.94s crisp selection on entry
  const splitVerdictLockU = progress(t, BEAT_3_1.start + 2.40, 0.34, 'snap'); // 28.00 -> 28.34s verdict lock
  const splitReadDriftU = clamp01(
    (t - (BEAT_3_1.start + 0.35)) / (BEAT_3_2.start - 0.35 - (BEAT_3_1.start + 0.35)),
  );
  const splitDriftPushScale = lerp(0.99, 1.022, splitReadDriftU);
  const splitDriftY = lerp(6, -6, splitReadDriftU);
  const splitOutU = progress(t, BEAT_3_2.start - 0.35, 0.48, 'leave');
  const splitPushScale = splitDriftPushScale * lerp(1.0, 1.24, splitOutU);
  const splitPushX = lerp(0, -180, splitOutU);
  const splitOpacity = 1 - clamp01((splitOutU - 0.38) / 0.62);

  // --- Unified Morphing Container across Beats 3.2 -> 3.3 -> 3.4 -> 3.5 ---
  const showUnifiedPanel = t >= BEAT_3_2.start - 0.18;
  const panelEnterU = progress(t, BEAT_3_2.start - 0.14, 0.36, 'land');
  const panelEnterScale = lerp(0.88, 0.982, panelEnterU);

  // Subtle continuous reading push across Beat 3.2 (settles at exact 1.000 before 34.80s Devlin click),
  // Beat 3.3 metadata diff, Beat 3.4 Abstract Spread, and Beat 3.5 Trace (hard cut at 48.00s).
  const morph32to33U = progress(t, CLICK_SWITCH_DEVLIN + 0.18, 0.62, 'land'); // 34.98 -> 35.60
  const morph33to34U = progress(t, BEAT_3_4.start - 0.32, 0.64, 'land'); // 40.28 -> 40.92
  const morph34to35U = progress(t, BEAT_3_5.start - 0.25, 0.50, 'land'); // 45.25 -> 45.75

  const beat32DriftU = clamp01(
    (t - (BEAT_3_2.start + 0.80)) / (CLICK_SWITCH_DEVLIN - 0.35 - (BEAT_3_2.start + 0.80)),
  );
  const beat32DriftScale = lerp(1.0, 1.01833, beat32DriftU);
  const beat32DriftY = lerp(8, 0, beat32DriftU);

  const beat33DriftU = clamp01(
    (t - (BEAT_3_3.start + 0.40)) / (BEAT_3_4.start - 0.35 - (BEAT_3_3.start + 0.40)),
  );
  const beat33DriftScale = lerp(1.0, 1.016, beat33DriftU);

  const beat34DriftU = clamp01(
    (t - (BEAT_3_4.start + 0.30)) / (BEAT_3_5.start - 0.25 - (BEAT_3_4.start + 0.30)),
  );
  const beat34DriftScale = lerp(0.99, 1.018, beat34DriftU);

  const beat35DriftU = clamp01((t - (BEAT_3_5.start + 0.20)) / (BEAT_3_5.end - (BEAT_3_5.start + 0.20)));
  const beat35DriftScale = lerp(0.99, 1.014, beat35DriftU);

  const panelDriftScale =
    beat32DriftScale *
    lerp(beat33DriftScale, 1.0, morph33to34U) *
    lerp(1.0, lerp(beat34DriftScale, beat35DriftScale, morph34to35U), morph33to34U);
  const panelDriftY =
    beat32DriftY +
    lerp(0, -8, beat33DriftU) * (1 - morph33to34U) +
    lerp(6, -6, beat34DriftU) * morph33to34U * (1 - morph34to35U) +
    lerp(5, -5, beat35DriftU) * morph34to35U;

  const rect3233 = morphRect(REASONING_RECT, DIFF_RECT, morph32to33U);
  const rect3234 = morphRect(rect3233, SPREAD_RECT, morph33to34U);
  const activeRect = morphRect(rect3234, TRACE_RECT, morph34to35U);

  // Beat 3.5 holds crisp full-scale up to exact 48.00s hard cut into Beat 4.1 charcoal plate
  const traceExitY = 0;
  const traceExitScale = 1;
  const traceExitOpacity = 1;

  // Interior cross-dissolve alphas inside the single morphing container
  const switcherAlpha =
    clamp01(panelEnterU) * (1 - clamp01((morph33to34U - 0.12) / 0.36));
  const reasoningAlpha =
    clamp01(panelEnterU) * (1 - clamp01((morph32to33U - 0.12) / 0.36));
  const diffAlpha =
    clamp01((morph32to33U - 0.42) / 0.44) * (1 - clamp01((morph33to34U - 0.12) / 0.36));
  const spreadAlpha =
    clamp01((morph33to34U - 0.42) / 0.44) * (1 - clamp01((morph34to35U - 0.12) / 0.36));
  const traceAlpha = clamp01((morph34to35U - 0.42) / 0.46);

  // Active citation citations
  const vaswani = CITATIONS[0];
  const devlin = CITATIONS[1];
  const kowalski = CITATIONS[2];

  // Devlin clicked state (`34.80s`)
  const devlinSelected = t >= CLICK_SWITCH_DEVLIN + 0.03;

  // Beat 3.2 Guardrail chip lock timing (after 3 forensic findings settle -> zero >2s freeze)
  const guardrailLockU = progress(t, BEAT_3_2.start + 1.55, 0.32, 'snap');

  // Beat 3.3 Diff reveal timings
  const yearRowU = progress(t, BEAT_3_3.start + 0.30, 0.38, 'land');
  const venueRowU = progress(t, BEAT_3_3.start + 1.05, 0.38, 'land');
  const doiRowU = progress(t, BEAT_3_3.start + 1.85, 0.38, 'land');
  const consensusU = progress(t, BEAT_3_3.start + 2.85, 0.42, 'snap');

  // Beat 3.4 Abstract Evidence Alignment timings
  const thesisRevealU = progress(t, BEAT_3_4.start + 0.25, 0.42, 'land');
  const abstractRevealU = progress(t, BEAT_3_4.start + 0.55, 0.42, 'land');
  const highlightSweepU = progress(t, BEAT_3_4.start + 1.15, 1.35, 'heavy');
  const supportedBadgeU = progress(t, BEAT_3_4.start + 2.65, 0.28, 'snap');

  // Split sourceAbstract cleanly around evidenceHighlight
  const abstractText = devlin.sourceAbstract ?? '';
  const highlightSubstr = devlin.evidenceHighlight ?? '';
  const highlightIdx = highlightSubstr ? abstractText.indexOf(highlightSubstr) : -1;
  const abstractBefore = highlightIdx >= 0 ? abstractText.slice(0, highlightIdx) : abstractText;
  const abstractMatch = highlightIdx >= 0 ? highlightSubstr : '';
  const abstractAfter =
    highlightIdx >= 0 ? abstractText.slice(highlightIdx + highlightSubstr.length) : '';

  // Beat 3.5 Headline & 5-Stage Trace
  const noBlackBoxStart = BEAT_3_5.start + 0.12;
  const stageTimes = FIVE_STAGE_TRACE.map((_, idx) => BEAT_3_5.start + 0.16 + idx * 0.28);

  // Root-layer cursor routing (fades out cleanly once parked in 3.1; stays clear until 33.62s in 3.2)
  const isBeat31Cursor = t < BEAT_3_2.start;
  const activeCursorSegments = isBeat31Cursor ? [BEAT_3_1_CURSOR_SEG] : [BEAT_3_2_CURSOR_SEG];
  const activeCursorClicks = isBeat31Cursor ? [] : [CLICK_SWITCH_DEVLIN];
  const activeCursorRange = isBeat31Cursor
    ? ([BEAT_3_1_CURSOR_SEG.startSec - 0.04, BEAT_3_1_CURSOR_SEG.startSec + BEAT_3_1_CURSOR_SEG.durationSec + 0.28] as const)
    : ([BEAT_3_2_CURSOR_SEG.startSec - 0.03, CLICK_SWITCH_DEVLIN + 0.20] as const);

  return (
    <AbsoluteFill style={{ opacity: movementEnterAlpha, overflow: 'hidden' }}>
      <PaperWorld keyLightShiftX={lightX} keyLightShiftY={lightY}>
        {/* Beat 3.1: Clean Solva Split-Pane Debugger (`82% W`) */}
        {showSplitPane && splitOpacity > 0.005 && (
          <div
            style={{
              position: 'absolute',
              left: SPLIT_RECT.x,
              top: SPLIT_RECT.y,
              width: SPLIT_RECT.w,
              height: SPLIT_RECT.h,
              opacity: splitOpacity,
              transform: `translate3d(${splitPushX.toFixed(2)}px, ${splitDriftY.toFixed(2)}px, 0) scale(${(
                splitSettleScale * splitPushScale
              ).toFixed(4)})`,
              transformOrigin: '62% 52%',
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
              {/* Clean Solva Debugger Workspace Header */}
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
                    CITRA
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
                    Forensic Inspector
                  </span>
                </div>

                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 18,
                    fontWeight: 600,
                    color: C.inkSoft,
                    backgroundColor: C.sand,
                    border: `1px solid ${C.line}`,
                    padding: '8px 18px',
                    borderRadius: 10,
                  }}
                >
                  {THESIS_DOC.filename} · CIS {THESIS_DOC.cisScore.toFixed(1)}% ·{' '}
                  {THESIS_DOC.totalReferences} refs
                </div>
              </div>

              {/* Split-Pane Body */}
              <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
                {/* Left Pane: Reference List with [3] Kowalski Highlighted */}
                <div
                  style={{
                    width: 580,
                    borderRight: `1px solid ${C.lineStrong}`,
                    backgroundColor: C.ivory,
                    padding: '28px 30px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 16,
                    boxSizing: 'border-box',
                  }}
                >
                  <div
                    style={{
                      fontFamily: F.mono,
                      fontSize: 16,
                      fontWeight: 600,
                      color: C.muted,
                      letterSpacing: '0.03em',
                      paddingBottom: 4,
                    }}
                  >
                    EXTRACTED BIBLIOGRAPHY · 24 REFERENCES
                  </div>

                  {CITATIONS.map((cit, idx) => {
                    const isTarget = cit.id === '3';
                    const isHighlighted = isTarget && kowalskiSelectU > 0.25;
                    const itemU = progress(t, BEAT_3_1.start - 0.02 + idx * 0.045, 0.18, 'land');
                    const badgeStyle =
                      cit.status === 'VERIFIED'
                        ? { color: C.forest, bg: C.mint, text: 'VERIFIED' }
                        : cit.status === 'METADATA_ERROR'
                          ? { color: C.ochre, bg: C.ochreSoft, text: 'YEAR DRIFT' }
                          : { color: C.vermilion, bg: C.vermilionSoft, text: 'HALLUCINATION' };

                    return (
                      <div
                        key={cit.id}
                        style={{
                          opacity: itemU,
                          transform: `translate3d(0, ${((1 - itemU) * 12).toFixed(2)}px, 0)`,
                          backgroundColor: isTarget
                            ? `rgba(253, 246, 245, ${lerp(0.25, 1, kowalskiSelectU).toFixed(3)})`
                            : C.paper,
                          border: isHighlighted
                            ? `1.5px solid rgba(184, 50, 39, ${lerp(0.18, 0.46, kowalskiSelectU).toFixed(3)})`
                            : `1px solid ${C.line}`,
                          borderLeft: isHighlighted
                            ? `4px solid rgba(184, 50, 39, ${lerp(0.25, 1, kowalskiSelectU).toFixed(3)})`
                            : `1px solid ${C.line}`,
                          borderRadius: 14,
                          padding: '20px 22px',
                          boxShadow: isHighlighted
                            ? `0 10px 26px -12px rgba(184, 50, 39, ${(0.22 * kowalskiSelectU).toFixed(3)})`
                            : 'none',
                        }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            gap: 12,
                          }}
                        >
                          <span
                            style={{
                              fontFamily: F.sans,
                              fontSize: 23,
                              fontWeight: isHighlighted ? 700 : 600,
                              color: C.ink,
                            }}
                          >
                            {cit.shortLabel}
                          </span>
                          <span
                            style={{
                              fontFamily: F.mono,
                              fontSize: 15,
                              fontWeight: 700,
                              color: badgeStyle.color,
                              backgroundColor: badgeStyle.bg,
                              padding: '5px 12px',
                              borderRadius: 8,
                              flexShrink: 0,
                            }}
                          >
                            {badgeStyle.text}
                          </span>
                        </div>
                        <div
                          style={{
                            fontFamily: F.serif,
                            fontSize: 19,
                            color: C.muted,
                            marginTop: 8,
                            lineHeight: 1.38,
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                          }}
                        >
                          {cit.title}
                        </div>
                      </div>
                    );
                  })}

                  <div
                    style={{
                      marginTop: 'auto',
                      fontFamily: F.sans,
                      fontSize: 17,
                      color: C.faint,
                      paddingTop: 6,
                    }}
                  >
                    + 21 additional verified references
                  </div>
                </div>

                {/* Right Pane: Inspecting Reference [3] */}
                <div
                  style={{
                    flex: 1,
                    backgroundColor: C.paper,
                    padding: '32px 42px',
                    display: 'flex',
                    flexDirection: 'column',
                    boxSizing: 'border-box',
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
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 29,
                        fontWeight: 700,
                        color: C.ink,
                        letterSpacing: '-0.02em',
                      }}
                    >
                      Inspecting Reference [3]
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 17,
                          fontWeight: 700,
                          color: C.vermilion,
                          backgroundColor: C.vermilionSoft,
                          border: `1px solid rgba(184, 50, 39, 0.35)`,
                          padding: '7px 15px',
                          borderRadius: 9,
                          opacity: clamp01(splitVerdictLockU / 0.35),
                          transform: `scale(${lerp(1.12, 1.0, splitVerdictLockU).toFixed(4)})`,
                        }}
                      >
                        {kowalski.guardrailRule}
                      </span>
                    </div>
                  </div>

                  <div
                    style={{
                      fontFamily: F.serif,
                      fontSize: 26,
                      lineHeight: 1.38,
                      color: C.inkSoft,
                      marginTop: 22,
                      opacity: clamp01(0.45 + 0.55 * kowalskiSelectU),
                    }}
                  >
                    {kowalski.title}
                  </div>
                  <div
                    style={{
                      fontFamily: F.mono,
                      fontSize: 20,
                      color: C.muted,
                      marginTop: 8,
                      opacity: clamp01(0.45 + 0.55 * kowalskiSelectU),
                    }}
                  >
                    {kowalski.authors} ({kowalski.year}) · doi:{kowalski.doi}
                  </div>

                  {/* Preview Forensic Checks (populate after cursor locks [3] at ~27.4s) */}
                  <div
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 14,
                      marginTop: 28,
                    }}
                  >
                    {(kowalski.forensicReasons ?? []).map((reason, idx) => {
                      const rowU = progress(t, BEAT_3_1.start + 1.85 + reactSec(idx), 0.34, 'land');
                      return (
                        <div
                          key={reason}
                          style={{
                            opacity: rowU,
                            transform: `translate3d(${((1 - rowU) * 16).toFixed(2)}px, 0, 0)`,
                            backgroundColor: '#FDF7F6',
                            border: '1px solid rgba(184, 50, 39, 0.25)',
                            borderRadius: 12,
                            padding: '18px 24px',
                            display: 'flex',
                            alignItems: 'center',
                            gap: 16,
                          }}
                        >
                          <VermilionCrossGlyph />
                          <span
                            style={{
                              fontFamily: F.sans,
                              fontSize: 25,
                              fontWeight: 600,
                              color: C.ink,
                            }}
                          >
                            {reason}
                          </span>
                        </div>
                      );
                    })}
                  </div>

                  <div
                    style={{
                      marginTop: 'auto',
                      paddingTop: 18,
                      borderTop: `1px solid ${C.line}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      fontFamily: F.sans,
                      fontSize: 20,
                      color: C.muted,
                      opacity: clamp01(splitVerdictLockU / 0.4),
                      transform: `translate3d(0, ${((1 - splitVerdictLockU) * 8).toFixed(2)}px, 0)`,
                    }}
                  >
                    <span>Neuro-Symbolic Verdict · Deterministic Guardrail Match</span>
                    <span
                      style={{
                        fontFamily: F.mono,
                        fontWeight: 700,
                        color: C.vermilion,
                        backgroundColor: C.vermilionSoft,
                        padding: '6px 14px',
                        borderRadius: 8,
                        border: '1px solid rgba(184, 50, 39, 0.3)',
                        transform: `scale(${lerp(1.1, 1.0, splitVerdictLockU).toFixed(4)})`,
                      }}
                    >
                      Remove Fabricated
                    </span>
                  </div>
                </div>
              </div>
            </SolvaCard>
          </div>
        )}

        {/* Beats 3.2 -> 3.5: Single Morphing Editorial Container (`morphRect`) */}
        {showUnifiedPanel && traceExitOpacity > 0.005 && (
          <>
            {/* Beat 3.5 Headline cleanly above the compact 5-Stage Trace Strip */}
            {traceAlpha > 0.01 && (
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  right: 0,
                  top: 256,
                  display: 'flex',
                  justifyContent: 'center',
                  opacity: traceAlpha * traceExitOpacity,
                  transform: `translate3d(0, ${traceExitY.toFixed(2)}px, 0) scale(${traceExitScale.toFixed(4)})`,
                  pointerEvents: 'none',
                }}
              >
                <EditorialHeadline
                  text={HEADLINES_EN.forensicNoBlackBox}
                  mode="trackIn"
                  startSec={noBlackBoxStart - headlineTimeOffset}
                  durationSec={0.34}
                  fontSize={80}
                  weight={300}
                  color={C.ink}
                  align="center"
                />
              </div>
            )}

            <div
              style={{
                position: 'absolute',
                left: activeRect.x,
                top: activeRect.y,
                width: activeRect.w,
                height: activeRect.h,
                opacity: clamp01(panelEnterU) * traceExitOpacity,
                transform: `translate3d(0, ${(traceExitY + panelDriftY).toFixed(2)}px, 0) scale(${(
                  panelEnterScale *
                  panelDriftScale *
                  traceExitScale
                ).toFixed(4)})`,
                transformOrigin: '50% 50%',
              }}
            >
              <SolvaCard
                radius={24}
                elevation="lg"
                style={{
                  width: '100%',
                  height: '100%',
                  overflow: 'hidden',
                  position: 'relative',
                }}
              >
                {/* Shared Reference Switcher Track anchored solid across Beats 3.2 & 3.3 */}
                {morph33to34U < 0.48 && switcherAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      left: 44,
                      right: 44,
                      top: 32,
                      height: 68,
                      padding: 6,
                      backgroundColor: C.ivory,
                      border: `1px solid ${C.lineStrong}`,
                      borderRadius: 14,
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr 1fr',
                      gap: 8,
                      boxSizing: 'border-box',
                      opacity: switcherAlpha,
                    }}
                  >
                    {/* Tab 1: [1] Vaswani */}
                    <div
                      style={{
                        borderRadius: 10,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: 10,
                        fontFamily: F.sans,
                        fontSize: 22,
                        fontWeight: 500,
                        color: C.muted,
                      }}
                    >
                      <span
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: 999,
                          backgroundColor: C.forest,
                        }}
                      />
                      <span>
                        {vaswani.refNumber} Vaswani ({vaswani.year})
                      </span>
                    </div>

                    {/* Tab 2: [2] Devlin (2018) — exact click target at 34.8s */}
                    <div
                      style={{
                        borderRadius: 10,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: 10,
                        fontFamily: F.sans,
                        fontSize: 22,
                        fontWeight: devlinSelected ? 700 : 600,
                        color: devlinSelected ? C.ink : C.inkSoft,
                        backgroundColor: devlinSelected ? C.paper : 'transparent',
                        border: devlinSelected
                          ? `1.5px solid rgba(179, 107, 20, 0.45)`
                          : '1.5px solid transparent',
                        boxShadow: devlinSelected
                          ? `0 4px 12px -4px ${C.shadowSoft}`
                          : 'none',
                        transform: `scale(${devlinTabPressScale.toFixed(4)})`,
                        transformOrigin: '50% 50%',
                      }}
                    >
                      <span
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: 999,
                          backgroundColor: C.ochre,
                        }}
                      />
                      <span>
                        {devlin.refNumber} Devlin ({devlin.year})
                      </span>
                    </div>

                    {/* Tab 3: [3] Kowalski (2024) */}
                    <div
                      style={{
                        borderRadius: 10,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: 10,
                        fontFamily: F.sans,
                        fontSize: 22,
                        fontWeight: !devlinSelected ? 700 : 500,
                        color: !devlinSelected ? C.ink : C.muted,
                        backgroundColor: !devlinSelected ? C.paper : 'transparent',
                        border: !devlinSelected
                          ? `1.5px solid rgba(184, 50, 39, 0.42)`
                          : '1.5px solid transparent',
                        boxShadow: !devlinSelected
                          ? `0 4px 12px -4px ${C.shadowSoft}`
                          : 'none',
                      }}
                    >
                      <span
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: 999,
                          backgroundColor: C.vermilion,
                        }}
                      />
                      <span>
                        {kowalski.refNumber} Kowalski ({kowalski.year})
                      </span>
                    </div>
                  </div>
                )}

                {/* Beat 3.2 Interior: Isolated 1.8x Forensic Reasoning (`text >= 32px`) */}
                {reasoningAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '126px 46px 36px',
                      boxSizing: 'border-box',
                      opacity: reasoningAlpha,
                      display: 'flex',
                      flexDirection: 'column',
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
                          fontSize: 38,
                          fontWeight: 700,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        {kowalski.shortLabel}
                      </div>

                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 24,
                          fontWeight: 700,
                          color: C.vermilion,
                          backgroundColor: C.vermilionSoft,
                          border: `1.5px solid ${C.vermilion}`,
                          borderRadius: 10,
                          padding: '10px 22px',
                          flexShrink: 0,
                          opacity: clamp01(guardrailLockU / 0.35),
                          transform: `scale(${lerp(1.16, 1.0, guardrailLockU).toFixed(4)})`,
                          transformOrigin: '50% 50%',
                        }}
                      >
                        {kowalski.guardrailRule}
                      </div>
                    </div>

                    <div
                      style={{
                        fontFamily: F.serif,
                        fontSize: 32,
                        lineHeight: 1.35,
                        color: C.inkSoft,
                        marginTop: 12,
                      }}
                    >
                      {kowalski.title}
                    </div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 24,
                        color: C.vermilion,
                        marginTop: 8,
                      }}
                    >
                      doi:{kowalski.doi}
                    </div>

                    {/* Three >= 32px Plain-English Forensic Reasoning Findings */}
                    <div
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 16,
                        marginTop: 28,
                      }}
                    >
                      {(kowalski.forensicReasons ?? []).map((reason, idx) => {
                        const rowU = progress(
                          t,
                          BEAT_3_2.start + 0.35 + reactSec(idx),
                          0.34,
                          'land',
                        );
                        const verdictTags = [
                          'Unregistered prefix',
                          'No scholarly record',
                          'Zero semantic match',
                        ] as const;
                        return (
                          <div
                            key={reason}
                            style={{
                              opacity: rowU,
                              transform: `translate3d(0, ${((1 - rowU) * 14).toFixed(2)}px, 0)`,
                              backgroundColor: '#FDF7F6',
                              border: '1px solid rgba(184, 50, 39, 0.28)',
                              borderRadius: 14,
                              padding: '22px 28px',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'space-between',
                              gap: 20,
                            }}
                          >
                            <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
                              <VermilionCrossGlyph large />
                              <span
                                style={{
                                  fontFamily: F.sans,
                                  fontSize: 33,
                                  fontWeight: 600,
                                  color: C.ink,
                                  letterSpacing: '-0.015em',
                                }}
                              >
                                {reason}
                              </span>
                            </div>

                            <span
                              style={{
                                fontFamily: F.mono,
                                fontSize: 20,
                                fontWeight: 600,
                                color: C.vermilion,
                                flexShrink: 0,
                              }}
                            >
                              {verdictTags[idx]}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Beat 3.3 Interior: [2] Devlin Metadata Diff (`2018 -> 2019`, `arXiv draft -> NAACL-HLT 2019`) */}
                {diffAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '124px 46px 34px',
                      boxSizing: 'border-box',
                      opacity: diffAlpha,
                      display: 'flex',
                      flexDirection: 'column',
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
                          fontSize: 36,
                          fontWeight: 700,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        {devlin.shortLabel}
                      </div>

                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 22,
                          fontWeight: 700,
                          color: C.ochre,
                          backgroundColor: C.ochreSoft,
                          border: `1.5px solid ${C.ochre}`,
                          borderRadius: 10,
                          padding: '9px 20px',
                          flexShrink: 0,
                        }}
                      >
                        {devlin.statusBadge}
                      </div>
                    </div>

                    <div
                      style={{
                        fontFamily: F.serif,
                        fontSize: 28,
                        lineHeight: 1.35,
                        color: C.inkSoft,
                        marginTop: 10,
                      }}
                    >
                      {devlin.title}
                    </div>

                    {/* Side-by-side Metadata Diff Table */}
                    <div
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 14,
                        marginTop: 24,
                      }}
                    >
                      {/* Row 1: Publication Year */}
                      <DiffComparisonRow
                        label="Year"
                        reveal={yearRowU}
                        beforeText={String(devlin.year)}
                        afterText={String(devlin.repairedYear ?? 2019)}
                        beforeMono
                        afterMono
                      />

                      {/* Row 2: Venue */}
                      <DiffComparisonRow
                        label="Venue"
                        reveal={venueRowU}
                        beforeText={devlin.venue}
                        afterText={devlin.repairedVenue ?? 'NAACL-HLT 2019'}
                      />

                      {/* Row 3: Canonical DOI */}
                      <DiffComparisonRow
                        label="DOI"
                        reveal={doiRowU}
                        beforeText="Unlinked draft"
                        afterText={`doi:${devlin.doi}`}
                        afterMono
                        mutedBefore
                      />
                    </div>

                    {/* Crossref + ACL Anthology Consensus Strip */}
                    <div
                      style={{
                        marginTop: 'auto',
                        backgroundColor: C.mint,
                        border: '1px solid rgba(46, 98, 74, 0.30)',
                        borderRadius: 12,
                        padding: '16px 24px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        opacity: clamp01(consensusU / 0.4),
                        transform: `scale(${lerp(0.97, 1.0, consensusU).toFixed(4)})`,
                        transformOrigin: '50% 50%',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                        <ForestCheckGlyph />
                        <span
                          style={{
                            fontFamily: F.sans,
                            fontSize: 25,
                            fontWeight: 600,
                            color: C.forest,
                          }}
                        >
                          Canonical record confirmed via {devlin.dbConsensus}
                        </span>
                      </div>
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 20,
                          fontWeight: 700,
                          color: C.forest,
                        }}
                      >
                        READY FOR REPAIR
                      </span>
                    </div>
                  </div>
                )}

                {/* Beat 3.4 Interior: Editorial Two-Column Abstract Evidence Spread */}
                {spreadAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '36px 50px',
                      boxSizing: 'border-box',
                      opacity: spreadAlpha,
                      display: 'flex',
                      flexDirection: 'column',
                    }}
                  >
                    {/* Spread Header */}
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        paddingBottom: 22,
                        borderBottom: `1px solid ${C.lineStrong}`,
                      }}
                    >
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 30,
                          fontWeight: 600,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        Abstract Evidence Alignment · [2] Devlin et al. ({devlin.repairedYear ?? 2019})
                      </div>

                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 10,
                          fontFamily: F.mono,
                          fontSize: 22,
                          fontWeight: 700,
                          color: C.forest,
                          backgroundColor: C.mint,
                          border: '1.5px solid rgba(46, 98, 74, 0.36)',
                          borderRadius: 10,
                          padding: '9px 20px',
                          opacity: clamp01(supportedBadgeU / 0.35),
                          transform: `scale(${lerp(1.16, 1.0, supportedBadgeU).toFixed(4)})`,
                        }}
                      >
                        <ForestCheckGlyph />
                        <span>Supported Claim</span>
                      </div>
                    </div>

                    {/* Two-Column Editorial Prose Spread */}
                    <div
                      style={{
                        flex: 1,
                        display: 'grid',
                        gridTemplateColumns: '0.92fr 1.08fr',
                        gap: 54,
                        paddingTop: 34,
                        minHeight: 0,
                      }}
                    >
                      {/* Left Column: Thesis Sentence */}
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          paddingRight: 44,
                          borderRight: `1px solid ${C.lineStrong}`,
                          opacity: thesisRevealU,
                          transform: `translate3d(0, ${((1 - thesisRevealU) * 14).toFixed(2)}px, 0)`,
                        }}
                      >
                        <div
                          style={{
                            fontFamily: F.mono,
                            fontSize: 19,
                            fontWeight: 600,
                            letterSpacing: '0.04em',
                            color: C.muted,
                            marginBottom: 22,
                          }}
                        >
                          THESIS SENTENCE · P. 14
                        </div>

                        <p
                          style={{
                            fontFamily: F.serif,
                            fontSize: 34,
                            lineHeight: 1.54,
                            color: C.ink,
                            margin: 0,
                          }}
                        >
                          {renderThesisSentence(devlin.thesisSentence ?? '')}
                        </p>

                        <div
                          style={{
                            marginTop: 'auto',
                            paddingTop: 18,
                            fontFamily: F.sans,
                            fontSize: 20,
                            color: C.muted,
                          }}
                        >
                          {THESIS_DOC.filename} · Inline Claim Anchor
                        </div>
                      </div>

                      {/* Right Column: Source Abstract with Soft Botanical Mint Highlight */}
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          opacity: abstractRevealU,
                          transform: `translate3d(0, ${((1 - abstractRevealU) * 14).toFixed(2)}px, 0)`,
                        }}
                      >
                        <div
                          style={{
                            fontFamily: F.mono,
                            fontSize: 19,
                            fontWeight: 600,
                            letterSpacing: '0.04em',
                            color: C.muted,
                            marginBottom: 22,
                          }}
                        >
                          SOURCE ABSTRACT · DEVLIN ET AL. (2019)
                        </div>

                        <p
                          style={{
                            fontFamily: F.serif,
                            fontSize: 32,
                            lineHeight: 1.56,
                            color: C.inkSoft,
                            margin: 0,
                          }}
                        >
                          <span>{abstractBefore}</span>
                          {abstractMatch && (
                            <span
                              style={{
                                backgroundImage: `linear-gradient(90deg, rgba(217, 238, 226, ${(
                                  highlightSweepU > 0.99
                                    ? 0.85 + 0.15 * Math.sin((t - (BEAT_3_4.start + 2.5)) * 2.4)
                                    : 1
                                ).toFixed(3)}) ${(highlightSweepU * 100).toFixed(1)}%, transparent ${(
                                  highlightSweepU * 100
                                ).toFixed(1)}%)`,
                                color: highlightSweepU > 0.15 ? C.forest : C.inkSoft,
                                fontWeight: highlightSweepU > 0.25 ? 500 : 400,
                                borderBottom:
                                  highlightSweepU > 0.2
                                    ? `2px solid rgba(46, 98, 74, ${(0.55 * highlightSweepU).toFixed(2)})`
                                    : '2px solid transparent',
                                padding: '2px 5px',
                                borderRadius: 5,
                              }}
                            >
                              {abstractMatch}
                            </span>
                          )}
                          <span>{abstractAfter}</span>
                        </p>

                        <div
                          style={{
                            marginTop: 'auto',
                            paddingTop: 18,
                            fontFamily: F.mono,
                            fontSize: 19,
                            color: C.forest,
                          }}
                        >
                          NAACL-HLT 2019 · doi:{devlin.doi}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {/* Beat 3.5 Interior: Compact 5-Stage Transparent Trace Strip */}
                {traceAlpha > 0.01 && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      padding: '34px 42px',
                      boxSizing: 'border-box',
                      opacity: traceAlpha,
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
                      }}
                    >
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 18,
                          fontWeight: 600,
                          letterSpacing: '0.04em',
                          color: C.muted,
                        }}
                      >
                        FIVE-STAGE VERIFICATION TRACE
                      </span>
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 18,
                          fontWeight: 600,
                          color: C.forest,
                        }}
                      >
                        Deterministic Audit Trail
                      </span>
                    </div>

                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 14,
                      }}
                    >
                      {FIVE_STAGE_TRACE.map((stage, idx) => {
                        const litAt = stageTimes[idx];
                        const lit = t >= litAt;
                        const litU = progress(t, litAt, 0.22, 'snap');
                        return (
                          <React.Fragment key={stage}>
                            <div
                              style={{
                                flex: 1,
                                backgroundColor: lit ? C.mint : C.ivory,
                                border: `1.5px solid ${
                                  lit ? 'rgba(46, 98, 74, 0.42)' : C.lineStrong
                                }`,
                                borderRadius: 14,
                                padding: '20px 16px',
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                gap: 10,
                                transform: `scale(${lerp(0.96, 1.0, litU).toFixed(4)})`,
                              }}
                            >
                              <span
                                style={{
                                  width: 24,
                                  height: 24,
                                  borderRadius: 999,
                                  backgroundColor: lit ? C.forest : C.sandDeep,
                                  color: C.paper,
                                  fontFamily: F.mono,
                                  fontSize: 13,
                                  fontWeight: 700,
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'center',
                                  flexShrink: 0,
                                }}
                              >
                                {idx + 1}
                              </span>
                              <span
                                style={{
                                  fontFamily: F.sans,
                                  fontSize: 21,
                                  fontWeight: 600,
                                  color: lit ? C.forest : C.muted,
                                  whiteSpace: 'nowrap',
                                }}
                              >
                                {stage}
                              </span>
                            </div>

                            {idx < FIVE_STAGE_TRACE.length - 1 && (
                              <span
                                style={{
                                  fontFamily: F.sans,
                                  fontSize: 22,
                                  fontWeight: 600,
                                  color: t >= stageTimes[idx + 1] ? C.forest : C.faint,
                                  flexShrink: 0,
                                }}
                              >
                                →
                              </span>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </div>

                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 19,
                        color: C.muted,
                      }}
                    >
                      Every citation decision preserves source evidence, rule trigger, and calibrated score.
                    </div>
                  </div>
                )}
              </SolvaCard>
            </div>
          </>
        )}
      </PaperWorld>

      {/* Root-layer physical cursor (immune to camera scaling, zero ripple rings) */}
      <EditorialCursor
        segments={activeCursorSegments}
        clickTimes={activeCursorClicks}
        visibleRangeSec={activeCursorRange}
        timeSec={t}
        sizePx={50}
      />
    </AbsoluteFill>
  );
};

type DiffComparisonRowProps = {
  label: string;
  reveal: number;
  beforeText: string;
  afterText: string;
  beforeMono?: boolean;
  afterMono?: boolean;
  mutedBefore?: boolean;
};

const DiffComparisonRow: React.FC<DiffComparisonRowProps> = ({
  label,
  reveal,
  beforeText,
  afterText,
  beforeMono = false,
  afterMono = false,
  mutedBefore = false,
}) => (
  <div
    style={{
      opacity: reveal,
      transform: `translate3d(0, ${((1 - reveal) * 12).toFixed(2)}px, 0)`,
      backgroundColor: C.ivory,
      border: `1px solid ${C.lineStrong}`,
      borderRadius: 14,
      padding: '20px 26px',
      display: 'grid',
      gridTemplateColumns: '120px 1fr 48px 1.25fr',
      alignItems: 'center',
      gap: 16,
    }}
  >
    <span
      style={{
        fontFamily: F.mono,
        fontSize: 19,
        fontWeight: 600,
        color: C.muted,
        letterSpacing: '0.02em',
      }}
    >
      {label}
    </span>

    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
      }}
    >
      <span
        style={{
          fontFamily: beforeMono ? F.mono : F.sans,
          fontSize: beforeMono ? 34 : 30,
          fontWeight: mutedBefore ? 500 : 700,
          color: mutedBefore ? C.muted : C.ochre,
          backgroundColor: mutedBefore ? C.sand : C.ochreSoft,
          padding: '8px 18px',
          borderRadius: 10,
        }}
      >
        {beforeText}
      </span>
    </div>

    <span
      style={{
        fontFamily: F.sans,
        fontSize: 30,
        color: C.muted,
        textAlign: 'center',
      }}
    >
      →
    </span>

    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
      }}
    >
      <span
        style={{
          fontFamily: afterMono ? F.mono : F.sans,
          fontSize: afterMono ? 31 : 31,
          fontWeight: 700,
          color: C.forest,
          backgroundColor: C.mint,
          padding: '8px 18px',
          borderRadius: 10,
        }}
      >
        {afterText}
      </span>
    </div>
  </div>
);

function renderThesisSentence(sentence: string): React.ReactNode {
  const idx = sentence.indexOf('[2]');
  if (idx < 0) return sentence;
  return (
    <>
      {sentence.slice(0, idx)}
      <span
        style={{
          fontFamily: F.mono,
          fontSize: 28,
          fontWeight: 700,
          color: C.forest,
          backgroundColor: C.mint,
          padding: '2px 10px',
          borderRadius: 8,
        }}
      >
        [2]
      </span>
      {sentence.slice(idx + 3)}
    </>
  );
}

const VermilionCrossGlyph: React.FC<{ large?: boolean }> = ({ large = false }) => (
  <div
    style={{
      width: large ? 34 : 26,
      height: large ? 34 : 26,
      borderRadius: 999,
      backgroundColor: C.vermilionSoft,
      border: '1.5px solid rgba(184, 50, 39, 0.36)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      flexShrink: 0,
    }}
  >
    <svg width={large ? 16 : 12} height={large ? 16 : 12} viewBox="0 0 16 16" fill="none">
      <path
        d="M4 4L12 12M12 4L4 12"
        stroke={C.vermilion}
        strokeWidth="2.2"
        strokeLinecap="round"
      />
    </svg>
  </div>
);

const ForestCheckGlyph: React.FC = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <circle cx="12" cy="12" r="10" fill={C.forest} />
    <path
      d="M7.5 12.2L10.6 15.3L16.8 9"
      stroke={C.paper}
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);
