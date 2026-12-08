import React from 'react';
import { AbsoluteFill, Img, staticFile, useVideoConfig } from 'remotion';
import captures from '../captures.json';
import { type CameraKey, clamp01 } from '../camera';
import { type CropInsets, type FocusRect, resolveCamera } from '../framing';
import { type CaptureId, FrameSequence } from './FrameSequence';

export { clampScale } from '../camera';

export type { CropInsets };

export type DofOptions = {
  /** Subject rectangle in source pixels that stays razor-sharp inside the focal plane. */
  subject: FocusRect;
  /** Peripheral defocus blur in px (>= 6 px per director ruling R-A; default 7). */
  blurPx?: number;
  /** Blend factor 0..1 so Wide -> Macro transitions smoothly engage shallow DoF. */
  amount?: number;
  /** Stage-tone vignette falloff toward viewport edges (0..1; default 0.36). */
  edgeFade?: number;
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
  /** Optional shallow depth-of-field periphery blur + edge fade for Macro shots (R-A). */
  dof?: DofOptions;
  style?: React.CSSProperties;
  children?: React.ReactNode;
};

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
  dof,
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

  const cam = resolveCamera({
    keys,
    t: tSec,
    dims: entry,
    crop,
    widthFrac,
    maxUpscale,
    stageW,
    ease,
  });
  const { winW, winH, dx, dy } = cam;
  const seg = { state: { rotX: cam.rotX, rotY: cam.rotY, x: cam.x, y: cam.y } };
  const safeScale = cam.scale;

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

  const renderCaptureMedia = () =>
    entry.kind === 'sequence' ? (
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
    );

  const dofAmount = dof ? clamp01(dof.amount ?? 1) : 0;
  const dofBlurPx = dof ? Math.max(6, dof.blurPx ?? 7) : 0;
  const dofEdgeFade = dof ? clamp01(dof.edgeFade ?? 0.36) : 0;
  let blurMask: string | undefined;
  if (dof && dofAmount > 0.01) {
    const cxPct = (((dof.subject.x + dof.subject.w / 2) / entry.width) * 100).toFixed(2);
    const cyPct = (((dof.subject.y + dof.subject.h / 2) / entry.height) * 100).toFixed(2);
    const rxPct = Math.max(8, ((dof.subject.w * 0.78) / entry.width) * 100).toFixed(2);
    const ryPct = Math.max(8, ((dof.subject.h * 0.84) / entry.height) * 100).toFixed(2);
    blurMask = `radial-gradient(ellipse ${rxPct}% ${ryPct}% at ${cxPct}% ${cyPct}%, rgba(0,0,0,0) 0%, rgba(0,0,0,0) 64%, #000 96%)`;
  }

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
          {renderCaptureMedia()}
          {children}
          {blurMask && (
            <div
              style={{
                position: 'absolute',
                inset: 0,
                opacity: dofAmount,
                filter: `blur(${dofBlurPx}px)`,
                WebkitMaskImage: blurMask,
                maskImage: blurMask,
                pointerEvents: 'none',
              }}
            >
              {renderCaptureMedia()}
            </div>
          )}
        </div>
      </div>
      {dofAmount > 0.01 && dofEdgeFade > 0.005 && (
        <AbsoluteFill
          style={{
            background: `radial-gradient(ellipse 84% 78% at 50% 50%, rgba(243, 241, 236, 0) 62%, rgba(243, 241, 236, ${(dofEdgeFade * dofAmount).toFixed(3)}) 100%)`,
            pointerEvents: 'none',
          }}
        />
      )}
    </AbsoluteFill>
  );
};
