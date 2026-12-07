import React from 'react';
import { Composition } from 'remotion';
import { CitraPromo } from './Video';
import { PosterV4 } from './v4/PosterV4';
import { TeaserV4 } from './v4/TeaserV4';
import { COMPOSITIONS, type CompositionMeta } from './v4/compositions';

export { COMPOSITIONS } from './v4/compositions';

const COMPONENTS: Record<CompositionMeta['id'], React.FC> = {
  CitraPromo,
  CitraPoster: PosterV4,
  CitraTeaser: TeaserV4,
};

export const RemotionRoot: React.FC = () => (
  <>
    {COMPOSITIONS.map((meta) => (
      <Composition
        key={meta.id}
        id={meta.id}
        component={COMPONENTS[meta.id]}
        durationInFrames={meta.durationInFrames}
        fps={meta.fps}
        width={meta.width}
        height={meta.height}
      />
    ))}
  </>
);
