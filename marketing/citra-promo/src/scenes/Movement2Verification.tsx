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
  quadBezier2D,
  reactSec,
} from '../components/motionKit';
import {
  CardinalMotionBlur,
  EditorialCursor,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import { CITATIONS, FEDERATED_LIBRARIES, THESIS_DOC } from './sceneData';
import type { MovementProps } from './Movement1Opening';

type BeatDef = (typeof timeline.beats)[number];

function getBeat(id: string): BeatDef {
  const beat = timeline.beats.find((b) => b.id === id);
  if (!beat) {
    throw new Error(`Missing beat "${id}" in timeline.json`);
  }
  return beat;
}

const BEAT_2_1 = getBeat('2.1');
const BEAT_2_2 = getBeat('2.2');
const BEAT_2_3 = getBeat('2.3');
const BEAT_2_4 = getBeat('2.4');

const CLICK_UPLOAD = timeline.foley.clicks[0]; // 11.2s
const CLICK_INSPECT = timeline.foley.clicks[1]; // 25.3s
const PAPER_TURN_QUEUE = timeline.foley.paperTurns[1]; // 13.0s
const HALLUCINATION_BREATH = timeline.foley.hallucinationBreath; // [24.5, 25.0]
const HALLUCINATION_HIT = timeline.foley.hallucinationHit; // 25.0s

const UPLOAD_CARD_W = 1420; // 74% of 1920px
const UPLOAD_CARD_H = 760;
const UPLOAD_CARD_X = (1920 - UPLOAD_CARD_W) / 2; // 250
const UPLOAD_CARD_Y = (1080 - UPLOAD_CARD_H) / 2; // 160

const DROP_RECT: Rect = { x: 110, y: 74, w: 1200, h: 430 };
const PARSED_RECT: Rect = { x: 56, y: 46, w: 1308, h: 592 };

const UPLOAD_CURSOR_SEG = {
  from: { x: 1580, y: 840 } satisfies Point2D,
  via: { x: 1260, y: 540 } satisfies Point2D,
  to: {
    x: UPLOAD_CARD_X + DROP_RECT.x + DROP_RECT.w / 2,
    y: UPLOAD_CARD_Y + 76 + DROP_RECT.y + DROP_RECT.h / 2,
  } satisfies Point2D,
  startSec: BEAT_2_1.start + 0.35, // 8.95s
  durationSec: 1.92, // parks at 10.87s (~0.33s before 11.2s click)
  role: 'land' as const,
};

const INSPECT_CURSOR_SEG = {
  from: { x: 1660, y: 890 } satisfies Point2D,
  via: { x: 1560, y: 800 } satisfies Point2D,
  to: { x: 1440, y: 777 } satisfies Point2D, // lands cleanly on "Open Forensic Trace ->"
  startSec: HALLUCINATION_HIT + 0.02, // 25.02s (keeps 24.5-25.0s breath 100% still)
  durationSec: 0.21, // arrives at 25.23s, parks 0.07s before 25.30s click
  role: 'land' as const,
};

const LIBRARY_RESOLVE_TIMES = [0.15, 0.58, 1.02, 1.46, 1.92, 2.36].map(
  (offset) => BEAT_2_3.start + offset,
);
const MACRO_LIBRARY_CHECK_TIMES = [0.45, 0.79, 1.13, 1.47, 1.81, 2.15].map(
  (offset) => BEAT_2_4.start + offset,
);

/**
 * Movement II — Ingest & Federated Verification (`08.6s – 25.6s`).
 * Beat 2.1 (`8.6–13.0s`): Clean Solva upload card; curved cursor delivers `thesis_2026.pdf`,
 *                         clicks (`11.2s`) -> `morphRect` expands into parsed bibliography.
 * Beat 2.2 (`13.0–17.5s`): Magnified `1.6×` Citation Queue (`>= 32px` legible text) populating via
 *                         `reactSec(i)`, ending in a `0.35s` horizontal whip-pan (`CardinalMotionBlur`).
 * Beat 2.3 (`17.5–21.8s`): Swiss Editorial Federated Libraries (`ACL Anthology`, `Crossref`,
 *                         `OpenAlex`, `arXiv`, `Retraction Watch`, `Wayback Machine`); `[1]` locks
 *                         `VERIFIED`, `[2]` flags `YEAR DRIFT: 2018 → 2019`.
 * Beat 2.4 (`21.8–25.6s`): Tight `1.85×` macro on `[3] Kowalski` (`0 / 15+ libraries`), `0.5s`
 *                         stillness breath (`24.5–25.0s`), decisive vermilion `HALLUCINATION` stamp
 *                         (`25.0s`), cursor clicks `[3]` (`25.3s`) for rebound cut into Movement III.
 */
export const Movement2Verification: React.FC<MovementProps> = ({ tSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = tSec ?? frame / fps;

  // Render strictly within Movement II window + optical cross-cut headroom
  if (t < BEAT_2_1.start - 0.08 || t > BEAT_2_4.end + 0.08) {
    return null;
  }

  // Smooth entry from Beat 1.3's warm ivory handoff (zero stray carry pill)
  const movementEnterAlpha = progress(t, BEAT_2_1.start - 0.06, 0.22, 'land');
  const workspaceSettleScale = lerp(0.95, 1.0, progress(t, BEAT_2_1.start - 0.06, 0.32, 'land'));

  const pressState = cursorPressScale(t, [CLICK_UPLOAD, CLICK_INSPECT]);

  // --- Beat 2.1 Upload & Morph (`8.6s – 13.0s`) ---
  const showUploadBeat = t <= PAPER_TURN_QUEUE + 0.18;
  const uploadMorphU = progress(t, CLICK_UPLOAD + 0.06, 0.56, 'land');
  const activeUploadRect = morphRect(DROP_RECT, PARSED_RECT, uploadMorphU);
  const dropHoverU = progress(t, CLICK_UPLOAD - 0.95, 0.55, 'land');
  const dropzonePressScale = pressState.pressedIdx === 0 ? pressState.targetScale : 1;
  const parseBarU = progress(t, CLICK_UPLOAD + 0.12, 0.58, 'heavy');
  const preMorphOpacity = clamp01(1 - uploadMorphU / 0.34);
  const postMorphOpacity = clamp01((uploadMorphU - 0.32) / 0.42);

  // Beat 2.1 -> 2.2 smooth handoff
  const beat21OutU = progress(t, PAPER_TURN_QUEUE - 0.14, 0.24, 'leave');
  const beat21ZoomOut = lerp(1.0, 1.08, beat21OutU);

  // Carried `thesis_2026.pdf` chip attached to cursor in Beat 2.1
  const cursorTravelU = progress(
    t,
    UPLOAD_CURSOR_SEG.startSec,
    UPLOAD_CURSOR_SEG.durationSec,
    UPLOAD_CURSOR_SEG.role,
  );
  const cursorPt = quadBezier2D(
    UPLOAD_CURSOR_SEG.from,
    UPLOAD_CURSOR_SEG.via,
    UPLOAD_CURSOR_SEG.to,
    cursorTravelU,
  );
  const chipAppearU = progress(t, UPLOAD_CURSOR_SEG.startSec - 0.02, 0.14, 'land');
  const chipDropU = progress(t, CLICK_UPLOAD + 0.01, 0.11, 'snap');
  const showCarriedChip =
    t >= UPLOAD_CURSOR_SEG.startSec - 0.04 && t <= CLICK_UPLOAD + 0.12 && chipDropU < 0.99;

  // --- Beat 2.2 Magnified Citation Queue + 0.35s Whip-Pan (`13.0s – 17.5s`) ---
  const whipStart = BEAT_2_2.end - 0.35; // 17.15s
  const whipEnd = BEAT_2_2.end; // 17.50s
  const showQueueBeat = t >= PAPER_TURN_QUEUE - 0.10 && t <= whipEnd + 0.04;
  const queueEnterU = progress(t, PAPER_TURN_QUEUE - 0.08, 0.28, 'land');
  const queueZoomSettle = lerp(0.92, 1.0, queueEnterU);
  const queueReadDriftU = clamp01(
    (t - (BEAT_2_2.start + 0.25)) / (whipStart - (BEAT_2_2.start + 0.25)),
  );
  const queueDriftX = lerp(16, -24, queueReadDriftU);
  const queueDriftY = lerp(6, -6, queueReadDriftU);
  const queueDriftScale = lerp(0.986, 1.016, queueReadDriftU);
  const whipU = progress(t, whipStart, 0.35, 'whip');
  const isWhipping = t >= whipStart && t <= whipEnd;
  const whipBlurX = isWhipping ? Math.sin(Math.PI * whipU) * 28 : 0;

  const queueTranslateX = queueDriftX - whipU * 1960;
  const queueOpacity = queueEnterU * (1 - clamp01((whipU - 0.84) / 0.16));

  // --- Beat 2.3 Federated Libraries Stream (`17.5s – 21.8s`) ---
  const showStreamBeat = t >= whipStart && t <= BEAT_2_3.end + 0.22;
  const streamTranslateX = (1 - whipU) * 1960;
  const streamReadDriftU = clamp01(
    (t - (BEAT_2_3.start + 0.15)) / (BEAT_2_3.end - 0.25 - (BEAT_2_3.start + 0.15)),
  );
  const streamDriftY = lerp(6, -6, streamReadDriftU);
  const streamDriftScale = lerp(0.99, 1.018, streamReadDriftU);
  const streamOutU = progress(t, BEAT_2_3.end - 0.24, 0.34, 'leave');
  const streamScale = lerp(1.0, 1.12, streamOutU) * streamDriftScale;
  const streamOpacity = (t < whipStart ? 0 : clamp01(whipU / 0.18)) * (1 - streamOutU);

  const vaswaniUnlockAt = BEAT_2_3.start + 1.42;
  const devlinFlagAt = BEAT_2_3.start + 2.45;
  const kowalskiEscalateAt = BEAT_2_3.start + 3.35;
  const vaswaniLocked = t >= vaswaniUnlockAt;
  const vaswaniLockU = progress(t, vaswaniUnlockAt, 0.24, 'snap');
  const devlinFlagged = t >= devlinFlagAt;
  const devlinFlagU = progress(t, devlinFlagAt, 0.24, 'snap');
  const kowalskiEscalating = t >= kowalskiEscalateAt;

  // --- Beat 2.4 Tight 1.85x Macro on [3] Kowalski (`21.8s – 25.6s`) ---
  const showMacroBeat = t >= BEAT_2_4.start - 0.12;
  const macroEnterU = progress(t, BEAT_2_4.start - 0.10, 0.42, 'heavy');
  const macroEnterScale = lerp(0.84, 0.984, macroEnterU);

  // Subtle continuous optical push-in across registry checks (strictly stops before 24.5-25.0s stillness breath)
  const macroReadDriftU = clamp01(
    (t - (BEAT_2_4.start + 0.26)) / (HALLUCINATION_BREATH[0] - 0.12 - (BEAT_2_4.start + 0.26)),
  );
  const macroReadScale = lerp(1.0, 1.01626, macroReadDriftU);
  const macroReadY = lerp(8, 0, macroReadDriftU);

  // Target depress at 25.30s followed by clean optical rebound cross-cut into Beat 3.1 (`25.44 -> 25.64s`)
  const macroPressScale = pressState.pressedIdx === 1 ? pressState.targetScale : 1;
  const macroExitU = progress(t, CLICK_INSPECT + 0.14, 0.20, 'leave');
  const reboundPushScale = lerp(1.0, 1.055, macroExitU);
  const macroCardScale = macroEnterScale * macroReadScale * macroPressScale * reboundPushScale;
  const macroOpacity = macroEnterU * (1 - macroExitU);

  const zeroMatchLocked = t >= HALLUCINATION_BREATH[0] - 0.35;
  const hallucinationStamped = t >= HALLUCINATION_HIT;
  const stampU = progress(t, HALLUCINATION_HIT, 0.16, 'snap');
  const stampScale = lerp(1.34, 1.0, stampU); // M10: arrives decelerating from large

  // Key light subtly tracks across paper stage
  const lightX = lerp(-2, 4, clamp01((t - BEAT_2_1.start) / (BEAT_2_4.end - BEAT_2_1.start)));
  const lightY = lerp(0, 3, clamp01((t - BEAT_2_1.start) / (BEAT_2_4.end - BEAT_2_1.start)));

  const activeCursorSegments = t < BEAT_2_2.end ? [UPLOAD_CURSOR_SEG] : [INSPECT_CURSOR_SEG];
  const activeCursorClicks = t < BEAT_2_2.end ? [CLICK_UPLOAD] : [CLICK_INSPECT];
  const activeCursorRange =
    t < BEAT_2_2.end
      ? ([UPLOAD_CURSOR_SEG.startSec - 0.05, CLICK_UPLOAD + 0.12] as const)
      : ([INSPECT_CURSOR_SEG.startSec - 0.02, CLICK_INSPECT + 0.22] as const);

  const vaswani = CITATIONS[0];
  const devlin = CITATIONS[1];
  const kowalski = CITATIONS[2];

  const streamVerdictRows = [
    {
      id: vaswani.id,
      label: vaswani.shortLabel,
      active: vaswaniLocked,
      activeBg: '#F4F9F6',
      activeBorder: 'rgba(46, 98, 74, 0.30)',
      badgeColor: C.forest,
      badgeBg: C.mint,
      badgeText: vaswani.statusBadge,
      scale: lerp(1.1, 1.0, vaswaniLockU),
    },
    {
      id: devlin.id,
      label: devlin.shortLabel,
      active: devlinFlagged,
      activeBg: '#FDF9F2',
      activeBorder: 'rgba(179, 107, 20, 0.32)',
      badgeColor: C.ochre,
      badgeBg: C.ochreSoft,
      badgeText: devlin.statusBadge,
      scale: lerp(1.1, 1.0, devlinFlagU),
    },
    {
      id: kowalski.id,
      label: kowalski.shortLabel,
      active: kowalskiEscalating,
      activeBg: '#FDF6F5',
      activeBorder: 'rgba(184, 50, 39, 0.30)',
      badgeColor: C.vermilion,
      badgeBg: C.vermilionSoft,
      badgeText: '0 MATCHES · INSPECTING',
      scale: 1,
    },
  ] as const;

  return (
    <AbsoluteFill style={{ opacity: movementEnterAlpha, overflow: 'hidden' }}>
      <PaperWorld keyLightShiftX={lightX} keyLightShiftY={lightY}>
        {/* Beat 2.1: Solva Upload Workspace -> Morph into Parsed Summary */}
        {showUploadBeat && (
          <AbsoluteFill
            style={{
              alignItems: 'center',
              justifyContent: 'center',
              opacity: 1 - beat21OutU,
              transform: `scale(${(workspaceSettleScale * beat21ZoomOut).toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <SolvaCard
              radius={22}
              elevation="lg"
              style={{
                width: UPLOAD_CARD_W,
                height: UPLOAD_CARD_H,
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {/* Clean Solva Workspace Top Header (matches 01-landing-light.png restraint) */}
              <div
                style={{
                  height: 76,
                  padding: '0 36px',
                  borderBottom: `1px solid ${C.line}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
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
                    Verification Workspace
                  </span>
                </div>

                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 16,
                    fontWeight: 500,
                    color: C.forest,
                    backgroundColor: C.mint,
                    padding: '7px 16px',
                    borderRadius: 999,
                  }}
                >
                  15+ Scholarly Indexes
                </div>
              </div>

              {/* Morphing Dropzone -> Live Parsed Bibliography */}
              <div style={{ position: 'relative', flex: 1 }}>
                <div
                  style={{
                    position: 'absolute',
                    left: activeUploadRect.x,
                    top: activeUploadRect.y,
                    width: activeUploadRect.w,
                    height: activeUploadRect.h,
                    borderRadius: lerp(18, 16, uploadMorphU),
                    backgroundColor:
                      uploadMorphU > 0.45
                        ? C.paper
                        : dropHoverU > 0.2
                          ? '#F5F8F6'
                          : C.ivory,
                    border:
                      uploadMorphU > 0.45
                        ? `1px solid ${C.line}`
                        : `2px dashed ${
                            dropHoverU > 0.25
                              ? 'rgba(46, 98, 74, 0.48)'
                              : 'rgba(28, 27, 24, 0.18)'
                          }`,
                    transform: `scale(${dropzonePressScale.toFixed(4)})`,
                    transformOrigin: '50% 50%',
                    overflow: 'hidden',
                    boxSizing: 'border-box',
                  }}
                >
                  {/* Pre-click Dropzone Prompt */}
                  {preMorphOpacity > 0.01 && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: 16,
                        opacity: preMorphOpacity,
                        padding: 36,
                        boxSizing: 'border-box',
                      }}
                    >
                      <div
                        style={{
                          width: 64,
                          height: 64,
                          borderRadius: 16,
                          backgroundColor: C.paper,
                          border: `1px solid ${C.lineStrong}`,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          boxShadow: `0 6px 18px -6px ${C.shadowSoft}`,
                        }}
                      >
                        <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
                          <path
                            d="M12 16V4M12 4L7.5 8.5M12 4L16.5 8.5M4 17V19C4 19.5523 4.44772 20 5 20H19C19.5523 20 20 19.5523 20 19V17"
                            stroke={C.ink}
                            strokeWidth="1.9"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </div>

                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 34,
                          fontWeight: 600,
                          color: C.ink,
                          letterSpacing: '-0.02em',
                        }}
                      >
                        Drop manuscript PDF or DOCX
                      </div>

                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 21,
                          color: C.muted,
                        }}
                      >
                        Supports APA · IEEE · Harvard · Vancouver · VN Legal
                      </div>

                      <div
                        style={{
                          marginTop: 8,
                          backgroundColor: C.ink,
                          color: C.ivory,
                          fontFamily: F.sans,
                          fontSize: 20,
                          fontWeight: 600,
                          padding: '14px 32px',
                          borderRadius: 12,
                        }}
                      >
                        Upload &amp; Verify
                      </div>
                    </div>
                  )}

                  {/* Post-click Live Parsed Bibliography Summary */}
                  {postMorphOpacity > 0.01 && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        padding: '30px 38px',
                        boxSizing: 'border-box',
                        opacity: postMorphOpacity,
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 20,
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                          <PdfBadge />
                          <span
                            style={{
                              fontFamily: F.sans,
                              fontSize: 32,
                              fontWeight: 600,
                              color: C.ink,
                              letterSpacing: '-0.02em',
                            }}
                          >
                            {THESIS_DOC.filename}
                          </span>
                        </div>

                        <div
                          style={{
                            fontFamily: F.mono,
                            fontSize: 21,
                            fontWeight: 600,
                            color: C.forest,
                            backgroundColor: C.mint,
                            padding: '10px 20px',
                            borderRadius: 12,
                          }}
                        >
                          {THESIS_DOC.extractionSummary}
                        </div>
                      </div>

                      {/* Clean Parsing Progress Rail */}
                      <div
                        style={{
                          width: '100%',
                          height: 6,
                          borderRadius: 999,
                          backgroundColor: C.sand,
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            width: `${(parseBarU * 100).toFixed(2)}%`,
                            height: '100%',
                            backgroundColor: C.forest,
                            borderRadius: 999,
                          }}
                        />
                      </div>

                      {/* Extracted Preview Rows */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 4 }}>
                        {CITATIONS.map((cit, idx) => {
                          const rowU = progress(
                            t,
                            CLICK_UPLOAD + 0.62 + reactSec(idx),
                            0.24,
                            'land',
                          );
                          return (
                            <div
                              key={cit.id}
                              style={{
                                opacity: rowU,
                                transform: `translate3d(0, ${((1 - rowU) * 14).toFixed(2)}px, 0)`,
                                backgroundColor: C.ivory,
                                border: `1px solid ${C.line}`,
                                borderRadius: 14,
                                padding: '20px 26px',
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                                gap: 24,
                              }}
                            >
                              <div style={{ minWidth: 0 }}>
                                <div
                                  style={{
                                    fontFamily: F.sans,
                                    fontSize: 28,
                                    fontWeight: 600,
                                    color: C.ink,
                                    letterSpacing: '-0.015em',
                                  }}
                                >
                                  {cit.shortLabel}
                                </div>
                                <div
                                  style={{
                                    fontFamily: F.serif,
                                    fontSize: 21,
                                    color: C.muted,
                                    marginTop: 4,
                                  }}
                                >
                                  {cit.title}
                                </div>
                              </div>

                              <span
                                style={{
                                  fontFamily: F.mono,
                                  fontSize: 18,
                                  fontWeight: 600,
                                  color: C.muted,
                                  backgroundColor: C.sand,
                                  padding: '8px 16px',
                                  borderRadius: 10,
                                  flexShrink: 0,
                                }}
                              >
                                EXTRACTED
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </SolvaCard>
          </AbsoluteFill>
        )}

        {/* Beats 2.2 & 2.3 share CardinalMotionBlur ONLY during the 0.35s horizontal whip-pan */}
        {(showQueueBeat || showStreamBeat) && (
          <CardinalMotionBlur bx={whipBlurX} by={0}>
            {/* Beat 2.2: Magnified 1.6x Citation Queue (`>= 32px` legible lines) */}
            {showQueueBeat && queueOpacity > 0.005 && (
              <AbsoluteFill
                style={{
                  alignItems: 'center',
                  justifyContent: 'center',
                  opacity: queueOpacity,
                  transform: `translate3d(${queueTranslateX.toFixed(2)}px, ${queueDriftY.toFixed(2)}px, 0) scale(${(
                    queueZoomSettle * queueDriftScale
                  ).toFixed(4)})`,
                  transformOrigin: '50% 50%',
                }}
              >
                <SolvaCard
                  radius={24}
                  elevation="lg"
                  padding="40px 48px"
                  style={{ width: 1320 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      justifyContent: 'space-between',
                      paddingBottom: 24,
                      marginBottom: 26,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 34,
                        fontWeight: 600,
                        color: C.ink,
                        letterSpacing: '-0.02em',
                      }}
                    >
                      Extracted Citation Queue
                    </div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 22,
                        fontWeight: 500,
                        color: C.muted,
                      }}
                    >
                      {THESIS_DOC.filename} · {THESIS_DOC.totalReferences} refs
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                    {CITATIONS.map((cit, idx) => {
                      const itemU = progress(t, BEAT_2_2.start + 0.08 + reactSec(idx), 0.3, 'land');
                      return (
                        <div
                          key={cit.id}
                          style={{
                            opacity: itemU,
                            transform: `translate3d(0, ${((1 - itemU) * 18).toFixed(2)}px, 0)`,
                            backgroundColor: C.ivory,
                            border: `1px solid ${C.lineStrong}`,
                            borderRadius: 16,
                            padding: '26px 32px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            gap: 28,
                          }}
                        >
                          <div style={{ minWidth: 0 }}>
                            <div
                              style={{
                                fontFamily: F.sans,
                                fontSize: 33,
                                fontWeight: 600,
                                color: C.ink,
                                letterSpacing: '-0.015em',
                              }}
                            >
                              {cit.shortLabel}
                            </div>
                            <div
                              style={{
                                fontFamily: F.serif,
                                fontSize: 24,
                                color: C.muted,
                                marginTop: 8,
                                lineHeight: 1.35,
                              }}
                            >
                              {cit.title}
                            </div>
                          </div>

                          <div
                            style={{
                              fontFamily: F.mono,
                              fontSize: 20,
                              fontWeight: 600,
                              color: C.muted,
                              backgroundColor: C.sand,
                              padding: '10px 18px',
                              borderRadius: 10,
                              flexShrink: 0,
                            }}
                          >
                            QUEUED
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </SolvaCard>
              </AbsoluteFill>
            )}

            {/* Beat 2.3: Swiss Editorial Federated Libraries Stream (`76% W`) */}
            {showStreamBeat && streamOpacity > 0.005 && (
              <AbsoluteFill
                style={{
                  alignItems: 'center',
                  justifyContent: 'center',
                  opacity: streamOpacity,
                  transform: `translate3d(${streamTranslateX.toFixed(2)}px, ${streamDriftY.toFixed(2)}px, 0) scale(${streamScale.toFixed(4)})`,
                  transformOrigin: '50% 50%',
                }}
              >
                <SolvaCard
                  radius={24}
                  elevation="lg"
                  padding="34px 44px"
                  style={{ width: 1460 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      justifyContent: 'space-between',
                      paddingBottom: 20,
                      marginBottom: 22,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    <div
                      style={{
                        fontFamily: F.sans,
                        fontSize: 32,
                        fontWeight: 600,
                        color: C.ink,
                        letterSpacing: '-0.02em',
                      }}
                    >
                      Federated Scholarly Check
                    </div>
                    <div
                      style={{
                        fontFamily: F.mono,
                        fontSize: 21,
                        fontWeight: 500,
                        color: C.muted,
                      }}
                    >
                      15+ Scholarly Registries
                    </div>
                  </div>

                  {/* 2x3 Crisp Swiss Library Registry Grid (zero ms telemetry spam) */}
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr',
                      gap: '14px 20px',
                      marginBottom: 24,
                    }}
                  >
                    {FEDERATED_LIBRARIES.map((lib, idx) => {
                      const resolveAt = LIBRARY_RESOLVE_TIMES[idx];
                      const resolved = t >= resolveAt;
                      const checkU = progress(t, resolveAt, 0.2, 'snap');
                      return (
                        <div
                          key={lib.id}
                          style={{
                            backgroundColor: resolved ? '#F7FAF8' : C.ivory,
                            border: `1px solid ${
                              resolved ? 'rgba(46, 98, 74, 0.28)' : C.line
                            }`,
                            borderRadius: 14,
                            padding: '16px 22px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            gap: 16,
                          }}
                        >
                          <div>
                            <div
                              style={{
                                fontFamily: F.sans,
                                fontSize: 27,
                                fontWeight: 600,
                                color: C.ink,
                                letterSpacing: '-0.015em',
                              }}
                            >
                              {lib.name}
                            </div>
                            <div
                              style={{
                                fontFamily: F.sans,
                                fontSize: 19,
                                color: C.inkSoft,
                                marginTop: 4,
                              }}
                            >
                              {lib.scope}
                            </div>
                          </div>

                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 8,
                              fontFamily: F.mono,
                              fontSize: 18,
                              fontWeight: 600,
                              color: resolved ? C.forest : C.muted,
                              flexShrink: 0,
                              opacity: resolved ? clamp01(0.4 + 0.6 * checkU) : 0.72,
                            }}
                          >
                            {resolved ? (
                              <>
                                <CheckGlyph color={C.forest} />
                                <span>Queried</span>
                              </>
                            ) : (
                              <span>Checking</span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Live Resolution Verdict Rows */}
                  <div
                    style={{
                      borderTop: `1px solid ${C.lineStrong}`,
                      paddingTop: 22,
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 12,
                    }}
                  >
                    {streamVerdictRows.map((row) => (
                      <div
                        key={row.id}
                        style={{
                          backgroundColor: row.active ? row.activeBg : C.ivory,
                          border: `1px solid ${row.active ? row.activeBorder : C.line}`,
                          borderRadius: 14,
                          padding: '16px 24px',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                        }}
                      >
                        <span
                          style={{
                            fontFamily: F.sans,
                            fontSize: 30,
                            fontWeight: 600,
                            color: C.ink,
                          }}
                        >
                          {row.label}
                        </span>
                        <span
                          style={{
                            fontFamily: F.mono,
                            fontSize: 21,
                            fontWeight: 700,
                            color: row.active ? row.badgeColor : C.muted,
                            backgroundColor: row.active ? row.badgeBg : C.sand,
                            padding: '8px 18px',
                            borderRadius: 10,
                            transform: `scale(${row.scale.toFixed(4)})`,
                          }}
                        >
                          {row.active ? row.badgeText : 'CHECKING...'}
                        </span>
                      </div>
                    ))}
                  </div>
                </SolvaCard>
              </AbsoluteFill>
            )}
          </CardinalMotionBlur>
        )}

        {/* Beat 2.4: Tight 1.85x Macro on [3] Kowalski, 0.5s breath, HALLUCINATION stamp, Click */}
        {showMacroBeat && macroOpacity > 0.005 && (
          <AbsoluteFill
            style={{
              alignItems: 'center',
              justifyContent: 'center',
              opacity: macroOpacity,
            }}
          >
            <SolvaCard
              radius={24}
              elevation="lg"
              padding="44px 52px"
              style={{
                width: 1320,
                border: `1.5px solid ${
                  hallucinationStamped ? 'rgba(184, 50, 39, 0.44)' : C.lineStrong
                }`,
                transform: `translate3d(0, ${macroReadY.toFixed(2)}px, 0) scale(${macroCardScale.toFixed(4)})`,
                transformOrigin: '50% 50%',
              }}
            >
              {/* Reference Header + Decisive HALLUCINATION Stamp */}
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

                {hallucinationStamped && (
                  <div
                    style={{
                      fontFamily: F.mono,
                      fontSize: 28,
                      fontWeight: 700,
                      letterSpacing: '0.06em',
                      color: C.vermilion,
                      backgroundColor: C.vermilionSoft,
                      border: `2px solid ${C.vermilion}`,
                      borderRadius: 10,
                      padding: '10px 24px',
                      opacity: clamp01(stampU / 0.35),
                      transform: `scale(${stampScale.toFixed(4)})`,
                      transformOrigin: '50% 50%',
                      flexShrink: 0,
                    }}
                  >
                    {kowalski.statusBadge}
                  </div>
                )}
              </div>

              {/* Paper Title & Fabricated DOI */}
              <div
                style={{
                  fontFamily: F.serif,
                  fontSize: 30,
                  lineHeight: 1.38,
                  color: C.inkSoft,
                  marginTop: 14,
                }}
              >
                {kowalski.title}
              </div>

              <div
                style={{
                  fontFamily: F.mono,
                  fontSize: 23,
                  color: C.muted,
                  marginTop: 10,
                }}
              >
                {kowalski.venue} · doi:{kowalski.doi}
              </div>

              {/* 6 Federated Registry No-Match Matrix */}
              <div
                style={{
                  borderTop: `1px solid ${C.lineStrong}`,
                  marginTop: 28,
                  paddingTop: 28,
                  display: 'grid',
                  gridTemplateColumns: '1fr 1fr',
                  gap: '14px 20px',
                }}
              >
                {FEDERATED_LIBRARIES.map((lib, idx) => {
                  const checked = t >= MACRO_LIBRARY_CHECK_TIMES[idx];
                  const checkU = progress(t, MACRO_LIBRARY_CHECK_TIMES[idx], 0.18, 'snap');
                  return (
                    <div
                      key={lib.id}
                      style={{
                        backgroundColor: checked ? '#FDF7F6' : C.ivory,
                        border: `1px solid ${
                          checked ? 'rgba(184, 50, 39, 0.24)' : C.line
                        }`,
                        borderRadius: 12,
                        padding: '15px 22px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                      }}
                    >
                      <span
                        style={{
                          fontFamily: F.sans,
                          fontSize: 25,
                          fontWeight: 600,
                          color: C.ink,
                        }}
                      >
                        {lib.name}
                      </span>
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 21,
                          fontWeight: 600,
                          color: checked ? C.vermilion : C.muted,
                          opacity: checked ? clamp01(0.45 + 0.55 * checkU) : 0.8,
                          transform: checked ? `scale(${lerp(1.08, 1.0, checkU).toFixed(4)})` : 'none',
                          transformOrigin: '100% 50%',
                        }}
                      >
                        {checked ? lib.kowalskiResult : 'Querying...'}
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Consensus Verdict Row */}
              <div
                style={{
                  borderTop: `1px solid ${C.lineStrong}`,
                  marginTop: 28,
                  paddingTop: 24,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <div
                  style={{
                    fontFamily: F.mono,
                    fontSize: 29,
                    fontWeight: 600,
                    color: zeroMatchLocked ? C.vermilion : C.muted,
                  }}
                >
                  {zeroMatchLocked
                    ? `${kowalski.dbConsensus} · No canonical match`
                    : 'Verifying canonical registries...'}
                </div>

                {hallucinationStamped && (
                  <div
                    style={{
                      fontFamily: F.sans,
                      fontSize: 21,
                      fontWeight: 500,
                      color: C.muted,
                    }}
                  >
                    Open Forensic Trace →
                  </div>
                )}
              </div>
            </SolvaCard>
          </AbsoluteFill>
        )}
      </PaperWorld>

      {/* Carried tactile `thesis_2026.pdf` chip beneath root cursor during Beat 2.1 */}
      {showCarriedChip && (
        <div
          aria-hidden="true"
          style={{
            position: 'absolute',
            left: cursorPt.x + 18,
            top: cursorPt.y + 22,
            opacity: chipAppearU * (1 - chipDropU),
            transform: `rotate(${(cursorPt.angleDeg * 0.4).toFixed(2)}deg) scale(${(
              (pressState.pressedIdx === 0 ? pressState.cursorScale : 1) *
              lerp(1, 0.84, chipDropU)
            ).toFixed(4)})`,
            backgroundColor: C.paper,
            border: `1px solid ${C.lineStrong}`,
            borderRadius: 12,
            padding: '10px 18px',
            boxShadow: `0 12px 28px -8px ${C.shadowDeep}`,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            pointerEvents: 'none',
            zIndex: 85,
          }}
        >
          <PdfBadge small />
          <span
            style={{
              fontFamily: F.mono,
              fontSize: 20,
              fontWeight: 600,
              color: C.ink,
            }}
          >
            {THESIS_DOC.filename}
          </span>
        </div>
      )}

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

const PdfBadge: React.FC<{ small?: boolean }> = ({ small = false }) => (
  <div
    style={{
      width: small ? 28 : 42,
      height: small ? 32 : 46,
      borderRadius: small ? 6 : 9,
      backgroundColor: C.vermilionSoft,
      border: '1px solid rgba(184, 50, 39, 0.25)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontFamily: F.mono,
      fontSize: small ? 10 : 13,
      fontWeight: 700,
      color: C.vermilion,
      flexShrink: 0,
    }}
  >
    PDF
  </div>
);

const CheckGlyph: React.FC<{ color: string }> = ({ color }) => (
  <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
    <path
      d="M4.5 10.5L8.2 14.2L15.8 6.4"
      stroke={color}
      strokeWidth="2.3"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);
