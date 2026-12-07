export type CameraKey = {
  t: number;
  focus: string | 'full';
  scale: number;
  rotX?: number;
  rotY?: number;
  x?: number;
  y?: number;
  /** Optional easing for the segment that ENDS at this key (overrides the call-level ease). */
  ease?: EaseName;
};

export type EaseName = 'linear' | 'keynote' | 'land' | 'whip' | 'drift';

export type CameraState = Required<Omit<CameraKey, 'focus' | 't' | 'ease'>> & {
  focus: string | 'full';
};

export type CameraSegmentState = {
  prev: CameraState;
  next: CameraState;
  u: number;
  state: CameraState;
};

export function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export function clamp01(value: number): number {
  return clamp(value, 0, 1);
}

export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/**
 * Evaluates a CSS-style cubic-bezier(x1, y1, x2, y2) curve at normalized progress `u` in [0, 1].
 */
export function cubicBezier(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  u: number,
): number {
  if (u <= 0) return 0;
  if (u >= 1) return 1;

  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;

  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;

  const sampleX = (s: number) => ((ax * s + bx) * s + cx) * s;
  const sampleDX = (s: number) => (3 * ax * s + 2 * bx) * s + cx;
  const sampleY = (s: number) => ((ay * s + by) * s + cy) * s;

  let lo = 0;
  let hi = 1;
  let s = u;

  for (let i = 0; i < 8; i++) {
    const err = sampleX(s) - u;
    if (Math.abs(err) < 1e-7) return clamp01(sampleY(s));
    if (err < 0) lo = Math.max(lo, s);
    else hi = Math.min(hi, s);

    const dx = sampleDX(s);
    if (Math.abs(dx) < 1e-6) break;
    const next = s - err / dx;
    s = next <= lo || next >= hi ? 0.5 * (lo + hi) : next;
  }

  for (let i = 0; i < 24 && hi - lo > 1e-7; i++) {
    const mid = 0.5 * (lo + hi);
    if (sampleX(mid) < u) lo = mid;
    else hi = mid;
    s = mid;
  }

  return clamp01(sampleY(s));
}

export const EASE = {
  linear: (u: number) => clamp01(u),
  keynote: (u: number) => cubicBezier(0.22, 1, 0.36, 1, u),
  land: (u: number) => cubicBezier(0.16, 1, 0.3, 1, u),
  whip: (u: number) => cubicBezier(0.76, 0, 0.24, 1, u),
  drift: (u: number) => cubicBezier(0.42, 0, 0.58, 1, u),
} as const;

function toState(key: CameraKey): CameraState {
  return {
    focus: key.focus,
    scale: key.scale,
    rotX: key.rotX ?? 0,
    rotY: key.rotY ?? 0,
    x: key.x ?? 0,
    y: key.y ?? 0,
  };
}

const DEFAULT_STATE: CameraState = {
  focus: 'full',
  scale: 1,
  rotX: 0,
  rotY: 0,
  x: 0,
  y: 0,
};

/**
 * Resolves both surrounding keyframes and eased interpolation progress `u` so callers
 * (such as FloatingWindow) can smoothly interpolate between different `focus` rect centers.
 */
export function cameraSegmentAt(
  keys: CameraKey[],
  t: number,
  ease: (u: number) => number = EASE.keynote,
): CameraSegmentState {
  if (keys.length === 0) {
    return { prev: DEFAULT_STATE, next: DEFAULT_STATE, u: 0, state: DEFAULT_STATE };
  }

  const sorted = keys.length > 1 ? [...keys].sort((a, b) => a.t - b.t) : keys;
  const first = sorted[0];
  const last = sorted[sorted.length - 1];

  if (t <= first.t) {
    const state = toState(first);
    return { prev: state, next: state, u: 0, state };
  }
  if (t >= last.t) {
    const state = toState(last);
    return { prev: state, next: state, u: 1, state };
  }

  let idx = 0;
  for (let i = 0; i < sorted.length - 1; i++) {
    if (t >= sorted[i].t && t <= sorted[i + 1].t) {
      idx = i;
      break;
    }
  }

  const a = sorted[idx];
  const b = sorted[idx + 1];
  const prev = toState(a);
  const next = toState(b);
  const span = b.t - a.t;
  const rawU = span <= 0 ? 1 : clamp01((t - a.t) / span);
  const segEase = b.ease ? EASE[b.ease] : ease;
  const u = clamp01(segEase(rawU));

  const state: CameraState = {
    focus: u >= 0.5 ? next.focus : prev.focus,
    scale: lerp(prev.scale, next.scale, u),
    rotX: lerp(prev.rotX, next.rotX, u),
    rotY: lerp(prev.rotY, next.rotY, u),
    x: lerp(prev.x, next.x, u),
    y: lerp(prev.y, next.y, u),
  };

  return { prev, next, u, state };
}

/**
 * Evaluates camera state at time `t` across keyframes.
 */
export function cameraAt(
  keys: CameraKey[],
  t: number,
  ease: (u: number) => number = EASE.keynote,
): CameraState {
  return cameraSegmentAt(keys, t, ease).state;
}

/**
 * Maximum scale keeping source pixels >= output pixels at `outW` (e.g. 2560px master).
 */
export function maxCrispScale(
  sourceW: number,
  outW: number,
  windowFrac: number,
): number {
  if (!Number.isFinite(sourceW) || !Number.isFinite(outW) || !Number.isFinite(windowFrac)) {
    return 1;
  }
  if (sourceW <= 0 || outW <= 0 || windowFrac <= 0) {
    return 1;
  }
  return sourceW / (outW * windowFrac);
}

/**
 * Clamps camera scale so rendered UI never upscales past native crisp resolution.
 */
export function clampScale(scale: number, max: number): number {
  if (!Number.isFinite(scale) || !Number.isFinite(max)) return 1;
  return Math.max(0, Math.min(scale, Math.max(0, max)));
}
