import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { isSentientSafe } from '../components/motionKit.ts';
import {
  THESIS_DOC,
  CITATIONS,
  FEDERATED_LIBRARIES,
  AUTO_HEAL_DIFFS,
  COHORT_DATA,
  OOD_GUARDRAIL_CASES,
  CANONICAL_METRICS,
  HEADLINES_EN,
} from '../scenes/sceneData.ts';

const BANNED_CLICHE_RE = /not just|don't just|unlock|flagged in seconds|the future of/i;

test('HEADLINES_EN passes Sentient glyph safety and contains zero banned SaaS clichés', () => {
  const entries = Object.entries(HEADLINES_EN);
  assert.ok(entries.length >= 6);
  for (const [key, headline] of entries) {
    assert.equal(
      isSentientSafe(headline),
      true,
      `HEADLINES_EN.${key} ("${headline}") violates Sentient Latin-only safety`,
    );
    assert.equal(
      BANNED_CLICHE_RE.test(headline),
      false,
      `HEADLINES_EN.${key} ("${headline}") contains banned SaaS cliché`,
    );
  }
});

test('Unified thesis story tracks [1] Vaswani, [2] Devlin repair (2018 -> 2019), and [3] Kowalski removal into Cohort Radar', () => {
  assert.equal(THESIS_DOC.filename, 'thesis_2026.pdf');
  assert.equal(THESIS_DOC.totalReferences, 24);

  const vaswani = CITATIONS.find((c) => c.id === '1');
  const devlin = CITATIONS.find((c) => c.id === '2');
  const kowalski = CITATIONS.find((c) => c.id === '3');

  assert.ok(vaswani && vaswani.shortLabel.includes('Vaswani'));
  assert.equal(vaswani.status, 'VERIFIED');

  assert.ok(devlin && devlin.shortLabel.includes('Devlin'));
  assert.equal(devlin.action, 'repair');
  assert.equal(devlin.year, 2018);
  assert.equal(devlin.repairedYear, 2019);
  assert.ok(devlin.yearDiff.includes('2018') && devlin.yearDiff.includes('2019'));

  assert.ok(kowalski && kowalski.shortLabel.includes('Kowalski'));
  assert.equal(kowalski.action, 'remove');
  assert.equal(kowalski.doi, '10.9999/fake.2024');
  assert.equal(COHORT_DATA.sharedHallucination.citationId, kowalski.id);
  assert.ok(COHORT_DATA.sharedHallucination.shortLabel.includes('Kowalski'));
  assert.equal(COHORT_DATA.sharedHallucination.doi, kowalski.doi);

  assert.equal(COHORT_DATA.enrolledStudents, 42);
  assert.equal(COHORT_DATA.courseName, 'Đồ án Tốt nghiệp CNTT 2026');
  assert.deepEqual(COHORT_DATA.sharedHallucination.students, ['Minh N.', 'Linh T.', 'Huy P.']);

  assert.ok(FEDERATED_LIBRARIES.length >= 6);
  assert.ok(AUTO_HEAL_DIFFS.some((d) => d.citationId === '2' && d.action === 'repair'));
  assert.ok(AUTO_HEAL_DIFFS.some((d) => d.citationId === '3' && d.action === 'remove'));
});

test('CANONICAL_METRICS and OOD_GUARDRAIL_CASES match v3.91.3 neuro_symbolic_benchmark_report.json', () => {
  assert.equal(CANONICAL_METRICS.totalPapers, 120000);
  assert.equal(CANONICAL_METRICS.neuroSymbolicAcc, 99.67);
  assert.equal(CANONICAL_METRICS.oodAcc, 99.96);
  assert.equal(CANONICAL_METRICS.pureMlOodAcc, 57.33);
  assert.equal(CANONICAL_METRICS.falseAccusations, 0);
  assert.equal(CANONICAL_METRICS.verifiedSupport, 6480);
  assert.equal(CANONICAL_METRICS.symbolicRules, 68);
  assert.equal(CANONICAL_METRICS.plattEce, 0.0405);

  const categories = OOD_GUARDRAIL_CASES.map((c) => c.category);
  assert.ok(categories.includes('Retracted Papers'));
  assert.ok(categories.includes('Fake / Placeholder URLs'));

  for (const item of OOD_GUARDRAIL_CASES) {
    assert.equal(item.pureMlAcc, 0);
    assert.equal(item.citraAcc, 100);
  }
});

test('theme.ts defines Solva Warm Editorial v3.2 palette with zero neon or purple tokens', () => {
  const themeSrc = fs.readFileSync(path.resolve(import.meta.dirname, '..', 'theme.ts'), 'utf8');
  for (const hex of ['#FAF8F3', '#FFFDF9', '#F4EFE4', '#1C1B18', '#181715', '#2E624A', '#B83227', '#B36B14', '#636058']) {
    assert.ok(themeSrc.includes(hex), `theme.ts missing required Solva palette color ${hex}`);
  }
  for (const forbiddenHex of ['#0B0E0D', '#6842D6', '#9B7BFF', '#3CE09B', '#38BDF8', '#F25549']) {
    assert.equal(themeSrc.includes(forbiddenHex), false, `theme.ts must not contain neon/purple hex ${forbiddenHex}`);
  }
  assert.equal(/\b(obsidian|violet|cyanBright|emeraldGlow)\s*:/.test(themeSrc), false, 'theme.ts must not export neon/obsidian/violet keys');
});
