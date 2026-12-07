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
import { Stage } from './primitives/Stage';
import { KineticType } from './primitives/KineticType';
import {
  Drift,
  K,
  MotionBlur,
  SIDEBAR_W,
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
const UPLOAD_CROP = { left: SIDEBAR_W, right: 120 };
const Shot7: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(7);
  const keys = [
    K(s.start, 1672, 960, 0.72, { ox: 60, oy: 30, rotY: 11, rotX: 5 }),
    K(beat(43) - 0.2, 1672, 1100, 0.84, { rotY: 2, rotX: 1, ease: 'keynote' }),
    K(beat(45) - 0.2, 1620, 1191, 1.12, { ease: 'drift' }),
    K(beat(47) + 0.02, 1700, 1222, 1.26, { ease: 'drift' }),
    K(beat(49) - 0.25, 2330, 1751, 1.2, { ox: 360, oy: 400, rotX: -3, ease: 'keynote' }),
    K(s.end, 2100, 1300, 0.86, { ox: 120, oy: 120, rotY: -5, ease: 'drift' }),
  ];
  return (
    <Stage variant="day">
      <UiWindow
        capture="uploadDrop"
        crop={UPLOAD_CROP}
        keys={keys}
        tSec={t}
        seqStartSec={UPLOAD_SEQ.start}
        playbackRate={UPLOAD_SEQ.rate}
      />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 8 · Processing
const PROC_CROP = { left: SIDEBAR_W, right: 120 };
const Shot8: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(8);
  const scrolled = PROCESSING_SEQ.start + 62 / 30 / PROCESSING_SEQ.rate; // real scroll to final state
  const keys = [
    K(s.start, 1672, 980, 0.66, { ox: 700, oy: 40, rotY: -12, rotX: 3 }),
    K(scrolled - 0.9, 1672, 1060, 0.75, { ox: 640, oy: 20, rotY: -8, rotX: 2, ease: 'linear' }),
    K(scrolled + 0.45, 1520, 1110, 1.06, { ox: 120, oy: 0, rotY: -3, ease: 'keynote' }),
    K(s.end, 1470, 1120, 1.45, { ox: 60, oy: -10, ease: 'drift' }),
  ];
  const typeOp = envelope(t, s.start, scrolled - 0.55, 0.01, 0.45);
  return (
    <Stage variant="day">
      <UiWindow
        capture="processing"
        crop={PROC_CROP}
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
            start={beat(53)}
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
const REPORT_CROP = { left: SIDEBAR_W };
const Shot9: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(9);
  const R = REPORT_SEQ;
  const keys = [
    K(s.start, 760, 330, 1.3, { ox: -140, oy: -40, rotX: 10, rotY: 14 }),
    K(s.start + 1.75, 1560, 700, 0.8, { ox: 0, oy: 20, ease: 'keynote' }),
    K(R.snapStart, 1530, 720, 0.86, { ox: 0, oy: 20, ease: 'linear' }),
    K(R.snapEnd, 1014, 919, 1.42, { ox: -80, oy: 40, ease: 'whip' }),
    K(beat(76), 1040, 919, 1.48, { ox: -60, oy: 30, rotY: 3, ease: 'drift' }),
    K(s.end, 1500, 900, 1.0, { ox: -40, oy: 0, rotY: -4, rotX: 2, ease: 'drift' }),
  ];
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
const DETAIL_CROP = { left: SIDEBAR_W };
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
  const keys = [
    K(INTERSTITIAL.end, 2141, 650, 1.24, { ox: 130, oy: 10, rotY: 7, rotX: 3 }),
    K(beat(87), 2141, 700, 1.3, { ox: 120, oy: -10, rotY: 2, rotX: 1, ease: 'drift' }),
    K(beat(90) + 0.1, 2141, 930, 1.34, { ox: 110, oy: -20, rotY: -2, ease: 'keynote' }),
    K(s.end, 2141, 1010, 1.38, { ox: 100, oy: -30, rotY: -4, rotX: -1, ease: 'drift' }),
  ];
  return (
    <Stage variant="day">
      <UiWindow capture="ref23Detail" crop={DETAIL_CROP} keys={keys} tSec={t} />
    </Stage>
  );
};

// ---------------------------------------------------------------- Shot 11 · Logic trace
const TRACE_CROP = { left: 1300, right: 0 };
const Shot11: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(11);
  const typeOut = beat(98) + 0.1;
  const keys = [
    K(s.start, 2100, 1560, 0.8, { ox: -400, rotY: 10 }),
    K(typeOut, 2100, 2080, 0.84, { ox: -390, rotY: 8, ease: 'drift' }),
    K(typeOut + 1.15, 2190, 2470, 1.3, { ease: 'keynote' }),
    K(s.end, 2190, 2860, 1.36, { ease: 'drift' }),
  ];
  const typeOp = envelope(t, s.start, typeOut + 0.4, 0.01, 0.4);
  return (
    <Stage variant="day">
      <UiWindow capture="logicTrace" crop={TRACE_CROP} keys={keys} tSec={t} />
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
            start={beat(95)}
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
const FIX_CROP = { left: 380, right: 380, top: 110, bottom: 120 };
const Shot12: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(12);
  const keys = [
    K(s.start, 1440, 860, 0.9, { oy: 330, rotX: 16 }),
    K(beat(109) - 0.3, 1440, 860, 0.94, { oy: 320, rotX: 9, ease: 'drift' }),
    K(beat(111) + 0.1, 920, 900, 1.42, { ox: -40, ease: 'keynote' }),
    K(beat(112) + 0.3, 960, 900, 1.45, { ox: -40, ease: 'linear' }),
    K(beat(115) - 0.2, 1959, 900, 1.45, { ox: 40, ease: 'keynote' }),
    K(s.end, 1700, 1080, 1.2, { oy: 40, rotY: -4, ease: 'drift' }),
  ];
  const typeOp = envelope(t, s.start, beat(110) - 0.1, 0.01, 0.4);
  return (
    <Stage variant="day">
      <UiWindow
        capture="fixFormat"
        crop={FIX_CROP}
        keys={keys}
        tSec={t}
        seqStartSec={FIX_SEQ.start}
        startFrame={FIX_SEQ.startFrame}
      />
      <AbsoluteFill style={{ opacity: typeOp }}>
        <KineticType
          lines={COPY[12]}
          tSec={t}
          start={s.start + EIGHTH_SEC}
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
const TEACHER_CROP = { left: SIDEBAR_W, right: 120 };
const Shot13: React.FC<{ t: number }> = ({ t }) => {
  const s = shotById(13);
  const slideIn = beat(119) + 0.05;
  const keys = [
    K(s.start, 1500, 600, 0.72, { ox: 2300, rotY: -16 }),
    K(slideIn, 1500, 600, 0.72, { ox: 2300, rotY: -16 }),
    K(slideIn + 0.85, 1500, 600, 0.78, { ox: 80, oy: 20, rotY: -4, ease: 'keynote' }),
    K(beat(123) + 0.3, 2129, 1400, 1.4, { ox: 90, oy: 20, ease: 'keynote' }),
    K(s.end, 2010, 1420, 1.44, { ox: 60, oy: 10, rotX: 2, ease: 'drift' }),
  ];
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
          start={s.start + EIGHTH_SEC}
          wordStepSec={EIGHTH_SEC}
          color={INK}
          fontSize={128}
        />
      </AbsoluteFill>
      <UiWindow capture="teacherClass" crop={TEACHER_CROP} keys={keys} tSec={t} />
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
