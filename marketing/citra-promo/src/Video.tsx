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
import { THESIS_DOC } from './scenes/sceneData';

// Seam 4 (`63.5s`): Left-column-constrained healed `.DOCX` card (`x: 203..1017`, strictly left of
// Beat 5.1's central gutter `x=1047`) gliding vertically into Beat 5.1 Cohort Row #1 (`COHORT_ROW1_RECT`).
export const HEALED_CARRY_FROM: Rect = {
  x: COHORT_ROW1_RECT.x,
  y: 342,
  w: COHORT_ROW1_RECT.w,
  h: 162,
};

/**
 * Shared root-coordinate carry layer bridging `thesis_2026_healed.docx` cleanly across the `63.5s`
 * act boundary strictly inside Beat 5.1's left column (`x: 203..1017`, zero gutter crossing).
 * Note: `8.6s`, `25.6s`, and `48.0s` use clean optical handoffs/hard cuts with zero floating overlays.
 */
const RootCarryLayer: React.FC<{ tSec: number }> = ({ tSec }) => {
  // --- Bridge 4 (`63.50s – 63.96s`): Left-column `.DOCX` card -> Cohort Row #1 ---
  const showSeam4 = tSec >= 63.50 && tSec <= 63.96;
  const seam4Glide = progress(tSec, 63.50, 0.34, 'land');
  const seam4Out = clamp01((tSec - 63.82) / 0.14);
  const seam4Rect = morphRect(HEALED_CARRY_FROM, COHORT_ROW1_RECT, seam4Glide);
  const seam4Opacity = 1 - seam4Out;

  if (!showSeam4 || seam4Opacity <= 0.005) {
    return null;
  }

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', zIndex: 70 }}>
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
          padding="20px 26px"
          style={{
            width: '100%',
            height: '100%',
            backgroundColor: '#F4F9F6',
            border: '1.5px solid rgba(46, 98, 74, 0.38)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 18,
            overflow: 'hidden',
          }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div
              style={{
                fontFamily: F.mono,
                fontSize: lerp(25, 27, seam4Glide),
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
                fontSize: lerp(20, 22, seam4Glide),
                color: C.muted,
                marginTop: 6,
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
              fontSize: lerp(19, 21, seam4Glide),
              fontWeight: 700,
              color: C.forest,
              backgroundColor: C.mint,
              padding: '8px 16px',
              borderRadius: 9,
              whiteSpace: 'nowrap',
              flexShrink: 0,
            }}
          >
            CIS 94.2 · HEALED
          </div>
        </SolvaCard>
      </div>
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
