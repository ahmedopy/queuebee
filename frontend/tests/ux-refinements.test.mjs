import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('shared bulk dropdown exposes loaded-matching selection and keeps operations explicit', () => {
  const bulk = source('src/components/bulk-selection.jsx');
  const toolbar = source('src/components/management-selection.jsx');
  assert.match(bulk, /export function BulkActions/);
  assert.match(bulk, /value="all-loaded"/);
  assert.match(bulk, /selection\.selectAll\(true\)/);
  assert.match(bulk, /selection\.clear\(\)/);
  assert.match(toolbar, /· Preview/);
  assert.doesNotMatch(toolbar, /\bapi(All)?\(/);
  assert.doesNotMatch(toolbar, /<SelectAll/);
});

test('shared tables reflow without clipping and numeric cells stay centered', () => {
  const ui = source('src/components/ui.jsx');
  const css = source('src/app/globals.css');
  const overview = source('src/components/overview-branches.jsx');
  assert.match(ui, /responsive-table/);
  assert.match(ui, /data-cell-label/);
  assert.match(css, /@container qb-table/);
  assert.match(css, /\.responsive-table \.data-table \.numeric-cell\s*\{\s*text-align: center/);
  assert.match(overview, /<th className="numeric-cell">Open \/ active counters<\/th>/);
  assert.match(overview, /<td className="numeric-cell">\s*\{snapshot\.waiting/);
});

test('shared errors and native validation feed one deduplicated notification host', () => {
  const ui = source('src/components/ui.jsx');
  const host = source('src/components/error-toast.jsx');
  assert.match(source('src/app/layout.jsx'), /<ErrorToastHost\s*\/>/);
  assert.match(ui, /useErrorToast\(message\)/);
  assert.match(host, /recent\.has\(text\)/);
  assert.match(host, /addEventListener\('invalid', invalid, true\)/);
  assert.match(host, /removeEventListener\('invalid', invalid, true\)/);
  assert.doesNotMatch(host, /\bfetch\(|localStorage|sessionStorage/);
});

test('live customer offers multiple selection but never posts an unsupported multiple-service payload', () => {
  const join = source('src/app/q/[businessSlug]/[branchSlug]/page.jsx');
  assert.match(join, /const chosen = !loading && !loadError && !missingSelection && selectedIds\.length === 1 && chosenServices\.length === 1 \? chosenServices\[0\] : null/);
  assert.match(join, /missingSelection = selectedIds\.some/);
  assert.match(join, /function toggleService\(id\)/);
  assert.match(join, /async function join\(\)\s*\{\s*if \(!chosen\) return;/);
  assert.match(join, /disabled=\{!chosen \|\| requiresPreferredStaff\}/);
  assert.match(join, /branch_service_id: offeringId, request_id/);
  assert.doesNotMatch(join, /branch_service_ids:/);
});


test('real QR join offers both staff modes without inventing a public staff contract', () => {
  const join = source('src/app/q/[businessSlug]/[branchSlug]/page.jsx');
  assert.match(join, /No preference — Best fit/);
  assert.match(join, /Choose preferred staff/);
  assert.match(join, /staffPreference\?\.scope === scope/);
  assert.match(join, /<select id="preferred-staff" disabled>/);
  assert.match(join, /if \(requiresPreferredStaff\) return;/);
  assert.doesNotMatch(join, /preferred_staff_id:|staff_id:|\/memberships\//);
});

test('preferred mode blocks the actual join function; automatic mode preserves the original request', async () => {
  const page = source('src/app/q/[businessSlug]/[branchSlug]/page.jsx');
  const handler = page.slice(page.indexOf('  async function join() {'), page.indexOf('  const countersClosed'));
  const calls = [];
  const redirects = [];
  const removed = [];
  const requests = [];
  const execute = new Function(
    'chosen', 'requiresPreferredStaff', 'setBusy', 'setError', 'getRequestId',
    'api', 'b', 'branch', 'sessionStorage', 'router',
    `${handler}\nreturn join();`
  );
  const run = (chosen, preferred) => execute(
    chosen, preferred, () => {}, () => {},
    (id) => { requests.push(id); return { key: 'pending', id: 'original-request' }; },
    async (...args) => { calls.push(args); return { tracking_url: '/t/sample' }; },
    'glow', 'dhanmondi', { removeItem: (key) => removed.push(key) },
    { push: (url) => redirects.push(url) }
  );
  await run({ id: 1, branch_service_id: 7 }, true);
  await run(null, false);
  assert.deepEqual(calls, []);
  assert.deepEqual(requests, []);
  await run({ id: 1, branch_service_id: 7 }, false);
  assert.deepEqual(calls, [[
    '/public/glow/dhanmondi/join/',
    { method: 'POST', data: { branch_service_id: 7, request_id: 'original-request' } }
  ]]);
  assert.deepEqual(requests, [7]);
  assert.deepEqual(removed, ['pending']);
  assert.deepEqual(redirects, ['/t/sample']);
});
