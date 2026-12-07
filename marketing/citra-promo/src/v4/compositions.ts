/**
 * Composition metadata (pure TS so node:test can import it; Root.tsx re-exports it).
 * CitraPromo = 1920×1080 @ 120 fps, 90 s (must equal timeline.v4.json fps × durationSec —
 * asserted by src/__tests__/v4-root.test.ts).
 */
export type CompositionMeta = {
  id: 'CitraPromo' | 'CitraPoster' | 'CitraTeaser';
  width: number;
  height: number;
  fps: number;
  durationInFrames: number;
};

export const FILM_FPS = 120;
export const FILM_DURATION_SEC = 90;

export const COMPOSITIONS: CompositionMeta[] = [
  {
    id: 'CitraPromo',
    width: 1920,
    height: 1080,
    fps: FILM_FPS,
    durationInFrames: FILM_FPS * FILM_DURATION_SEC,
  },
  { id: 'CitraPoster', width: 1920, height: 1080, fps: 30, durationInFrames: 1 },
  { id: 'CitraTeaser', width: 1920, height: 1080, fps: 30, durationInFrames: 120 },
];
