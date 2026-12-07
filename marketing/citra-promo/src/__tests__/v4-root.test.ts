import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { COMPOSITIONS } from '../v4/compositions.ts';
import { BEAT_SEC, MONTAGE, SFX_CUES, beat, retimeSequence } from '../v4/cues.ts';

const srcDir = path.resolve(import.meta.dirname, '..');
const v4Dir = path.join(srcDir, 'v4');
const timeline = JSON.parse(fs.readFileSync(path.join(v4Dir, 'timeline.v4.json'), 'utf8')) as {
  fps: number;
  durationSec: number;
  shots: Array<{ id: number; start: number; end: number; capture?: string; resolveAt?: number }>;
};
const beatgrid = JSON.parse(fs.readFileSync(path.join(v4Dir, 'beatgrid.json'), 'utf8')) as {
  bpm: number;
  beats: number[];
};

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : walk(full);
    return /\.(tsx?|json)$/.test(entry.name) ? [full] : [];
  });
}

const onBeat = (t: number) =>
  beatgrid.beats.some((b) => Math.abs(b - t) <= 0.002);

test('COMPOSITIONS declares CitraPromo, CitraPoster and CitraTeaser with the delivery contract', () => {
  const byId = Object.fromEntries(COMPOSITIONS.map((c) => [c.id, c]));
  assert.deepEqual(Object.keys(byId).sort(), ['CitraPoster', 'CitraPromo', 'CitraTeaser']);

  assert.deepEqual(byId.CitraPromo, {
    id: 'CitraPromo',
    width: 1920,
    height: 1080,
    fps: timeline.fps,
    durationInFrames: Math.round(timeline.durationSec * timeline.fps),
  });
  assert.equal(byId.CitraPromo.fps, 120);
  assert.equal(byId.CitraPromo.durationInFrames, 10800);

  assert.deepEqual(byId.CitraPoster, {
    id: 'CitraPoster',
    width: 1920,
    height: 1080,
    fps: 30,
    durationInFrames: 1,
  });
  assert.deepEqual(byId.CitraTeaser, {
    id: 'CitraTeaser',
    width: 1920,
    height: 1080,
    fps: 30,
    durationInFrames: 120,
  });
});

test('Root.tsx re-exports COMPOSITIONS and registers v4 components; Video mounts FilmV4 + music_v4', () => {
  const root = fs.readFileSync(path.join(srcDir, 'Root.tsx'), 'utf8');
  assert.match(root, /export\s*\{\s*COMPOSITIONS\s*\}\s*from\s*'\.\/v4\/compositions'/);
  assert.match(root, /COMPOSITIONS\.map/);
  for (const name of ['PosterV4', 'TeaserV4', 'CitraPromo']) {
    assert.ok(root.includes(name), `Root.tsx must reference ${name}`);
  }
  const video = fs.readFileSync(path.join(srcDir, 'Video.tsx'), 'utf8');
  assert.match(video, /<FilmV4\b/);
  assert.match(video, /staticFile\('audio\/music_v4\.wav'\)/);
  assert.ok(!video.includes('soundtrack.wav'), 'synthesized v3 score must not be mounted');
});

test('v3 movements, editorial primitives and the synthesized score are retired', () => {
  const offenders = walk(srcDir).filter((file) => {
    const text = fs.readFileSync(file, 'utf8');
    return /from\s+['"][^'"]*(scenes\/|EditorialPrimitives)/.test(text) ||
      /from\s+['"][^'"]*\/timeline\.json['"]/.test(text);
  });
  assert.deepEqual(offenders, []);
  for (const gone of [
    'scenes',
    'components/EditorialPrimitives.tsx',
    'timeline.json',
    '__tests__/motion-and-timeline.test.ts',
    '__tests__/scene-copy.test.ts',
  ]) {
    assert.ok(!fs.existsSync(path.join(srcDir, gone)), `${gone} must be deleted`);
  }
  for (const gone of ['make_music.py', 'test_make_music.py']) {
    assert.ok(!fs.existsSync(path.join(srcDir, '..', 'audio', gone)), `audio/${gone} must be retired`);
  }
});

test('v4 Stage ignores the legacy --props grain flag (ruling 5)', () => {
  const stage = fs.readFileSync(path.join(v4Dir, 'primitives', 'Stage.tsx'), 'utf8');
  assert.ok(!stage.includes('getInputProps'), 'Stage must not read legacy input props');
});

test('beat() reproduces the analysed beat grid', () => {
  assert.equal(beatgrid.bpm, 115);
  assert.ok(Math.abs(BEAT_SEC - 60 / 115) < 1e-12);
  beatgrid.beats.forEach((b, i) => assert.ok(Math.abs(beat(i) - b) < 2e-5, `beat ${i}`));
});

test('SFX cues: low hit on shot 4 "never published", subtle clicks on real clicks in shots 7 and 9, all on beats', () => {
  const shot = (id: number) => timeline.shots.find((s) => s.id === id)!;
  const hits = SFX_CUES.filter((c) => c.src === 'audio/sfx_low_hit.wav');
  assert.equal(hits.length, 1);
  assert.ok(Math.abs(hits[0].t - shot(4).start) < 0.002, 'low hit lands on the shot 4 cut');
  for (const id of [7, 9]) {
    const clicks = SFX_CUES.filter((c) => c.src === 'audio/sfx_click.wav' && c.shot === id);
    assert.ok(clicks.length >= 1, `shot ${id} needs a click`);
  }
  for (const cue of SFX_CUES) {
    const s = shot(cue.shot);
    assert.ok(cue.t >= s.start - 1e-6 && cue.t < s.end, `${cue.id} inside shot ${cue.shot}`);
    assert.ok(onBeat(cue.t), `${cue.id} on a beat`);
    assert.ok(cue.volume > 0 && cue.volume <= 0.6, `${cue.id} stays subtle`);
  }
});

test('retimed real-UI sequences land their real click frames on the cue beats', () => {
  const r = retimeSequence({ aMs: 1530, aAt: beat(45), bMs: 3039, bAt: beat(49) });
  assert.ok(r.rate > 0.5 && r.rate < 1.2);
  assert.ok(Math.abs(r.start + 1.53 / r.rate - beat(45)) < 1e-9);
  assert.ok(Math.abs(r.start + 3.039 / r.rate - beat(49)) < 1e-9);
});

test('shot 17 montage: 6 beat-locked cuts from 6 different real captures, each a different camera move', () => {
  const s17 = timeline.shots.find((s) => s.id === 17)!;
  assert.equal(MONTAGE.length, 6);
  assert.ok(Math.abs(MONTAGE[0].start - s17.start) < 0.002);
  MONTAGE.forEach((cut, i) => {
    assert.ok(onBeat(cut.start), `cut ${i} on beat`);
    const end = i + 1 < MONTAGE.length ? MONTAGE[i + 1].start : s17.end;
    assert.ok(end - cut.start >= 0.5, `cut ${i} readable`);
  });
  assert.equal(new Set(MONTAGE.map((c) => c.capture)).size, 6);
  assert.equal(new Set(MONTAGE.map((c) => c.move)).size, 6);
});
