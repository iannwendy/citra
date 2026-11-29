import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, F } from '../theme';
import { PaperWorld, SolvaCard } from '../components/EditorialPrimitives';
import { CITATIONS, FEDERATED_LIBRARIES, HEADLINES_EN } from './sceneData';

const TOP_CARD_W = 360;
const TOP_GAP = 20;
const TOP_STEP = TOP_CARD_W + TOP_GAP; // 380px
const TOP_CYCLE_W = FEDERATED_LIBRARIES.length * TOP_STEP; // 6 * 380 = 2280px

const BOTTOM_CARD_W = 740;
const BOTTOM_GAP = 28;
const BOTTOM_STEP = BOTTOM_CARD_W + BOTTOM_GAP; // 768px
const BOTTOM_CYCLE_W = CITATIONS.length * BOTTOM_STEP; // 3 * 768 = 2304px

/**
 * Seamless 4.0-second (`120` frames @ `30 fps`) muted teaser loop (`state(0) === state(1)`).
 * - Mathematically periodic: all horizontal tickers translate an exact integer cycle `[0, 1)`
 *   and all status pulses evaluate `sin(2π·p)` / `cos(2π·p)`.
 * - Dead center (`y: 35%–63%`) remains completely serene behind `CitraFilm.tsx`'s dark Play pill.
 * - Grain disabled (`grainOpacity={0}`) so frame 119 -> frame 0 wraps with zero noise jump.
 */
export const CitraTeaser: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();

  const period = Math.max(1, durationInFrames);
  const p = (((frame % period) + period) % period) / period;
  const twoPiP = 2 * Math.PI * p;

  // Periodic subtle desk-light breath
  const lightX = Math.sin(twoPiP) * 2.5;
  const lightY = Math.cos(twoPiP) * 1.5;

  // Seamless periodic modular translation across 2 identical cycles
  const topOffsetX = -(p * TOP_CYCLE_W);
  const bottomOffsetX = (p - 1) * BOTTOM_CYCLE_W;

  const liveDotPulse = 0.5 + 0.5 * Math.sin(twoPiP);

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <PaperWorld grainOpacity={0} vignetteStrength={0.05} keyLightShiftX={lightX} keyLightShiftY={lightY}>
        {/* Fine architectural paper hairline frame */}
        <div
          aria-hidden="true"
          style={{
            position: 'absolute',
            inset: 38,
            borderRadius: 18,
            border: `1px solid ${C.line}`,
            pointerEvents: 'none',
          }}
        />

        {/* Upper Editorial Band (`y: 6%–30%`): Stable CITRA mark + seamless Federated Registry Ticker */}
        <div
          style={{
            position: 'absolute',
            left: 0,
            right: 0,
            top: 68,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 16,
            }}
          >
            <Img
              src={staticFile('brand/citra-logo.png')}
              style={{ width: 52, height: 52, objectFit: 'contain', display: 'block' }}
            />
            <span
              style={{
                fontFamily: F.display,
                fontSize: 40,
                fontWeight: 400,
                lineHeight: 1,
                letterSpacing: '-0.025em',
                color: C.ink,
              }}
            >
              {HEADLINES_EN.brandMark}
            </span>
            <span style={{ color: C.lineStrong, fontSize: 28, margin: '0 4px' }}>·</span>
            <span
              style={{
                fontFamily: F.display,
                fontSize: 32,
                fontWeight: 300,
                lineHeight: 1.1,
                letterSpacing: '-0.02em',
                color: C.inkSoft,
              }}
            >
              {HEADLINES_EN.posterTagline}
            </span>
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: 999,
                marginLeft: 8,
                backgroundColor: C.forest,
                opacity: 0.45 + 0.55 * liveDotPulse,
                transform: `scale(${(0.9 + 0.2 * liveDotPulse).toFixed(3)})`,
              }}
            />
          </div>

          {/* Seamless Periodic Scholarly Index Ticker */}
          <div
            style={{
              position: 'relative',
              width: 1740,
              height: 124,
              marginTop: 42,
              overflow: 'hidden',
              maskImage: 'linear-gradient(to right, transparent 0%, black 7%, black 93%, transparent 100%)',
              WebkitMaskImage:
                'linear-gradient(to right, transparent 0%, black 7%, black 93%, transparent 100%)',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: TOP_GAP,
                width: TOP_CYCLE_W * 2,
                transform: `translate3d(${topOffsetX.toFixed(2)}px, 0, 0)`,
              }}
            >
              {[...FEDERATED_LIBRARIES, ...FEDERATED_LIBRARIES].map((lib, idx) => {
                const phase = idx % FEDERATED_LIBRARIES.length;
                const pulse = 0.5 + 0.5 * Math.cos(twoPiP - (phase / FEDERATED_LIBRARIES.length) * Math.PI * 2);
                return (
                  <SolvaCard
                    key={`${lib.id}-${idx}`}
                    radius={14}
                    elevation="sm"
                    padding="16px 22px"
                    style={{
                      width: TOP_CARD_W,
                      height: 86,
                      flexShrink: 0,
                      backgroundColor: 'rgba(255, 253, 249, 0.94)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                    }}
                  >
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div
                        style={{
                          fontFamily: F.sans,
                          fontSize: 20,
                          fontWeight: 600,
                          color: C.ink,
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {lib.name}
                      </div>
                      <div
                        style={{
                          fontFamily: F.mono,
                          fontSize: 13,
                          color: C.muted,
                          marginTop: 4,
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {lib.scope}
                      </div>
                    </div>

                    <div
                      style={{
                        width: 12,
                        height: 12,
                        borderRadius: 999,
                        backgroundColor: C.forest,
                        opacity: 0.4 + 0.6 * pulse,
                        flexShrink: 0,
                      }}
                    />
                  </SolvaCard>
                );
              })}
            </div>
          </div>
        </div>

        {/* Dead Center (`y: 35%–63%`): Completely calm archival space behind `CitraFilm.tsx`'s Play pill */}

        {/* Lower Editorial Band (`y: 67%–92%`): Counter-scrolling Periodic Live Citation Audit Strip */}
        <div
          style={{
            position: 'absolute',
            left: 90,
            right: 90,
            top: 734,
            height: 220,
            overflow: 'hidden',
            maskImage: 'linear-gradient(to right, transparent 0%, black 6%, black 94%, transparent 100%)',
            WebkitMaskImage:
              'linear-gradient(to right, transparent 0%, black 6%, black 94%, transparent 100%)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: BOTTOM_GAP,
              width: BOTTOM_CYCLE_W * 2,
              transform: `translate3d(${bottomOffsetX.toFixed(2)}px, 0, 0)`,
            }}
          >
            {[...CITATIONS, ...CITATIONS].map((cit, idx) => {
              const isHallucination = cit.status === 'HALLUCINATION';
              const isRepair = cit.status === 'METADATA_ERROR';
              const pulse = isHallucination
                ? 0.5 + 0.5 * Math.sin(twoPiP)
                : 0.5 + 0.5 * Math.cos(twoPiP + (idx % 3) * 1.1);

              const badgeColor = isHallucination ? C.vermilion : C.forest;
              const badgeBg = isHallucination ? C.vermilionSoft : C.mint;
              const borderCol = isHallucination
                ? `rgba(184, 50, 39, ${(0.24 + 0.2 * pulse).toFixed(3)})`
                : `rgba(46, 98, 74, ${(0.18 + 0.14 * pulse).toFixed(3)})`;
              const statusLabel = isHallucination
                ? 'HALLUCINATION · 0 / 15+ DBs'
                : isRepair
                  ? 'REPAIRED · 2018 → 2019'
                  : 'VERIFIED · 15 / 15+ DBs';

              return (
                <SolvaCard
                  key={`${cit.id}-${idx}`}
                  radius={18}
                  elevation="md"
                  padding="24px 30px"
                  style={{
                    width: BOTTOM_CARD_W,
                    height: 186,
                    flexShrink: 0,
                    backgroundColor: isHallucination ? '#FDF7F6' : 'rgba(255, 253, 249, 0.96)',
                    border: `1.5px solid ${borderCol}`,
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
                      gap: 16,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: F.sans,
                        fontSize: 27,
                        fontWeight: 700,
                        color: C.ink,
                        letterSpacing: '-0.015em',
                      }}
                    >
                      {cit.shortLabel}
                    </span>

                    <span
                      style={{
                        fontFamily: F.mono,
                        fontSize: 16,
                        fontWeight: 700,
                        color: badgeColor,
                        backgroundColor: badgeBg,
                        padding: '6px 14px',
                        borderRadius: 8,
                        opacity: 0.8 + 0.2 * pulse,
                        flexShrink: 0,
                      }}
                    >
                      {statusLabel}
                    </span>
                  </div>

                  <div
                    style={{
                      fontFamily: F.serif,
                      fontSize: 21,
                      color: C.inkSoft,
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {cit.title}
                  </div>

                  <div
                    style={{
                      fontFamily: F.mono,
                      fontSize: 17,
                      color: isHallucination ? C.vermilion : C.muted,
                    }}
                  >
                    doi:{cit.doi} · {isRepair ? cit.repairedVenue : cit.venue}
                  </div>
                </SolvaCard>
              );
            })}
          </div>
        </div>
      </PaperWorld>
    </AbsoluteFill>
  );
};
