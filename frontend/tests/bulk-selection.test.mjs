import test from 'node:test';
import assert from 'node:assert/strict';
import { eligibleSelection, selectionStatus } from '../src/lib/selection.mjs';

test('selection intersects the authorized loaded records and removes duplicate IDs', () => {
  assert.deepEqual(eligibleSelection([1, '1', 2, 999], ['1', '2']), ['1', '2']);
});

test('empty selection is neither all nor mixed', () => {
  assert.deepEqual(selectionStatus([], []), { selected: [], all: false, mixed: false });
});

test('partial and full selections are accurately distinguished', () => {
  assert.deepEqual(selectionStatus([1], [1, 2]), { selected: ['1'], all: false, mixed: true });
  assert.deepEqual(selectionStatus([1, 2], [1, 2]), { selected: ['1', '2'], all: true, mixed: false });
});

test('records removed from access or filters are not retained as selected', () => {
  assert.deepEqual(selectionStatus([1, 2, 3], [4, 5]), { selected: [], all: false, mixed: false });
});

test('shared bulk controls expose selected count and a visible clear action', async () => {
  const { readFileSync } = await import('node:fs');
  const bulk = readFileSync(new URL('../src/components/bulk-selection.jsx', import.meta.url), 'utf8');
  const management = readFileSync(new URL('../src/components/management-selection.jsx', import.meta.url), 'utf8');
  assert.match(bulk, /\{count\} selected/);
  assert.match(bulk, /className=\{styles\.clearSelection\}/);
  assert.match(bulk, /Select all \{selection\.total\} loaded matches/);
  assert.match(management, /Known eligible/);
  assert.match(management, /Blocked/);
  assert.match(management, /Unknown/);
  assert.match(management, /PREVIEW ONLY · No production data changed/);
  assert.doesNotMatch(management, /\bapi(All)?\(/);
});
