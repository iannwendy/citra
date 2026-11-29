import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import timeline from '../timeline.json';
import { C, F } from '../theme';
import {
  clamp01,
  lerp,
  progress,
} from '../components/motionKit';
import {
  BotanicalMat,
  EditorialHeadline,
  FountainPenRedline,
  PaperWorld,
  SolvaCard,
} from '../components/EditorialPrimitives';
import { CITATIONS, HEADLINES_EN, THESIS_DOC } from './sceneData';

export type MovementProps = {
  /** Global film timestamp in seconds (`0.0..90.0`); defaults to `useCurrentFrame() / fps`. */
  tSec?: number;
};

type BeatDef = (typeof timeline.beats)[number];

function getBeat(id: string): BeatDef {
  const beat = timeline.beats.find((b) => b.id === id);
  if (!beat) {
    throw new Error(`Missing beat "${id}" in timeline.json`);
  }
  return beat;
}

const BEAT_1_1 = getBeat('1.1');
const BEAT_1_2 = getBeat('1.2');
const BEAT_1_3 = getBeat('1.3');

const PEN_STROKE_SEC = timeline.foley.penStroke;
const REDLINE_BREATH = timeline.foley.redlineBreath;
const PAPER_TURN_STAMP = timeline.foley.paperTurns[0];

const SHEET_WIDTH_PX = 1382; // 72% of 1920px viewport

/**
 * Movement I — The Quiet Crack (`00.0s – 08.6s`).
 * Beat 1.1 (`0.0–3.2s`): Archival thesis bibliography sheet (`thesis_2026.pdf`), calm downward read.
 * Beat 1.2 (`3.2–6.8s`): 1.45× macro push on `[3] Kowalski`, breath, 12Hz fountain-pen oval + strike,
 *                         cut-on headline `"Looks real. Doesn't exist."`, floating card lift.
 * Beat 1.3 (`6.8–8.6s`): Restrained `hero-bg.png` botanical frame with decelerating `1.6× -> 1.0×`
 *                         CITRA stamp and quick forward push handing off into Movement II.
 */
export const Movement1Opening: React.FC<MovementProps> = ({ tSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = tSec ?? frame / fps;

  // Render strictly within global Movement I window + 0.15s seam headroom
  if (t < BEAT_1_1.start - 0.05 || t > BEAT_1_3.end + 0.15) {
    return null;
  }

  const showPaperAct = t <= PAPER_TURN_STAMP - 0.12;
  const showBotanicalAct = t >= PAPER_TURN_STAMP - 0.12;

  // --- Beat 1.1 & 1.2 Paper World choreography ---
  const readGlideU = progress(t, BEAT_1_1.start, BEAT_1_1.end - BEAT_1_1.start, 'heavy');
  const macroStart = BEAT_1_2.start - 0.12;
  const macroEnd = REDLINE_BREATH[1];
  const macroPushU = progress(t, macroStart, macroEnd - macroStart, 'heavy');

  // Card lift (`6.15s -> 6.80s`) elevates [3] off the archival paper before Beat 1.3 opens
  const liftStart = BEAT_1_2.end - 0.65;
  const postRedlineDriftU = clamp01((t - 4.80) / (liftStart - 4.80));
  const readExtraScale = lerp(1.0, 1.022, postRedlineDriftU);
  const readExtraY = lerp(0, -10, postRedlineDriftU);

  // Calm scroll from [1] Vaswani down onto [3] Kowalski, then macro lock onto [3] + continuous read push
  const baseTranslateY = lerp(78, -68, readGlideU);
  const macroTranslateY = lerp(baseTranslateY, -162, macroPushU) + readExtraY;
  const paperScale = (lerp(1.0, 1.04, readGlideU) + (1.45 - 1.04) * macroPushU) * readExtraScale;

  // Isolate [3] cleanly during the redline breath so upper headline space stays serene
  const surroundingAlpha = 1 - progress(t, REDLINE_BREATH[0], 0.34, 'land');

  const liftU = progress(t, liftStart, 0.56, 'land');
  const liftY = lerp(0, -16, liftU);
  const liftScale = lerp(1, 1.022, liftU);
  const sheetFadeOutU = progress(t, PAPER_TURN_STAMP - 0.38, 0.22, 'leave');
  const paperActExitOpacity =
    t >= PAPER_TURN_STAMP - 0.34 ? 1 - progress(t, PAPER_TURN_STAMP - 0.34, 0.20, 'leave') : 1;

  // Pen stroke timings anchored to `foley.penStroke` (`3.6s`)
  const ovalStart = PEN_STROKE_SEC;
  const ovalDur = 0.68;
  const strikeStart = PEN_STROKE_SEC + 0.62;
  const strikeDur = 0.56;
  const headlineStart = PEN_STROKE_SEC + 1.08; // ~4.68s crisp cut after redline reads
  const headlineExitU = progress(t, PAPER_TURN_STAMP - 0.42, 0.20, 'leave');

  // Subtle key light drift across paper surface
  const lightShiftX = lerp(-2, 4, clamp01(t / BEAT_1_2.end));
  const lightShiftY = lerp(-1, 3, clamp01(t / BEAT_1_2.end));

  // --- Beat 1.3 Botanical Brand Stamp (`6.8s -> 8.6s`): Unified `[Icon] CITRA` lockup ---
  const stampDur = BEAT_1_3.end - BEAT_1_3.start;
  const stampEnterU = progress(t, PAPER_TURN_STAMP - 0.12, 0.18, 'land');
  const logoDecelU = progress(t, PAPER_TURN_STAMP - 0.08, 0.62, 'land');
  const lockupScale = lerp(1.32, 1.0, logoDecelU);
  const lockupOpacity = clamp01(progress(t, PAPER_TURN_STAMP - 0.10, 0.16, 'land'));

  const wordmarkU = progress(t, PAPER_TURN_STAMP - 0.08, 0.56, 'land');
  const wordmarkTracking = lerp(0.015, -0.025, wordmarkU);

  // Quick forward push (`8.30s -> 8.60s`) handing seamlessly into Movement II (keep botanical contrast alive so 0 blank frames)
  const handoffPushStart = BEAT_1_3.end - 0.3;
  const handoffPushU = progress(t, handoffPushStart, 0.32, 'whip');
  const botanicalPushScale = lerp(1.0, 1.18, handoffPushU);
  const botanicalWarmVeil = progress(t, BEAT_1_3.end - 0.16, 0.18, 'land') * 0.72;
  const movementExitFade =
    t > BEAT_1_3.end ? 1 - progress(t, BEAT_1_3.end, 0.14, 'leave') : 1;

  const vaswani = CITATIONS[0];
  const devlin = CITATIONS[1];
  const kowalski = CITATIONS[2];

  const headlineEffectiveStart =
    tSec !== undefined ? (t >= headlineStart ? -1 : 9999) : headlineStart;

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <PaperWorld keyLightShiftX={lightShiftX} keyLightShiftY={lightShiftY}>
        {/* Beats 1.1 & 1.2: Archival thesis bibliography sheet -> 1.45x macro redline */}
        {showPaperAct && paperActExitOpacity > 0.005 && (
          <AbsoluteFill
            style={{
              alignItems: 'center',
              justifyContent: 'center',
              opacity: paperActExitOpacity,
            }}
          >
            <div
              style={{
                width: SHEET_WIDTH_PX,
                transformOrigin: '50% 50%',
                transform: `translate3d(0, ${macroTranslateY.toFixed(2)}px, 0) scale(${paperScale.toFixed(4)})`,
              }}
            >
              <div
                style={{
                  backgroundColor: lerpColorWarmPaper(sheetFadeOutU),
                  border: `1px solid ${rgbaInk(0.09 * (1 - sheetFadeOutU))}`,
                  borderRadius: 18,
                  boxShadow:
                    sheetFadeOutU < 0.99
                      ? [
                          `0 2px 4px rgba(28, 27, 24, ${(0.04 * (1 - sheetFadeOutU)).toFixed(3)})`,
                          `0 18px 44px -16px rgba(28, 27, 24, ${(0.1 * (1 - sheetFadeOutU)).toFixed(3)})`,
                          `0 36px 80px -26px rgba(28, 27, 24, ${(0.12 * (1 - sheetFadeOutU)).toFixed(3)})`,
                        ].join(', ')
                      : 'none',
                  padding: '68px 110px 76px',
                  boxSizing: 'border-box',
                }}
              >
                {/* Manuscript sheet metadata & section header */}
                <div style={{ opacity: surroundingAlpha * (1 - sheetFadeOutU) }}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'baseline',
                      marginBottom: 28,
                      fontFamily: F.mono,
                      fontSize: 15,
                      letterSpacing: '0.02em',
                      color: C.muted,
                    }}
                  >
                    <span>
                      {THESIS_DOC.filename} · {THESIS_DOC.institution}
                    </span>
                    <span>References · p. 42</span>
                  </div>

                  <div
                    style={{
                      fontFamily: F.serif,
                      fontSize: 38,
                      fontWeight: 600,
                      color: C.ink,
                      letterSpacing: '-0.015em',
                      paddingBottom: 18,
                      marginBottom: 30,
                      borderBottom: `1px solid ${C.lineStrong}`,
                    }}
                  >
                    References
                  </div>

                  {/* [1] Vaswani */}
                  <p
                    style={{
                      fontFamily: F.serif,
                      fontSize: 23.5,
                      lineHeight: 1.56,
                      color: C.ink,
                      margin: '0 0 28px 0',
                    }}
                  >
                    {vaswani.bibliographyLine}
                  </p>

                  {/* [2] Devlin */}
                  <p
                    style={{
                      fontFamily: F.serif,
                      fontSize: 23.5,
                      lineHeight: 1.56,
                      color: C.ink,
                      margin: '0 0 32px 0',
                    }}
                  >
                    {devlin.bibliographyLine}
                  </p>
                </div>

                {/* [3] Kowalski — focal macro target & floating editorial card lift */}
                <div
                  style={{
                    position: 'relative',
                    transform: `translate3d(0, ${liftY.toFixed(2)}px, 0) scale(${liftScale.toFixed(4)})`,
                    padding: '26px 32px',
                    margin: '-26px -32px 0',
                    borderRadius: 16,
                    backgroundColor:
                      liftU > 0.01
                        ? `rgba(255, 253, 249, ${(0.96 * liftU).toFixed(3)})`
                        : 'transparent',
                    border: `1px solid rgba(184, 50, 39, ${(0.24 * liftU).toFixed(3)})`,
                    boxShadow:
                      liftU > 0.01
                        ? [
                            `0 2px 4px rgba(28, 27, 24, ${(0.05 * liftU).toFixed(3)})`,
                            `0 16px 34px -10px rgba(28, 27, 24, ${(0.14 * liftU).toFixed(3)})`,
                            `0 36px 72px -22px rgba(28, 27, 24, ${(0.18 * liftU).toFixed(3)})`,
                          ].join(', ')
                        : 'none',
                  }}
                >
                  <div
                    style={{
                      fontFamily: F.serif,
                      fontSize: 24,
                      lineHeight: 1.58,
                      color: C.ink,
                    }}
                  >
                    <span>
                      {kowalski.refNumber} {kowalski.authors} ({kowalski.year}).{' '}
                    </span>
                    <span
                      style={{
                        position: 'relative',
                        display: 'inline-block',
                      }}
                    >
                      {kowalski.title}.
                      <span
                        style={{
                          position: 'absolute',
                          left: '-1.5%',
                          right: '-1.5%',
                          top: '12%',
                          height: '76%',
                          pointerEvents: 'none',
                        }}
                      >
                        <FountainPenRedline
                          width={700}
                          height={32}
                          variant="strike"
                          progress={
                            tSec !== undefined
                              ? clamp01((t - strikeStart) / strikeDur)
                              : undefined
                          }
                          startSec={strikeStart}
                          durationSec={strikeDur}
                          color={C.vermilion}
                          strokeWidth={3.4}
                          style={{ width: '100%', height: '100%' }}
                        />
                      </span>
                    </span>{' '}
                    <span>{kowalski.venue}.</span>
                    <span
                      style={{
                        position: 'relative',
                        display: 'inline-block',
                        padding: '0 6px',
                        marginLeft: 14,
                      }}
                    >
                      <span
                        style={{
                          fontFamily: F.mono,
                          fontSize: 22,
                          color: C.ink,
                        }}
                      >
                        doi:{kowalski.doi}
                      </span>
                      <span
                        style={{
                          position: 'absolute',
                          left: -18,
                          right: -18,
                          top: -12,
                          bottom: -12,
                          pointerEvents: 'none',
                        }}
                      >
                        <FountainPenRedline
                          width={340}
                          height={58}
                          variant="oval"
                          progress={
                            tSec !== undefined
                              ? clamp01((t - ovalStart) / ovalDur)
                              : undefined
                          }
                          startSec={ovalStart}
                          durationSec={ovalDur}
                          color={C.vermilion}
                          strokeWidth={3.5}
                          style={{ width: '100%', height: '100%' }}
                        />
                      </span>
                    </span>
                  </div>
                </div>

                {/* Subtle continuation hint for a 24-reference thesis page */}
                <p
                  style={{
                    fontFamily: F.serif,
                    fontSize: 23.5,
                    lineHeight: 1.56,
                    color: C.faint,
                    margin: '34px 0 0 0',
                    opacity: 0.45 * surroundingAlpha * (1 - sheetFadeOutU),
                  }}
                >
                  [4] Radford, A., Narasimhan, K., Salimans, T., &amp; Sutskever, I. (2018).
                  Improving Language Understanding by Generative Pre-Training.
                </p>
              </div>
            </div>

            {/* Crisp cut-on Sentient headline cleanly positioned above [3] */}
            <div
              style={{
                position: 'absolute',
                left: 0,
                right: 0,
                top: 142,
                display: 'flex',
                justifyContent: 'center',
                opacity: 1 - headlineExitU,
                pointerEvents: 'none',
              }}
            >
              <EditorialHeadline
                text={HEADLINES_EN.openingRedline}
                mode="cut"
                startSec={headlineEffectiveStart}
                fontSize={74}
                weight={300}
                color={C.ink}
                align="center"
              />
            </div>
          </AbsoluteFill>
        )}

        {/* Beat 1.3: Restrained botanical frame & decelerating CITRA stamp */}
        {showBotanicalAct && movementExitFade > 0.005 && (
          <AbsoluteFill
            style={{
              opacity: stampEnterU * movementExitFade,
              transform: `scale(${botanicalPushScale.toFixed(4)})`,
              transformOrigin: '50% 50%',
            }}
          >
            <BotanicalMat
              painting="hero-bg.png"
              matPadding={56}
              radius={24}
              driftDir={1}
              driftProgress={clamp01((t - BEAT_1_3.start) / stampDur)}
              veilOpacity={0.18}
              outerBackground={C.ivory}
            >
              <AbsoluteFill
                style={{
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <SolvaCard
                  radius={26}
                  padding="44px 68px"
                  elevation="lg"
                  style={{
                    backgroundColor: 'rgba(255, 253, 249, 0.94)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 30,
                    opacity: lockupOpacity,
                    transform: `scale(${lockupScale.toFixed(4)})`,
                    transformOrigin: '50% 50%',
                  }}
                >
                  <div
                    style={{
                      width: 92,
                      height: 92,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <Img
                      src={staticFile('brand/citra-logo.png')}
                      style={{
                        width: 92,
                        height: 92,
                        objectFit: 'contain',
                        display: 'block',
                      }}
                    />
                  </div>
                  <div
                    style={{
                      fontFamily: F.display,
                      fontSize: 82,
                      fontWeight: 400,
                      lineHeight: 1,
                      letterSpacing: `${wordmarkTracking.toFixed(4)}em`,
                      color: C.ink,
                    }}
                  >
                    {HEADLINES_EN.brandMark}
                  </div>
                </SolvaCard>
              </AbsoluteFill>
            </BotanicalMat>

            {/* Warm ivory light veil easing forward push straight into Movement II */}
            {botanicalWarmVeil > 0.005 && (
              <AbsoluteFill
                style={{
                  backgroundColor: C.ivory,
                  opacity: botanicalWarmVeil,
                  pointerEvents: 'none',
                }}
              />
            )}
          </AbsoluteFill>
        )}
      </PaperWorld>
    </AbsoluteFill>
  );
};

function rgbaInk(alpha: number): string {
  return `rgba(28, 27, 24, ${clamp01(alpha).toFixed(3)})`;
}

function lerpColorWarmPaper(fadeOutU: number): string {
  const alpha = clamp01(1 - fadeOutU);
  return `rgba(255, 253, 249, ${alpha.toFixed(3)})`;
}
