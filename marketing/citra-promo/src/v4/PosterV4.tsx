import React from 'react';
import { AbsoluteFill } from 'remotion';
import { COPY } from './copy';
import { V4_COLORS, ensureV4Fonts } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { K, SIDEBAR_W, UiWindow } from './shotKit';

/**
 * `CitraPoster` — shot 10 verdict keyframe. The real [23] verdict (Reference [23] · Source Not Found ·
 * fabricated title) sits in the top band and dissolves into the Night stage; the statement sits in the
 * bottom band. The centre band (y 35–63 %) is calm, dark stage for the web Play pill.
 */
export const PosterV4: React.FC = () => {
  ensureV4Fonts();
  const fade = 'linear-gradient(to bottom, #000 0%, #000 21%, rgba(0,0,0,0) 33.5%)';
  return (
    <Stage variant="night">
      <AbsoluteFill style={{ WebkitMaskImage: fade, maskImage: fade }}>
        <UiWindow
          capture="ref23Detail"
          crop={{ left: SIDEBAR_W }}
          tSec={0}
          keys={[K(0, 2141, 648, 1.26, { ox: 110, oy: -380, rotX: 5 })]}
        />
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
