// Tests for the v4 capture guard (node:test). Run: node --test capture/capture_v4.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { findForbidden } from './forbidden.mjs';

test('flags dev-only plan / role strings', () => {
  assert.deepEqual(findForbidden('Administrator ULTRA'), ['Administrator', 'ULTRA']);
});

test('passes the demo student name and demo file name', () => {
  assert.deepEqual(findForbidden('Nguyễn Minh Anh · thesis_2026_nguyen_minh_anh.pdf'), []);
});

test('flags any email address', () => {
  const hits = findForbidden('mail me at a@b.com');
  assert.ok(hits.some((h) => h.includes('a@b.com')), `expected email match, got ${JSON.stringify(hits)}`);
});

test('flags the remaining global-constraint strings', () => {
  for (const s of ['race.pdf', 'admin@example.com', 'Unlimited', 'Credit Refunded', 'Failed', 'example.com', 'localhost']) {
    assert.ok(findForbidden(`x ${s} y`).length > 0, `expected ${s} to be flagged`);
  }
});

test('flags demo account emails', () => {
  assert.ok(findForbidden('nam.lehoang@tdtu.edu.vn').length > 0);
  assert.ok(findForbidden('Signed in as minhanh.nguyen@student.tdtu.edu.vn').length > 0);
});

test('does not flag ordinary report copy', () => {
  assert.deepEqual(findForbidden('47 references · Suspected hallucination · Verified · Citation Score 96'), []);
});
