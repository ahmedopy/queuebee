
from datetime import datetime
from pathlib import Path
import shutil


TARGET = (
    Path(__file__).resolve().parent
    / "src"
    / "lib"
    / "demo-api.js"
)

source = TARGET.read_text(encoding="utf-8-sig")


def replace(old, new):

    global source

    if source.count(old) != 1:
        raise RuntimeError(
            f"Source mismatch: {old[:150]}"
        )

    source = source.replace(old, new, 1)


def replace_between(start, end, new):

    global source

    if source.count(start) != 1:
        raise RuntimeError(
            f"Unexpected source marker: {start}"
        )

    a = source.index(start)
    b = source.index(end, a)

    source = source[:a] + new.rstrip() + "\n" + source[b:]


# -----------------------------------------------------
# 1. Separate authenticated business context
#    from anonymous customer session.
# -----------------------------------------------------

replace(
    "const uuid=()=>crypto.randomUUID();",
    """const ACTIVE_BUSINESS_KEY =
  'queuebee_demo_active_business_v9';

function activeBusinessId() {
  const raw = localStorage.getItem(ACTIVE_BUSINESS_KEY);
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

function setActiveBusiness(id) {
  localStorage.setItem(ACTIVE_BUSINESS_KEY, String(id));
}

const uuid=()=>crypto.randomUUID();""",
)


# -----------------------------------------------------
# 2. Strict tenant membership and branch scope.
# -----------------------------------------------------

replace_between(
    "function scoped(db,businessId)",
    "function roleChoice(",
    """
function scoped(db, businessId) {
  const user = me(db);
  const current = activeBusinessId();
  const requested = Number(businessId ?? current);

  if (
    current === null ||
    !Number.isSafeInteger(requested) ||
    requested !== current
  ) {
    fail(
      'TENANT_FORBIDDEN',
      'Business context does not match the active session.',
      403
    );
  }

  const membership = db.memberships.find(
    m => m.user === user.id &&
         m.business === requested &&
         m.is_active
  );

  if (!membership) {
    fail('TENANT_FORBIDDEN', 'Business access denied.', 403);
  }

  return membership;
}

function allowedBranches(membership) {
  if (membership.role === 'OWNER') return null;

  if (membership.all_branches === true) return null;

  if (Array.isArray(membership.branch_ids)) {
    return [...new Set(
      membership.branch_ids.map(Number)
        .filter(id => Number.isSafeInteger(id) && id > 0)
    )];
  }

  return membership.branch == null
    ? []
    : [Number(membership.branch)];
}

function branchScoped(db, membership, branchId) {
  const id = Number(branchId);

  const branch = db.branches.find(
    item => item.id === id &&
            item.business === membership.business
  );

  const scope = allowedBranches(membership);

  if (!branch || (scope !== null && !scope.includes(id))) {
    fail('BRANCH_SCOPE_DENIED', 'Branch access denied.', 403);
  }
}

function requireQueueScope(db, membership, params = {}) {
  const scope = allowedBranches(membership);

  if (scope !== null && scope.length === 0) {
    fail(
      'BRANCH_SCOPE_DENIED',
      'No branches are assigned to your account.',
      403
    );
  }

  if (params.branch != null && params.branch !== '') {
    branchScoped(db, membership, params.branch);
  }
}

function effectiveMembership(db, member) {
  const owner = member.role === 'OWNER';

  const selected = owner ? null : db.roles.find(
    role => role.id === member.role_id &&
            role.business === member.business &&
            role.code !== 'OWNER'
  );

  const permissions = owner
    ? defaultPermissions('OWNER')
    : normalizePermissions(selected?.permissions || {});

  if (!owner) {
    for (const page of ['team', 'plan', 'setup']) {
      permissions[page].edit = false;
      permissions[page].delete = false;
    }
  }

  let ids = owner || selected
    ? allowedBranches(member)
    : [];

  if (Array.isArray(ids)) {
    ids = ids.filter(id => db.branches.some(
      branch => branch.id === id &&
                branch.business === member.business
    ));
  }

  return {
    role_id: selected?.id ?? null,
    role_code: owner ? 'OWNER' : selected?.code || member.role,
    role_name: owner ? 'Owner' : selected?.name || member.role,
    permissions,
    all_branches: ids === null,
    branch_ids: ids,
  };
}

function membershipPayload(db, member) {
  const effective = effectiveMembership(db, member);
  const ids = effective.branch_ids;

  return {
    ...member,
    role_id: effective.role_id,
    role_code: effective.role_code,
    role_name: effective.role_name,
    role: member.role === 'OWNER'
      ? 'OWNER'
      : ['MANAGER', 'STAFF'].includes(effective.role_code)
        ? effective.role_code
        : 'STAFF',
    branch: ids?.length === 1 ? ids[0] : null,
    all_branches: effective.all_branches,
    branch_ids: ids,
    branches: ids === null ? [] : db.branches
      .filter(branch =>
        branch.business === member.business &&
        ids.includes(branch.id)
      )
      .map(({ id, name, slug }) => ({ id, name, slug })),
  };
}

function permissionFor(db, membership, page, action = 'view') {
  return permissionAllowed(
    effectiveMembership(db, membership).permissions,
    page,
    action
  );
}

function requirePermission(db, membership, page, action = 'view') {
  if (!permissionFor(db, membership, page, action)) {
    fail(
      'PERMISSION_DENIED',
      `You do not have ${action} access to ${page}.`,
      403
    );
  }
}
""",
)


# -----------------------------------------------------
# 3. Explicit branch assignment validation.
# -----------------------------------------------------

replace_between(
    "function validateBranchAssignment(",
    "function requireRole(",
    """
function validateBranchAssignment(db, businessId, data) {
  if (
    'branch' in data &&
    ('all_branches' in data || 'branch_ids' in data)
  ) {
    fail('VALIDATION_ERROR', 'Conflicting branch fields.', 400);
  }

  if (
    'all_branches' in data &&
    typeof data.all_branches !== 'boolean'
  ) {
    fail('VALIDATION_ERROR', 'A Boolean is required.', 400);
  }

  if (
    'branch_ids' in data &&
    !Array.isArray(data.branch_ids)
  ) {
    fail('VALIDATION_ERROR', 'Branch IDs must be an array.', 400);
  }

  const ids = Array.isArray(data.branch_ids)
    ? data.branch_ids.map(Number)
    : data.branch == null ? [] : [Number(data.branch)];

  if (new Set(ids).size !== ids.length) {
    fail('VALIDATION_ERROR', 'Duplicate branch IDs.', 400);
  }

  if (data.all_branches === true && ids.length) {
    fail('VALIDATION_ERROR', 'Conflicting branch scope.', 400);
  }

  if (ids.some(id => !db.branches.some(
    branch => branch.id === id &&
              branch.business === Number(businessId) &&
              branch.is_active
  ))) {
    fail('VALIDATION_ERROR', 'Choose valid active branches.', 400);
  }

  // Empty assignment is valid and grants no branch access.
  return ids;
}
""",
)

replace(
    "data.all_branches = data.all_branches !== false && (data.branch == null && !ids.length || data.all_branches === true);",
    "data.all_branches = data.all_branches === true;",
)

replace(
    "data.branch = data.all_branches ? null : ids[0];",
    "data.branch = !data.all_branches && ids.length === 1 ? ids[0] : null;",
)

replace(
    "const allBranches = data.all_branches === true || (data.all_branches === undefined && data.branch == null);",
    "const allBranches = data.all_branches === true;",
)

replace(
    "const branch = allBranches ? null : ids[0];",
    "const branch = !allBranches && ids.length === 1 ? ids[0] : null;",
)


# -----------------------------------------------------
# 4. Authentication and session switching.
# -----------------------------------------------------

replace(
    "localStorage.setItem(USER_KEY,u.email);",
    "localStorage.setItem(USER_KEY,u.email);\n"
    "      setActiveBusiness(business.id);",
)

replace(
    "save(db);localStorage.setItem(USER_KEY,email);",
    "save(db);localStorage.setItem(USER_KEY,email);\n"
    "      setActiveBusiness(business.id);",
)

replace(
    "if(parts[1]==='logout'){localStorage.removeItem(USER_KEY);return {detail:'Logged out'};}",
    """if(parts[1]==='logout'){
      localStorage.removeItem(USER_KEY);
      localStorage.removeItem(ACTIVE_BUSINESS_KEY);
      return {detail:'Logged out'};
    }

    if(parts[1]==='switch-business' && method==='POST'){
      const user = me(db);

      if (user.must_change_password) {
        fail('PASSWORD_CHANGE_REQUIRED',
          'Change your temporary password first.', 403);
      }

      const id = Number(data?.business_id);

      if (
        Object.keys(data || {}).some(key => key !== 'business_id') ||
        typeof data?.business_id === 'boolean' ||
        !Number.isSafeInteger(id) ||
        id <= 0
      ) {
        fail('VALIDATION_ERROR', 'Invalid business ID.', 400);
      }

      const member = db.memberships.find(
        m => m.user === user.id &&
             m.business === id &&
             m.is_active
      );

      if (!member) {
        fail('TENANT_FORBIDDEN', 'Business access denied.', 403);
      }

      const effective = effectiveMembership(db, member);

      setActiveBusiness(id);

      return {
        business_id: id,
        ...effective,
      };
    }""",
)


# -----------------------------------------------------
# 5. New auth/me response fields.
# -----------------------------------------------------

replace(
    "memberships:db.memberships.filter(m=>m.user===user.id&&m.is_active)",
    "business_id:activeBusinessId(),"
    "memberships:db.memberships"
    ".filter(m=>m.user===user.id&&m.is_active)"
    ".map(m=>membershipPayload(db,m))",
)


# -----------------------------------------------------
# 6. New business creation updates the session.
# -----------------------------------------------------

replace(
    "if(method==='POST'){const u=me(db),{business,subscription}=makeBusiness(db,u,",
    "if(method==='POST'){const u=me(db);"
    "requireRole(scoped(db,activeBusinessId()),['OWNER']);"
    "const {business,subscription}=makeBusiness(db,u,",
)

replace(
    "save(db);return {...business,plan:subscription.plan,plan_code:subscription.plan,ends_at:subscription.ends_at};",
    "save(db);setActiveBusiness(business.id);"
    "return {...business,plan:subscription.plan,"
    "plan_code:subscription.plan,ends_at:subscription.ends_at};",
)

replace(
    "const list=scopeRecords(db,'businesses');",
    """const list=scopeRecords(db,'businesses').map(business=>{
      const member=db.memberships.find(m=>
        m.user===me(db).id &&
        m.business===business.id &&
        m.is_active
      );

      const effective=effectiveMembership(db,member);

      const row={
        ...business,
        role:member.role,
        role_code:effective.role_code,
        role_name:effective.role_name,
      };

      if(member.role!=='OWNER') delete row.business_code;

      return row;
    });""",
)

replace(
    "const b = Number(params.business), m = scoped(db, b);",
    "const b = Number(params.business ?? activeBusinessId()), "
    "m = scoped(db, b);",
)


# -----------------------------------------------------
# 7. Effective permissions endpoint.
# -----------------------------------------------------

replace_between(
    "  if (root === 'permissions' && parts[1] === 'effective'",
    "  if (root === 'roles')",
    """
  if (
    root === 'permissions' &&
    parts[1] === 'effective' &&
    method === 'GET'
  ) {
    return effectiveMembership(db, m);
  }
""",
)


# -----------------------------------------------------
# 8. Empty queue scope and explicit branch filters.
# -----------------------------------------------------

replace(
    "requirePermission(db,m,'reports','view');const date=",
    "requirePermission(db,m,'reports','view');"
    "requireQueueScope(db,m,params);const date=",
)

replace(
    "requirePermission(db,m,'queue',parts[2]&&method==='POST'?'edit':'view');",
    "requirePermission(db,m,'queue',parts[2]&&method==='POST'?'edit':'view');"
    "\n    requireQueueScope(db,m,params);",
)

replace(
    "requirePermission(db,m,'queue',parts[2]==='close'?'edit':'view');",
    "requirePermission(db,m,'queue',method==='POST'?'edit':'view');"
    "\n    requireQueueScope(db,m,params);",
)

replace(
    "if(m.role==='STAFF')requireRole(m);",
    "if(effectiveMembership(db,m).role_code==='STAFF')"
    "fail('PERMISSION_DENIED','Staff cannot close queue days.',403);",
)

replace(
    "requirePermission(db,m,'queue','edit');",
    "requirePermission(db,m,'queue','edit');"
    "\n    requireQueueScope(db,m,params);",
)


# -----------------------------------------------------
# 9. Read-only branch and counter dependencies.
# -----------------------------------------------------

replace(
    "    requirePermission(db, m, page, action);",
    """
    let lookup = null;

    if (!permissionFor(db, m, page, action)) {
      if (
        method === 'GET' &&
        table === 'branches' &&
        ['queue','services','counters','reports','team'].some(
          page => permissionFor(db,m,page,'view')
        )
      ) {
        lookup = 'branch';
      } else if (
        method === 'GET' &&
        table === 'counters' &&
        !parts[1] &&
        permissionFor(db,m,'queue','view')
      ) {
        lookup = 'operational-counter';
      } else if (
        method === 'GET' &&
        table === 'counters' &&
        !parts[1] &&
        permissionFor(db,m,'services','view')
      ) {
        lookup = 'counter';
      } else {
        requirePermission(db,m,page,action);
      }
    }
""".rstrip(),
)

replace(
    "    if(method==='GET'){\n      if(parts[1])return rows.find",
    """
    if(table==='services' && allowedBranches(m)?.length === 0) {
      rows = [];
    }

    if(method==='GET'){
      if(table==='memberships') {
        rows=rows.map(member=>membershipPayload(db,member));
      }

      if(lookup==='branch') {
        rows=rows.map(({id,name,slug,is_active})=>({
          id,name,slug,is_active
        }));
      }

      if(lookup==='counter') {
        rows=rows.map(({id,number,label,branch})=>({
          id,number,label,branch
        }));
      }

      if(lookup==='operational-counter') {
        rows=rows.map(({id,number,label,branch,is_active,is_open})=>({
          id,number,label,branch,is_active,is_open
        }));
      }

      if(parts[1])return rows.find""",
)


# -----------------------------------------------------
# 10. Do not allow implicit shared catalog writes.
# -----------------------------------------------------

replace(
    "    if (table === 'memberships' && method !== 'GET') requireRole(m, ['OWNER']);",
    """    if (table === 'memberships' && method !== 'GET') {
      requireRole(m, ['OWNER']);
    }

    if (
      method !== 'GET' &&
      (
        table === 'services' ||
        (table === 'branches' && method === 'POST')
      ) &&
      allowedBranches(m) !== null
    ) {
      fail('BRANCH_SCOPE_DENIED',
        'Business-wide branch access is required.',403);
    }

    if (method === 'POST') {
      if (table === 'counters' || table === 'branchServices') {
        branchScoped(db,m,data.branch);
      }

      if (table === 'branchServices' && !db.services.some(
        service=>service.id===Number(data.service) &&
                 service.business===b
      )) {
        fail('VALIDATION_ERROR','Invalid service.',400);
      }

      if (table === 'counterServices') {
        const counter=db.counters.find(c=>c.id===Number(data.counter));
        const offering=db.branchServices.find(
          o=>o.id===Number(data.branch_service)
        );

        if (!counter || !offering || counter.branch!==offering.branch) {
          fail('INVALID_MAPPING','Invalid counter mapping.',400);
        }

        branchScoped(db,m,counter.branch);
      }
    }""",
)


# -----------------------------------------------------
# 11. Preserve memberships on removal.
# -----------------------------------------------------

replace(
    "    arr.splice(arr.indexOf(existing),1);save(db);return null;}",
    """    if(table==='memberships'){
      existing.is_active=false;
      save(db);
      return null;
    }
    arr.splice(arr.indexOf(existing),1);save(db);return null;}""",
)


# -----------------------------------------------------
# 12. Save only after all replacements succeed.
# -----------------------------------------------------

stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

backup = TARGET.with_name(
    f"demo-api.js.pre_workspace_{stamp}.bak"
)

shutil.copy2(TARGET, backup)

temporary = TARGET.with_name(
    "demo-api.js.workspace.tmp"
)

temporary.write_text(source, encoding="utf-8")
temporary.replace(TARGET)

print(f"Backup: {backup}")
print(f"Updated: {TARGET}")
print("DEMO_WORKSPACE_PATCH: SUCCESS")
