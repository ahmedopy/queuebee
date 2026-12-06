import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync,readFileSync } from 'node:fs';
const root=new URL('../src/app/',import.meta.url);
const pages=['login/page.jsx','register/page.jsx','app/page.jsx','app/setup/page.jsx','app/branches/page.jsx','app/services/page.jsx','app/counters/page.jsx','app/staff/page.jsx','app/queue/page.jsx','app/reports/page.jsx','app/plan/page.jsx','q/[businessSlug]/[branchSlug]/page.jsx','t/[trackingToken]/page.jsx','display/[businessSlug]/[branchSlug]/page.jsx'];
test('all thirteen document routes and the additional counters route exist',()=>{for(const page of pages)assert.ok(existsSync(new URL(page,root)),`${page} missing`);assert.equal(pages.length,14);});
test('public and staff polling intervals match spec',()=>{const read=(name)=>readFileSync(new URL(name,root),'utf8');assert.match(read('t/[trackingToken]/page.jsx'),/\],8000\)/);assert.match(read('display/[businessSlug]/[branchSlug]/page.jsx'),/\],5000\)/);assert.match(read('app/queue/page.jsx'),/\],5000\)/);});

test('public registration has no role selector; owner creates team users',()=>{
  const register=readFileSync(new URL('register/page.jsx',root),'utf8');
  const staff=readFileSync(new URL('app/staff/page.jsx',root),'utf8');
  const login=readFileSync(new URL('login/page.jsx',root),'utf8');
  assert.doesNotMatch(register,/account-type-grid|joining a team|setAccountType/);
  assert.match(register,/register-business/);
  assert.match(register,/business_code/);
  assert.match(staff,/temporary_password/);
  assert.match(staff,/Create team account/);
  assert.match(login,/business_code/);
  assert.ok(existsSync(new URL('change-password/page.jsx',root)));
});

test('signup and plan management use the new business-scoped subscription contract',()=>{
 const register=readFileSync(new URL('register/page.jsx',root),'utf8');
 const plan=readFileSync(new URL('app/plan/page.jsx',root),'utf8');
 const setup=readFileSync(new URL('app/setup/page.jsx',root),'utf8');
 assert.match(register,/register-business/);
 assert.match(register,/plan_code/);
 assert.doesNotMatch(register,/joining a team/i);
 assert.match(setup,/plan_code/);
 assert.match(plan,/subscription\/change-plan/);
 assert.match(plan,/PlanChooser/);
});
