import React from 'react';
import { AbsoluteFill, Audio, Sequence, staticFile, useVideoConfig } from 'remotion';
import { FilmV4 } from './v4/FilmV4';
import { SFX_CUES } from './v4/cues';

/**
 * `CitraPromo` — film v4 picture + the approved Pixabay track (exactly 90.0 s) + light sound design
 * (soft clicks on real UI clicks, one low hit on "never published"; cue sheet in v4/cues.ts).
 */
export const CitraPromo: React.FC = () => {
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ backgroundColor: '#0D0D0B' }}>
      <FilmV4 />
      <Audio src={staticFile('audio/music_v4.wav')} />
      {SFX_CUES.map((cue) => (
        <Sequence
          key={cue.id}
          name={`sfx:${cue.id}`}
          from={Math.round(cue.t * fps)}
          durationInFrames={Math.round(1.2 * fps)}
          layout="none"
        >
          <Audio src={staticFile(cue.src)} volume={cue.volume} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
