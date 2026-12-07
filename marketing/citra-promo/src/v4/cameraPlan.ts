/**
 * Camera plan for every real-UI shot (pure TS — rendered by the Acts, verified by node:test).
 * Per controller ruling R-A, every UI camera key uses strictly one of two framings:
 *   - 'wide'  : the whole window is visible inside the 1920×1080 frame with >= 6% margins each side;
 *   - 'macro' : the window covers the whole 1920×1080 frame (no window edge) AND its `subject`
 *               rect sits fully inside the frame with >= 48px padding on all four sides, while
 *               periphery is shallow-DoF defocused (>= 6px blur + soft stage-edge fade).
 */
import { type CameraKey, EASE, clamp01, lerp } from './camera.ts';
import { type CropInsets, type FocusRect, type KOpts, K } from './framing.ts';
import { MONTAGE, PROCESSING_SEQ, REPORT_SEQ, beat } from './cues.ts';

export type FrameKind = 'macro' | 'wide';
export type PlanKey = CameraKey & { kind: FrameKind; subject?: FocusRect };
export type ShotPlan = {
  name: string;
  shot: number;
  capture: string;
  crop: CropInsets;
  start: number;
  end: number;
  maxUpscale?: number;
  keys: PlanKey[];
};

export const MAX_TILT_DEG = 12;
export const UI_MAX_UPSCALE = 2;
export const MACRO_DOF_BLUR_PX = 7;

const P = (
  t: number,
  sx: number,
  sy: number,
  mag: number,
  kind: FrameKind,
  o: KOpts & { subject?: FocusRect } = {},
): PlanKey => ({
  ...K(t, sx, sy, mag, o),
  kind,
  subject: o.subject,
});

/** The dev-only sidebar (and its plan/user footer) is cropped out of every UI shot. */
export const SIDEBAR_W = 464;
export const APP_CROP: CropInsets = { left: SIDEBAR_W, right: 120 };
export const REPORT_CROP: CropInsets = { left: SIDEBAR_W };
export const TEACHER_CROP: CropInsets = { left: SIDEBAR_W, right: 0 };
/** Inside the Fix & Format dialog (captures.json fixFormat.modal = 416,162 2048×1476) — no backdrop. */
export const FIX_CROP: CropInsets = { left: 420, right: 420, top: 166, bottom: 166 };
export const TRACE_CROP: CropInsets = { left: 1000, right: 0 };

/** Focus subjects in source capture pixels (verified >= 48px inside 1920×1080 in v4-framing.test.ts). */
export const SUBJECTS: Record<string, FocusRect> = {
  dropZone: { x: 842, y: 919, w: 1660, h: 544 },
  step05Libs: { x: 826, y: 968, w: 1692, h: 242 },
  issuesList: { x: 574, y: 632, w: 880, h: 605 },
  ref23Card: { x: 574, y: 820, w: 880, h: 198 },
  doiComparison: { x: 1534, y: 1190, w: 1214, h: 310 },
  traceFinal: { x: 1566, y: 2583, w: 1150, h: 425 },
  ref7Before: { x: 466, y: 644, w: 904, h: 439 },
  ref7After: { x: 1510, y: 644, w: 904, h: 439 },
  flaggedRow: { x: 1542, y: 1243, w: 1174, h: 314 },
  sharedIn3: { x: 2040, y: 1265, w: 660, h: 52 },
};

const SCROLLED = PROCESSING_SEQ.start + 62 / 30 / PROCESSING_SEQ.rate; // 31.29s
export const SHOT8_UI_IN = beat(55);
export const SHOT11_UI_IN = beat(97);
export const SHOT12_UI_IN = beat(109);
export const SHOT13_UI_IN = beat(120);

export const PLANS: Record<string, ShotPlan> = {
  shot7: {
    name: 'shot7',
    shot: 7,
    capture: 'uploadDrop',
    crop: APP_CROP,
    start: beat(40),
    end: beat(52),
    keys: [
      P(beat(40), 1612, 900, 0.48, 'wide', { rotY: 5 }),
      P(beat(42.4), 1612, 900, 0.49, 'wide', { rotY: 2, ease: 'drift' }),
      P(beat(43.2), 1672, 1191, 1.0, 'macro', { subject: SUBJECTS.dropZone, ease: 'keynote' }),
      P(beat(48), 1672, 1191, 1.05, 'macro', { subject: SUBJECTS.dropZone, ease: 'drift' }),
      P(beat(48.8), 1612, 900, 0.48, 'wide', { rotY: -2, ease: 'keynote' }),
      P(beat(52), 1612, 900, 0.49, 'wide', { rotY: -4, ease: 'drift' }),
    ],
  },
  shot8: {
    name: 'shot8',
    shot: 8,
    capture: 'processing',
    crop: APP_CROP,
    start: SHOT8_UI_IN,
    end: beat(64),
    keys: [
      P(SHOT8_UI_IN, 1672, 900, 0.49, 'wide', { rotY: -4 }),
      P(SCROLLED + 0.05, 1672, 900, 0.5, 'wide', { rotY: -1, ease: 'linear' }),
      P(beat(61), 1672, 1089, 1.0, 'macro', { subject: SUBJECTS.step05Libs, ease: 'keynote' }),
      P(beat(64), 1672, 1089, 1.06, 'macro', { subject: SUBJECTS.step05Libs, ease: 'drift' }),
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
      P(beat(64), 1672, 900, 0.49, 'wide', { rotY: 3 }),
      P(beat(68.2), 1672, 900, 0.5, 'wide', { rotY: 0, ease: 'drift' }),
      P(beat(69), 1014, 934, 1.32, 'macro', { ox: -245, subject: SUBJECTS.issuesList, ease: 'keynote' }),
      P(REPORT_SEQ.snapStart, 1014, 934, 1.36, 'macro', { ox: -245, subject: SUBJECTS.issuesList, ease: 'linear' }),
      P(REPORT_SEQ.snapEnd, 1014, 919, 1.44, 'macro', { ox: -197, subject: SUBJECTS.ref23Card, ease: 'whip' }),
      P(beat(80), 1014, 919, 1.5, 'macro', { ox: -190, rotY: 2, subject: SUBJECTS.ref23Card, ease: 'drift' }),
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
      P(beat(83), 2141, 1345, 1.38, 'macro', { oy: 110, rotY: 3, subject: SUBJECTS.doiComparison }),
      P(beat(89), 2141, 1355, 1.43, 'macro', { oy: 90, rotY: 0, subject: SUBJECTS.doiComparison, ease: 'drift' }),
      P(beat(94), 2141, 1365, 1.48, 'macro', { oy: 70, rotY: -2, subject: SUBJECTS.doiComparison, ease: 'drift' }),
    ],
  },
  shot11: {
    name: 'shot11',
    shot: 11,
    capture: 'logicTrace',
    crop: TRACE_CROP,
    start: SHOT11_UI_IN,
    end: beat(105),
    keys: [
      P(SHOT11_UI_IN, 2141, 2760, 1.36, 'macro', { rotX: 2, subject: SUBJECTS.traceFinal }),
      P(beat(105), 2141, 2825, 1.44, 'macro', { rotX: 0, subject: SUBJECTS.traceFinal, ease: 'drift' }),
    ],
  },
  shot12: {
    name: 'shot12',
    shot: 12,
    capture: 'fixFormat',
    crop: FIX_CROP,
    start: SHOT12_UI_IN,
    end: beat(117),
    keys: [
      P(SHOT12_UI_IN, 918, 864, 1.41, 'macro', { ox: -266, subject: SUBJECTS.ref7Before }),
      P(beat(112.5), 918, 864, 1.44, 'macro', { ox: -252, subject: SUBJECTS.ref7Before, ease: 'drift' }),
      P(beat(114.6), 1962, 864, 1.41, 'macro', { ox: 266, subject: SUBJECTS.ref7After, ease: 'keynote' }),
      P(beat(117), 1962, 864, 1.44, 'macro', { ox: 252, subject: SUBJECTS.ref7After, ease: 'drift' }),
    ],
  },
  shot13: {
    name: 'shot13',
    shot: 13,
    capture: 'teacherClass',
    crop: TEACHER_CROP,
    start: SHOT13_UI_IN,
    end: beat(128),
    maxUpscale: 2.35,
    keys: [
      P(SHOT13_UI_IN, 2129, 1400, 1.38, 'macro', { oy: 40, subject: SUBJECTS.flaggedRow }),
      P(beat(123), 2129, 1400, 1.46, 'macro', { oy: 25, subject: SUBJECTS.flaggedRow, ease: 'drift' }),
      P(beat(124.8), 2295, 1300, 1.68, 'macro', { ox: 0, oy: 15, subject: SUBJECTS.sharedIn3, ease: 'keynote' }),
      P(beat(128), 2295, 1300, 1.74, 'macro', { ox: 0, oy: 0, subject: SUBJECTS.sharedIn3, ease: 'drift' }),
    ],
  },
};

const cutEnd = (i: number) => (i + 1 < MONTAGE.length ? MONTAGE[i + 1].start : beat(161));

/** Shot 17 montage: 6 beat-locked macro cuts from captures already introduced in Shots 7–13. */
export const MONTAGE_PLANS: ShotPlan[] = MONTAGE.map((cut, i) => {
  const a = cut.start;
  const b = cutEnd(i);
  const base = { name: `shot17-${cut.move}`, shot: 17, capture: cut.capture, start: a, end: b };
  switch (cut.move) {
    case 'push':
      return {
        ...base,
        crop: APP_CROP,
        keys: [
          P(a, 1672, 1191, 0.98, 'macro', { subject: SUBJECTS.dropZone }),
          P(b, 1672, 1191, 1.06, 'macro', { subject: SUBJECTS.dropZone, ease: 'drift' }),
        ],
      };
    case 'pull':
      return {
        ...base,
        crop: APP_CROP,
        keys: [
          P(a, 1672, 1089, 1.06, 'macro', { subject: SUBJECTS.step05Libs }),
          P(b, 1672, 1089, 0.99, 'macro', { subject: SUBJECTS.step05Libs, ease: 'drift' }),
        ],
      };
    case 'tilt':
      return {
        ...base,
        crop: REPORT_CROP,
        keys: [
          P(a, 1014, 919, 1.46, 'macro', { ox: -197, rotY: -4, subject: SUBJECTS.ref23Card }),
          P(b, 1014, 919, 1.46, 'macro', { ox: -197, rotY: 4, subject: SUBJECTS.ref23Card, ease: 'drift' }),
        ],
      };
    case 'vertical':
      return {
        ...base,
        crop: TRACE_CROP,
        keys: [
          P(a, 2141, 2765, 1.38, 'macro', { subject: SUBJECTS.traceFinal }),
          P(b, 2141, 2825, 1.42, 'macro', { subject: SUBJECTS.traceFinal, ease: 'drift' }),
        ],
      };
    case 'lateral':
      return {
        ...base,
        crop: FIX_CROP,
        keys: [
          P(a, 1962, 864, 1.41, 'macro', { ox: 266, subject: SUBJECTS.ref7After }),
          P(b, 1962, 864, 1.44, 'macro', { ox: 252, subject: SUBJECTS.ref7After, ease: 'drift' }),
        ],
      };
    default:
      return {
        ...base,
        crop: TEACHER_CROP,
        maxUpscale: 2.35,
        keys: [
          P(a, 2295, 1300, 1.74, 'macro', { oy: 15, subject: SUBJECTS.sharedIn3 }),
          P(b, 2295, 1300, 1.66, 'macro', { oy: 0, subject: SUBJECTS.sharedIn3, ease: 'keynote' }),
        ],
      };
  }
});

export const ALL_PLANS: ShotPlan[] = [...Object.values(PLANS), ...MONTAGE_PLANS];

const lerpRect = (a: FocusRect, b: FocusRect, u: number): FocusRect => ({
  x: lerp(a.x, b.x, u),
  y: lerp(a.y, b.y, u),
  w: lerp(a.w, b.w, u),
  h: lerp(a.h, b.h, u),
});

/** Resolves shallow depth-of-field parameters at time `t` for any ShotPlan (R-A). */
export function dofForPlan(
  plan: ShotPlan,
  t: number,
): { subject: FocusRect; blurPx: number; amount: number } | undefined {
  const keys = [...plan.keys].sort((a, b) => a.t - b.t);
  let i = 0;
  while (i < keys.length - 2 && t > keys[i + 1].t) i++;
  const prev = keys[i];
  const next = keys[Math.min(i + 1, keys.length - 1)];
  const span = next.t - prev.t;
  const rawU = span > 1e-6 ? clamp01((t - prev.t) / span) : 1;
  const u = EASE[next.ease ?? 'keynote'](rawU);

  const prevMacro = prev.kind === 'macro' && prev.subject ? 1 : 0;
  const nextMacro = next.kind === 'macro' && next.subject ? 1 : 0;
  const amount = lerp(prevMacro, nextMacro, u);
  if (amount <= 0.01) return undefined;

  const sA = prev.subject ?? next.subject!;
  const sB = next.subject ?? prev.subject!;
  return {
    subject: lerpRect(sA, sB, u),
    blurPx: MACRO_DOF_BLUR_PX,
    amount,
  };
}
