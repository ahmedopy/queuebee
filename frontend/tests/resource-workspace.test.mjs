import test from 'node:test';
import assert from 'node:assert/strict';
import { applyPermissionColumn, eligiblePermissionPages } from '../src/lib/permission-selection.mjs';
import { defaultPermissions } from '../src/lib/permissions.mjs';

test('bulk edit and delete selection exclude protected pages and establish view access', () => {
  for (const action of ['edit', 'delete']) {
    const original = defaultPermissions('STAFF');
    const next = applyPermissionColumn(original, action, true);
    for (const key of ['team', 'plan', 'setup', 'reports']) {
      assert.deepEqual(next[key], original[key]);
      assert.equal(eligiblePermissionPages(action).some((page) => page.key === key), false);
    }
    for (const { key } of eligiblePermissionPages(action)) {
      assert.equal(next[key].view, true);
      assert.equal(next[key][action], true);
    }
    assert.equal(original.branches[action], false);
  }
});

test('clearing view in bulk clears dependent edit and delete permissions', () => {
  const original = defaultPermissions('MANAGER');
  const next = applyPermissionColumn(original, 'view', false);
  for (const page of eligiblePermissionPages('view')) {
    assert.deepEqual(next[page.key], { view: false, edit: false, delete: false });
  }
  assert.equal(original.queue.edit, true);
});

test('unknown permission actions cannot change permissions', () => {
  const original = defaultPermissions('STAFF');
  assert.deepEqual(applyPermissionColumn(original, 'admin', true), original);
});
