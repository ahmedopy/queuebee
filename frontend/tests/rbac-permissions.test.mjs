import test from 'node:test';
import assert from 'node:assert/strict';

import {
  defaultPermissions,
  normalizePermissions,
  normalizeEffectiveAccess,
  legacyEffectiveAccess,
  permissionAllowed,
  branchIdsFromMembership,
  hasBranchAccess,
} from '../src/lib/permissions.mjs';

test('no effective access means no branch access', () => {
  assert.equal(
    hasBranchAccess({
      role: 'OWNER',
      membership: { all_branches: true },
      access: null,
      branchId: 4,
    }),
    false
  );
});

test('all non-owner roles fail closed with empty scope', () => {
  for (const role of [
    'MANAGER',
    'STAFF',
    'SUPERVISOR',
  ]) {
    const access = normalizeEffectiveAccess({
      role_code: role,
      permissions: defaultPermissions('MANAGER'),
      all_branches: false,
      branch_ids: [],
    });

    assert.deepEqual(access.branchIds, []);

    assert.equal(
      hasBranchAccess({ access, branchId: 4 }),
      false
    );
  }
});

test('multiple branches allow only assigned IDs', () => {
  const access = normalizeEffectiveAccess({
    role_code: 'SUPERVISOR',
    all_branches: false,
    branch_ids: [4, 9],
  });

  assert.equal(
    hasBranchAccess({ access, branchId: 4 }),
    true
  );

  assert.equal(
    hasBranchAccess({ access, branchId: 9 }),
    true
  );

  assert.equal(
    hasBranchAccess({ access, branchId: 5 }),
    false
  );
});

test('explicit all branches works for every role', () => {
  for (const role of [
    'OWNER',
    'MANAGER',
    'STAFF',
    'SUPERVISOR',
  ]) {
    const access = normalizeEffectiveAccess({
      role_code: role,
      all_branches: true,
      branch_ids: null,
    });

    assert.equal(
      hasBranchAccess({ access, branchId: 4 }),
      true
    );
  }
});

test('stale membership cannot override latest effective scope', () => {
  const access = normalizeEffectiveAccess({
    role_code: 'MANAGER',
    all_branches: false,
    branch_ids: [],
  });

  assert.equal(
    hasBranchAccess({
      access,
      membership: { all_branches: true },
      branchId: 4,
    }),
    false
  );

  assert.deepEqual(
    branchIdsFromMembership({
      branch: null,
      all_branches: false,
    }),
    []
  );
});

test('missing permission API cannot grant default owner permissions', () => {
  const access = normalizeEffectiveAccess(
    {},
    'OWNER'
  );

  assert.equal(
    permissionAllowed(
      access.permissions,
      'team',
      'edit'
    ),
    false
  );

  assert.equal(
    permissionAllowed(
      legacyEffectiveAccess('OWNER').permissions,
      'team',
      'edit'
    ),
    false
  );
});

test('delete permission does not imply edit permission', () => {
  const permissions = normalizePermissions({
    services: {
      view: true,
      edit: false,
      delete: true,
    },
  });

  assert.equal(
    permissionAllowed(
      permissions,
      'services',
      'delete'
    ),
    true
  );

  assert.equal(
    permissionAllowed(
      permissions,
      'services',
      'edit'
    ),
    false
  );
});

test('edit and delete require view permission', () => {
  const permissions = normalizePermissions({
    services: {
      view: false,
      edit: true,
      delete: true,
    },
  });

  assert.equal(permissions.services.edit, false);
  assert.equal(permissions.services.delete, false);
});