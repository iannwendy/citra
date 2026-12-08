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

export const WIDE_MIN_MARGIN_FRAC = 0.06;
export const MACRO_SUBJECT_PAD_PX = 48;

export type Pt = { x: number; y: number };

function projectLocalRect(
  cam: ResolvedCamera,
  localRect: { left: number; top: number; right: number; bottom: number },
  stageW = 1920,
  stageH = 1080,
  perspective = 1800,
): Pt[] {
  const rx = (cam.rotX * Math.PI) / 180;
  const ry = (cam.rotY * Math.PI) / 180;
  const corners: Pt[] = [
    { x: localRect.left, y: localRect.top },
    { x: localRect.right, y: localRect.top },
    { x: localRect.right, y: localRect.bottom },
    { x: localRect.left, y: localRect.bottom },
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

/** Projects the window's four corners to screen space (TL, TR, BR, BL). */
export function projectWindowQuad(
  cam: ResolvedCamera,
  stageW = 1920,
  stageH = 1080,
  perspective = 1800,
): Pt[] {
  return projectLocalRect(
    cam,
    { left: -cam.winW / 2, top: -cam.winH / 2, right: cam.winW / 2, bottom: cam.winH / 2 },
    stageW,
    stageH,
    perspective,
  );
}

/** Projects a source-pixel focus subject rect to 1920×1080 screen corners (TL, TR, BR, BL). */
export function projectSubjectQuad(
  cam: ResolvedCamera,
  subject: FocusRect,
  dims: CaptureDims,
  crop?: CropInsets,
  stageW = 1920,
  stageH = 1080,
  perspective = 1800,
): Pt[] {
  const { w: croppedW } = croppedSize(dims, crop);
  const pxRatio = cam.winW / croppedW;
  const cropLeft = crop?.left ?? 0;
  const cropTop = crop?.top ?? 0;
  const left = (subject.x - cropLeft) * pxRatio - cam.winW / 2;
  const top = (subject.y - cropTop) * pxRatio - cam.winH / 2;
  return projectLocalRect(
    cam,
    {
      left,
      top,
      right: left + subject.w * pxRatio,
      bottom: top + subject.h * pxRatio,
    },
    stageW,
    stageH,
    perspective,
  );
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

/** True when all corners sit inside [padX, w - padX] × [padY, h - padY]. */
export function quadInsideMargins(
  quad: Pt[],
  w = 1920,
  h = 1080,
  padX = 0,
  padY = padX,
): boolean {
  return quad.every(
    (p) =>
      p.x >= padX - 1e-6 &&
      p.x <= w - padX + 1e-6 &&
      p.y >= padY - 1e-6 &&
      p.y <= h - padY + 1e-6,
  );
}

/** True when the whole projected window is inside the frame (establishing wide). */
export function quadInsideFrame(quad: Pt[], w = 1920, h = 1080): boolean {
  return quadInsideMargins(quad, w, h, 0, 0);
}

/** True when a Wide establishing frame leaves at least `frac` (default 6%) margin on every side. */
export function wideMarginsOk(
  quad: Pt[],
  w = 1920,
  h = 1080,
  frac = WIDE_MIN_MARGIN_FRAC,
): boolean {
  return quadInsideMargins(quad, w, h, w * frac, h * frac);
}
