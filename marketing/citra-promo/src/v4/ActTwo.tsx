import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { COPY } from './copy';
import { EASE, lerp } from './camera';
import {
  EIGHTH_SEC,
  FIX_SEQ,
  INTERSTITIAL,
  PROCESSING_SEQ,
  REPORT_SEQ,
  UPLOAD_SEQ,
  beat,
} from './cues';
import { V4_COLORS } from './fonts';
import { PLANS, REPORT_CROP, SHOT11_TYPE_OUT, SHOT13_SLIDE_IN } from './cameraPlan';
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import {
  Drift,
  MotionBlur,
  UiWindow,
  envelope,
  prog,
  shotAt,
  shotById,
  whipAmount,
} from './shotKit';

/**
 * Act II — The product (16.72 – 66.81 s) · Day · music builds, first drop on shot 9.
 * Every pixel inside a window is a real CITRA capture; all motion is camera (FloatingWindow keys)
 * plus the real recorded UI sequences retimed to the beat grid (see cues.ts).
 */

const INK = V4_COLORS.ink;

// ---------------------------------------------------------------- Shot 6 · logo bloom
const Shot6: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(6);
  const bloom = EASE.land(prog(t, s.start, s.start + 0.75));
  const r = lerp(0, 155, bloom);
  const nightMask = `radial-gradient(circle at 50% 46%, rgba(0,0,0,0) ${r.toFixed(2)}%, #000 ${(r + 26).toFixed(2)}%)`;
  const flash = Math.sin(Math.PI * prog(t, s.start, s.start + 1.0)) * 0.6;
  const logoIn = EASE.land(prog(t, s.start + 0.12, s.start + 1.0));
  return (
    <Stage variant="day">
      <Drift tSec={t} start={s.start} end={s.end} from={{ s: 1 }} to={{ s: 1.035 }}>
        <AbsoluteFill style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
          <Img
            src={staticFile('brand/citra-logo.png')}
            style={{
              width: 156,
              height: 156,
              marginBottom: 26,
              opacity: logoIn,
              transform: `scale(${lerp(0.84, 1, logoIn).toFixed(4)})`,
              filter: `blur(${lerp(14, 0, logoIn).toFixed(2)}px)`,
            }}
          />
          <KineticType
            lines={[COPY[6][0]]}
            tSec={t}
            start={beat(33)}
            placement="inline"
            color={INK}
            fontSize={184}
            revealDurSec={0.45}
            letterSpacing="-0.04em"
          />
          <div style={{ height: 30 }} />
          <KineticType
            lines={[COPY[6][1]]}
            tSec={t}
            start={beat(36)}
            wordStepSec={EIGHTH_SEC}
            placement="inline"
            color="#4A4842"
            fontSize={96}
            fontWeight={300}
          />
        </AbsoluteFill>
      </Drift>
      {bloom < 1 && (
        <AbsoluteFill
          style={{ backgroundColor: V4_COLORS.nightBg, WebkitMaskImage: nightMask, maskImage: nightMask }}
        />
      )}
      {flash > 0.001 && (
        <AbsoluteFill
          style={{
            background:
              'radial-gradient(circle at 50% 46%, rgba(255,253,247,1) 0%, rgba(255,250,238,0.55) 36%, rgba(255,250,238,0) 70%)',
            opacity: flash,
          }}
        />
      )}
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 7 · New Check
const Shot7: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(7);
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
      />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 8 · Processing
const Shot8: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(8);
  const scrolled = PROCESSING_SEQ.start + 62 / 30 / PROCESSING_SEQ.rate; // real scroll to final state
  const { keys, crop } = PLANS.shot8;
  const typeOp = envelope(t, s.start, scrolled - 0.55, 0.01, 0.45);
  return (
    <Stage variant="day">
      <UiWindow
        capture="processing"
        crop={crop}
        keys={keys}
        tSec={t}
        seqStartSec={PROCESSING_SEQ.start}
        playbackRate={PROCESSING_SEQ.rate}
        startFrame={PROCESSING_SEQ.startFrame}
      />
      <AbsoluteFill
        style={{
          justifyContent: 'center',
          paddingLeft: 112,
          opacity: typeOp,
          transform: `translate3d(${lerp(-40, 0, typeOp).toFixed(2)}px, 0, 0)`,
        }}
      >
        <div style={{ width: 620 }}>
          <KineticType
            lines={COPY[8]}
            tSec={t}
            start={s.start + 0.06}
            wordStepSec={EIGHTH_SEC}
            placement="inline"
            align="left"
            color={INK}
            fontSize={96}
            lineHeight={1.06}
          />
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 9 · Report (drop)
const Shot9: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(9);
  const R = REPORT_SEQ;
  const { keys } = PLANS.shot9;
  const blur = whipAmount(t, R.snapStart, R.snapEnd, 1);
  let seq: React.ReactNode;
  if (t < R.swapAt) {
    seq = (
      <UiWindow
        capture="reportOverview"
        crop={REPORT_CROP}
        keys={keys}
        tSec={t}
        startFrame={R.overviewFrame}
        endFrame={R.overviewFrame}
      />
    );
  } else if (t < R.snapMid) {
    seq = (
      <UiWindow capture="reportIssues" crop={REPORT_CROP} keys={keys} tSec={t} seqStartSec={R.issuesAStart} />
    );
  } else {
    seq = (
      <UiWindow
        capture="reportIssues"
        crop={REPORT_CROP}
        keys={keys}
        tSec={t}
        seqStartSec={R.issuesBStart}
        startFrame={R.issuesBFrame}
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

// ---------------------------------------------------------------- Shot 10 · Not found
const Shot10: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(10);
  if (t < INTERSTITIAL.end) {
    return (
      <Stage variant="night">
        <Drift tSec={t} start={INTERSTITIAL.start} end={INTERSTITIAL.end} from={{ s: 1.0 }} to={{ s: 1.04 }}>
          <KineticType
            lines={COPY[10]}
            tSec={t}
            start={INTERSTITIAL.start}
            wordStepSec={EIGHTH_SEC}
            revealDurSec={0.3}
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
      <UiWindow capture="ref23Detail" crop={crop} keys={keys} tSec={t} />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 11 · Logic trace
const Shot11: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(11);
  const typeOut = SHOT11_TYPE_OUT;
  const { keys, crop } = PLANS.shot11;
  const typeOp = envelope(t, s.start, typeOut + 0.4, 0.01, 0.4);
  return (
    <Stage variant="day">
      <UiWindow capture="logicTrace" crop={crop} keys={keys} tSec={t} />
      <AbsoluteFill
        style={{
          justifyContent: 'center',
          paddingLeft: 1196,
          opacity: typeOp,
          transform: `translate3d(${lerp(60, 0, typeOp).toFixed(2)}px, 0, 0)`,
        }}
      >
        <div style={{ width: 660 }}>
          <KineticType
            lines={COPY[11]}
            tSec={t}
            start={s.start + 0.06}
            wordStepSec={EIGHTH_SEC}
            placement="inline"
            align="left"
            color={INK}
            fontSize={96}
            lineHeight={1.06}
          />
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 12 · Fix & Format
const Shot12: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(12);
  const { keys, crop } = PLANS.shot12;
  const typeOp = envelope(t, s.start, beat(110) - 0.1, 0.01, 0.4);
  return (
    <Stage variant="day">
      <UiWindow
        capture="fixFormat"
        crop={crop}
        keys={keys}
        tSec={t}
        seqStartSec={FIX_SEQ.start}
        startFrame={FIX_SEQ.startFrame}
      />
      <AbsoluteFill style={{ opacity: typeOp }}>
        <KineticType
          lines={COPY[12]}
          tSec={t}
          start={s.start + 0.03}
          wordStepSec={EIGHTH_SEC}
          placement="topLeft"
          align="center"
          color={INK}
          fontSize={96}
          style={{ alignItems: 'center', padding: '58px 120px 0 120px' }}
        />
      </AbsoluteFill>
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 13 · Teacher view
const Shot13: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(13);
  const slideIn = SHOT13_SLIDE_IN;
  const { keys, crop } = PLANS.shot13;
  const typeU = EASE.keynote(prog(t, slideIn, slideIn + 0.55));
  return (
    <Stage variant="day">
      <AbsoluteFill
        style={{
          opacity: 1 - typeU,
          transform: `translate3d(${lerp(0, -260, typeU).toFixed(2)}px, 0, 0)`,
        }}
      >
        <KineticType
          lines={COPY[13]}
          tSec={t}
          start={s.start - 0.08}
          wordStepSec={EIGHTH_SEC}
          color={INK}
          fontSize={128}
        />
      </AbsoluteFill>
      <UiWindow capture="teacherClass" crop={crop} keys={keys} tSec={t} />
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
