import test from 'node:test';
import assert from 'node:assert/strict';
import { getCounterGuidance, getServiceGuidance } from '../src/lib/setup-guidance.mjs';

const b = { id: 1, name: 'Main', is_active: true };
const s = { id: 2, name: 'Haircut', is_active: true };
const o = { id: 3, branch: b.id, service: s.id, is_active: true };
const c = { id: 4, branch: b.id, number: 1, is_active: true, is_open: true };
const m = { id: 5, counter: c.id, branch_service: o.id, is_active: true };
const ready = () => ({role:'OWNER', branches:[b], services:[s], offerings:[o], counters:[c], mappings:[m]});

const check = (name, setup, expected) => test(name, () => assert.equal(getCounterGuidance(setup).key, expected));
check('owner: no branch -> create branch', { ...ready(), branches:[] }, 'branch');
check('manager: no branch -> request branch access', { ...ready(), role:'MANAGER', branches:[] }, 'branch-access');
check('staff: no branch -> request branch access', { ...ready(), role:'STAFF', branches:[] }, 'branch-access');
check('owner: no service -> create service', { ...ready(), services:[] }, 'service');
check('owner: inactive service -> create service', { ...ready(), services:[{...s,is_active:false}] }, 'service');
check('owner: no branch offering -> configure offering', { ...ready(), offerings:[] }, 'offering');
check('owner: no counter -> create counter', { ...ready(), counters:[], mappings:[] }, 'counter');
check('owner: inactive counter -> activate', { ...ready(), counters:[{...c,is_active:false}] }, 'activate');
check('owner: unmapped counter -> configure eligibility', { ...ready(), mappings:[] }, 'mapping');
check('owner: inactive mapping -> configure eligibility', { ...ready(), mappings:[{...m,is_active:false}] }, 'mapping');
check('owner: mapped but closed counter -> open counter', { ...ready(), counters:[{...c,is_open:false}] }, 'open');
check('owner: mapped and open counter -> ready', ready(), 'ready');
check('staff: no counter -> wait for configuration', { ...ready(), role:'STAFF', counters:[] }, 'staff-wait');
check('staff: counter closed -> open', { ...ready(), role:'STAFF', counters:[{...c,is_open:false}] }, 'open');
check('staff: open counter -> live queue', { ...ready(), role:'STAFF' }, 'ready');

// A non-eligible counter being open cannot make the queue operational.
// The only mapped/eligible counter is still closed in this scenario.
test('owner: opening an unmapped counter does NOT count as ready', () => {
  const config={...ready(), counters:[{id:9,branch:1,is_active:true,is_open:true},{...c,is_open:false}]};
  const guidance=getCounterGuidance(config);
  assert.equal(guidance.key,'open');
  assert.equal(guidance.steps.find(x=>x.label==='Open counter').done,false);
  assert.equal(guidance.targetCounterId, c.id);
});

test('service guidance: search with no results suggests clearing search',()=>{
  const result=getServiceGuidance({tab:'services',search:'missing'});
  assert.equal(result.action,'clear');
});
test('service guidance: offerings require a branch first',()=>{
  const result=getServiceGuidance({tab:'offerings',role:'OWNER',branches:[],services:[s]});
  assert.equal(result.action,'branch');
});
test('service guidance: offerings require an active service',()=>{
  const result=getServiceGuidance({tab:'offerings',role:'OWNER',branches:[b],services:[{...s,is_active:false}]});
  assert.equal(result.action,'service');
});
test('service guidance: mappings require a counter first',()=>{
  const result=getServiceGuidance({tab:'mappings',counters:[],offerings:[o]});
  assert.equal(result.action,'counter');
});
