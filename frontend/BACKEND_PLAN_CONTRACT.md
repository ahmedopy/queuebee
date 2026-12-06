> **Historical reference only.** The current backend integration authority is [QueueBee_Backend_Developer_Handoff.docx](docs/QueueBee_Backend_Developer_Handoff.docx). Follow the latest approved contract and current backend source when historical notes conflict.

# QueueBee SaaS plan selection and self-service plan changes — backend contract

**Important scope change:** This feature supersedes the original 7-day requirements document's rule that every new business starts with STARTER and that plan changes happen only in Django Admin. The user explicitly requested plan selection during OWNER sign-up and Owner self-service changes in **My Plan**. No payments or plan prices were specified. The frontend therefore does not collect money or promise paid access.

## Data ownership and permissions

- Store the selected plan on the **Business Subscription** (`Subscription.plan` FK to `SaaSPlan`), not on the User. One User can belong to several businesses, with different roles or plans in each.
- **Latest owner-only team flow overrides this previous contract**: STAFF/MANAGER **do not self-register**. The OWNER creates team credentials and membership atomically using `POST /memberships/`. See `BACKEND_FLOW_CHANGES.md` for new required login code and first-login password reset.
- Owner signup **atomically creates** User + Business + OWNER BusinessMembership + active Subscription pointing to the specified plan. Never create an OWNER membership solely because a user registered as a team member.
- All owner/subscription endpoints must enforce Django session, CSRF, tenant access and OWNER role server-side. Never trust UI role or business ID for security.

## NEW endpoint: `POST /api/v1/auth/register-business/`

Public but CSRF-protected; same-origin session cookie behavior as `/auth/register/`. Form example:

```json
{
  "email": "owner@example.com",
  "password": "example-password",
  "business_name": "CarePoint Diagnostics",
  "business_slug": "carepoint",
  "plan_code": "BUSINESS"
}
```

Under `transaction.atomic()` validate uniqueness of email and business slug and verify plan code is active and matches one of `STARTER`, `BUSINESS`, `ENTERPRISE`. Create User, Business (with a new server-generated unique `business_code`), OWNER membership and Subscription referencing the selected plan **in one transaction**. If anything fails, roll all inserts back. Authenticated session may be established by this endpoint, or the client falls back to `/auth/login/` with `{business_code,email,password}` if `/auth/me/` returns unauthenticated.

Return HTTP 201 with *confirmed persisted plan* and business identity, e.g.:

```json
{
  "id": 42,
  "email": "owner@example.com",
  "business": {"id": 19, "name": "CarePoint Diagnostics", "slug": "carepoint", "business_code": "QB-7F8A2B91", "status": "ACTIVE"},
  "subscription": {
    "id": 32,
    "business": 19,
    "plan_code": "BUSINESS",
    "status": "ACTIVE",
    "starts_at": "2026-11-18T10:00:00Z",
    "ends_at": "2026-12-18T10:00:00Z"
  }
}
```

If `plan_code` is absent or invalid, return `400 {"code":"PLAN_REQUIRED","detail":"Select a plan","fields":{}}`. Never silently select STARTER when the client submitted another plan. Do not trust client-supplied quotas, prices, dates, role or plan limits.

## EXTENSION to existing `POST /api/v1/businesses/`

For a pre-existing authenticated user creating an additional business from `/app/setup`, require `plan_code` along with `name,slug`. Atomically create Business + OWNER membership + Subscription for that plan. Return `plan_code` or `plan` matching the persisted code plus the new `business_code`. The new UI requires explicit plan selection, rather than automatically defaulting to STARTER.

## Existing `GET /api/v1/subscription/?business=19`

OWNER only. Return subscription `status`, `starts_at`, `ends_at`, `business`, plus either `plan_code:"BUSINESS"` or `plan:{code:"BUSINESS",max_branches:3,max_counters:10,max_staff:15}`. Returning a nested `plan` with limits is preferred. The frontend accepts both.

## NEW endpoint: `POST /api/v1/subscription/change-plan/?business=19`

Session-authenticated, CSRF protected, **OWNER only**, payload:

```json
{"business":19,"plan_code":"ENTERPRISE"}
```

Inside `transaction.atomic()` lock Business and active Subscription, verify member's OWNER role, plan active, and subscription active. Compute active branch, counter and member counts under the same Business lock (following the plan-limit locking policy). If downgrade quota is exceeded, reject with HTTP 409 / `PLAN_LIMIT_REACHED`; do not change the subscription. On success, update `Subscription.plan`, preserve `starts_at`/`ends_at` for this no-payment prototype, and return the same shape as GET subscription with the **new persisted plan**. Do not update or access another business even if `business` is forged. Only active resources count, owner included in member count. Repeat requests with same plan should be harmless.

**Billing/product policy not yet specified:** Plan prices, checkout, paid status, upgrade proration, downgrade credits, invoicing, and subscription renewal are not defined. The demo simulates changes with unchanged expiry and no charge. Before launching a paid SaaS, implement an explicit billing contract, payment verification and subscription lifecycle on the backend. Do not treat this prototype as payment authorization.

## Existing plan quotas

| Plan | Active branches | Active counters | Active members (incl. owner) |
| --- | ---: | ---: | ---: |
| STARTER | 1 | 2 | 3 |
| BUSINESS | 3 | 10 | 15 |
| ENTERPRISE | 10 | 50 | 100 |

## Test cases for backend

1. Selecting BUSINESS on owner signup must create BUSINESS subscription, not STARTER.
2. Invalid plan and slug collision must leave no user/tenant/membership/subscription partially created.
3. The OWNER creates STAFF/MANAGER credentials plus membership; plain self-registration for team members is disabled.
4. Non-OWNER and another business's OWNER must not change a subscription.
5. Downgrade to a quota below live resource usage must fail without modifying plan.
6. Successful change must update GET /subscription, and limits must apply immediately.
7. Two concurrent downgrade/resource-create requests must not bypass limits.
8. No user-supplied plan price, expiry, resource limit, or role can override server policy.
9. Ensure no migration/database destruction. Add migrations only when required.
