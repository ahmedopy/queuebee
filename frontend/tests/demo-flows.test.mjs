import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { webcrypto } from 'node:crypto';
import { todayDhaka, slugify, ACTIVE_STATUSES } from '../src/lib/format.mjs';
import {
  defaultPermissions,
  normalizePermissions,
  permissionAllowed,
} from '../src/lib/permissions.mjs';

// Dependency-free harness for the browser-only preview adapter. This validates
// its actual source without requiring a Next.js dev server or npm registry.
class ApiError extends Error {
  constructor(code, detail, status = 0, fields = {}, payload = {}) {
    super(detail); Object.assign(this, { code, status, fields, payload });
  }
}
function fakeStorage() { const values = new Map(); return { getItem: key => values.get(key) || null, setItem: (key, value) => values.set(key, String(value)), removeItem: key => values.delete(key) }; }
function preview() {
  const file = new URL(
    '../src/lib/demo-api.js',
    import.meta.url
  );

  const source = readFileSync(file, 'utf8')
    .replace(/^import .*;$/gm, '')
    .replace(/^export /gm, '')
    + '\nthis.demoRequest = demoRequest;';

  const context = {
    ApiError,
    todayDhaka,
    slugify,
    ACTIVE_STATUSES,

    // RBAC dependencies
    defaultPermissions,
    normalizePermissions,
    permissionAllowed,

    crypto: webcrypto,
    localStorage: fakeStorage(),
    sessionStorage: fakeStorage(),
    setTimeout,
    Date,
    JSON,
    Number,
    String,
    Math,
  };

  vm.createContext(context);

  vm.runInContext(source, context, {
    filename: 'demo-api.js',
  });

  return {
    request: (path, options) =>
      context.demoRequest(path, options),
    context,
  };
}

test('preview: login, IDempotent join, same-session cancellation and reports', async () => {
  const { request } = preview();
  const login = await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  assert.equal(login.email, 'owner@queuebee.demo');
  const offerings = await request('/public/brightside-health/dhanmondi/services/');
  assert.equal(offerings.services.length, 3);
  const requestId = webcrypto.randomUUID();
  const join = () => request('/public/brightside-health/dhanmondi/join/', { method: 'POST', data: { branch_service_id: 2, request_id: requestId } });
  const ticket = await join(), retry = await join();
  assert.equal(ticket.tracking_token, retry.tracking_token);
  assert.match(ticket.display_token, /^B-\d{3,}$/);
  const tracked = await request(`/public/tickets/${ticket.tracking_token}/`);
  assert.equal(tracked.can_cancel, true);
  assert.equal(typeof tracked.number_ahead, 'number');
  const cancelled = await request(`/public/tickets/${ticket.tracking_token}/cancel/`, { method: 'POST' });
  assert.equal(cancelled.status, 'CANCELLED');
  const report = await request('/reports/overview/', { params: { business: 1, branch: 1, date: todayDhaka() } });
  assert.ok(report.total > 0);
});

test('preview: counter busy, quotas and owner signup without role selector', async () => {
  const { request } = preview();
  await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  await assert.rejects(() => request('/counters/1/call-next/', { method: 'POST', params: { business: 1 } }), e => e.code === 'COUNTER_BUSY');
  const first = await request('/branches/', { method: 'POST', params: { business: 1 }, data: { name: 'Mirpur', slug: 'mirpur' } });
  assert.equal(first.slug, 'mirpur');
  await assert.rejects(() => request('/branches/', { method: 'POST', params: { business: 1 }, data: { name: 'Uttara', slug: 'uttara' } }), e => e.code === 'PLAN_LIMIT_REACHED');
  await assert.rejects(() => request('/auth/register/', { method: 'POST', data: { email: 'independent-staff@example.com', password: 'password123' } }), e => e.code === 'REGISTRATION_DISABLED');
});

test('owner creates staff and manager logins, each requires business code', async () => {
  const { request } = preview();
  await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  for (const [email, role] of [['candidate-staff@queuebee.dev', 'STAFF'], ['candidate-manager@queuebee.dev', 'MANAGER']]) {
    const attached = await request('/memberships/', { method: 'POST', params: { business: 1 }, data: { email, temporary_password: 'FirstLogin123', role, branch: 1 } });
    assert.equal(attached.role, role);
    await assert.rejects(() => request('/auth/login/', { method: 'POST', data: { email, password: 'FirstLogin123', business_code: 'QB-WRONG' } }), e => e.code === 'INVALID_CREDENTIALS');
    const login = await request('/auth/login/', { method: 'POST', data: { email, password: 'FirstLogin123', business_code: 'QB-BRIGHT1' } });
    assert.equal(login.must_change_password, true);
    const before = await request('/auth/me/');
    assert.equal(before.must_change_password, true);
    await assert.rejects(() => request('/tickets/', { params: { business: 1 } }), e => e.code === 'PASSWORD_CHANGE_REQUIRED');
    await request('/auth/change-password/', { method: 'POST', data: { current_password: 'FirstLogin123', new_password: 'PersonalSecret123' } });
    const after = await request('/auth/me/');
    assert.equal(after.must_change_password, false);
    assert.equal(after.memberships.length, 1);
    assert.equal(after.memberships[0].role, role);
    assert.equal(after.memberships[0].business, 1);
    await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  }
});

test('owner signup atomically saves the requested business subscription and OWNER membership', async () => {
  const { request } = preview();
  const created = await request('/auth/register-business/', { method: 'POST', data: { email: 'newowner@example.com', password: 'password123', business_name: 'Oceanic Studio', business_slug: 'oceanic-studio', plan_code: 'ENTERPRISE' } });
  assert.equal(created.plan_code, 'ENTERPRISE');
  assert.match(created.business.business_code, /^QB-[A-Z0-9]{8}$/);
  assert.equal(created.subscription.plan.code, 'ENTERPRISE');
  const myProfile = await request('/auth/me/');
  assert.equal(myProfile.memberships.length, 1);
  assert.equal(myProfile.memberships[0].role, 'OWNER');
  assert.equal(myProfile.memberships[0].business, created.business.id);
  const businesses = await request('/businesses/');
  assert.equal(businesses.results[0].business_code, created.business.business_code);
  const persisted = await request('/subscription/', { params: { business: created.business.id } });
  assert.equal(persisted.plan_code, 'ENTERPRISE');
  assert.equal(persisted.max_branches, 10);
  assert.equal(persisted.ends_at, created.subscription.ends_at);
});

test('invalid signup plan does not leave a registered user behind', async () => {
  const { request } = preview();
  const form = { email: 'unassigned-owner@example.com', password: 'password123', business_name: 'Invalid Plan', business_slug: 'invalid-plan', plan_code: 'UNKNOWN' };
  await assert.rejects(() => request('/auth/register-business/', { method: 'POST', data: form }), e => e.code === 'PLAN_REQUIRED');
  await assert.rejects(() => request('/auth/login/', { method: 'POST', data: { email: form.email, password: form.password } }), e => e.code === 'INVALID_CREDENTIALS');
});

test('owner can create a second business with a distinct login code and plan', async () => {
  const { request } = preview();
  await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  await assert.rejects(() => request('/businesses/', { method: 'POST', data: { name: 'No Plan', slug: 'no-plan' } }), e => e.code === 'PLAN_REQUIRED');
  const created = await request('/businesses/', { method: 'POST', data: { name: 'Chosen Business', slug: 'chosen-business', plan_code: 'BUSINESS' } });
  assert.equal(created.plan_code, 'BUSINESS');
  assert.ok(created.business_code);
  assert.notEqual(created.business_code, 'QB-BRIGHT1');
  const sub = await request('/subscription/', { params: { business: created.id } });
  assert.equal(sub.plan_code, 'BUSINESS');
  const login = await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: created.business_code } });
  assert.equal(login.business_id, created.id);
});

test('team provisioning never overwrites existing login or creates owner roles', async () => {
  const { request } = preview();

  await request('/auth/login/', {
    method: 'POST',
    data: {
      email: 'owner@queuebee.demo',
      password: 'password123',
      business_code: 'QB-BRIGHT1'
    }
  });

  await assert.rejects(
    () => request('/memberships/', {
      method: 'POST',
      params: { business: 1 },
      data: {
        email: 'staff@queuebee.demo',
        temporary_password: 'anything123',
        role: 'STAFF'
      }
    }),
    e => e.code === 'EMAIL_EXISTS'
  );

  await assert.rejects(
    () => request('/memberships/', {
      method: 'POST',
      params: { business: 1 },
      data: {
        email: 'fakeowner@queuebee.demo',
        temporary_password: 'anything123',
        role: 'OWNER'
      }
    }),
    e => e.code === 'INVALID_ROLE'
  );

  await assert.rejects(
    () => request('/memberships/', {
      method: 'POST',
      params: { business: 1 },
      data: {
        email: 'newman@queuebee.demo',
        temporary_password: 'anything123',
        role: 'MANAGER',
        branch: 99999
      }
    }),
    e => e.code === 'VALIDATION_ERROR' && e.status === 400
  );
});

test('owner can change plans; new limits apply and original expiration is preserved', async () => {
  const { request } = preview();
  await request('/auth/login/', { method: 'POST', data: { email: 'owner@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  const before = await request('/subscription/', { params: { business: 1 } });
  assert.equal(before.plan_code, 'BUSINESS');
  await assert.rejects(() => request('/subscription/change-plan/', { method: 'POST', params: { business: 1 }, data: { business: 1, plan_code: 'STARTER' } }), e => e.code === 'PLAN_LIMIT_REACHED');
  const after = await request('/subscription/change-plan/', { method: 'POST', params: { business: 1 }, data: { business: 1, plan_code: 'ENTERPRISE' } });
  assert.equal(after.plan.code, 'ENTERPRISE');
  assert.equal(after.ends_at, before.ends_at);
  const loaded = await request('/subscription/', { params: { business: 1 } });
  assert.equal(loaded.plan_code, 'ENTERPRISE');
  const afterUp = await request('/branches/', { method: 'POST', params: { business: 1 }, data: { name: 'Uttara', slug: 'uttara' } });
  assert.equal(afterUp.slug, 'uttara');
});

test('manager or staff cannot change a business subscription', async () => {
  const { request } = preview();
  await request('/auth/login/', { method: 'POST', data: { email: 'manager@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  await assert.rejects(() => request('/subscription/change-plan/', { method: 'POST', params: { business: 1 }, data: { business: 1, plan_code: 'ENTERPRISE' } }), e => e.code === 'TENANT_FORBIDDEN');
  await request('/auth/login/', { method: 'POST', data: { email: 'staff@queuebee.demo', password: 'password123', business_code: 'QB-BRIGHT1' } });
  await assert.rejects(() => request('/subscription/change-plan/', { method: 'POST', params: { business: 1 }, data: { business: 1, plan_code: 'ENTERPRISE' } }), e => e.code === 'TENANT_FORBIDDEN');
});
