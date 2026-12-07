/**
 * Camera plan for every real-UI shot (pure TS — rendered by the Acts, verified by node:test).
 * Each key is tagged:
 *   - 'macro'  : the window must cover the whole 1920×1080 frame (no window edge, no empty stage);
 *   - 'wide'   : an intentional establishing frame — the whole window is visible inside the frame;
 *   - 'layout' : a type-plus-product composition or an entrance (window deliberately not full-bleed).
 * Tilts are capped at 12° (spec §6). `src/__tests__/v4-framing.test.ts` projects every sampled
 * camera state between two macro keys and fails if the frame is not covered.
 */
import type { CameraKey } from './camera.ts';
import { type CropInsets, type KOpts, K } from './framing.ts';
import { MONTAGE, PROCESSING_SEQ, REPORT_SEQ, beat } from './cues.ts';

export type FrameKind = 'macro' | 'wide' | 'layout';
export type PlanKey = CameraKey & { kind: FrameKind };
export type ShotPlan = {
  name: string;
  shot: number;
  capture: string;
  crop: CropInsets;
  start: number;
  end: number;
  keys: PlanKey[];
};

export const MAX_TILT_DEG = 12;
export const UI_MAX_UPSCALE = 2;

const P = (t: number, sx: number, sy: number, mag: number, kind: FrameKind, o: KOpts = {}): PlanKey => ({
  ...K(t, sx, sy, mag, o),
  kind,
});

/** The dev-only sidebar (and its plan/user footer) is cropped out of every UI shot. */
export const SIDEBAR_W = 464;
export const APP_CROP: CropInsets = { left: SIDEBAR_W, right: 120 };
export const REPORT_CROP: CropInsets = { left: SIDEBAR_W };
/** Inside the Fix & Format dialog (captures.json fixFormat.modal = 416,162 2048×1476) — no backdrop. */
export const FIX_CROP: CropInsets = { left: 420, right: 420, top: 166, bottom: 166 };
export const TRACE_CROP: CropInsets = { left: 1300, right: 0 };
/** Quick Check content column (x 776..2568) plus a little page margin. */
export const QUICK_CROP: CropInsets = { left: 740, right: 280 };

const SCROLLED = PROCESSING_SEQ.start + 62 / 30 / PROCESSING_SEQ.rate; // real scroll to final state
export const SHOT11_TYPE_OUT = beat(98) + 0.1;
export const SHOT13_SLIDE_IN = beat(119) + 0.05;

export const PLANS: Record<string, ShotPlan> = {
  shot7: {
    name: 'shot7',
    shot: 7,
    capture: 'uploadDrop',
    crop: APP_CROP,
    start: beat(40),
    end: beat(52),
    keys: [
      P(beat(40), 1612, 900, 0.52, 'wide', { rotY: 8 }),
      P(beat(43) - 0.2, 1612, 1100, 0.9, 'macro', { rotY: 2, rotX: 1, ease: 'keynote' }),
      P(beat(45) - 0.2, 1620, 1191, 1.12, 'macro', { ease: 'drift' }),
      P(beat(47) + 0.02, 1700, 1222, 1.26, 'macro', { ease: 'drift' }),
      P(beat(49) - 0.25, 2330, 1751, 1.15, 'macro', { ox: 500, oy: 492, ease: 'keynote' }),
      P(beat(52), 2100, 1300, 0.92, 'macro', { ox: 440, oy: 140, rotY: -4, ease: 'drift' }),
    ],
  },
  shot8: {
    name: 'shot8',
    shot: 8,
    capture: 'processing',
    crop: APP_CROP,
    start: beat(52),
    end: beat(64),
    keys: [
      P(beat(52), 1672, 980, 0.66, 'layout', { ox: 700, oy: 40, rotY: -12, rotX: 3 }),
      P(SCROLLED - 0.9, 1672, 1060, 0.75, 'layout', { ox: 640, oy: 20, rotY: -8, rotX: 2, ease: 'linear' }),
      P(SCROLLED + 0.45, 1520, 1110, 1.06, 'macro', { ox: 120, rotY: -3, ease: 'keynote' }),
      P(beat(64), 1470, 1120, 1.45, 'macro', { ox: 60, oy: -10, ease: 'drift' }),
    ],
  },
  shot9: {
    name: 'shot9',
    shot: 9,
    capture: 'reportOverview',
    crop: REPORT_CROP,
    start: beat(64),
    end: beat(80),
    keys: [
      P(beat(64), 902, 323, 1.3, 'macro', { ox: -440, oy: -200, rotX: 4, rotY: 9 }),
      P(beat(64) + 1.75, 1672, 760, 0.84, 'macro', { ease: 'keynote' }),
      P(REPORT_SEQ.snapStart, 1650, 740, 0.88, 'macro', { ease: 'linear' }),
      P(REPORT_SEQ.snapEnd, 1014, 919, 1.42, 'macro', { ox: -190, oy: 40, ease: 'whip' }),
      P(beat(76), 1040, 919, 1.48, 'macro', { ox: -150, oy: 30, rotY: 3, ease: 'drift' }),
      P(beat(80), 1500, 900, 1.0, 'macro', { ox: -40, rotY: -4, rotX: 2, ease: 'drift' }),
    ],
  },
  shot10: {
    name: 'shot10',
    shot: 10,
    capture: 'ref23Detail',
    crop: REPORT_CROP,
    start: beat(83),
    end: beat(94),
    keys: [
      P(beat(83), 2141, 650, 1.24, 'macro', { ox: 130, oy: 10, rotY: 7, rotX: 3 }),
      P(beat(87), 2141, 700, 1.3, 'macro', { ox: 120, oy: -10, rotY: 2, rotX: 1, ease: 'drift' }),
      P(beat(90) + 0.1, 2141, 930, 1.34, 'macro', { ox: 110, oy: -20, rotY: -2, ease: 'keynote' }),
      P(beat(94), 2141, 1010, 1.38, 'macro', { ox: 100, oy: -30, rotY: -4, rotX: -1, ease: 'drift' }),
    ],
  },
  shot11: {
    name: 'shot11',
    shot: 11,
    capture: 'logicTrace',
    crop: TRACE_CROP,
    start: beat(94),
    end: beat(105),
    keys: [
      P(beat(94), 2100, 1560, 0.8, 'layout', { ox: -400, rotY: 10 }),
      P(SHOT11_TYPE_OUT, 2100, 2080, 0.84, 'layout', { ox: -390, rotY: 8, ease: 'drift' }),
      P(SHOT11_TYPE_OUT + 1.15, 2110, 2470, 1.3, 'macro', { ox: 20, ease: 'keynote' }),
      P(beat(105), 2110, 2860, 1.36, 'macro', { ox: 20, ease: 'drift' }),
    ],
  },
  shot12: {
    name: 'shot12',
    shot: 12,
    capture: 'fixFormat',
    crop: FIX_CROP,
    start: beat(105),
    end: beat(117),
    keys: [
      P(beat(105), 1440, 860, 1.04, 'layout', { oy: 430, rotX: 10 }),
      P(beat(109) - 0.3, 1440, 860, 1.06, 'layout', { oy: 420, rotX: 6, ease: 'drift' }),
      P(beat(111) + 0.1, 920, 900, 1.42, 'macro', { ox: -290, ease: 'keynote' }),
      P(beat(112) + 0.3, 960, 900, 1.45, 'macro', { ox: -290, ease: 'linear' }),
      P(beat(115) - 0.2, 1959, 900, 1.45, 'macro', { ox: 280, ease: 'keynote' }),
      P(beat(117), 1440, 1100, 1.2, 'macro', { oy: 40, rotY: -4, ease: 'drift' }),
    ],
  },
  shot13: {
    name: 'shot13',
    shot: 13,
    capture: 'teacherClass',
    crop: APP_CROP,
    start: beat(117),
    end: beat(128),
    keys: [
      P(beat(117), 1500, 600, 0.86, 'layout', { ox: 2300, rotY: -12 }),
      P(SHOT13_SLIDE_IN, 1500, 600, 0.86, 'layout', { ox: 2300, rotY: -12 }),
      P(SHOT13_SLIDE_IN + 0.85, 1500, 600, 0.86, 'macro', { ox: -100, oy: -60, rotY: -2, ease: 'keynote' }),
      P(beat(123) + 0.3, 2129, 1400, 1.4, 'macro', { ox: 110, oy: 20, ease: 'keynote' }),
      P(beat(128), 2010, 1420, 1.44, 'macro', { ox: 60, oy: 10, rotX: 2, ease: 'drift' }),
    ],
  },
};

const cutEnd = (i: number) => (i + 1 < MONTAGE.length ? MONTAGE[i + 1].start : beat(161));

/** Shot 17 montage: one plan per beat-locked cut (captures/moves from cues.MONTAGE). */
export const MONTAGE_PLANS: ShotPlan[] = MONTAGE.map((cut, i) => {
  const a = cut.start;
  const b = cutEnd(i);
  const base = { name: `shot17-${cut.move}`, shot: 17, capture: cut.capture, start: a, end: b };
  switch (cut.move) {
    case 'push':
      return {
        ...base,
        crop: REPORT_CROP,
        keys: [
          P(a, 902, 330, 0.95, 'macro', { ox: -560, oy: -250 }),
          P(b, 902, 330, 1.32, 'macro', { ox: -420, oy: -230, ease: 'drift' }),
        ],
      };
    case 'pull':
      return {
        ...base,
        crop: REPORT_CROP,
        keys: [
          P(a, 1014, 1560, 1.45, 'macro', { ox: -190, oy: 230 }),
          P(b, 1100, 1480, 1.0, 'macro', { ox: -430, oy: 250, ease: 'drift' }),
        ],
      };
    case 'tilt':
      return {
        ...base,
        crop: TRACE_CROP,
        keys: [
          P(a, 2090, 2380, 1.4, 'macro', { rotY: -8, rotX: 3 }),
          P(b, 2090, 2440, 1.4, 'macro', { rotY: 6, ease: 'drift' }),
        ],
      };
    case 'lateral':
      return {
        ...base,
        crop: FIX_CROP,
        keys: [
          P(a, 980, 900, 1.3, 'macro', { ox: -260 }),
          P(b, 1900, 900, 1.3, 'macro', { ox: 260, ease: 'drift' }),
        ],
      };
    case 'vertical':
      return {
        ...base,
        crop: APP_CROP,
        keys: [
          P(a, 1900, 1480, 1.18, 'macro', { oy: 190 }),
          P(b, 1900, 1000, 1.18, 'macro', { oy: 40, ease: 'drift' }),
        ],
      };
    default:
      return {
        ...base,
        crop: QUICK_CROP,
        keys: [
          P(a, 1670, 760, 1.2, 'macro', { oy: 60, rotX: 12 }),
          P(b, 1670, 820, 1.34, 'macro', { ease: 'keynote' }),
        ],
      };
  }
});

export const ALL_PLANS: ShotPlan[] = [...Object.values(PLANS), ...MONTAGE_PLANS];
