import React from 'react';
import { AbsoluteFill } from 'remotion';
import { COPY } from './copy';
import { EASE, clamp01, lerp } from './camera';
import { FIX_SEQ, INTERSTITIAL, PROCESSING_SEQ, REPORT_SEQ, UPLOAD_SEQ, beat } from './cues';
import { V4_COLORS } from './fonts';
import {
  PLANS,
  SHOT8_UI_IN,
  SHOT11_UI_IN,
  SHOT12_UI_IN,
  SHOT13_UI_IN,
  dofForPlan,
} from './cameraPlan';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import { CitraLockup, Drift, MotionBlur, UiWindow, prog, shotAt, shotById, whipAmount } from './shotKit';

/**
 * Act II — The product (16.72 – 66.81 s) · Day · music builds, first drop on shot 9.
 * Every UI shot adheres to controller rulings R-A (Wide >= 6% margins or Macro with >= 48px
 * subject padding + >= 6px DoF blur on periphery) and R-B (pixels strictly match copy).
 */

const INK = V4_COLORS.ink;

/** Optical warm highlight sweep anchored in capture percentage coordinates (no UI chrome drawn). */
const HighlightSweep: React.FC<{
  rect: { x: number; y: number; w: number; h: number };
  dims: { width: number; height: number };
  t: number;
  start: number;
  end: number;
  tint?: string;
}> = ({ rect, dims, t, start, end, tint = 'rgba(218, 128, 42, 0.22)' }) => {
  const p = prog(t, start, end);
  if (p <= 0) return null;
  const fade = clamp01(p / 0.18);
  const sweepPct = lerp(-15, 115, EASE.drift(p));
  return (
    <div
      style={{
        position: 'absolute',
        left: `${((rect.x / dims.width) * 100).toFixed(3)}%`,
        top: `${((rect.y / dims.height) * 100).toFixed(3)}%`,
        width: `${((rect.w / dims.width) * 100).toFixed(3)}%`,
        height: `${((rect.h / dims.height) * 100).toFixed(3)}%`,
        borderRadius: 10,
        background: `linear-gradient(90deg, rgba(218,128,42,0) 0%, ${tint} ${Math.max(0, sweepPct - 24).toFixed(1)}%, ${tint} ${Math.min(100, sweepPct + 12).toFixed(1)}%, rgba(218,128,42,0) 100%)`,
        mixBlendMode: 'multiply',
        opacity: fade,
        pointerEvents: 'none',
      }}
    />
  );
};

// ---------------------------------------------------------------- Shot 6 · crisp Night -> Day lockup
const Shot6: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(6);
  const lockIn = EASE.land(prog(t, s.start - 0.08, s.start + 0.65));
  return (
    <Stage variant="day">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1 }} to={{ s: 1.035 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
          <CitraLockup
            wordmark={COPY[6][0]}
            tSec={t}
            start={s.start - 0.12}
            opacity={lerp(0.38, 1, lockIn)}
            translateY={lerp(16, 0, lockIn)}
          />
          <div style={{ height: 32 }} />
          <KineticType
            lines={[COPY[6][1]]}
            tSec={t}
            start={beat(35)}
            mode="lines"
            revealDurSec={0.42}
            placement="inline"
            color="#4A4842"
            fontSize={96}
            fontWeight={300}
          />
        </AbsoluteFill>
      </Drift>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 7 · New Check (Wide -> Drop Macro -> Wide Click)
const Shot7: React.FC<{ t: number }> = ({ t }) => {
  const { keys, crop } = PLANS.shot7;
  return (
    <Stage variant="day">
      <UiWindow
        capture="uploadDrop"
        crop={crop}
        keys={keys}
        tSec={t}
        seqStartSec={UPLOAD_SEQ.start}
        playbackRate={UPLOAD_SEQ.rate}
        dof={dofForPlan(PLANS.shot7, t)}
      />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 8 · Processing (Type -> Wide -> 05/08 Macro)
const Shot8: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(8);
  const { keys, crop } = PLANS.shot8;
  const typeIn = EASE.land(prog(t, s.start - 0.06, s.start + 0.35));
  const uiIn = EASE.land(prog(t, SHOT8_UI_IN - 0.18, SHOT8_UI_IN + 0.22));
  return (
    <Stage variant="day">
      {uiIn < 0.999 && (
        <AbsoluteFill
          style={{
            opacity: (1 - uiIn) * lerp(0.35, 1, typeIn),
            transform: `translate3d(0, ${lerp(14, 0, typeIn).toFixed(2)}px, 0)`,
          }}
        >
          <KineticType
            lines={COPY[8]}
            tSec={t}
            start={s.start - 0.08}
            mode="lines"
            revealDurSec={0.36}
            color={INK}
            fontSize={116}
          />
        </AbsoluteFill>
      )}
      {uiIn > 0.001 && (
        <AbsoluteFill style={{ opacity: uiIn }}>
          <UiWindow
            capture="processing"
            crop={crop}
            keys={keys}
            tSec={t}
            seqStartSec={PROCESSING_SEQ.start}
            playbackRate={PROCESSING_SEQ.rate}
            startFrame={PROCESSING_SEQ.startFrame}
            dof={dofForPlan(PLANS.shot8, t)}
          />
        </AbsoluteFill>
      )}
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 9 · Report (Wide -> Issues List -> [23] Card)
const Shot9: React.FC<{ t: number }> = ({ t }) => {
  const R = REPORT_SEQ;
  const { keys, crop } = PLANS.shot9;
  const blur = whipAmount(t, R.snapStart, R.snapEnd, 1);
  const dof = dofForPlan(PLANS.shot9, t);
  let seq: React.ReactNode;
  if (t < R.swapAt) {
    seq = (
      <UiWindow
        capture="reportOverview"
        crop={crop}
        keys={keys}
        tSec={t}
        startFrame={R.overviewFrame}
        endFrame={R.overviewFrame}
        dof={dof}
      />
    );
  } else if (t < R.snapMid) {
    seq = <UiWindow capture="reportIssues" crop={crop} keys={keys} tSec={t} seqStartSec={R.issuesAStart} dof={dof} />;
  } else {
    seq = (
      <UiWindow
        capture="reportIssues"
        crop={crop}
        keys={keys}
        tSec={t}
        seqStartSec={R.issuesBStart}
        startFrame={R.issuesBFrame}
        dof={dof}
      />
    );
  }
  return (
    <Stage variant="day">
      <MotionBlur id="v4-shot9-snap" x={16 * blur} y={7 * blur}>
        {seq}
      </MotionBlur>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 10 · Not found + DOI comparison macro
const Shot10: React.FC<{ t: number }> = ({ t }) => {
  if (t < INTERSTITIAL.end) {
    return (
      <Stage variant="night">
        <Drift tSec={t} start={INTERSTITIAL.start} end={INTERSTITIAL.end} from={{ s: 1.0 }} to={{ s: 1.04 }}>
          <KineticType
            lines={COPY[10]}
            tSec={t}
            start={INTERSTITIAL.start - 0.06}
            mode="words"
            wordStepSec={0.11}
            revealDurSec={0.22}
            fontSize={136}
            emphasis={{ word: 'Anywhere', color: V4_COLORS.vermilion }}
          />
        </Drift>
      </Stage>
    );
  }
  const { keys, crop } = PLANS.shot10;
  return (
    <Stage variant="day">
      <UiWindow capture="ref23Detail" crop={crop} keys={keys} tSec={t} dof={dofForPlan(PLANS.shot10, t)}>
        <HighlightSweep
          rect={{ x: 1545, y: 1245, w: 1190, h: 105 }}
          dims={{ width: 2880, height: 1800 }}
          t={t}
          start={beat(85)}
          end={beat(93)}
          tint="rgba(200, 55, 45, 0.18)"
        />
      </UiWindow>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 11 · Logic trace (Type -> Final Result macro)
const Shot11: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(11);
  const { keys, crop } = PLANS.shot11;
  const uiIn = EASE.land(prog(t, SHOT11_UI_IN - 0.16, SHOT11_UI_IN + 0.2));
  return (
    <Stage variant="day">
      {uiIn < 0.999 && (
        <AbsoluteFill style={{ opacity: 1 - uiIn }}>
          <KineticType
            lines={COPY[11]}
            tSec={t}
            start={s.start - 0.08}
            mode="lines"
            revealDurSec={0.36}
            color={INK}
            fontSize={116}
          />
        </AbsoluteFill>
      )}
      {uiIn > 0.001 && (
        <AbsoluteFill style={{ opacity: uiIn }}>
          <UiWindow capture="logicTrace" crop={crop} keys={keys} tSec={t} dof={dofForPlan(PLANS.shot11, t)} />
        </AbsoluteFill>
      )}
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 12 · Fix & Format (Type -> [7] Before -> After)
const Shot12: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(12);
  const { keys, crop } = PLANS.shot12;
  const uiIn = EASE.land(prog(t, SHOT12_UI_IN - 0.16, SHOT12_UI_IN + 0.2));
  return (
    <Stage variant="day">
      {uiIn < 0.999 && (
        <AbsoluteFill style={{ opacity: 1 - uiIn }}>
          <KineticType
            lines={COPY[12]}
            tSec={t}
            start={s.start - 0.08}
            mode="lines"
            revealDurSec={0.36}
            color={INK}
            fontSize={116}
          />
        </AbsoluteFill>
      )}
      {uiIn > 0.001 && (
        <AbsoluteFill style={{ opacity: uiIn }}>
          <UiWindow
            capture="fixFormat"
            crop={crop}
            keys={keys}
            tSec={t}
            seqStartSec={FIX_SEQ.start}
            startFrame={FIX_SEQ.startFrame}
            dof={dofForPlan(PLANS.shot12, t)}
          />
        </AbsoluteFill>
      )}
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 13 · Teacher class (Type -> Flagged -> Shared in 3 papers)
const Shot13: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(13);
  const { keys, crop, maxUpscale } = PLANS.shot13;
  const uiIn = EASE.land(prog(t, SHOT13_UI_IN - 0.16, SHOT13_UI_IN + 0.2));
  return (
    <Stage variant="day">
      {uiIn < 0.999 && (
        <AbsoluteFill style={{ opacity: 1 - uiIn }}>
          <KineticType
            lines={COPY[13]}
            tSec={t}
            start={s.start - 0.08}
            mode="lines"
            revealDurSec={0.36}
            color={INK}
            fontSize={124}
          />
        </AbsoluteFill>
      )}
      {uiIn > 0.001 && (
        <AbsoluteFill style={{ opacity: uiIn }}>
          <UiWindow
            capture="teacherClass"
            crop={crop}
            keys={keys}
            tSec={t}
            maxUpscale={maxUpscale}
            dof={dofForPlan(PLANS.shot13, t)}
          >
            <HighlightSweep
              rect={{ x: 2040, y: 1265, w: 660, h: 52 }}
              dims={{ width: 2880, height: 1800 }}
              t={t}
              start={beat(123)}
              end={beat(127.5)}
              tint="rgba(200, 55, 45, 0.24)"
            />
          </UiWindow>
        </AbsoluteFill>
      )}
    </Stage>
  );
};

export const ActTwo: React.FC<{ tSec: number }> = ({ tSec }) => {
  switch (shotAt(tSec).id) {
    case 6:
      return <Shot6 t={tSec} />;
    case 7:
      return <Shot7 t={tSec} />;
    case 8:
      return <Shot8 t={tSec} />;
    case 9:
      return <Shot9 t={tSec} />;
    case 10:
      return <Shot10 t={tSec} />;
    case 11:
      return <Shot11 t={tSec} />;
    case 12:
      return <Shot12 t={tSec} />;
    default:
      return <Shot13 t={tSec} />;
  }
};
