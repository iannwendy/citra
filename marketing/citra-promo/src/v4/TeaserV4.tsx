import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { Stage } from './primitives/Stage';
import { K, SIDEBAR_W, UiWindow } from './shotKit';

/**
 * `CitraTeaser` — 4.0 s seamless loop (120 f @ 30 fps) of the real report drifting in space.
 * Every motion term is periodic in p = frame / durationInFrames, so frame 0 ≡ frame 120.
 * Grain is off (random grain would break the loop seam); a soft stage-tone veil keeps the
 * centre band calm behind the web Play pill.
 */
export const TeaserV4: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = frame / durationInFrames;
  const w = 2 * Math.PI * p;
  const key = K(
    0,
    1560 + 90 * Math.sin(w),
    860 + 30 * Math.sin(2 * w),
    0.8 + 0.02 * Math.cos(w),
    { rotY: 3.2 * Math.sin(w), rotX: 2 + 1.2 * Math.cos(w) },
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
          background:
            'radial-gradient(ellipse 30% 22% at 50% 49%, rgba(243,241,236,0.86) 0%, rgba(243,241,236,0.6) 52%, rgba(243,241,236,0) 100%)',
        }}
      />
    </Stage>
  );
};
