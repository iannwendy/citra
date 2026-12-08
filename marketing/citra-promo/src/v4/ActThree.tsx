import React from 'react';
import { AbsoluteFill } from 'remotion';
import { COPY, STATS } from './copy';
import { EASE, lerp } from './camera';
import { MONTAGE, beat } from './cues';
import { V4_COLORS } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { Counter } from './primitives/Counter';
import { CitraLockup, Drift, UiWindow, prog, shotAt, shotById } from './shotKit';
import { MONTAGE_PLANS, dofForPlan } from './cameraPlan';
import type { CaptureId } from './primitives/FrameSequence';

/**
 * Act III — Proof & confidence (66.81 – 90 s) · Night → Day · music breakdown, lift, outro.
 * Shots 14–16: unified centered benchmark cards, ivory labels locked before number lock.
 * Shot 17: six beat-locked macro cuts from already-introduced captures with shallow DoF.
 * Shot 18: consistent horizontal CITRA lockup + citra.io.vn, sharp entry, static from resolveAt.
 */

const LABEL_COLOR = 'rgba(244, 241, 234, 0.84)';

const StatLabel: React.FC<{ text: string; t: number; start: number }> = ({ text, t, start }) => (
  <KineticType
    lines={[text]}
    tSec={t}
    start={start}
    mode="lines"
    revealDurSec={0.28}
    placement="inline"
    align="center"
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
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 0.985 }} to={{ s: 1.045 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 34 }}>
          <Counter
            value={STATS.benchmark}
            label=""
            tSec={t}
            start={s.start - 0.25}
            lockAt={beat(132)}
            fontSize={300}
            placement="inline"
          />
          <StatLabel text={COPY[14][1]} t={t} start={s.start - 0.14} />
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

const Shot15: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(15);
  return (
    <Stage variant="night">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1.04 }} to={{ s: 0.985 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 30 }}>
          <Counter
            value={STATS.accuracy}
            label=""
            tSec={t}
            start={s.start - 0.25}
            lockAt={beat(138)}
            fontSize={300}
            align="center"
            placement="inline"
          />
          <div style={{ width: 1320 }}>
            <StatLabel text={COPY[15][1]} t={t} start={s.start - 0.14} />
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
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 0.98 }} to={{ s: 1.045 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 20 }}>
          <Counter
            value={STATS.falseHallucinationFlags}
            label=""
            tSec={t}
            start={s.start - 0.14}
            lockAt={s.start + 0.52}
            fontSize={440}
            color={V4_COLORS.ivory}
            placement="inline"
          />
          <div style={{ width: 1200 }}>
            <StatLabel text={COPY[16][1]} t={t} start={s.start - 0.14} />
          </div>
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 17 · montage
const STILL_FRAME: Record<string, { startFrame: number; endFrame: number } | undefined> = {
  uploadDrop: { startFrame: 90, endFrame: 90 },
  processing: { startFrame: 63, endFrame: 63 },
  reportIssues: { startFrame: 98, endFrame: 98 },
  fixFormat: { startFrame: 146, endFrame: 146 },
};

/** One beat-locked macro cut; keys/crops/subjects live in cameraPlan.MONTAGE_PLANS (coverage-tested). */
const MontageCut: React.FC<{ t: number; index: number }> = ({ t, index }) => {
  const plan = MONTAGE_PLANS[index];
  return (
    <UiWindow
      capture={plan.capture as CaptureId}
      crop={plan.crop}
      keys={plan.keys}
      tSec={t}
      maxUpscale={plan.maxUpscale}
      dof={dofForPlan(plan, t)}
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
        <CitraLockup
          wordmark={COPY[18][0]}
          tSec={t}
          start={s.start - 0.12}
          opacity={lerp(0.38, 1, lockIn)}
          translateY={lerp(16, 0, lockIn)}
        />
        <div style={{ height: 36 }} />
        <KineticType
          lines={[COPY[18][1]]}
          tSec={t}
          start={beat(164)}
          mode="lines"
          revealDurSec={0.65}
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
