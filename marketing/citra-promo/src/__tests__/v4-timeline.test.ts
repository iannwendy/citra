import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { COPY, STATS } from '../v4/copy.ts';

const v4Dir = path.resolve(import.meta.dirname, '..', 'v4');
const timelinePath = path.join(v4Dir, 'timeline.v4.json');
const beatgridPath = path.join(v4Dir, 'beatgrid.json');
const capturesPath = path.join(v4Dir, 'captures.json');
const benchmarkPath = path.resolve(
  import.meta.dirname,
  '..',
  '..',
  '..',
  '..',
  'data',
  'models',
  'neuro_symbolic_benchmark_report.json',
);

const timeline = JSON.parse(fs.readFileSync(timelinePath, 'utf8')) as {
  fps: number;
  durationSec: number;
  shots: Array<{
    id: number;
    act: 1 | 2 | 3;
    start: number;
    end: number;
    stage: 'night' | 'day';
    capture?: string;
    type?: string[];
    resolveAt?: number;
  }>;
};
const beatgrid = JSON.parse(fs.readFileSync(beatgridPath, 'utf8')) as {
  bpm: number;
  beats: number[];
  bars: number[];
  sections: {
    intro: [number, number];
    build: [number, number];
    drop: number;
    breakdown: [number, number];
    lift: [number, number];
    outro: [number, number];
  };
};
const captures = JSON.parse(fs.readFileSync(capturesPath, 'utf8')) as Record<string, unknown>;
const report = JSON.parse(fs.readFileSync(benchmarkPath, 'utf8')) as {
  dataset_summary: {
    total_samples: number;
    splits: { test: number };
  };
  neuro_symbolic_platt_calibrated: {
    classification: {
      accuracy: number;
      support: { verified: number };
      confusion_matrix: {
        verified: { suspected_hallucination: number };
      };
    };
  };
};

function nearestDelta(target: number, grid: number[]): number {
  let best = Infinity;
  for (const val of grid) {
    const d = Math.abs(target - val);
    if (d < best) best = d;
  }
  return best;
}

function countWords(line: string): number {
  const trimmed = line.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

const VIETNAMESE_DIACRITIC_RE =
  /[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵÁÀẢÃẠẤẦẨẪẬẮẰẲẴẶÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ\u0300-\u036f]/u;

const FORBIDDEN_STRINGS = [
  'race.pdf',
  'administrator',
  'admin@example.com',
  'ultra',
  'unlimited',
  'credit refunded',
  'failed',
  'example.com',
  'localhost',
];

test('timeline.v4.json has 18 contiguous shots (1..18) spanning 0..90s at 120fps', () => {
  assert.equal(timeline.fps, 120);
  assert.equal(timeline.durationSec, 90);
  assert.ok(Array.isArray(timeline.shots));
  assert.equal(timeline.shots.length, 18);

  assert.equal(timeline.shots[0].start, 0);
  assert.equal(timeline.shots[timeline.shots.length - 1].end, 90);

  for (let i = 0; i < timeline.shots.length; i++) {
    const shot = timeline.shots[i];
    assert.equal(shot.id, i + 1, `shot index ${i} should have id ${i + 1}`);
    assert.ok(shot.act === 1 || shot.act === 2 || shot.act === 3);
    assert.ok(shot.stage === 'night' || shot.stage === 'day');
    assert.ok(shot.end > shot.start, `shot ${shot.id} must have positive duration`);
    if (i > 0) {
      assert.equal(
        shot.start,
        timeline.shots[i - 1].end,
        `shot ${shot.id} start (${shot.start}) must equal shot ${i} end (${timeline.shots[i - 1].end})`,
      );
    }
    if (shot.capture !== undefined) {
      assert.ok(
        Object.prototype.hasOwnProperty.call(captures, shot.capture),
        `shot ${shot.id} capture "${shot.capture}" must exist in captures.json`,
      );
    }
  }
});

test('timeline.v4.json internal cuts snap within 0.25s of beatgrid.beats, act boundaries to bars, and shot 9 to sections.drop', () => {
  for (let i = 0; i < timeline.shots.length - 1; i++) {
    const cut = timeline.shots[i].end;
    const delta = nearestDelta(cut, beatgrid.beats);
    assert.ok(delta <= 0.25, `cut after shot ${timeline.shots[i].id} at ${cut}s is ${delta.toFixed(4)}s from nearest beat`);
  }

  // Act I -> II boundary at bar 16.722752
  const shot5 = timeline.shots[4];
  const shot6 = timeline.shots[5];
  assert.equal(shot5.act, 1);
  assert.equal(shot6.act, 2);
  assert.ok(
    Math.abs(shot5.end - 16.722752) < 1e-6,
    `Act I->II boundary expected 16.722752, got ${shot5.end}`,
  );
  assert.ok(nearestDelta(shot5.end, beatgrid.bars) <= 0.25);

  // Act II -> III boundary at bar nearest 66s
  const shot13 = timeline.shots[12];
  const shot14 = timeline.shots[13];
  assert.equal(shot13.act, 2);
  assert.equal(shot14.act, 3);
  const nearestBarTo66 = beatgrid.bars.reduce((best, b) =>
    Math.abs(b - 66) < Math.abs(best - 66) ? b : best,
  );
  assert.ok(
    Math.abs(shot13.end - nearestBarTo66) < 1e-6,
    `Act II->III boundary expected bar nearest 66s (${nearestBarTo66}), got ${shot13.end}`,
  );
  assert.ok(nearestDelta(shot13.end, beatgrid.bars) <= 0.25);

  // Shot 9 starts on sections.drop
  const shot9 = timeline.shots[8];
  assert.equal(shot9.id, 9);
  assert.ok(
    Math.abs(shot9.start - beatgrid.sections.drop) <= 0.25,
    `shot 9 start ${shot9.start} must match sections.drop ${beatgrid.sections.drop}`,
  );
  assert.ok(Math.abs(shot9.start - beatgrid.sections.drop) < 1e-6);

  // Shot 18 resolveAt carries >= 1.2s hold before 90.0s (and <= 1.4s for G3 audit)
  const shot18 = timeline.shots[17];
  assert.equal(shot18.id, 18);
  assert.equal(typeof shot18.resolveAt, 'number', 'shot 18 must specify resolveAt');
  const hold = shot18.end - (shot18.resolveAt as number);
  assert.ok(hold >= 1.2 && hold <= 1.4, `shot 18 hold (${hold}s) must be within [1.2, 1.4]s`);
});

test('no two consecutive day shots share identical capture', () => {
  for (let i = 1; i < timeline.shots.length; i++) {
    const prev = timeline.shots[i - 1];
    const curr = timeline.shots[i];
    if (prev.stage === 'day' && curr.stage === 'day' && prev.capture && curr.capture) {
      assert.notEqual(
        curr.capture,
        prev.capture,
        `consecutive day shots ${prev.id} and ${curr.id} must not use identical capture "${curr.capture}"`,
      );
    }
  }
});

test('COPY lines have <= 6 words, Sentient-safe English, no forbidden strings, and match timeline type arrays', () => {
  for (const [idStr, lines] of Object.entries(COPY)) {
    const id = Number(idStr);
    assert.ok(Array.isArray(lines), `COPY[${id}] must be an array`);
    assert.ok(lines.length <= 2, `COPY[${id}] must have at most 2 lines`);
    for (const line of lines) {
      const words = countWords(line);
      assert.ok(words > 0 && words <= 6, `COPY[${id}] line "${line}" has ${words} words (max 6)`);
      assert.equal(
        VIETNAMESE_DIACRITIC_RE.test(line),
        false,
        `COPY[${id}] line "${line}" contains non-Sentient diacritics`,
      );
      const lower = line.toLowerCase();
      for (const bad of FORBIDDEN_STRINGS) {
        assert.equal(lower.includes(bad), false, `COPY[${id}] line "${line}" contains forbidden "${bad}"`);
      }
      assert.equal(line.includes('@'), false, `COPY[${id}] line "${line}" must not contain email "@"`);
    }
  }

  for (const shot of timeline.shots) {
    const expected = COPY[shot.id] ?? [];
    assert.deepEqual(shot.type ?? [], expected, `timeline shot ${shot.id} type must match COPY[${shot.id}]`);
  }
});

test('STATS match neuro_symbolic_benchmark_report.json exact Platt-calibrated values', () => {
  const platt = report.neuro_symbolic_platt_calibrated.classification;
  const accuracyPct = Math.round(platt.accuracy * 10000) / 100;

  assert.equal(STATS.benchmark, report.dataset_summary.total_samples);
  assert.equal(STATS.benchmark, 120000);

  assert.equal(accuracyPct, 99.67);
  assert.equal(STATS.accuracy, `${accuracyPct}%`);

  assert.equal(STATS.heldOut, report.dataset_summary.splits.test);
  assert.equal(STATS.heldOut, 18000);

  assert.equal(STATS.verifiedTested, platt.support.verified);
  assert.equal(STATS.verifiedTested, 6480);

  assert.equal(STATS.falseHallucinationFlags, platt.confusion_matrix.verified.suspected_hallucination);
  assert.equal(STATS.falseHallucinationFlags, 0);
});
