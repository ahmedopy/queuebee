import test from 'node:test';
import assert from 'node:assert/strict';
import {listResults,slugify,statusLabel,duration,branchIdOf,isAuthorizedBranch} from '../src/lib/format.mjs';
test('slugify produces safe lowercase slug',()=>assert.equal(slugify('Bright Side — Health!'),'bright-side-health'));
test('paginated DRF list extraction',()=>assert.deepEqual(listResults({count:1,results:[{id:4}]}),[{id:4}]));
test('roles recognize scoped branches',()=>{assert.equal(isAuthorizedBranch('STAFF',{branch:1},2),false);assert.equal(isAuthorizedBranch('OWNER',{branch:1},2),true);});
test('status labels and nullable durations',()=>{assert.equal(statusLabel('NO_SHOW'),'No-show');assert.equal(duration(null),'—');assert.equal(duration(125),'2m 5s');});
