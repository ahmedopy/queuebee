
import definition from './permission.json' with { type: 'json' };

export const PERMISSION_PAGES = definition.pages;
export const PERMISSION_ACTIONS = definition.actions;
export const ROLE_DEFAULTS = definition.defaults;

export function normalizePermissions(input = {}) {
  const result = {};

  for (const page of PERMISSION_PAGES) {
    const value = input?.[page.key] || {};

    result[page.key] = Object.fromEntries(
      PERMISSION_ACTIONS.map(action => [
        action,
        Array.isArray(value)
          ? value.includes(action)
          : value[action] === true,
      ])
    );

    if (!result[page.key].view) {
      result[page.key].edit = false;
      result[page.key].delete = false;
    }
  }

  return result;
}

export function defaultPermissions(role = 'STAFF') {
  return normalizePermissions(ROLE_DEFAULTS[role] || {});
}

export function permissionAllowed(
  permissions,
  page,
  action = 'view'
) {
  return (
    PERMISSION_ACTIONS.includes(action) &&
    permissions?.[page]?.view === true &&
    permissions?.[page]?.[action] === true
  );
}

function validBranchId(value) {
  if (
    typeof value !== 'number' &&
    typeof value !== 'string'
  ) return false;

  return (
    Number.isSafeInteger(Number(value)) &&
    Number(value) > 0
  );
}

function normalizeIds(values) {
  if (!Array.isArray(values)) return [];

  return [...new Set(
    values.filter(validBranchId).map(Number)
  )].sort((a, b) => a - b);
}

export function normalizeEffectiveAccess(payload, role) {
  const effective = payload?.effective || payload || {};

  const allBranches =
    effective.all_branches === true;

  return {
    permissions: normalizePermissions(
      effective.permissions || {}
    ),

    roleId:
      effective.role_id ?? effective.role?.id ?? null,

    roleCode:
      effective.role_code || null,

    roleName:
      effective.role_name ||
      effective.role?.name ||
      null,

    branchIds: allBranches
      ? null
      : normalizeIds(effective.branch_ids),

    allBranches,

    source: 'backend',
  };
}

// Preserve the existing export for compatibility.
// Production WorkspaceProvider will not use it.
export function legacyEffectiveAccess(role) {
  return {
    permissions: normalizePermissions({}),
    roleId: null,
    roleCode: role,
    roleName: role,
    branchIds: [],
    allBranches: false,
    source: 'legacy',
  };
}

export function branchIdsFromMembership(membership) {
  if (!membership) return [];

  if (membership.all_branches === true) {
    return null;
  }

  if (Array.isArray(membership.branch_ids)) {
    return normalizeIds(membership.branch_ids);
  }

  if (Array.isArray(membership.branches)) {
    return normalizeIds(
      membership.branches.map(
        branch => branch?.id ?? branch
      )
    );
  }

  // Read the old single-branch field for display only
  // when no v9 branch assignment fields are present.
  if (
    'branch_ids' in membership ||
    'all_branches' in membership
  ) {
    return [];
  }

  const branch =
    membership.branch?.id ??
    membership.branch ??
    membership.branch_id;

  return validBranchId(branch)
    ? [Number(branch)]
    : [];
}

export function hasBranchAccess({
  access,
  branchId,
}) {
  if (
    !access ||
    access.source !== 'backend' ||
    !validBranchId(branchId)
  ) {
    return false;
  }

  if (access.allBranches === true) {
    return true;
  }

  return normalizeIds(access.branchIds).includes(
    Number(branchId)
  );
}
