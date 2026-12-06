import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { updateGroupSelection } from '../src/lib/selection.mjs';

const source = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('page select-all preserves selections from other pages and excludes unauthorized IDs', () => {
  assert.deepEqual(updateGroupSelection([1], [2, 3, 999], [1, 2, 3, 4], true), ['1', '2', '3']);
  assert.deepEqual(updateGroupSelection([1, 2, 3, 999], [2, 3], [1, 2, 3, 4], false), ['1']);
});

test('global and contextual service workspaces share the same implementation', () => {
  assert.match(source('src/app/app/services/page.jsx'), /<ServicesWorkspace\s*\/>/);
  assert.match(source('src/components/branch-workspace.jsx'), /<ServicesWorkspace branchId=\{branch.id\}/);
  assert.match(source('src/components/services-workspace.jsx'), /can\('branches', 'view'\) && canAccessBranch\(branchId\)/);
});

test('future package and advanced settings previews have no production API or persistence', () => {
  const preview = source('src/components/service-previews.jsx');
  assert.doesNotMatch(preview, /\b(?:apiAll|api|fetch|localStorage|sessionStorage)\s*[.(]/);
  assert.match(preview, /Design preview · no live changes/);
  assert.match(preview, /not included in the existing service save payload/);
});

import {
  activeCounterMappingCount,
  scopeServiceResources,
  servicesOfferedAtBranch,
} from '../src/lib/service-workspace.mjs';

test('branch service workspace scopes offerings, counters and mappings to the selected branch', () => {
  const scoped = scopeServiceResources({
    branches: [{ id: 1 }, { id: 2 }],
    offerings: [
      { id: 11, branch: 1, service: 5 },
      { id: 12, branch: 2, service: 5 },
    ],
    counters: [
      { id: 21, branch: 1 },
      { id: 22, branch: 2 },
    ],
    mappings: [
      { id: 31, counter: 21, branch_service: 11 },
      { id: 32, counter: 22, branch_service: 12 },
    ],
    branchId: 1,
  });
  assert.deepEqual(scoped.branches.map((item) => item.id), [1]);
  assert.deepEqual(scoped.offerings.map((item) => item.id), [11]);
  assert.deepEqual(scoped.counters.map((item) => item.id), [21]);
  assert.deepEqual(scoped.mappings.map((item) => item.id), [31]);
});

test('branch context lists existing master services and does not create duplicate Service records', () => {
  const services = [{ id: 1, name: 'Consultation' }, { id: 2, name: 'Dental' }];
  const offerings = [{ id: 10, branch: 4, service: 1 }, { id: 11, branch: 5, service: 2 }];
  assert.deepEqual(servicesOfferedAtBranch(services, offerings, 4).map((item) => item.id), [1]);
  const workspace = source('src/components/services-workspace.jsx');
  assert.match(workspace, /Add existing service/);
  assert.match(workspace, /api\(editing\.mode === 'create' \? '\/branch-services\/'/);
  assert.doesNotMatch(workspace.slice(workspace.indexOf('function openAddExistingService'), workspace.indexOf('async function submit')), /api\(/);
});

test('service detail uses one contextual workflow and keeps relationship records distinct', () => {
  const workspace = source('src/components/services-workspace.jsx');
  assert.doesNotMatch(workspace, /const TABS\s*=/);
  assert.doesNotMatch(workspace, /Manage offerings|Manage eligibility/);
  assert.match(workspace, /Branch availability & counter eligibility/);
  assert.match(workspace, /Add to branch/);
  assert.match(workspace, /Edit prefix/);
  assert.match(workspace, /Configure eligibility/);
  assert.match(workspace, /PREVIEW ONLY/);
  assert.match(workspace, /\/branch-services\//);
  assert.match(workspace, /\/counter-services\//);
});

test('counter eligibility opens in counter context and never navigates to global mappings', () => {
  const counters = source('src/components/counters-workspace.jsx');
  const details = source('src/components/resource-previews.jsx');
  assert.doesNotMatch(counters, /\/app\/services\?tab=mappings/);
  assert.doesNotMatch(details, /\/app\/services\?tab=mappings/);
  assert.match(counters, /onToggleEligibility=/);
  assert.match(details, /Select all eligible services/);
  assert.match(details, /Batch change · PREVIEW ONLY/);
  assert.match(details, /changes\.length === 1/);
});

test('service mapping counts include only active CounterService records', () => {
  assert.equal(activeCounterMappingCount({ id: 3, is_active: true }, [
    { id: 1, service: 3, branch: 1, is_active: true },
    { id: 2, service: 3, branch: 1, is_active: true },
  ], [
    { counter: 8, branch_service: 1, is_active: true },
    { counter: 9, branch_service: 2, is_active: false },
    { counter: 10, branch_service: 2, is_active: true },
  ], [8, 9, 10].map(id => ({ id, branch: 1, is_active: true }))), 2);
});

test('live eligibility and counter state remain fail-closed when backend flags are unknown', () => {
  const services = source('src/components/services-workspace.jsx');
  const counters = source('src/components/counters-workspace.jsx');
  const details = source('src/components/resource-previews.jsx');
  assert.match(services, /targetCounter\.is_active === true/);
  assert.match(services, /branchOffering\.is_active === true/);
  assert.match(counters, /mappingAvailability\(offering, counter, mapping, master\) === 'Assigned'/);
  assert.match(source('src/lib/service-workspace.mjs'), /mapping\.is_active === true \? 'Assigned' : 'Unknown eligibility'/);
  assert.match(details, /counter\.is_active === true && counter\.is_open === true/);
  assert.match(details, /Open does not mean available/);
  assert.match(details, /Unknown/);
});

test('service and counter guidance no longer points to removed Services relationship tabs', () => {
  const guidance = source('src/lib/setup-guidance.mjs');
  const counters = source('src/components/counters-workspace.jsx');
  assert.doesNotMatch(guidance, /\/app\/services\?tab=/);
  assert.doesNotMatch(counters, /\/app\/services\?tab=/);
  assert.match(counters, /guidance\.key === 'mapping'/);
});
