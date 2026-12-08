import React from 'react';
import { Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import captures from '../captures.json';

export type CaptureId = keyof typeof captures;

export type FrameSequenceProps = {
  capture: CaptureId;
  tSec?: number;
  start?: number;
  playbackRate?: number;
  startFrame?: number;
  endFrame?: number;
  style?: React.CSSProperties;
};

function formatFramePath(pattern: string, index: number): string {
  return pattern.replace(/%0(\d+)d/, (_match, widthStr: string) => {
    const pad = Number.parseInt(widthStr, 10) || 4;
    return String(index).padStart(pad, '0');
  });
}

/**
 * Plays a pre-captured PNG frame sequence (`f%04d.png`) from `captures.json`
 * starting at `start` (sec) with optional `startFrame` trim, `endFrame` cap,
 * and `playbackRate`, holding cleanly on the final frame.
 */
export const FrameSequence: React.FC<FrameSequenceProps> = ({
  capture,
  tSec,
  start = 0,
  playbackRate = 1,
  startFrame = 0,
  endFrame,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timeSec = tSec ?? frame / fps;

  const entry = captures[capture] as {
    kind: 'still' | 'sequence';
    path: string;
    frames?: number;
    fps?: number;
  };

  let srcPath = entry.path;
  if (entry.kind === 'sequence') {
    const totalFrames = Math.max(1, entry.frames ?? 1);
    const seqFps = entry.fps ?? 30;
    const first = Math.max(0, Math.min(totalFrames - 1, Math.floor(startFrame)));
    const last = Math.max(
      first,
      Math.min(totalFrames - 1, Math.floor(endFrame ?? totalFrames - 1)),
    );
    const elapsed = Math.max(0, timeSec - start) * Math.max(0, playbackRate);
    const rawIdx = first + Math.floor(elapsed * seqFps + 1e-6);
    const clampedIdx = Math.max(first, Math.min(last, rawIdx));
    srcPath = formatFramePath(entry.path, clampedIdx);
  }

  return (
    <Img
      src={staticFile(srcPath)}
      style={{
        width: '100%',
        height: '100%',
        display: 'block',
        objectFit: 'cover',
        ...style,
      }}
    />
  );
};
