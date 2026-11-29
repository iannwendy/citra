import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  CURVES,
  cubicBezier,
  easeRole,
  dur,
  reactSec,
  progress,
  quadBezier2D,
  cursorPressScale,
  morphRect,
  isSentientSafe,
  assertSentientSafe,
  quantizeClock,
  parseOdometerTokens,
  sec,
  clamp,
  clamp01,
  lerp,
  type CurveRole,
} from '../components/motionKit.ts';

const timelinePath = path.resolve(import.meta.dirname, '..', 'timeline.json');
const timeline = JSON.parse(fs.readFileSync(timelinePath, 'utf8'));

test('timeline.json enforces 90s at 120fps, all 22 Spec §4 beats contiguous 0..90 with <= 5.5s ceiling, variance >= 2.5, and <= 1.4s final hold', () => {
  assert.equal(timeline.fps, 120);
  assert.equal(timeline.durationSec, 90);
  assert.ok(Array.isArray(timeline.beats), 'timeline.beats must be an array');
  // Spec §4 enumerates 22 contiguous beats across Movements I–V (3 + 4 + 5 + 4 + 6 = 22)
  assert.equal(timeline.beats.length, 22);

  const expectedIds = [
    '1.1', '1.2', '1.3',
    '2.1', '2.2', '2.3', '2.4',
    '3.1', '3.2', '3.3', '3.4', '3.5',
    '4.1', '4.2', '4.3', '4.4',
    '5.1', '5.2', '5.3', '5.4', '5.5', '5.6',
  ];
  assert.deepEqual(
    timeline.beats.map((b: { id: string }) => b.id),
    expectedIds,
  );

  let cursor = 0;
  let minDur = Infinity;
  let maxDur = 0;
  for (const beat of timeline.beats) {
    assert.ok(Math.abs(beat.start - cursor) < 1e-9, `beat ${beat.id} expected start ${cursor}, got ${beat.start}`);
    const d = beat.end - beat.start;
    assert.ok(d > 0 && d <= 5.5, `beat ${beat.id} duration ${d}s violates (0, 5.5]s anti-fatigue ceiling`);
    assert.ok(typeof beat.movement === 'number' && beat.movement >= 1 && beat.movement <= 5);
    assert.ok(typeof beat.world === 'string' && beat.world.length > 0);
    minDur = Math.min(minDur, d);
    maxDur = Math.max(maxDur, d);
    cursor = beat.end;
  }

  assert.ok(Math.abs(cursor - 90) < 1e-9, `timeline must end at 90.0s, got ${cursor}`);
  assert.ok(maxDur / minDur >= 2.5, `shot-length variance ${maxDur / minDur} must be >= 2.5`);

  const finalBeat = timeline.beats[timeline.beats.length - 1];
  assert.equal(finalBeat.id, '5.6');
  assert.equal(finalBeat.end, 90);
  const hold = finalBeat.end - finalBeat.resolveAt;
  assert.ok(Math.abs(hold - 1.25) < 1e-6 && hold <= 1.4, `final beat hold must be 1.25s <= 1.4s, got ${hold}`);

  assert.deepEqual(timeline.foley, {
    redlineBreath: [3.2, 3.65],
    penStroke: 3.6,
    paperTurns: [6.8, 13.0, 25.6, 48.0, 63.5, 81.2],
    clicks: [11.2, 25.3, 34.8, 52.2],
    hallucinationBreath: [24.5, 25.0],
    hallucinationHit: 25.0,
    autoHealResolve: 60.2,
  });
});

test('motionKit primitives sec, clamp, clamp01, and lerp behave deterministically at 120fps', () => {
  assert.equal(sec(0), 0);
  assert.equal(sec(1), 120);
  assert.equal(sec(0.45), 54);
  assert.equal(sec(90), 10800);
  assert.equal(clamp(5, 0, 3), 3);
  assert.equal(clamp(-2, 0, 3), 0);
  assert.equal(clamp01(1.4), 1);
  assert.equal(clamp01(-0.2), 0);
  assert.equal(lerp(10, 20, 0.25), 12.5);
});

test('CURVES, cubicBezier, easeRole, and progress enforce exact endpoint clamping and monotonic easing', () => {
  const roles = Object.keys(CURVES) as CurveRole[];
  assert.deepEqual(roles.sort(), ['heavy', 'land', 'leave', 'snap', 'whip']);

  assert.ok(Math.abs(cubicBezier(0.25, 0.25, 0.75, 0.75, 0.5) - 0.5) < 1e-6);

  for (const role of roles) {
    assert.equal(easeRole(role, 0), 0, `${role}(0) must equal 0`);
    assert.equal(easeRole(role, 1), 1, `${role}(1) must equal 1`);
    assert.equal(easeRole(role, -0.5), 0, `${role}(-0.5) must clamp to 0`);
    assert.equal(easeRole(role, 1.5), 1, `${role}(1.5) must clamp to 1`);

    let prev = 0;
    for (let i = 1; i <= 100; i++) {
      const val = easeRole(role, i / 100);
      assert.ok(val >= prev - 1e-9 && val <= 1 + 1e-9, `${role} non-monotonic at ${i / 100}: ${val}`);
      prev = val;
    }
  }

  assert.equal(progress(2.0, 2.5, 0.8, 'land'), 0);
  assert.equal(progress(3.5, 2.5, 0.8, 'land'), 1);
  const mid = progress(2.9, 2.5, 0.8, 'land');
  assert.ok(mid > 0.5 && mid < 1, `land midpoint should decelerate past 0.5, got ${mid}`);
});

test('dur() scales with distance and visual weight, and reactSec() produces accelerating uneven gaps', () => {
  assert.ok(dur(400, 1.35) > dur(120, 0.7));
  assert.ok(dur(400, 1.0) > dur(120, 1.0));

  const expectedFrames = [0, 4, 9, 15, 22, 30];
  const values = expectedFrames.map((_, i) => reactSec(i));
  for (let i = 0; i < expectedFrames.length; i++) {
    assert.ok(
      Math.abs(values[i] - expectedFrames[i] / 30) < 1e-9,
      `reactSec(${i}) expected ${expectedFrames[i] / 30}, got ${values[i]}`,
    );
  }
  for (let i = 1; i < expectedFrames.length - 1; i++) {
    const prevGap = values[i] - values[i - 1];
    const nextGap = values[i + 1] - values[i];
    assert.ok(nextGap > prevGap, `reactSec gap must accelerate: ${prevGap} -> ${nextGap}`);
  }
});

test('quadBezier2D, morphRect, and cursorPressScale satisfy physical cursor and squash choreography', () => {
  const p0 = { x: 100, y: 200 };
  const p1 = { x: 400, y: 80 };
  const p2 = { x: 800, y: 240 };
  const startPt = quadBezier2D(p0, p1, p2, 0);
  const midPt = quadBezier2D(p0, p1, p2, 0.5);
  const endPt = quadBezier2D(p0, p1, p2, 1);

  assert.equal(startPt.x, 100);
  assert.equal(startPt.y, 200);
  assert.equal(endPt.x, 800);
  assert.equal(endPt.y, 240);
  assert.ok(midPt.x > 400 && midPt.y < 200);
  assert.ok(Math.abs(midPt.angleDeg) <= 5 && midPt.angleDeg > 0);

  const rect = morphRect({ x: 100, y: 200, w: 300, h: 120 }, { x: 500, y: 100, w: 700, h: 400 }, 0.5);
  assert.deepEqual(rect, { x: 300, y: 150, w: 500, h: 260 });

  const click = 11.2;
  const idleBefore = cursorPressScale(click - 0.1, [click]);
  assert.equal(idleBefore.cursorScale, 1);
  assert.equal(idleBefore.targetScale, 1);
  assert.equal(idleBefore.pressedIdx, -1);

  const atClickPlus30ms = cursorPressScale(click + 0.03, [click]);
  assert.ok(atClickPlus30ms.cursorScale <= 0.86, `expected cursorScale <= 0.86, got ${atClickPlus30ms.cursorScale}`);
  assert.equal(atClickPlus30ms.targetScale, 1, 'targetScale must lag cursor press by 1 frame (30fps equiv)');
  assert.equal(atClickPlus30ms.pressedIdx, 0);

  const oneFrameLater = cursorPressScale(click + 0.03 + 0.033, [click]);
  assert.ok(oneFrameLater.targetScale <= 0.97, `expected targetScale <= 0.97 1f later, got ${oneFrameLater.targetScale}`);

  const idleAfter = cursorPressScale(click + 0.4, [click]);
  assert.equal(idleAfter.cursorScale, 1);
  assert.equal(idleAfter.targetScale, 1);
  assert.equal(idleAfter.pressedIdx, -1);
});

test('isSentientSafe and assertSentientSafe reject Vietnamese diacritics and allow English editorial punctuation', () => {
  assert.equal(isSentientSafe("Looks real. Doesn't exist."), true);
  assert.equal(isSentientSafe('120,000 papers audited — 99.67% accuracy · Zero false accusations.'), true);
  assert.equal(isSentientSafe('Đồ án Tốt nghiệp CNTT 2026'), false);
  assert.equal(isSentientSafe('Kiểm chứng trích dẫn'), false);
  assert.throws(() => assertSentientSafe('Đồ án Tốt nghiệp CNTT 2026'));
});

test('quantizeClock steps cleanly at 12fps increments and clamps outputs within [0, 1]', () => {
  assert.equal(quantizeClock(-0.25, 12), 0);
  assert.equal(quantizeClock(0, 12), 0);
  assert.equal(quantizeClock(0.04, 12), 0);
  assert.equal(quantizeClock(0.08, 12), 0);
  assert.ok(Math.abs(quantizeClock(1 / 12, 12) - 1 / 12) < 1e-9);
  assert.ok(Math.abs(quantizeClock(0.15, 12) - 1 / 12) < 1e-9);
  assert.ok(Math.abs(quantizeClock(0.5, 12) - 0.5) < 1e-9);
  assert.ok(Math.abs(quantizeClock(0.54, 12) - 0.5) < 1e-9);
  assert.ok(Math.abs(quantizeClock(11 / 12 + 0.01, 12) - 11 / 12) < 1e-9);
  assert.equal(quantizeClock(1, 12), 1);
  assert.equal(quantizeClock(1.4, 12), 1);

  const distinct = new Set<number>();
  let prev = 0;
  for (let i = 0; i <= 120; i++) {
    const val = quantizeClock(i / 120, 12);
    assert.ok(val >= 0 && val <= 1);
    assert.ok(val >= prev - 1e-9, `quantizeClock regressed at ${i}: ${val} < ${prev}`);
    prev = val;
    distinct.add(Number(val.toFixed(9)));
  }
  assert.equal(distinct.size, 13, '12fps clock over [0, 1] should hit exact 13 grid stops (0/12..12/12)');
});

test('parseOdometerTokens separates numeric digit slots from fixed punctuation without horizontal drift', () => {
  assert.deepEqual(parseOdometerTokens('99.96%'), [
    { kind: 'digit', char: '9', value: 9 },
    { kind: 'digit', char: '9', value: 9 },
    { kind: 'static', char: '.' },
    { kind: 'digit', char: '9', value: 9 },
    { kind: 'digit', char: '6', value: 6 },
    { kind: 'static', char: '%' },
  ]);

  const formatted = parseOdometerTokens('120,000');
  assert.equal(formatted.filter((t) => t.kind === 'digit').length, 6);
  assert.deepEqual(formatted[3], { kind: 'static', char: ',' });
  assert.equal(formatted.map((t) => t.char).join(''), '120,000');

  assert.deepEqual(parseOdometerTokens('0'), [{ kind: 'digit', char: '0', value: 0 }]);
  assert.deepEqual(parseOdometerTokens('+84.0%').map((t) => t.kind), [
    'static',
    'digit',
    'digit',
    'static',
    'digit',
    'static',
  ]);
});

test('EditorialPrimitives preserves charcoal backgroundColor, border-box mat padding, and 12Hz multi-step redline strike clock', () => {
  const durationSec = 1.5;
  const steps = Math.max(1, Math.round(durationSec * 12));
  const strikeIntermediate = new Set<number>();
  for (let f = 0; f <= durationSec * 120; f++) {
    const q = quantizeClock(f / (durationSec * 120), steps);
    const strikeT = easeRole('heavy', clamp01((q - 0.56) / 0.44));
    if (strikeT > 0 && strikeT < 1) {
      strikeIntermediate.add(Number(strikeT.toFixed(4)));
    }
  }
  assert.ok(
    strikeIntermediate.size >= 5,
    `expected >= 5 intermediate 12Hz strike steps over ${durationSec}s, got ${strikeIntermediate.size}`,
  );

  const primitivesPath = path.resolve(import.meta.dirname, '..', 'components', 'EditorialPrimitives.tsx');
  const src = fs.readFileSync(primitivesPath, 'utf8');
  assert.ok(src.includes('backgroundImage,'), 'PaperWorld must apply gradient via backgroundImage so backgroundColor is not reset');
  assert.ok(src.includes("boxSizing: 'border-box'") && src.includes('padding: safePadding'), 'BotanicalMat must use border-box sizing with padding');
  assert.ok(src.includes('durationSec) * 12'), 'FountainPenRedline must quantize uncontrolled time onto a true 12Hz clock');
});
