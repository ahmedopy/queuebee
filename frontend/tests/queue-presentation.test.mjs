import test from 'node:test';
import assert from 'node:assert/strict';
import {
  bulkPreviewImpact,
  elapsedMinutes,
  filterQueueTickets,
  previewActions,
  queueCounts,
} from '../src/lib/queue-presentation.mjs';

const date = '2026-12-02';
const tickets = [
  { id: 1, status: 'WAITING', service_name: 'Haircut', counter: null, local_date: date },
  { id: 2, status: 'CALLED', service_name: 'Hair wash', counter: 4, local_date: date },
  { id: 3, status: 'SERVING', service_name: 'Haircut', counter: 5, local_date: '2026-12-01' },
  { id: 4, status: 'COMPLETED', service_name: 'Haircut', counter: 4, local_date: date },
  { id: 5, status: 'COMPLETED', service_name: 'Haircut', counter: 4, local_date: '2026-12-01' },
];

test('branch metrics deduplicate active tickets and retain previous-day serving', () => {
  assert.deepEqual(queueCounts([...tickets, tickets[2]], date), {
    WAITING: 1, CALLED: 1, SERVING: 1, COMPLETED: 1,
  });
});

test('counter filters are assigned-counter filters, never inferred eligibility', () => {
  assert.deepEqual(filterQueueTickets(tickets, { counter: '4', status: 'CALLED' }), [tickets[1]]);
  assert.deepEqual(filterQueueTickets(tickets, { counter: 'unassigned' }), [tickets[0]]);
  assert.deepEqual(filterQueueTickets(tickets, { service: 'Haircut', status: 'WAITING' }), [tickets[0]]);
});

test('bulk transfer skips called, serving and terminal tickets and detects missing IDs', () => {
  const impact = bulkPreviewImpact(tickets, ['1', '2', '3', '4', '999'], 'transfer');
  assert.deepEqual(impact.affected, [tickets[0]]);
  assert.deepEqual(impact.skipped, tickets.slice(1, 4));
  assert.equal(impact.missing, 1);
});

test('bulk cancellation cannot include ongoing service or terminal tickets', () => {
  const impact = bulkPreviewImpact(tickets, [1, 2, 3, 4], 'cancel');
  assert.deepEqual(impact.affected, tickets.slice(0, 2));
  assert.deepEqual(impact.skipped, tickets.slice(2, 4));
  assert.deepEqual(previewActions(tickets[3]), []);
  assert.ok(previewActions(tickets[2]).includes('handover'));
  assert.equal(bulkPreviewImpact(tickets, [1], 'unknown').affected.length, 0);
});

test('elapsed wait is derived from timestamps, invalid or future timestamps are unknown', () => {
  const observed = Date.parse('2026-12-02T04:10:00Z');
  assert.equal(elapsedMinutes('2026-12-02T04:00:00Z', observed), '10 min');
  assert.equal(elapsedMinutes('2026-12-02T04:11:00Z', observed), '—');
  assert.equal(elapsedMinutes(null, observed), '—');
});
