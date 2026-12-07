import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { COPY, STATS } from './copy';
import { EASE, lerp } from './camera';
import { EIGHTH_SEC, MONTAGE, beat } from './cues';
import { V4_COLORS } from './fonts';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { Counter } from './primitives/Counter';
import { Drift, K, SIDEBAR_W, UiWindow, prog, shotAt, shotById } from './shotKit';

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
const APP_CROP = { left: SIDEBAR_W, right: 120 };
const TRACE_CROP = { left: 1300, right: 0 };
const FIX_CROP = { left: 380, right: 380, top: 110, bottom: 120 };

const MontageCut: React.FC<{ t: number; index: number }> = ({ t, index }) => {
  const a = MONTAGE[index].start;
  const b = index + 1 < MONTAGE.length ? MONTAGE[index + 1].start : shotById(17).end;
  switch (MONTAGE[index].move) {
    case 'push': // report score ring — push in
      return (
        <UiWindow
          capture="reportOverview"
          startFrame={3}
          endFrame={3}
          tSec={t}
          keys={[
            K(a, 902, 330, 0.95, { ox: -260, oy: -240 }),
            K(b, 902, 330, 1.32, { ox: -200, oy: -230, ease: 'drift' }),
          ]}
        />
      );
    case 'pull': // verified badges — pull out
      return (
        <UiWindow
          capture="reportIssues"
          crop={{ left: SIDEBAR_W }}
          startFrame={0}
          endFrame={0}
          tSec={t}
          keys={[
            K(a, 1014, 1560, 1.45, { ox: -190, oy: 230 }),
            K(b, 1100, 1480, 1.0, { ox: -430, oy: 250, ease: 'drift' }),
          ]}
        />
      );
    case 'tilt': // logic trace — 3D tilt sweep
      return (
        <UiWindow
          capture="logicTrace"
          crop={TRACE_CROP}
          tSec={t}
          keys={[
            K(a, 2190, 2380, 1.34, { rotY: -9, rotX: 4 }),
            K(b, 2190, 2440, 1.34, { rotY: 6, rotX: 0, ease: 'drift' }),
          ]}
        />
      );
    case 'lateral': // fix diff — lateral pan before → after
      return (
        <UiWindow
          capture="fixFormat"
          crop={FIX_CROP}
          startFrame={146}
          endFrame={146}
          tSec={t}
          keys={[K(a, 980, 900, 1.3), K(b, 1900, 900, 1.3, { ease: 'drift' })]}
        />
      );
    case 'vertical': // teacher flagged row — vertical pan
      return (
        <UiWindow
          capture="teacherClass"
          crop={APP_CROP}
          tSec={t}
          keys={[
            K(a, 1900, 1480, 1.18, { oy: 170 }),
            K(b, 1900, 1000, 1.18, { oy: 40, ease: 'drift' }),
          ]}
        />
      );
    default: // quick check — the window settles flat
      return (
        <UiWindow
          capture="quickCheck"
          crop={APP_CROP}
          tSec={t}
          keys={[
            K(a, 1672, 760, 0.95, { oy: 60, rotX: 18 }),
            K(b, 1672, 820, 1.22, { ease: 'keynote' }),
          ]}
        />
      );
  }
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
  const lockIn = EASE.land(prog(t, s.start, s.start + 0.95));
  const settle = EASE.drift(prog(t, s.start, resolveAt));
  const scale = lerp(1.035, 1, settle);
  return (
    // grain 0: the end hold must be pixel-static (G3 end-hold oracle)
    <Stage variant="day" grain={0}>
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
            start={s.start}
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
          revealDurSec={0.6}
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
