import React from 'react';
import { Composition } from 'remotion';
import { CitraPromo } from './Video';
import { CitraPoster } from './scenes/CitraPoster';
import { CitraTeaser } from './scenes/CitraTeaser';
import timeline from './timeline.json';
import './theme';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="CitraPromo"
      component={CitraPromo}
      durationInFrames={timeline.durationSec * timeline.fps}
      fps={timeline.fps}
      width={1920}
      height={1080}
    />
    <Composition
      id="CitraPoster"
      component={CitraPoster}
      durationInFrames={1}
      fps={30}
      width={1920}
      height={1080}
    />
    <Composition
      id="CitraTeaser"
      component={CitraTeaser}
      durationInFrames={120}
      fps={30}
      width={1920}
      height={1080}
    />
  </>
);
