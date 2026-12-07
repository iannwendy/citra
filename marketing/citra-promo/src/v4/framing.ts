/**
 * Pure camera/framing math shared by FloatingWindow (rendering) and the tests (coverage oracle).
 * Mirrors the FloatingWindow transform exactly:
 *   translate3d(x, y, 0) scale(s) rotateX(rx) rotateY(ry) translate3d(-dx, -dy, 0)
 * with transform-origin at the window centre (= stage centre) and `perspective` on the stage.
 */
import {
  type CameraKey,
  type EaseName,
  EASE,
  cameraSegmentAt,
  clampScale,
  lerp,
  maxCrispScale,
} from './camera.ts';

export type CropInsets = { top?: number; right?: number; bottom?: number; left?: number };
export type FocusRect = { x: number; y: number; w: number; h: number };
export type CaptureDims = { width: number; height: number; focus?: Record<string, FocusRect> };

export type ResolvedCamera = {
  winW: number;
  winH: number;
  dx: number;
  dy: number;
  scale: number;
  rotX: number;
  rotY: number;
  x: number;
  y: number;
};

export type KOpts = { ox?: number; oy?: number; rotX?: number; rotY?: number; ease?: EaseName };

/**
 * Camera key in source-pixel terms: point (sx, sy) of the full capture lands at screen
 * centre + (ox, oy), magnified `mag` comp px per source px (when widthFrac = croppedW / 1920).
 */
export const K = (t: number, sx: number, sy: number, mag: number, o: KOpts = {}): CameraKey => ({
  t,
  focus: `@${Math.round(sx)},${Math.round(sy)}`,
  scale: mag,
  x: o.ox ?? 0,
  y: o.oy ?? 0,
  rotX: o.rotX ?? 0,
  rotY: o.rotY ?? 0,
  ease: o.ease,
});

export function croppedSize(dims: CaptureDims, crop?: CropInsets): { w: number; h: number } {
  return {
    w: Math.max(1, dims.width - (crop?.left ?? 0) - (crop?.right ?? 0)),
    h: Math.max(1, dims.height - (crop?.top ?? 0) - (crop?.bottom ?? 0)),
  };
}

export function resolveCamera(opts: {
  keys: CameraKey[];
  t: number;
  dims: CaptureDims;
  crop?: CropInsets;
  widthFrac: number;
  maxUpscale?: number;
  stageW?: number;
  ease?: (u: number) => number;
}): ResolvedCamera {
  const { keys, t, dims, crop, widthFrac, maxUpscale = 1, stageW = 1920 } = opts;
  const cropLeft = crop?.left ?? 0;
  const cropTop = crop?.top ?? 0;
  const { w: croppedW, h: croppedH } = croppedSize(dims, crop);
  const winW = stageW * widthFrac;
  const winH = winW * (croppedH / croppedW);

  const norm = (focusName: string): { nx: number; ny: number } => {
    // `@x,y` = an explicit point in full-capture source pixels (for thirds-line framing).
    if (focusName.startsWith('@')) {
      const [px, py] = focusName.slice(1).split(',').map(Number);
      if (Number.isFinite(px) && Number.isFinite(py)) {
        return { nx: (px - cropLeft) / croppedW, ny: (py - cropTop) / croppedH };
      }
    }
    const rect = dims.focus?.[focusName];
    if (focusName === 'full' || !rect) return { nx: 0.5, ny: 0.5 };
    return {
      nx: (rect.x + rect.w / 2 - cropLeft) / croppedW,
      ny: (rect.y + rect.h / 2 - cropTop) / croppedH,
    };
  };

  const seg = cameraSegmentAt(keys, t, opts.ease ?? EASE.keynote);
  const a = norm(seg.prev.focus);
  const b = norm(seg.next.focus);
  const dx = (lerp(a.nx, b.nx, seg.u) - 0.5) * winW;
  const dy = (lerp(a.ny, b.ny, seg.u) - 0.5) * winH;
  // Enforce source px >= output px at the 2560px master width (× allowed upscale).
  const crispMax = maxCrispScale(croppedW, 2560, widthFrac) * Math.max(1, maxUpscale);
  return {
    winW,
    winH,
    dx,
    dy,
    scale: clampScale(seg.state.scale, crispMax),
    rotX: seg.state.rotX,
    rotY: seg.state.rotY,
    x: seg.state.x,
    y: seg.state.y,
  };
}

export type Pt = { x: number; y: number };

/** Projects the window's four corners to screen space (TL, TR, BR, BL). */
export function projectWindowQuad(
  cam: ResolvedCamera,
  stageW = 1920,
  stageH = 1080,
  perspective = 1800,
): Pt[] {
  const rx = (cam.rotX * Math.PI) / 180;
  const ry = (cam.rotY * Math.PI) / 180;
  const corners: Pt[] = [
    { x: -cam.winW / 2, y: -cam.winH / 2 },
    { x: cam.winW / 2, y: -cam.winH / 2 },
    { x: cam.winW / 2, y: cam.winH / 2 },
    { x: -cam.winW / 2, y: cam.winH / 2 },
  ];
  return corners.map((c) => {
    const qx = c.x - cam.dx;
    const qy = c.y - cam.dy;
    // rotateY first (rightmost in the matrix product), then rotateX
    const x1 = qx * Math.cos(ry);
    const z1 = -qx * Math.sin(ry);
    const y2 = qy * Math.cos(rx) - z1 * Math.sin(rx);
    const z2 = qy * Math.sin(rx) + z1 * Math.cos(rx);
    // scale() is 2D: x/y only
    const X = cam.x + cam.scale * x1;
    const Y = cam.y + cam.scale * y2;
    const k = perspective / (perspective - z2);
    return { x: stageW / 2 + X * k, y: stageH / 2 + Y * k };
  });
}

const cross = (o: Pt, a: Pt, b: Pt) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);

function insideConvex(quad: Pt[], p: Pt): boolean {
  let sign = 0;
  for (let i = 0; i < quad.length; i++) {
    const c = cross(quad[i], quad[(i + 1) % quad.length], p);
    if (Math.abs(c) < 1e-9) continue;
    const s = Math.sign(c);
    if (sign === 0) sign = s;
    else if (s !== sign) return false;
  }
  return true;
}

/** True when the projected window covers the whole frame (no visible edge / empty stage). */
export function quadCoversFrame(quad: Pt[], w = 1920, h = 1080): boolean {
  return [
    { x: 0, y: 0 },
    { x: w, y: 0 },
    { x: w, y: h },
    { x: 0, y: h },
  ].every((p) => insideConvex(quad, p));
}

/** True when the whole projected window is inside the frame (establishing wide). */
export function quadInsideFrame(quad: Pt[], w = 1920, h = 1080): boolean {
  return quad.every((p) => p.x >= 0 && p.x <= w && p.y >= 0 && p.y <= h);
}
