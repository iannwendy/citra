import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  type CaptureDims,
  K,
  MACRO_SUBJECT_PAD_PX,
  WIDE_MIN_MARGIN_FRAC,
  croppedSize,
  projectSubjectQuad,
  projectWindowQuad,
  quadCoversFrame,
  quadInsideFrame,
  quadInsideMargins,
  resolveCamera,
  wideMarginsOk,
} from '../v4/framing.ts';
import {
  ALL_PLANS,
  FIX_CROP,
  MACRO_DOF_BLUR_PX,
  MAX_TILT_DEG,
  MONTAGE_PLANS,
  PLANS,
  type ShotPlan,
  UI_MAX_UPSCALE,
  dofForPlan,
} from '../v4/cameraPlan.ts';
import { MONTAGE } from '../v4/cues.ts';

const v4Dir = path.resolve(import.meta.dirname, '..', 'v4');
const captures = JSON.parse(fs.readFileSync(path.join(v4Dir, 'captures.json'), 'utf8')) as Record<
  string,
  CaptureDims
>;
const timeline = JSON.parse(fs.readFileSync(path.join(v4Dir, 'timeline.v4.json'), 'utf8')) as {
  shots: Array<{ id: number; start: number; end: number; capture?: string }>;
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
    maxUpscale: plan.maxUpscale ?? UI_MAX_UPSCALE,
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
  const small = resolveCamera({ keys: [K(0, 960, 540, 0.85)], t: 0, dims, widthFrac: 1, maxUpscale: 2 });
  assert.ok(!quadCoversFrame(projectWindowQuad(small)));
  assert.ok(quadInsideFrame(projectWindowQuad(small)));
  assert.ok(wideMarginsOk(projectWindowQuad(small)));
  // tilt shrinks the receding edge: a just-fitting window no longer covers
  const tilted = resolveCamera({ keys: [K(0, 960, 540, 1, { rotY: 10 })], t: 0, dims, widthFrac: 1, maxUpscale: 2 });
  assert.ok(!quadCoversFrame(projectWindowQuad(tilted)));
});

test('every UI camera key keeps 3D tilt within the spec cap (<= 12 deg)', () => {
  for (const plan of ALL_PLANS) {
    for (const key of plan.keys) {
      assert.ok(Math.abs(key.rotX ?? 0) <= MAX_TILT_DEG, `${plan.name} rotX ${key.rotX} at ${key.t}`);
      assert.ok(Math.abs(key.rotY ?? 0) <= MAX_TILT_DEG, `${plan.name} rotY ${key.rotY} at ${key.t}`);
    }
  }
});

test('R-A macro framing: covers full frame, subject sits >= 48px inside frame, periphery defocused >= 6px (120 fps)', () => {
  assert.ok(MACRO_DOF_BLUR_PX >= 6, 'DoF peripheral blur must be >= 6px');
  for (const plan of ALL_PLANS) {
    const dims = captures[plan.capture];
    const keys = [...plan.keys].sort((a, b) => a.t - b.t);
    for (const key of keys) {
      if (key.kind === 'macro') {
        assert.ok(key.subject, `${plan.name} macro key at ${key.t} must declare a subject rect`);
      }
    }
    for (let t = keys[0].t; t <= keys[keys.length - 1].t + 1e-9; t += 1 / 120) {
      let i = 0;
      while (i < keys.length - 2 && t > keys[i + 1].t) i++;
      const prev = keys[i];
      const next = keys[Math.min(i + 1, keys.length - 1)];
      const atPrev = Math.abs(t - prev.t) < 1e-9;
      const macro = atPrev ? prev.kind === 'macro' : prev.kind === 'macro' && next.kind === 'macro';
      if (!macro) continue;

      const cam = camAt(plan, t);
      const winQuad = projectWindowQuad(cam);
      assert.ok(
        quadCoversFrame(winQuad),
        `${plan.name} uncovered at t=${t.toFixed(3)}: ${winQuad.map((p) => `${p.x.toFixed(0)},${p.y.toFixed(0)}`).join(' ')}`,
      );

      // Verify subject rect padding (>= 48px) when holding/tracking a macro subject
      const dof = dofForPlan(plan, t);
      assert.ok(dof && dof.blurPx >= 6 && dof.amount >= 0.99, `${plan.name} missing DoF at t=${t.toFixed(3)}`);
      const subjQuad = projectSubjectQuad(cam, dof.subject, dims, plan.crop);
      assert.ok(
        quadInsideMargins(subjQuad, 1920, 1080, MACRO_SUBJECT_PAD_PX, MACRO_SUBJECT_PAD_PX),
        `${plan.name} subject lacks ${MACRO_SUBJECT_PAD_PX}px padding at t=${t.toFixed(3)}: ${subjQuad
          .map((p) => `${p.x.toFixed(0)},${p.y.toFixed(0)}`)
          .join(' ')}`,
      );
    }
  }
});

test('R-A wide establishing keys show the whole window inside >= 6% margins on every side', () => {
  for (const plan of ALL_PLANS) {
    const keys = [...plan.keys].sort((a, b) => a.t - b.t);
    for (let t = keys[0].t; t <= keys[keys.length - 1].t + 1e-9; t += 1 / 120) {
      let i = 0;
      while (i < keys.length - 2 && t > keys[i + 1].t) i++;
      const prev = keys[i];
      const next = keys[Math.min(i + 1, keys.length - 1)];
      const atPrev = Math.abs(t - prev.t) < 1e-9;
      const wide = atPrev ? prev.kind === 'wide' : prev.kind === 'wide' && next.kind === 'wide';
      if (!wide) continue;
      const quad = projectWindowQuad(camAt(plan, t));
      assert.ok(
        wideMarginsOk(quad, 1920, 1080, WIDE_MIN_MARGIN_FRAC),
        `${plan.name} wide violates >= 6% margins at t=${t.toFixed(3)}: ${quad
          .map((p) => `${p.x.toFixed(0)},${p.y.toFixed(0)}`)
          .join(' ')}`,
      );
    }
  }
});

test('plans sit inside their timeline shots; montage uses only already-introduced captures', () => {
  const introduced = new Set(
    timeline.shots
      .filter((s) => s.id < 17 && s.capture)
      .map((s) => s.capture as string)
      .concat(['reportOverview', 'reportIssues']), // Shot 9 sequences
  );
  for (const plan of Object.values(PLANS)) {
    const shot = timeline.shots.find((s) => s.id === plan.shot)!;
    assert.ok(plan.start >= shot.start - 0.002 && plan.end <= shot.end + 0.002, plan.name);
    for (const key of plan.keys) assert.ok(key.t >= plan.start - 1e-6 && key.t <= plan.end + 1e-6, plan.name);
  }
  assert.deepEqual(
    MONTAGE_PLANS.map((p) => p.capture),
    MONTAGE.map((c) => c.capture),
  );
  for (const cut of MONTAGE) {
    assert.ok(introduced.has(cut.capture), `Montage capture "${cut.capture}" was not introduced before Shot 17`);
  }
});

test('Fix & Format crop stays inside the dialog (no dark backdrop strip)', () => {
  const fix = captures.fixFormat;
  const modal = fix.focus!.modal;
  assert.ok((FIX_CROP.left ?? 0) >= modal.x);
  assert.ok((FIX_CROP.top ?? 0) >= modal.y);
  assert.ok(fix.width - (FIX_CROP.right ?? 0) <= modal.x + modal.w);
  assert.ok(fix.height - (FIX_CROP.bottom ?? 0) <= modal.y + modal.h);
});
