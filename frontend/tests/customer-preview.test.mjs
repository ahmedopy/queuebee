import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { individualChoices, sampleSummary } from '../src/lib/customer-preview.mjs';

const source = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('sample package prevents duplicate included services', () => {
  const summary = sampleSummary(['haircut', 'wash', 'beard', 'beard', 'invalid'], true);
  assert.equal(summary.services.length, 3);
  assert.equal(summary.total, 900);
  assert.equal(summary.minutes, 65);
  assert.equal(summary.savings, 50);
});

test('Select All uses only compatible individual services', () => {
  assert.deepEqual(individualChoices(['haircut', 'wash', 'beard', 'facial', 'unknown'], true), ['beard', 'facial']);
  assert.equal(sampleSummary(['beard', 'facial'], true).total, 2100);
});

test('individual-only and empty choices have correct sample totals', () => {
  assert.equal(sampleSummary(['haircut', 'haircut', 'wash'], false).total, 700);
  assert.equal(sampleSummary([], false).total, 0);
});

test('customer preview has no live API, storage or payment integration', () => {
  const preview = source('src/components/customer-preview.jsx');
  assert.doesNotMatch(preview, /from ['"]@\/lib\/api|\bfetch\(|\bapi\(|sessionStorage|localStorage|useLive\(|navigator\.geolocation/);
  assert.match(preview, /Illustrative data · no live changes/);
  assert.match(source('src/app/preview/customer/layout.jsx'), /index: false, follow: false/);
});

test('existing real customer contract and browser cancellation guard remain', () => {
  const join = source('src/app/q/[businessSlug]/[branchSlug]/page.jsx');
  const track = source('src/app/t/[trackingToken]/page.jsx');
  assert.match(join, /branch_service_id: offeringId, request_id/);
  assert.match(join, /globalThis\.crypto\.getRandomValues/);
  assert.match(join, /ACTIVE_TICKET_EXISTS/);
  assert.match(track, /data\.can_cancel && data\.status === 'WAITING'/);
  assert.match(track, /\[trackingToken\],8000\)/);
  assert.match(track, /\/cancel\/`, \{ method: 'POST', data: \{\} \}/);
  assert.match(source('src/app/t/[trackingToken]/layout.jsx'), /index: false, follow: false/);
});
