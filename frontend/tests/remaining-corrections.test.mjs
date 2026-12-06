import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { canAssignOffering, mappingAvailability, scopeServiceResources } from '../src/lib/service-workspace.mjs';
import { validateImportRows, granularConfigurationChecks, BRANCH_TRANSITIONS } from '../src/lib/branch-policy.mjs';
import { eligibleSampleStaff, previewDiscount, sampleBonus, sampleSummary } from '../src/lib/customer-preview.mjs';
import { appointmentSelection, appointmentStaffOptions, multiStageSlotAvailable, sampleArrivalAllowed, SAMPLE_DATE } from '../src/lib/appointment-preview.mjs';
import { SAMPLE_VISITS, branchSnapshot, detailedSampleAnalytics, sampleSatisfaction } from '../src/lib/analytics-preview.mjs';

const source = (name) => readFileSync(new URL(`../src/components/${name}.jsx`, import.meta.url), 'utf8');
const service = { id: 1, is_active: true };
const offering = { id: 2, service: 1, branch: 3, is_active: true, masterActive: true };
const counter = { id: 4, branch: 3, is_active: true };

test('assignment requires active master, offering and counter in the same branch', () => {
  assert.equal(canAssignOffering(service, offering, counter), true);
  assert.equal(canAssignOffering({ ...service, is_active: false }, offering, counter), false);
  assert.equal(canAssignOffering(service, { ...offering, is_active: false }, counter), false);
  assert.equal(canAssignOffering(service, offering, { ...counter, is_active: false }), false);
  assert.equal(canAssignOffering(service, offering, { ...counter, branch: 7 }), false);
  assert.equal(canAssignOffering(undefined, offering, counter), false);
});

test('paused and inactive mappings remain distinguishable from not assigned', () => {
  const mapping = { is_active: true };
  assert.equal(mappingAvailability({ ...offering, masterActive: false }, counter, mapping), 'Service inactive');
  assert.equal(mappingAvailability({ ...offering, is_active: false }, counter, mapping), 'Branch offering paused');
  assert.equal(mappingAvailability(offering, { ...counter, is_active: false }, mapping), 'Counter inactive');
  assert.equal(mappingAvailability(offering, counter, { is_active: false }), 'Mapping paused');
  assert.equal(mappingAvailability(offering, counter, undefined), 'Not assigned');
});

test('invalid cross-branch mapping is excluded even when both branches are authorized', () => {
  const result = scopeServiceResources({ branches: [{ id: 3 }, { id: 5 }], offerings: [offering, { ...offering, id: 6, branch: 5 }], counters: [counter], mappings: [{ id: 1, counter: 4, branch_service: 2 }, { id: 2, counter: 4, branch_service: 6 }] });
  assert.deepEqual(result.mappings.map(row => row.id), [1]);
});

test('eligibility editor distinguishes live single changes from preview and retains failed draft', () => {
  const details = source('resource-previews');
  assert.match(details, /Single change · Live update/);
  assert.match(details, /PREVIEW ONLY · No production data changed/);
  assert.match(details, /Paused \/ unavailable mappings/);
  assert.match(details, /UNASSIGNED/);
  assert.match(details, /catch \(error\) \{\s*setEligibilityError\(error\);/);
  assert.match(source('counters-workspace'), /canAssignOffering\(master, authorizedOffering, authorizedCounter\)/);
});

test('CSV entity validation flags duplicate identifiers, prefix conflicts and bad emails', () => {
  assert.ok(validateImportRows('Branches', 'name,slug,address,code\nA,a,D,C1\nB,b,D,C1').every(row => row.errors.includes('Duplicate branch code')));
  assert.ok(validateImportRows('BranchServices', 'branch_slug,service_slug,token_prefix\na,s,A\na,t,A').every(row => row.errors.includes('Duplicate token prefix within branch')));
  assert.ok(validateImportRows('Staff', 'email,branch_slug,role\ninvalid,a,STAFF')[0].errors.includes('Invalid email address'));
  assert.ok(validateImportRows('Counters', 'branch_slug,number,label\na,1,First\na,01,Second').every(row => row.errors.includes('Duplicate preview identifier')));
});

test('CSV references are validated against loaded relationships and unknowns are warnings', () => {
  const csv = 'branch_slug,counter_number,service_slug\na,1,s';
  const [unknown] = validateImportRows('CounterServices', csv);
  assert.ok(unknown.warnings.length > 0);
  const [invalid] = validateImportRows('CounterServices', csv, { branches: [{ slug: 'a' }], services: [{ slug: 's' }], counters: [{ branch_slug: 'b', number: 1 }], offerings: [{ branch_slug: 'b', service_slug: 's' }] });
  assert.ok(invalid.errors.includes('Unknown counter in loaded references'));
  assert.ok(invalid.errors.includes('Unknown branch service in loaded references'));
});

test('readiness does not certify launch or unsupplied persisted policy; archive is terminal', () => {
  const checks = granularConfigurationChecks({ branch: { id: 1, name: 'A', slug: 'a' }, services: null, offerings: null, counters: null, mappings: null, members: null });
  assert.equal(checks.find(row => row.label === 'Timezone & operating hours').value, null);
  assert.equal(checks.find(row => row.label === 'Review & launch').value, null);
  assert.deepEqual(BRANCH_TRANSITIONS.ARCHIVED, []);
});

test('sample discount math, duplicate prevention and bonus eligibility', () => {
  assert.deepEqual(previewDiscount(1000, 'percentage', 20), { discount: 200, total: 800, percent: 20 });
  assert.equal(previewDiscount(1000, 'percentage', 101), null);
  assert.equal(previewDiscount(1000, 'fixed', -1), null);
  const summary = sampleSummary(['haircut', 'wash', 'beard'], true);
  assert.equal(summary.services.length, 3);
  assert.equal(summary.total, 900);
  assert.equal(sampleBonus(summary, 'new', true).finalTotal, 810);
  assert.equal(sampleBonus(summary, 'returning', true).bonus, 0);
  assert.equal(sampleBonus(summary, 'new', false).bonus, 0);
});

test('sample staff choices keep qualification and allow unrated staff', () => {
  assert.equal(eligibleSampleStaff(['haircut', 'beard', 'facial']).length, 0);
  assert.equal(eligibleSampleStaff(['beard'], 'rated')[0].id, 'rafi');
  assert.equal(eligibleSampleStaff(['beard'], 'fastest')[0].id, 'arif');
  assert.ok(eligibleSampleStaff(['beard'], 'rated').some(row => row.rating === null));
});

test('appointment previews deduplicate package stages and require compatible operators', () => {
  const plan = appointmentSelection(['haircut', 'wash', 'beard', 'facial'], true);
  assert.equal(plan.stages.length, 4);
  assert.equal(plan.minutes, 110);
  assert.equal(appointmentStaffOptions(plan.stages.map(row => row.id)).length, 0);
  assert.equal(multiStageSlotAvailable({ date: SAMPLE_DATE, time: '09:00', stages: plan.stages, staffByService: { haircut: 'rafi', wash: 'rafi', beard: 'rafi', facial: 'rafi' } }, []), false);
  assert.equal(multiStageSlotAvailable({ date: SAMPLE_DATE, time: '09:00', stages: plan.stages, staffByService: { haircut: 'rafi', wash: 'rafi', beard: 'rafi', facial: 'sumi' } }, []), true);
  assert.equal(sampleArrivalAllowed(-16), false);
  assert.equal(sampleArrivalAllowed(11), false);
  assert.equal(sampleArrivalAllowed(-15), true);
});

test('analytics deduplicates sample visits and leaves unsupported utilization unknown', () => {
  const rows = detailedSampleAnalytics([...SAMPLE_VISITS, SAMPLE_VISITS[0]], 'counter');
  assert.ok(rows.length > 0 && rows.every(row => row.utilization === null));
  const satisfaction = sampleSatisfaction([...SAMPLE_VISITS, SAMPLE_VISITS[0]]);
  assert.equal(satisfaction.distribution.reduce((sum, row) => sum + row.count, 0), satisfaction.count);
  assert.equal(branchSnapshot({ id: 1 }, null, [{ id: 1, branch: 1 }]).active, null);
});

test('new sample-only customer and analytics screens do not introduce live API calls', () => {
  for (const component of ['service-previews', 'customer-preview', 'customer-appointment-preview', 'appointment-calendar', 'analytics-preview', 'branch-create-preview', 'branch-policy', 'business-settings-preview']) {
    assert.doesNotMatch(source(component), /\b(?:apiAll|api|fetch)\s*\(/, component);
  }
});
