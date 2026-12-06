import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SAMPLE_DATE, SAMPLE_APPOINTMENTS, calendarDays, eligibleAppointments, sampleSlotAvailable, shiftCalendar } from '../src/lib/appointment-preview.mjs';
import { observeCallEvents } from '../src/lib/display-events.mjs';

const source = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const slot = { date: SAMPLE_DATE, time: '10:00', staff: 'rafi', service: 'combo' };

test('sample calendar navigates complete week and month boundaries', () => {
  assert.deepEqual(calendarDays(SAMPLE_DATE, 'Day'), [SAMPLE_DATE]);
  assert.equal(calendarDays(SAMPLE_DATE, 'Week')[0], '2026-11-30');
  assert.equal(calendarDays(SAMPLE_DATE, 'Week').at(-1), '2026-12-06');
  assert.equal(calendarDays('2028-02-15', 'Month').length, 29);
  assert.equal(shiftCalendar('2026-12-31', 'Month', 1), '2027-01-01');
});

test('sample slot rejects overlapping reservations, break, invalid date and closing time', () => {
  assert.equal(sampleSlotAvailable(slot), false);
  assert.equal(sampleSlotAvailable({ ...slot, time: '10:30' }), false);
  assert.equal(sampleSlotAvailable({ ...slot, time: '11:30' }), true);
  assert.equal(sampleSlotAvailable({ ...slot, time: '10:00', staff: 'sumi' }), true);
  assert.equal(sampleSlotAvailable({ ...slot, time: '12:30' }), false);
  assert.equal(sampleSlotAvailable({ ...slot, time: '15:30' }), false);
  assert.equal(sampleSlotAvailable({ ...slot, date: '2026-12-0x' }), false);
  assert.equal(sampleSlotAvailable({ ...slot, date: '2026-12-01' }), false);
  assert.equal(sampleSlotAvailable({ ...slot, staff: 'unknown' }), false);
});

test('only reserved sample appointments are eligible for bulk selection', () => {
  assert.equal(eligibleAppointments(SAMPLE_APPOINTMENTS).length, 5);
  assert.ok(!eligibleAppointments(SAMPLE_APPOINTMENTS).includes('AP-105'));
});

test('call-event identifiers deduplicate polling and preserve distinct recalls', () => {
  const seed = observeCallEvents(new Set(), [{ id: 'a' }], { seed: true });
  assert.deepEqual(seed.fresh, []);
  const next = observeCallEvents(seed.seen, [{ id: 'a' }, { id: 'b' }, { id: 'b' }, { token: 'A-034' }]);
  assert.deepEqual(next.fresh, ['b']);
  const recall = observeCallEvents(next.seen, [{ id: 'c' }]);
  assert.deepEqual(recall.fresh, ['c']);
  assert.deepEqual(observeCallEvents(recall.seen, [{ id: 'b' }, { id: 'c' }]).fresh, []);
});

test('offline or disabled sample observations are seeded without later replay', () => {
  const offline = observeCallEvents(new Set(), [{ id: 'offline' }], { seed: true });
  assert.deepEqual(observeCallEvents(offline.seen, [{ id: 'offline' }]).fresh, []);
});

test('appointment and sound previews do not call live APIs or storage', () => {
  for (const path of ['appointment-calendar.jsx', 'customer-appointment-preview.jsx', 'tv-display-preview.jsx']) {
    const code = source(`src/components/${path}`);
    assert.doesNotMatch(code, /from ['"]@\/lib\/api|\bfetch\(|\bapi\(|sessionStorage|localStorage|useLive\(/);
    assert.match(code, /Design preview/);
  }
  const customer = source('src/components/customer-appointment-preview.jsx');
  assert.match(customer, /if \(!verified \|\| !valid\) return/);
  assert.match(customer, /disabled=\{!verified \|\| !consent \|\| booking.status !== \'Reserved\'\}/);
  const branch = source('src/components/branch-workspace.jsx');
  assert.match(branch, /section === 'appointments' && role === 'OWNER' && can\('queue', 'view'\)/);
  assert.match(source('src/app/preview/appointments/page.jsx'), /index: false, follow: false/);
});

test('real TV retains existing public display endpoint and 5-second interval without inferred audio IDs', () => {
  const display = source('src/app/display/[businessSlug]/[branchSlug]/page.jsx');
  assert.match(display, /api\(`\/public\/\$\{businessSlug\}\/\$\{branchSlug\}\/display\/`\)/);
  assert.match(display, /\[businessSlug, branchSlug\],5000\)/);
  assert.equal((display.match(/useLive\(/g) || []).length, 1);
  assert.doesNotMatch(display, /AudioContext|observeCallEvents/);
  assert.match(source('src/components/tv-display.jsx'), /OFFLINE · LAST KNOWN/);
});
