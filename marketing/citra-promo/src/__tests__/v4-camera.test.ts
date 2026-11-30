import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  type CameraKey,
  cameraAt,
  clampScale,
  maxCrispScale,
} from '../v4/camera.ts';

const SAMPLE_KEYS: CameraKey[] = [
  { t: 1.0, focus: 'full', scale: 1.0, rotX: 0, rotY: 8, x: 0, y: 0 },
  { t: 3.0, focus: 'verdictBadge', scale: 1.4, rotX: 4, rotY: 0, x: -40, y: 20 },
];

test('cameraAt returns first key before start and last key after end with defaults', () => {
  const before = cameraAt(SAMPLE_KEYS, 0.2);
  assert.deepEqual(before, {
    focus: 'full',
    scale: 1.0,
    rotX: 0,
    rotY: 8,
    x: 0,
    y: 0,
  });

  const atStart = cameraAt(SAMPLE_KEYS, 1.0);
  assert.deepEqual(atStart, before);

  const after = cameraAt(SAMPLE_KEYS, 5.0);
  assert.deepEqual(after, {
    focus: 'verdictBadge',
    scale: 1.4,
    rotX: 4,
    rotY: 0,
    x: -40,
    y: 20,
  });

  const sparseKeys: CameraKey[] = [
    { t: 0, focus: 'full', scale: 1 },
    { t: 2, focus: 'ref23', scale: 1.3 },
  ];
  assert.deepEqual(cameraAt(sparseKeys, -1), {
    focus: 'full',
    scale: 1,
    rotX: 0,
    rotY: 0,
    x: 0,
    y: 0,
  });
});

test('cameraAt interpolates monotonically between keyframes', () => {
  let prev = cameraAt(SAMPLE_KEYS, 1.0);
  for (let i = 1; i <= 40; i++) {
    const t = 1.0 + (2.0 * i) / 40;
    const curr = cameraAt(SAMPLE_KEYS, t);
    assert.ok(curr.scale >= prev.scale - 1e-9, `scale non-monotonic at t=${t}`);
    assert.ok(curr.rotX >= prev.rotX - 1e-9, `rotX non-monotonic at t=${t}`);
    assert.ok(curr.rotY <= prev.rotY + 1e-9, `rotY non-monotonic at t=${t}`);
    assert.ok(curr.x <= prev.x + 1e-9, `x non-monotonic at t=${t}`);
    assert.ok(curr.y >= prev.y - 1e-9, `y non-monotonic at t=${t}`);
    prev = curr;
  }

  const midLinear = cameraAt(SAMPLE_KEYS, 2.0, (u) => u);
  assert.ok(Math.abs(midLinear.scale - 1.2) < 1e-9);
  assert.ok(Math.abs(midLinear.rotX - 2.0) < 1e-9);
  assert.ok(Math.abs(midLinear.rotY - 4.0) < 1e-9);
  assert.ok(Math.abs(midLinear.x - -20) < 1e-9);
  assert.ok(Math.abs(midLinear.y - 10) < 1e-9);
});

test('maxCrispScale(2880, 2560, 0.8) ~= 1.406 and clampScale never exceeds max', () => {
  const max = maxCrispScale(2880, 2560, 0.8);
  assert.ok(Math.abs(max - 1.40625) < 1e-6, `expected 1.40625, got ${max}`);
  assert.ok(Math.abs(max - 1.406) < 0.001);

  assert.equal(clampScale(1.0, max), 1.0);
  assert.equal(clampScale(max, max), max);
  assert.equal(clampScale(2.5, max), max);
  assert.ok(clampScale(1.9, max) <= max);

  const fwPath = path.resolve(import.meta.dirname, '..', 'v4', 'primitives', 'FloatingWindow.tsx');
  const fwSrc = fs.readFileSync(fwPath, 'utf8');
  assert.ok(fwSrc.includes('clampScale'), 'FloatingWindow.tsx must export and use clampScale');
  assert.ok(fwSrc.includes('2560'), 'FloatingWindow.tsx must clamp against 2560px master output width');
});
