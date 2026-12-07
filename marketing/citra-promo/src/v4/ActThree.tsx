import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { COPY, STATS } from './copy';
import { EASE, lerp } from './camera';
import { EIGHTH_SEC, MONTAGE, beat } from './cues';
import { V4_COLORS } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { Counter } from './primitives/Counter';
import { Drift, UiWindow, prog, shotAt, shotById } from './shotKit';
import { MONTAGE_PLANS } from './cameraPlan';
import type { CaptureId } from './primitives/FrameSequence';

/**
 * Act III — Proof & confidence (66.81 – 90 s) · Night → Day · music breakdown, lift, outro.
 * Shots 14–16: benchmark numbers (STATS) lock on beats, three different framings.
 * Shot 17: six beat-locked real-UI cuts, six different moves. Shot 18: end card, static from resolveAt.
 */

const LABEL_COLOR = 'rgba(244, 241, 234, 0.74)';

const StatLabel: React.FC<{ text: string; t: number; start: number; align?: 'center' | 'left' }> = ({
  text,
  t,
  start,
  align = 'center',
}) => (
  <KineticType
    lines={[text]}
    tSec={t}
    start={start}
    wordStepSec={EIGHTH_SEC / 2}
    revealDurSec={0.36}
    placement="inline"
    align={align}
    fontSize={96}
    fontWeight={300}
    color={LABEL_COLOR}
    lineHeight={1.08}
    letterSpacing="-0.02em"
  />
);

const Shot14: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(14);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1 }} to={{ s: 1.04 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 34 }}>
          <Counter
            value={STATS.benchmark}
            label=""
            tSec={t}
            start={s.start + 0.04}
            lockAt={beat(132)}
            fontSize={300}
            placement="inline"
          />
          <StatLabel text={COPY[14][1]} t={t} start={beat(130)} />
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

const Shot15: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(15);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ x: 0 }} to={{ x: 30 }}>
        <AbsoluteFill style={{ justifyContent: 'center', paddingLeft: 168 }}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 30, width: 1320 }}>
            <Counter
              value={STATS.accuracy}
              label=""
              tSec={t}
              start={s.start + 0.04}
              lockAt={beat(138)}
              fontSize={300}
              align="left"
              placement="inline"
            />
            <StatLabel text={COPY[15][1]} t={t} start={beat(136)} align="left" />
          </div>
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

const Shot16: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(16);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1.03 }} to={{ s: 1 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 20 }}>
          <Counter
            value={STATS.falseHallucinationFlags}
            label=""
            tSec={t}
            start={s.start}
            lockAt={beat(144)}
            fontSize={440}
            color={V4_COLORS.ivory}
            placement="inline"
          />
          <div style={{ width: 1200 }}>
            <StatLabel text={COPY[16][1]} t={t} start={beat(144)} />
          </div>
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 17 · montage
const STILL_FRAME: Record<string, { startFrame: number; endFrame: number } | undefined> = {
  reportOverview: { startFrame: 3, endFrame: 3 },
  reportIssues: { startFrame: 0, endFrame: 0 },
  fixFormat: { startFrame: 146, endFrame: 146 },
};

/** One beat-locked cut; keys/crops live in cameraPlan.MONTAGE_PLANS (coverage-tested). */
const MontageCut: React.FC<{ t: number; index: number }> = ({ t, index }) => {
  const plan = MONTAGE_PLANS[index];
  return (
    <UiWindow
      capture={plan.capture as CaptureId}
      crop={plan.crop}
      keys={plan.keys}
      tSec={t}
      {...STILL_FRAME[plan.capture]}
    />
  );
};

const Shot17: React.FC<{ t: number }> = ({ t }) => {
  let index = 0;
  for (let i = 0; i < MONTAGE.length; i++) if (t >= MONTAGE[i].start) index = i;
  return (
    <Stage variant="day">
      <MontageCut t={t} index={index} />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 18 · end card
const Shot18: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(18);
  const resolveAt = s.resolveAt ?? s.end - 1.2;
  const lockIn = EASE.land(prog(t, s.start - 0.12, beat(164)));
  const p = prog(t, s.start, resolveAt);
  const settle = 0.65 * p + 0.35 * EASE.drift(p);
  const scale = lerp(1.1, 1, settle);
  const vignette = lerp(0.42, 0.085, settle);
  // Subtle Day grain active through settle and eased to 0 right at resolveAt so the end hold is pixel-static
  const grain = t < resolveAt ? 0.02 * (1 - prog(t, resolveAt - 0.5, resolveAt)) : 0;
  return (
    <Stage variant="day" grain={grain} vignette={vignette}>
      <AbsoluteFill
        style={{
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          transform: `scale(${scale.toFixed(5)})`,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 40,
            opacity: lockIn,
            transform: `translate3d(0, ${lerp(26, 0, lockIn).toFixed(2)}px, 0)`,
            filter: lockIn < 1 ? `blur(${lerp(10, 0, lockIn).toFixed(2)}px)` : 'none',
          }}
        >
          <Img src={staticFile('brand/citra-logo.png')} style={{ width: 176, height: 176 }} />
          <KineticType
            lines={[COPY[18][0]]}
            tSec={t}
            start={s.start - 0.12}
            mode="scaleIn"
            revealDurSec={0.01}
            placement="inline"
            color={V4_COLORS.ink}
            fontSize={210}
            letterSpacing="-0.045em"
          />
        </div>
        <div style={{ height: 40 }} />
        <KineticType
          lines={[COPY[18][1]]}
          tSec={t}
          start={beat(164)}
          mode="lines"
          revealDurSec={0.75}
          placement="inline"
          color="#5A574F"
          fontSize={96}
          fontWeight={300}
          letterSpacing="-0.01em"
        />
      </AbsoluteFill>
    </Stage>
  );
};

export const ActThree: React.FC<{ tSec: number }> = ({ tSec }) => {
  switch (shotAt(tSec).id) {
    case 14:
      return <Shot14 t={tSec} />;
    case 15:
      return <Shot15 t={tSec} />;
    case 16:
      return <Shot16 t={tSec} />;
    case 17:
      return <Shot17 t={tSec} />;
    default:
      return <Shot18 t={tSec} />;
  }
};
