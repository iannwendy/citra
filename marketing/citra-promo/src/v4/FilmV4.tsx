import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { ensureV4Fonts } from './fonts';
import { shotAt } from './shotKit';
import { ActOne } from './ActOne';
import { ActTwo } from './ActTwo';
import { ActThree } from './ActThree';

/**
 * CITRA film v4 — "Looks Real." 90 s keynote product film on real CITRA UI.
 * Picks the act for the current time from timeline.v4.json; each act renders exactly one shot.
 * (Ignores any legacy v3 props such as `grain` — controller ruling 5.)
 */
export const FilmV4: React.FC = () => {
  ensureV4Fonts();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const tSec = frame / fps;
  const { act } = shotAt(tSec);
  if (act === 1) return <ActOne tSec={tSec} />;
  if (act === 2) return <ActTwo tSec={tSec} />;
  return <ActThree tSec={tSec} />;
};
