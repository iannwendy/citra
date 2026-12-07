import React from 'react';
import { AbsoluteFill } from 'remotion';
import captures from './captures.json';
import timeline from './timeline.v4.json';
import { type CameraKey, type EaseName, EASE, clamp01, lerp } from './camera';
import { FloatingWindow, type FloatingWindowProps } from './primitives/FloatingWindow';
import type { CaptureId } from './primitives/FrameSequence';

export type ShotDef = {
  id: number;
  act: number;
  start: number;
  end: number;
  stage: string;
  capture?: string;
  type?: string[];
  resolveAt?: number;
};

export const SHOTS: ShotDef[] = timeline.shots as ShotDef[];
export const FPS: number = timeline.fps;

export const shotById = (id: number): ShotDef => {
  const shot = SHOTS.find((s) => s.id === id);
  if (!shot) throw new Error(`Unknown shot ${id}`);
  return shot;
};

export const shotAt = (t: number): ShotDef =>
  SHOTS.find((s) => t >= s.start && t < s.end) ?? SHOTS[SHOTS.length - 1];

/** Linear 0..1 progress of `t` across [a, b]. */
export const prog = (t: number, a: number, b: number): number =>
  b <= a ? (t >= b ? 1 : 0) : clamp01((t - a) / (b - a));

export type KOpts = { ox?: number; oy?: number; rotX?: number; rotY?: number; ease?: EaseName };

/**
 * Camera key in source-pixel terms: point (sx, sy) of the full capture lands at screen
 * centre + (ox, oy), magnified `mag` comp px per source px (UiWindow maps scale ≡ mag).
 */
export const K = (t: number, sx: number, sy: number, mag: number, o: KOpts = {}): CameraKey => ({
  t,
  focus: `@${Math.round(sx)},${Math.round(sy)}`,
  scale: mag,
  x: o.ox ?? 0,
  y: o.oy ?? 0,
  rotX: o.rotX ?? 0,
  rotY: o.rotY ?? 0,
  ease: o.ease,
});

/** The dev-only sidebar (and its plan/user footer) is cropped out of most UI shots. */
export const SIDEBAR_W = 464;

type CaptureMeta = { width: number; height: number };

export type UiWindowProps = Omit<FloatingWindowProps, 'widthFrac'>;

/**
 * FloatingWindow whose layout width equals the cropped capture width in comp px, so a camera
 * key's `scale` is literally the magnification (comp px per source px). Upscale is capped at
 * 2× the 2560-master pixel parity (≤ 1.5 comp px per source px) for macro readability.
 */
export const UiWindow: React.FC<UiWindowProps> = ({ capture, crop, maxUpscale = 2, ...rest }) => {
  const entry = (captures as Record<string, CaptureMeta>)[capture];
  const croppedW = entry.width - (crop?.left ?? 0) - (crop?.right ?? 0);
  return (
    <FloatingWindow
      capture={capture as CaptureId}
      crop={crop}
      widthFrac={croppedW / 1920}
      maxUpscale={maxUpscale}
      {...rest}
    />
  );
};

/** Directional gaussian motion blur (SVG filter) — tree shape is constant so images never remount. */
export const MotionBlur: React.FC<{ id: string; x: number; y: number; children: React.ReactNode }> = ({
  id,
  x,
  y,
  children,
}) => {
  const on = x > 0.05 || y > 0.05;
  return (
    <AbsoluteFill>
      <svg width={0} height={0} style={{ position: 'absolute' }} aria-hidden>
        <defs>
          <filter id={id} x="-5%" y="-5%" width="110%" height="110%" colorInterpolationFilters="sRGB">
            <feGaussianBlur stdDeviation={`${x.toFixed(2)} ${y.toFixed(2)}`} />
          </filter>
        </defs>
      </svg>
      <AbsoluteFill style={{ filter: on ? `url(#${id})` : 'none' }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};

/** Bell-shaped blur amount across a whip window. */
export const whipAmount = (t: number, a: number, b: number, peak: number): number => {
  if (t <= a || t >= b) return 0;
  return Math.sin(Math.PI * prog(t, a, b)) * peak;
};

/**
 * Slow linear dolly layered on top of a shot so nothing is ever perfectly static
 * (no UI hold > 1.5 s), independent of the eased camera keys.
 */
export const Drift: React.FC<{
  tSec: number;
  start: number;
  end: number;
  from?: { x?: number; y?: number; s?: number };
  to?: { x?: number; y?: number; s?: number };
  ease?: EaseName;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ tSec, start, end, from = {}, to = {}, ease = 'linear', children, style }) => {
  const u = EASE[ease](prog(tSec, start, end));
  const x = lerp(from.x ?? 0, to.x ?? 0, u);
  const y = lerp(from.y ?? 0, to.y ?? 0, u);
  const s = lerp(from.s ?? 1, to.s ?? 1, u);
  return (
    <AbsoluteFill
      style={{
        transform: `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) scale(${s.toFixed(5)})`,
        transformOrigin: '50% 50%',
        ...style,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

/** Opacity envelope: fades in over `inDur` from `a`, out over `outDur` ending at `b`. */
export const envelope = (t: number, a: number, b: number, inDur = 0.25, outDur = 0.25): number => {
  const fin = inDur <= 0 ? (t >= a ? 1 : 0) : clamp01((t - a) / inDur);
  const fout = outDur <= 0 ? (t < b ? 1 : 0) : clamp01((b - t) / outDur);
  return Math.min(fin, fout);
};
