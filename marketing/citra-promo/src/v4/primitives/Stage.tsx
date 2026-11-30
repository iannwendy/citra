import React from 'react';
import {
  AbsoluteFill,
  getInputProps,
  random,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { V4_COLORS } from '../fonts';

export type StageProps = {
  variant: 'night' | 'day';
  grain?: number;
  vignette?: number;
  children?: React.ReactNode;
  style?: React.CSSProperties;
};

function resolveInputGrainEnabled(): boolean {
  try {
    const props = getInputProps() as { grain?: boolean } | undefined;
    return props?.grain !== false;
  } catch {
    return true;
  }
}

/**
 * Apple-keynote stage plate:
 * - `night`: `#0D0D0B` with subtle overhead studio glow, vignette, and 24Hz grain
 *   (never flat pure black so blank-frame luma-std audits remain meaningful).
 * - `day`: `#F3F1EC` warm gallery canvas with soft key-light falloff and perimeter vignette.
 */
export const Stage: React.FC<StageProps> = ({
  variant,
  grain,
  vignette,
  children,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const isNight = variant === 'night';
  const defaultGrain = isNight ? 0.038 : 0.02;
  const resolvedGrain =
    grain !== undefined
      ? Math.max(0, grain)
      : resolveInputGrainEnabled()
        ? defaultGrain
        : 0;

  const resolvedVignette = vignette ?? (isNight ? 0.42 : 0.085);

  // Quantize grain offset at 24Hz so film texture moves organically without 120Hz shimmer
  const grainStep = Math.max(1, Math.round(fps / 24));
  const grainBucket = Math.floor(frame / grainStep);
  const gx = Math.floor(random(`v4-stage-gx-${grainBucket}`) * 256);
  const gy = Math.floor(random(`v4-stage-gy-${grainBucket}`) * 256);

  const backgroundColor = isNight ? V4_COLORS.nightBg : V4_COLORS.dayBg;
  const backgroundImage = isNight
    ? [
        `radial-gradient(112% 102% at 50% 42%, rgba(244, 241, 234, 0.055) 0%, rgba(28, 27, 24, 0.015) 48%, rgba(0, 0, 0, ${resolvedVignette}) 100%)`,
      ].join(', ')
    : [
        `radial-gradient(124% 114% at 50% 40%, rgba(255, 253, 249, 0.56) 0%, rgba(243, 241, 236, 0) 56%, rgba(28, 27, 24, ${resolvedVignette}) 100%)`,
      ].join(', ');

  return (
    <AbsoluteFill
      style={{
        backgroundColor,
        backgroundImage,
        overflow: 'hidden',
        ...style,
      }}
    >
      {resolvedGrain > 0 && (
        <AbsoluteFill
          style={{
            backgroundImage: `url(${staticFile('brand/noise.png')})`,
            backgroundSize: '256px 256px',
            backgroundPosition: `${gx}px ${gy}px`,
            opacity: resolvedGrain,
            mixBlendMode: isNight ? 'screen' : 'multiply',
            pointerEvents: 'none',
          }}
        />
      )}
      {children}
    </AbsoluteFill>
  );
};
