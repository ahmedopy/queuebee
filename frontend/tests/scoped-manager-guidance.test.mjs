import test from 'node:test';
import assert from 'node:assert/strict';
import { canManageGlobalServices, getCounterGuidance, getServiceGuidance } from '../src/lib/setup-guidance.mjs';

const branch = {id:1};
const service = {id:2,is_active:true};
const counter = {id:3,branch:1,is_active:true,is_open:false};
const offering = {id:4,branch:1,service:2,is_active:true};
const scoped = {role:'MANAGER',branchScope:1,branches:[branch],counters:[counter]};

test('global services: owner and unscoped manager can modify',()=>{
  assert.equal(canManageGlobalServices('OWNER',1),true);
  assert.equal(canManageGlobalServices('MANAGER',null),true);
});
test('global services: scoped manager, staff and unknown role cannot modify',()=>{
  assert.equal(canManageGlobalServices('MANAGER',1),false);
  assert.equal(canManageGlobalServices('MANAGER','1'),false);
  assert.equal(canManageGlobalServices('STAFF',null),false);
  assert.equal(canManageGlobalServices(null,null),false);
});
for(const tab of ['services','offerings','mappings']) {
  test(`scoped manager: ${tab} without active service requests authorized help`,()=>{
    const result=getServiceGuidance({...scoped,tab,services:[]});
    assert.equal(result.action,null);
    assert.equal(result.actionLabel,null);
    assert.match(result.description,/business owner/);
  });
}
test('scoped manager: inactive service does not offer create action',()=>{
  assert.equal(getServiceGuidance({...scoped,tab:'offerings',services:[{...service,is_active:false}]}).action,null);
});
test('scoped manager: counter guidance does not link to service creation',()=>{
  for(const services of [[],[{...service,is_active:false}]]) {
    const result=getCounterGuidance({...scoped,services});
    assert.equal(result.key,'service-access');
    assert.equal(result.href,null);
    assert.equal(result.actionLabel,null);
  }
});
test('scoped manager: branch offering setup remains available',()=>{
  assert.equal(getServiceGuidance({...scoped,tab:'offerings',services:[service]}).action,'offering');
  assert.equal(getCounterGuidance({...scoped,services:[service]}).key,'offering');
});
test('scoped manager: mapping setup remains available',()=>{
  assert.equal(getServiceGuidance({...scoped,tab:'mappings',services:[service],offerings:[offering]}).action,'mapping');
  assert.equal(getCounterGuidance({...scoped,services:[service],offerings:[offering]}).key,'mapping');
});
test('business-wide manager: service creation guidance remains available',()=>{
  const global={...scoped,branchScope:null};
  assert.equal(getServiceGuidance({...global,tab:'services'}).action,'service');
  assert.equal(getServiceGuidance({...global,tab:'offerings'}).action,'service');
  assert.equal(getCounterGuidance(global).key,'service');
});
test('scoped manager: search can still be cleared',()=>{
  assert.equal(getServiceGuidance({...scoped,tab:'services',search:'missing'}).action,'clear');
});
