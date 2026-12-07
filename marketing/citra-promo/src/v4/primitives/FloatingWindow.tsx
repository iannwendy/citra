import React from 'react';
import { AbsoluteFill, Img, staticFile, useVideoConfig } from 'remotion';
import captures from '../captures.json';
import {
  type CameraKey,
  cameraSegmentAt,
  clampScale,
  lerp,
  maxCrispScale,
} from '../camera';
import { type CaptureId, FrameSequence } from './FrameSequence';

export { clampScale } from '../camera';

export type CropInsets = {
  top?: number;
  right?: number;
  bottom?: number;
  left?: number;
};

export type FloatingWindowProps = {
  capture: CaptureId;
  keys: CameraKey[];
  tSec: number;
  widthFrac: number;
  ease?: (u: number) => number;
  seqStartSec?: number;
  playbackRate?: number;
  startFrame?: number;
  endFrame?: number;
  crop?: CropInsets;
  radius?: number;
  perspective?: number;
  border?: string;
  shadow?: string;
  backgroundColor?: string;
  /**
   * Allowed upscale beyond source-pixel parity at the 2560px master (default 1 = never upscale).
   * Macro shots use > 1 so key UI text reaches >= 40px at 1080p.
   */
  maxUpscale?: number;
  style?: React.CSSProperties;
  children?: React.ReactNode;
};

type FocusRect = { x: number; y: number; w: number; h: number };

type CaptureEntry = {
  kind: 'still' | 'sequence';
  path: string;
  width: number;
  height: number;
  focus?: Record<string, FocusRect>;
};

const DEFAULT_SHADOW = [
  '0 1px 2px rgba(13, 13, 11, 0.05)',
  '0 14px 30px -6px rgba(13, 13, 11, 0.09)',
  '0 38px 78px -16px rgba(13, 13, 11, 0.14)',
  '0 64px 124px -26px rgba(13, 13, 11, 0.10)',
].join(', ');

/**
 * Floating real-UI capture window with 14px corners, layered soft contact shadow,
 * 1800px 3D camera perspective, smooth focus-rect centering, and 2560px crisp-scale clamping.
 */
export const FloatingWindow: React.FC<FloatingWindowProps> = ({
  capture,
  keys,
  tSec,
  widthFrac,
  ease,
  seqStartSec = 0,
  playbackRate = 1,
  startFrame,
  endFrame,
  crop,
  radius = 14,
  perspective = 1800,
  border = '1px solid rgba(28, 27, 24, 0.085)',
  shadow = DEFAULT_SHADOW,
  backgroundColor = '#FFFFFF',
  maxUpscale = 1,
  style,
  children,
}) => {
  const { width: stageW, height: stageH } = useVideoConfig();
  const entry = captures[capture] as CaptureEntry;

  const cropLeft = crop?.left ?? 0;
  const cropRight = crop?.right ?? 0;
  const cropTop = crop?.top ?? 0;
  const cropBottom = crop?.bottom ?? 0;

  const croppedW = Math.max(1, entry.width - cropLeft - cropRight);
  const croppedH = Math.max(1, entry.height - cropTop - cropBottom);

  const winW = stageW * widthFrac;
  const winH = winW * (croppedH / croppedW);

  const resolveFocusNorm = (focusName: string | 'full'): { nx: number; ny: number } => {
    // `@x,y` = an explicit point in full-capture source pixels (for thirds-line framing).
    if (focusName.startsWith('@')) {
      const [px, py] = focusName.slice(1).split(',').map(Number);
      if (Number.isFinite(px) && Number.isFinite(py)) {
        return { nx: (px - cropLeft) / croppedW, ny: (py - cropTop) / croppedH };
      }
    }
    if (focusName === 'full' || !entry.focus || !entry.focus[focusName]) {
      return { nx: 0.5, ny: 0.5 };
    }
    const rect = entry.focus[focusName];
    const cx = rect.x + rect.w / 2;
    const cy = rect.y + rect.h / 2;
    return {
      nx: (cx - cropLeft) / croppedW,
      ny: (cy - cropTop) / croppedH,
    };
  };

  const seg = cameraSegmentAt(keys, tSec, ease);
  const prevNorm = resolveFocusNorm(seg.prev.focus);
  const nextNorm = resolveFocusNorm(seg.next.focus);
  const normX = lerp(prevNorm.nx, nextNorm.nx, seg.u);
  const normY = lerp(prevNorm.ny, nextNorm.ny, seg.u);

  const dx = (normX - 0.5) * winW;
  const dy = (normY - 0.5) * winH;

  // Enforce source px >= output px at the 2560px master width.
  const crispMax = maxCrispScale(croppedW, 2560, widthFrac) * Math.max(1, maxUpscale);
  const safeScale = clampScale(seg.state.scale, crispMax);

  const hasTilt =
    Math.abs(seg.state.rotX) > 1e-4 || Math.abs(seg.state.rotY) > 1e-4;
  const rotPart = hasTilt
    ? ` rotateX(${seg.state.rotX.toFixed(3)}deg) rotateY(${seg.state.rotY.toFixed(3)}deg)`
    : '';

  const transform = [
    `translate3d(${seg.state.x.toFixed(2)}px, ${seg.state.y.toFixed(2)}px, 0)`,
    `scale(${safeScale.toFixed(5)})`,
    rotPart.trim(),
    `translate3d(${(-dx).toFixed(2)}px, ${(-dy).toFixed(2)}px, 0)`,
  ]
    .filter(Boolean)
    .join(' ');

  const pxRatio = winW / croppedW;
  const innerW = entry.width * pxRatio;
  const innerH = entry.height * pxRatio;
  const innerLeft = -cropLeft * pxRatio;
  const innerTop = -cropTop * pxRatio;

  const resolvedStartFrame =
    startFrame !== undefined ? startFrame : capture === 'processing' ? 1 : 0;

  return (
    <AbsoluteFill
      style={{
        perspective,
        perspectiveOrigin: '50% 50%',
        overflow: 'hidden',
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          position: 'absolute',
          left: stageW / 2 - winW / 2,
          top: stageH / 2 - winH / 2,
          width: winW,
          height: winH,
          borderRadius: radius,
          border,
          boxShadow: shadow,
          backgroundColor,
          overflow: 'hidden',
          transformOrigin: 'center center',
          transform,
          ...style,
        }}
      >
        <div
          style={{
            position: 'relative',
            width: innerW,
            height: innerH,
            left: innerLeft,
            top: innerTop,
          }}
        >
          {entry.kind === 'sequence' ? (
            <FrameSequence
              capture={capture}
              tSec={tSec}
              start={seqStartSec}
              playbackRate={playbackRate}
              startFrame={resolvedStartFrame}
              endFrame={endFrame}
              style={{ width: innerW, height: innerH, objectFit: 'fill' }}
            />
          ) : (
            <Img
              src={staticFile(entry.path)}
              style={{
                width: innerW,
                height: innerH,
                display: 'block',
              }}
            />
          )}
          {children}
        </div>
      </div>
    </AbsoluteFill>
  );
};
