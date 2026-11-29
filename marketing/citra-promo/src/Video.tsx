import React from 'react';
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, F } from './theme';
import { type Rect, clamp01, lerp, morphRect, progress } from './components/motionKit';
import { SolvaCard } from './components/EditorialPrimitives';
import { Movement1Opening } from './scenes/Movement1Opening';
import { Movement2Verification } from './scenes/Movement2Verification';
import { Movement3Forensic } from './scenes/Movement3Forensic';
import { Movement4AutoHeal } from './scenes/Movement4AutoHeal';
import { COHORT_ROW1_RECT, Movement5CohortProofClose } from './scenes/Movement5CohortProofClose';
import { CITATIONS, THESIS_DOC } from './scenes/sceneData';

// Seam 1 (`8.6s`): Carried thesis slip bridging Beat 1.3 forward zoom -> Beat 2.1 Verification Workspace
const SEAM_8_6_FROM: Rect = { x: 640, y: 486, w: 640, h: 108 };
const SEAM_8_6_TO: Rect = { x: 660, y: 248, w: 600, h: 96 };

// Seam 2 (`25.6s`): Carried `[3] Kowalski` pill bridging Beat 2.4 click rebound -> Beat 3.1 Inspector
const SEAM_25_6_FROM: Rect = { x: 1050, y: 716, w: 540, h: 96 };
const SEAM_25_6_TO: Rect = { x: 790, y: 224, w: 540, h: 96 };

// Seam 4 (`63.5s`): Exact Beat 4.4 `DOCX_CARD_RECT` (1306×680 @ scale 0.42 centered at 960, 540)
// gliding directly into Beat 5.1 Cohort Row #1 (`COHORT_ROW1_RECT`).
const HEALED_CARRY_FROM: Rect = {
  x: 960 - (1306 * 0.42) / 2,
  y: 540 - (680 * 0.42) / 2,
  w: 1306 * 0.42,
  h: 680 * 0.42,
};

/**
 * Shared root-coordinate carry layer bridging persistent elements across act boundaries
 * without `<Sequence>` mount pops (`8.6s`, `25.6s`, `63.5s`).
 * Note: `48.0s` (Movement III -> Beat 4.1 matte charcoal plate) is an intentional crisp hard cut.
 */
const RootCarryLayer: React.FC<{ tSec: number }> = ({ tSec }) => {
  const kowalski = CITATIONS[2];

  // --- Bridge 1 (`8.44s – 8.86s`): Opening Stamp -> Verification Workspace ---
  const showSeam1 = tSec >= 8.44 && tSec <= 8.88;
  const seam1In = progress(tSec, 8.44, 0.14, 'land');
  const seam1Glide = progress(tSec, 8.54, 0.28, 'land');
  const seam1Out = progress(tSec, 8.74, 0.14, 'leave');
  const seam1Rect = morphRect(SEAM_8_6_FROM, SEAM_8_6_TO, seam1Glide);
  const seam1Opacity = seam1In * (1 - seam1Out);

  // --- Bridge 2 (`25.32s – 25.92s`): Macro Click Rebound -> Forensic Inspector ---
  const showSeam2 = tSec >= 25.32 && tSec <= 25.92;
  const seam2In = progress(tSec, 25.32, 0.12, 'snap');
  const seam2Glide = progress(tSec, 25.44, 0.34, 'land');
  const seam2Out = progress(tSec, 25.74, 0.18, 'leave');
  const seam2Rect = morphRect(SEAM_25_6_FROM, SEAM_25_6_TO, seam2Glide);
  const seam2Opacity = seam2In * (1 - seam2Out);

  // --- Bridge 4 (`63.50s – 64.26s`): `thesis_2026_healed.docx` (0.42x) -> Cohort Row #1 ---
  // Starts opaque right at `63.50s` so Movement IV's fading card underneath never double-exposes,
  // then hands off cleanly once Movement V's Row #1 has reached full opacity (`64.16–64.26s`).
  const showSeam4 = tSec >= 63.50 && tSec <= 64.28;
  const seam4Glide = progress(tSec, 63.52, 0.62, 'land');
  const seam4Out = clamp01((tSec - 64.16) / 0.12);
  const seam4Rect = morphRect(HEALED_CARRY_FROM, COHORT_ROW1_RECT, seam4Glide);
  const seam4Opacity = 1 - seam4Out;

  if (!showSeam1 && !showSeam2 && !showSeam4) {
    return null;
  }

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', zIndex: 70 }}>
      {showSeam1 && seam1Opacity > 0.005 && (
        <div
          style={{
            position: 'absolute',
            left: seam1Rect.x,
            top: seam1Rect.y,
            width: seam1Rect.w,
            height: seam1Rect.h,
            opacity: seam1Opacity,
          }}
        >
          <SolvaCard
            radius={14}
            elevation="md"
            padding="18px 26px"
            style={{
              width: '100%',
              height: '100%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              border: '1px solid rgba(184, 50, 39, 0.28)',
            }}
          >
            <span style={{ fontFamily: F.sans, fontSize: 22, fontWeight: 700, color: C.ink }}>
              {THESIS_DOC.filename}
            </span>
            <span style={{ fontFamily: F.mono, fontSize: 18, fontWeight: 600, color: C.vermilion }}>
              {kowalski.shortLabel}
            </span>
          </SolvaCard>
        </div>
      )}

      {showSeam2 && seam2Opacity > 0.005 && (
        <div
          style={{
            position: 'absolute',
            left: seam2Rect.x,
            top: seam2Rect.y,
            width: seam2Rect.w,
            height: seam2Rect.h,
            opacity: seam2Opacity,
          }}
        >
          <SolvaCard
            radius={14}
            elevation="md"
            padding="18px 26px"
            style={{
              width: '100%',
              height: '100%',
              backgroundColor: '#FDF7F6',
              border: '1.5px solid rgba(184, 50, 39, 0.4)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <span style={{ fontFamily: F.sans, fontSize: 23, fontWeight: 700, color: C.ink }}>
              {kowalski.shortLabel}
            </span>
            <span
              style={{
                fontFamily: F.mono,
                fontSize: 16,
                fontWeight: 700,
                color: C.vermilion,
                backgroundColor: C.vermilionSoft,
                padding: '6px 12px',
                borderRadius: 8,
              }}
            >
              {kowalski.statusBadge}
            </span>
          </SolvaCard>
        </div>
      )}

      {showSeam4 && seam4Opacity > 0.005 && (
        <div
          style={{
            position: 'absolute',
            left: seam4Rect.x,
            top: seam4Rect.y,
            width: seam4Rect.w,
            height: seam4Rect.h,
            opacity: seam4Opacity,
          }}
        >
          <SolvaCard
            radius={lerp(18, 14, seam4Glide)}
            elevation="lg"
            padding="18px 24px"
            style={{
              width: '100%',
              height: '100%',
              backgroundColor: '#F4F9F6',
              border: '1.5px solid rgba(46, 98, 74, 0.36)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
              overflow: 'hidden',
            }}
          >
            <div style={{ minWidth: 0, flex: 1 }}>
              <div
                style={{
                  fontFamily: F.mono,
                  fontSize: lerp(18, 25, seam4Glide),
                  fontWeight: 700,
                  color: C.ink,
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {THESIS_DOC.healedFilename}
              </div>
              <div
                style={{
                  fontFamily: F.sans,
                  fontSize: lerp(14, 19, seam4Glide),
                  color: C.muted,
                  marginTop: 5,
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {THESIS_DOC.author} · 23 Verified · 1 Repaired · 1 Removed
              </div>
            </div>

            <div
              style={{
                fontFamily: F.mono,
                fontSize: lerp(15, 19, seam4Glide),
                fontWeight: 700,
                color: C.forest,
                backgroundColor: C.mint,
                padding: '7px 14px',
                borderRadius: 9,
                whiteSpace: 'nowrap',
                flexShrink: 0,
              }}
            >
              CIS 94.2 · HEALED
            </div>
          </SolvaCard>
        </div>
      )}
    </AbsoluteFill>
  );
};

export const CitraPromo: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const tSec = frame / fps;

  return (
    <AbsoluteFill style={{ backgroundColor: C.ivory, overflow: 'hidden' }}>
      <Movement1Opening tSec={tSec} />
      <Movement2Verification tSec={tSec} />
      <Movement3Forensic tSec={tSec} />
      <Movement4AutoHeal tSec={tSec} />
      <Movement5CohortProofClose tSec={tSec} />
      <RootCarryLayer tSec={tSec} />
      <Audio src={staticFile('audio/soundtrack.wav')} />
    </AbsoluteFill>
  );
};
