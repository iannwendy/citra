import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { Stage } from './primitives/Stage';
import { K, SIDEBAR_W, UiWindow } from './shotKit';

/**
 * `CitraTeaser` — 4.0 s seamless loop (120 f @ 30 fps) of the real report drifting in space.
 * Every motion term is periodic in p = frame / durationInFrames, so frame 0 ≡ frame 120, and the
 * drift is slow (≤ ~0.8 px/frame) so the loop seam is invisible (audit TEASER_LOOP: MAD < 2.0).
 * Grain is off (random grain would break the seam). The centre band behind the web Play pill is
 * calmed with a soft optical blur + stage-tone veil (allowed: blur/vignette — no UI is edited)
 * so it reads as depth of field (audit TEASER_LOOP: centre spatial std < 12).
 */
const CALM_MASK = 'radial-gradient(ellipse 34% 30% at 50% 49%, #000 62%, rgba(0,0,0,0) 100%)';

export const TeaserV4: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const w = (2 * Math.PI * frame) / durationInFrames;
  const key = K(
    0,
    1560 + 30 * Math.sin(w),
    860 + 10 * Math.sin(2 * w),
    0.8 + 0.008 * Math.cos(w),
    { rotY: 1.4 * Math.sin(w), rotX: 1 + 0.6 * Math.cos(w) },
  );
  return (
    <Stage variant="day" grain={0}>
      <UiWindow
        capture="reportOverview"
        crop={{ left: SIDEBAR_W }}
        startFrame={3}
        endFrame={3}
        tSec={0}
        keys={[key]}
      />
      <AbsoluteFill
        style={{
          backdropFilter: 'blur(18px)',
          WebkitBackdropFilter: 'blur(18px)',
          backgroundColor: 'rgba(243, 241, 236, 0.62)',
          WebkitMaskImage: CALM_MASK,
          maskImage: CALM_MASK,
        }}
      />
    </Stage>
  );
};
