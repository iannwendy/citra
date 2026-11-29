/**
 * Deterministic 120fps editorial motion primitives for CITRA v3.2.
 * Pure TypeScript with zero Remotion/DOM runtime side effects so `node --test` executes in <50ms.
 */

export const DEFAULT_FPS = 120;

export const sec = (seconds: number, fps: number = DEFAULT_FPS): number =>
  Math.round(seconds * fps);

export const clamp = (x: number, lo: number, hi: number): number =>
  Math.max(lo, Math.min(hi, x));

export const clamp01 = (x: number): number => clamp(x, 0, 1);

export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;

export const CURVES = {
  land: [0.16, 1, 0.3, 1],
  heavy: [0.22, 1, 0.36, 1],
  whip: [0.76, 0, 0.24, 1],
  leave: [0.55, 0, 1, 0.45],
  snap: [0.08, 0.96, 0.2, 1],
} as const satisfies Record<string, readonly [number, number, number, number]>;

export type CurveRole = keyof typeof CURVES;

/**
 * Evaluates a CSS-style cubic-bezier(x1, y1, x2, y2) curve at normalized time `u`.
 * Uses Newton-Raphson with bracketed bisection fallback to converge within 1e-7.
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
    if (next <= lo || next >= hi) {
      s = 0.5 * (lo + hi);
    } else {
      s = next;
    }
  }

  for (let i = 0; i < 24 && hi - lo > 1e-7; i++) {
    const mid = 0.5 * (lo + hi);
    if (sampleX(mid) < u) lo = mid;
    else hi = mid;
    s = mid;
  }

  return clamp01(sampleY(s));
}

export function easeRole(role: CurveRole, u: number): number {
  const [x1, y1, x2, y2] = CURVES[role];
  return cubicBezier(x1, y1, x2, y2, u);
}

/**
 * Scales move duration (seconds) naturally to pixel travel distance and visual weight:
 * `0.7` chip, `1.0` panel, `1.35` full stage.
 */
export function dur(px: number, weight: 0.7 | 1.0 | 1.35 = 1.0): number {
  const dist = Math.max(0, Math.abs(px));
  const baseSec = 0.18 + 0.022 * Math.sqrt(dist);
  return clamp(baseSec * weight, 0.16, 1.25);
}

const REACT_BASE_FRAMES = [0, 4, 9, 15, 22, 30] as const;

/**
 * Uneven reactive cascade offset in seconds: `[0, 4, 9, 15, 22, 30] / 30` for indices 0..5,
 * extending smoothly with accelerating gaps (+9, +10, ...) beyond index 5.
 */
export function reactSec(index: number): number {
  if (index <= 0) return 0;
  if (index < REACT_BASE_FRAMES.length) {
    return REACT_BASE_FRAMES[index] / 30;
  }
  const frames = 3 * index + (index * (index + 1)) / 2;
  return frames / 30;
}

export function progress(
  t: number,
  start: number,
  duration: number,
  role: CurveRole = 'land',
): number {
  if (duration <= 0) return t >= start ? 1 : 0;
  const u = clamp01((t - start) / duration);
  return easeRole(role, u);
}

export type Point2D = { x: number; y: number };

/**
 * Evaluates a quadratic Bezier cursor trajectory and subtle horizontal velocity lean (`±5°`),
 * settling upright to `0°` at rest (`u = 0` and `u = 1`).
 */
export function quadBezier2D(
  p0: Point2D,
  p1: Point2D,
  p2: Point2D,
  u: number,
): { x: number; y: number; angleDeg: number } {
  const t = clamp01(u);
  const inv = 1 - t;
  const x = inv * inv * p0.x + 2 * inv * t * p1.x + t * t * p2.x;
  const y = inv * inv * p0.y + 2 * inv * t * p1.y + t * t * p2.y;

  const dx = 2 * inv * (p1.x - p0.x) + 2 * t * (p2.x - p1.x);
  const dy = 2 * inv * (p1.y - p0.y) + 2 * t * (p2.y - p1.y);
  const speed = Math.hypot(dx, dy);
  const rawLean = speed > 1e-6 ? (dx / speed) * 5 : 0;
  const angleDeg = clamp(rawLean * Math.sin(Math.PI * t), -5, 5);

  return { x, y, angleDeg };
}

const CLICK_WINDOW_SEC = 0.18;
const CURSOR_DOWN_SEC = 0.025;
const CURSOR_HOLD_END_SEC = 2 / 30; // 2f @ 30fps equiv = 8f @ 120fps
const CURSOR_RELEASE_END_SEC = 0.15;
const TARGET_DELAY_SEC = 1 / 30; // 1f @ 30fps lag before target depresses
const TARGET_DOWN_END_SEC = TARGET_DELAY_SEC + 0.025;
const TARGET_HOLD_END_SEC = TARGET_DELAY_SEC + 0.062;

/**
 * Computes physical cursor click squash (`<= 0.84`) and 1-frame-delayed target depress (`<= 0.96`).
 */
export function cursorPressScale(
  t: number,
  clickTimes: readonly number[],
): { cursorScale: number; targetScale: number; pressedIdx: number } {
  let pressedIdx = -1;
  let activeDt = 0;

  for (let i = 0; i < clickTimes.length; i++) {
    const dt = t - clickTimes[i];
    if (dt >= 0 && dt < CLICK_WINDOW_SEC) {
      pressedIdx = i;
      activeDt = dt;
    }
  }

  if (pressedIdx === -1) {
    return { cursorScale: 1, targetScale: 1, pressedIdx: -1 };
  }

  let cursorScale = 1;
  if (activeDt < CURSOR_DOWN_SEC) {
    cursorScale = lerp(1, 0.84, easeRole('snap', activeDt / CURSOR_DOWN_SEC));
  } else if (activeDt < CURSOR_HOLD_END_SEC) {
    cursorScale = 0.84;
  } else if (activeDt < CURSOR_RELEASE_END_SEC) {
    cursorScale = lerp(
      0.84,
      1,
      easeRole('land', (activeDt - CURSOR_HOLD_END_SEC) / (CURSOR_RELEASE_END_SEC - CURSOR_HOLD_END_SEC)),
    );
  }

  let targetScale = 1;
  if (activeDt >= TARGET_DELAY_SEC) {
    if (activeDt < TARGET_DOWN_END_SEC) {
      targetScale = lerp(
        1,
        0.96,
        easeRole('snap', (activeDt - TARGET_DELAY_SEC) / (TARGET_DOWN_END_SEC - TARGET_DELAY_SEC)),
      );
    } else if (activeDt < TARGET_HOLD_END_SEC) {
      targetScale = 0.96;
    } else {
      targetScale = lerp(
        0.96,
        1,
        easeRole('land', (activeDt - TARGET_HOLD_END_SEC) / (CLICK_WINDOW_SEC - TARGET_HOLD_END_SEC)),
      );
    }
  }

  return { cursorScale, targetScale, pressedIdx };
}

export type Rect = { x: number; y: number; w: number; h: number };

export function morphRect(from: Rect, to: Rect, u: number): Rect {
  const t = clamp01(u);
  return {
    x: lerp(from.x, to.x, t),
    y: lerp(from.y, to.y, t),
    w: lerp(from.w, to.w, t),
    h: lerp(from.h, to.h, t),
  };
}

const VIETNAMESE_DIACRITIC_RE =
  /[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵÁÀẢÃẠẤẦẨẪẬẮẰẲẴẶÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ\u0300-\u036f]/u;

/**
 * Verifies display copy rendered in `Sentient` (`F.display`) contains zero Vietnamese
 * diacritics that would trigger mid-word glyph fallback.
 */
export function isSentientSafe(text: string): boolean {
  return !VIETNAMESE_DIACRITIC_RE.test(text);
}

export function assertSentientSafe(text: string): void {
  if (!isSentientSafe(text)) {
    throw new Error(
      `Sentient font safety violation: "${text}" contains unsupported diacritics; use F.sans or F.serif instead.`,
    );
  }
}

/**
 * Quantizes normalized progress `[0, 1]` onto a discrete step clock (e.g. `12` fps for ink strokes)
 * while clamping outputs cleanly inside `[0, 1]`.
 */
export function quantizeClock(progress: number, hz = 12): number {
  if (!Number.isFinite(progress) || progress <= 0) return 0;
  if (progress >= 1) return 1;
  if (!Number.isFinite(hz) || hz <= 0) return clamp01(progress);
  return clamp01(Math.floor(progress * hz + 1e-9) / hz);
}

export type OdometerToken =
  | { kind: 'digit'; char: string; value: number }
  | { kind: 'static'; char: string };

/**
 * Splits numeric readout strings (e.g. `'99.96%'`, `'120,000'`) into fixed-width scrolling
 * digit slots and stationary punctuation tokens so decimals, commas, and units never jitter.
 */
export function parseOdometerTokens(value: string): OdometerToken[] {
  return Array.from(value).map((char) => {
    if (char >= '0' && char <= '9') {
      return { kind: 'digit', char, value: char.charCodeAt(0) - 48 };
    }
    return { kind: 'static', char };
  });
}
