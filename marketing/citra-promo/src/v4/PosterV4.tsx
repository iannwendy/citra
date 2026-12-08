import React from 'react';
import { AbsoluteFill } from 'remotion';
import { COPY } from './copy';
import { V4_COLORS, ensureV4Fonts } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { K, UiWindow } from './shotKit';

/**
 * `CitraPoster` — shot 10 verdict keyframe. Crop starts cleanly inside the right-hand
 * Reference [23] detail card (left=1460 eliminates the half-cropped left-column dropdown),
 * softly veiled into the Night stage without any harsh bar, keeping y=35–63% clean for the Play pill.
 */
export const PosterV4: React.FC = () => {
  ensureV4Fonts();
  const topFade =
    'linear-gradient(to bottom, rgba(0,0,0,0.92) 0%, rgba(0,0,0,0.88) 14%, rgba(0,0,0,0.42) 23.5%, rgba(0,0,0,0) 32%)';
  const sideFeather =
    'linear-gradient(to right, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 6%, rgba(0,0,0,1) 94%, rgba(0,0,0,0) 100%)';
  return (
    <Stage variant="night">
      <AbsoluteFill style={{ WebkitMaskImage: sideFeather, maskImage: sideFeather }}>
        <AbsoluteFill style={{ WebkitMaskImage: topFade, maskImage: topFade }}>
          <UiWindow
            capture="ref23Detail"
            crop={{ left: 1460 }}
            tSec={0}
            keys={[K(0, 2170, 660, 1.38, { ox: 0, oy: -355, rotX: 3 })]}
          />
        </AbsoluteFill>
      </AbsoluteFill>
      <KineticType
        lines={COPY[10]}
        tSec={99}
        start={0}
        placement="lowerThird"
        fontSize={124}
        emphasis={{ word: 'Anywhere', color: V4_COLORS.vermilion }}
        style={{ paddingBottom: 140 }}
      />
    </Stage>
  );
};
