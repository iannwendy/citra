import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  type CaptureDims,
  croppedSize,
  projectWindowQuad,
  quadCoversFrame,
  quadInsideFrame,
  resolveCamera,
  K,
} from '../v4/framing.ts';
import {
  ALL_PLANS,
  FIX_CROP,
  MAX_TILT_DEG,
  MONTAGE_PLANS,
  PLANS,
  UI_MAX_UPSCALE,
  type ShotPlan,
} from '../v4/cameraPlan.ts';
import { MONTAGE } from '../v4/cues.ts';

const v4Dir = path.resolve(import.meta.dirname, '..', 'v4');
const captures = JSON.parse(fs.readFileSync(path.join(v4Dir, 'captures.json'), 'utf8')) as Record<
  string,
  CaptureDims
>;
const timeline = JSON.parse(fs.readFileSync(path.join(v4Dir, 'timeline.v4.json'), 'utf8')) as {
  shots: Array<{ id: number; start: number; end: number }>;
};

/** Same widthFrac rule as shotKit.UiWindow: layout width = cropped capture width. */
function camAt(plan: ShotPlan, t: number) {
  const dims = captures[plan.capture];
  const { w } = croppedSize(dims, plan.crop);
  return resolveCamera({
    keys: plan.keys,
    t,
    dims,
    crop: plan.crop,
    widthFrac: w / 1920,
    maxUpscale: UI_MAX_UPSCALE,
  });
}

test('projection helper: an unrotated window exactly the frame size covers it; a smaller one does not', () => {
  const dims = { width: 1920, height: 1080 };
  const fit = resolveCamera({ keys: [K(0, 960, 540, 1)], t: 0, dims, widthFrac: 1, maxUpscale: 2 });
  const quad = projectWindowQuad(fit);
  assert.deepEqual(quad.map((p) => [Math.round(p.x), Math.round(p.y)]), [
    [0, 0],
    [1920, 0],
    [1920, 1080],
    [0, 1080],
  ]);
  assert.ok(quadCoversFrame(quad));
  const small = resolveCamera({ keys: [K(0, 960, 540, 0.9)], t: 0, dims, widthFrac: 1, maxUpscale: 2 });
  assert.ok(!quadCoversFrame(projectWindowQuad(small)));
  assert.ok(quadInsideFrame(projectWindowQuad(small)));
  // tilt shrinks the receding edge: a just-fitting window no longer covers
  const tilted = resolveCamera({ keys: [K(0, 960, 540, 1, { rotY: 10 })], t: 0, dims, widthFrac: 1, maxUpscale: 2 });
  assert.ok(!quadCoversFrame(projectWindowQuad(tilted)));
});

test('every UI camera key keeps 3D tilt within the spec cap (≤ 12°)', () => {
  for (const plan of ALL_PLANS) {
    for (const key of plan.keys) {
      assert.ok(Math.abs(key.rotX ?? 0) <= MAX_TILT_DEG, `${plan.name} rotX ${key.rotX} at ${key.t}`);
      assert.ok(Math.abs(key.rotY ?? 0) <= MAX_TILT_DEG, `${plan.name} rotY ${key.rotY} at ${key.t}`);
    }
  }
});

test('macro framing never shows a window edge or empty stage (sampled at 120 fps)', () => {
  for (const plan of ALL_PLANS) {
    const keys = [...plan.keys].sort((a, b) => a.t - b.t);
    for (let t = keys[0].t; t <= keys[keys.length - 1].t + 1e-9; t += 1 / 120) {
      let i = 0;
      while (i < keys.length - 2 && t > keys[i + 1].t) i++;
      const prev = keys[i];
      const next = keys[Math.min(i + 1, keys.length - 1)];
      const atPrev = Math.abs(t - prev.t) < 1e-9;
      const macro = atPrev ? prev.kind === 'macro' : prev.kind === 'macro' && next.kind === 'macro';
      if (!macro) continue;
      const quad = projectWindowQuad(camAt(plan, t));
      assert.ok(
        quadCoversFrame(quad),
        `${plan.name} uncovered at t=${t.toFixed(3)}: ${quad.map((p) => `${p.x.toFixed(0)},${p.y.toFixed(0)}`).join(' ')}`,
      );
    }
  }
});

test('wide establishing keys show the whole window inside the frame', () => {
  for (const plan of ALL_PLANS) {
    for (const key of plan.keys.filter((k) => k.kind === 'wide')) {
      assert.ok(quadInsideFrame(projectWindowQuad(camAt(plan, key.t))), `${plan.name} wide at ${key.t}`);
    }
  }
});

test('plans sit inside their timeline shots; montage plans follow cues.MONTAGE', () => {
  for (const plan of Object.values(PLANS)) {
    const shot = timeline.shots.find((s) => s.id === plan.shot)!;
    assert.ok(plan.start >= shot.start - 0.002 && plan.end <= shot.end + 0.002, plan.name);
    for (const key of plan.keys) assert.ok(key.t >= plan.start - 1e-6 && key.t <= plan.end + 1e-6, plan.name);
  }
  assert.deepEqual(
    MONTAGE_PLANS.map((p) => p.capture),
    MONTAGE.map((c) => c.capture),
  );
});

test('Fix & Format crop stays inside the dialog (no dark backdrop strip)', () => {
  const fix = captures.fixFormat;
  const modal = fix.focus!.modal;
  assert.ok((FIX_CROP.left ?? 0) >= modal.x);
  assert.ok((FIX_CROP.top ?? 0) >= modal.y);
  assert.ok(fix.width - (FIX_CROP.right ?? 0) <= modal.x + modal.w);
  assert.ok(fix.height - (FIX_CROP.bottom ?? 0) <= modal.y + modal.h);
});
