import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SAMPLE_VISITS, filterSampleVisits, summarizeSampleVisits, groupSampleVisits, sampleCsv, branchSnapshot, reportBreakdown } from '../src/lib/analytics-preview.mjs';

const range = ['2026-11-26', '2026-12-02'];

test('sample report excludes test records and deduplicates visits independently of service stages', () => {
  const rows = filterSampleVisits([...SAMPLE_VISITS, SAMPLE_VISITS[0]], {}, ...range);
  assert.equal(rows.length, 6);
  const summary = summarizeSampleVisits(rows);
  assert.equal(summary.completed, 4);
  assert.equal(summary.stages, 5);
  assert.equal(summary.rating, 14 / 3);
  assert.equal(groupSampleVisits(rows, 'branch').reduce((sum, row) => sum + row.completed, 0), 4);
});

test('date and multiple dimension filters use explicit empty selection rather than silently including all', () => {
  assert.equal(filterSampleVisits(SAMPLE_VISITS, { branch: [] }, ...range).length, 0);
  assert.equal(filterSampleVisits(SAMPLE_VISITS, { branch: ['Dhanmondi', 'Gulshan'], service: ['Haircut'] }, ...range).length, 3);
  assert.equal(filterSampleVisits(SAMPLE_VISITS, {}, range[1], range[0]).length, 0);
  assert.equal(filterSampleVisits(SAMPLE_VISITS, {}, range[1], range[1]).length, 3);
  assert.equal(summarizeSampleVisits([]).rating, null);
});

test('sample CSV is labeled and neutralizes spreadsheet formulas and escapes quotes', () => {
  const csv = sampleCsv([{ ...SAMPLE_VISITS[0], id: '  =1+1', service: 'A"B' }]);
  assert.match(csv, /PREVIEW — NOT LIVE/);
  assert.ok(csv.includes('"\'  =1+1"'));
  assert.ok(csv.includes('"A""B"'));
});

test('branch summary does not include another branch, duplicate ticket or inactive counter', () => {
  const ticket = { id: 1, branch: 1, status: 'WAITING' };
  assert.deepEqual(branchSnapshot({ id: 1 }, [ticket, ticket, { id: 2, branch: 2, status: 'WAITING' }], [
    { id: 1, branch: 1, is_active: true, is_open: true },
    { id: 2, branch: 1, is_active: false, is_open: true },
    { id: 3, branch: 2, is_active: true, is_open: true },
  ]), { waiting: 1, serving: 0, completed: 0, open: 1, active: 1 });
  assert.deepEqual(branchSnapshot({ id: 1 }, null, null), { waiting: null, serving: null, completed: null, open: null, active: null });
});

test('status breakdown requires complete, consistent server counts', () => {
  const data = { total: 4, waiting: 1, called: 0, serving: 1, completed: 2, no_show: 0, cancelled: 0, expired: 0 };
  assert.equal(reportBreakdown(data).total, 4);
  assert.equal(reportBreakdown({ ...data, total: 5 }), null);
  assert.equal(reportBreakdown({ ...data, expired: undefined }), null);
  assert.equal(reportBreakdown({ ...data, waiting: -1 }), null);
});

test('new settings and analytics previews are local only and owner gate is explicit', () => {
  const settings = readFileSync(new URL('../src/components/business-settings-preview.jsx', import.meta.url), 'utf8');
  const analytics = readFileSync(new URL('../src/components/analytics-preview.jsx', import.meta.url), 'utf8');
  assert.match(settings, /role === 'OWNER'/);
  assert.match(settings, /access\?\.source === 'backend'/);
  assert.match(settings, /Branches cannot override payment timing/);
  for (const source of [settings, analytics]) {
    assert.doesNotMatch(source, /\b(?:api|apiAll|fetch)\s*\(/);
    assert.doesNotMatch(source, /localStorage|sessionStorage/);
  }
});
