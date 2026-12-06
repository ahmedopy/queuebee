> **Historical reference only.** The current backend integration authority is [QueueBee_Backend_Developer_Handoff.docx](docs/QueueBee_Backend_Developer_Handoff.docx). Follow the latest approved contract and current backend source when historical notes conflict.

# QueueBee — NEW owner-only signup and business-code team login

**Latest requested flow supersedes the team-self-registration wording in the earlier QueueBee SaaS MVP v2.0 document.** This is a frontend-only package. The Django developer **must** update the actual auth and team endpoints before turning off Demo Mode. Do not delete existing databases or migrations.

## 1. Exactly what changed

| Previous flow | NEW required flow |
|---|---|
| `/register` asked Business Owner vs Joining a Team | `/register` is **owner-only**; no role choice |
| Staff or manager registered on their own at `/register` | **Owner creates every staff and manager login** from `/app/staff` |
| Owner selected a plan; business had slug | Owner still selects plan; backend also generates immutable unique `business_code` per business |
| `/login` accepted `{email,password}` | Login requires `{business_code,email,password}` for **every role** |
| Owner added an already registered email to a membership | Owner creates **new User + Membership atomically** using email, temporary password, role and optional branch |
| Newly added staff used their existing password | New staff use the owner-provided temporary password; first login requires a password change |
| `/app/plan` lets Owner change subscriptions | **Unchanged**: subscriptions belong to the Business, not the User |
| Public QR uses slug / branch | **Unchanged**: business code is NOT the QR code or customer join URL |

The existing 14 frontend screens remain, with one extra `/change-password` screen for temporary credentials. Queue/report/public ticket functionality is unchanged.

## 2. Data model / migration needed (Django)

- `Business.business_code`: string (e.g. `QB-7F8A2B91`), UNIQUE, non-null after safe backfill, generated **server side** with a cryptographically secure source. Use a retry loop on uniqueness collisions. Create a migration which backfills all existing businesses with distinct codes before enforcing the non-null + unique constraint. **Never use business slug or a sequential integer as an authentication code.** A code identifies the business but is not a substitute for a password.
- `User.must_change_password`: Boolean default `False` (or an equivalent credential-reset policy). Set it `True` for Owner-created staff and manager accounts. Never store the raw temporary password; Django must hash it using its normal password APIs.
- `Membership`: same existing `User + Business + role + optional branch + is_active`, no global staff/owner role. `OWNER` membership is created during business signup only, cannot be edited/removed by staff CRUD.
- `Subscription`: remains tied to a Business. Preserve three seeded plans and existing quota enforcement.
- Optional: audit who provisioned a staff account and when. Log creation/revocation, not plaintext passwords or business-code/password combinations.

## 3. Owner public signup — `POST /api/v1/auth/register-business/`

Request (same as previous except **do not accept a business code**):

```json
{
  "email": "owner@example.com",
  "password": "owner-password",
  "business_name": "CarePoint Diagnostics",
  "business_slug": "carepoint-diagnostics",
  "plan_code": "BUSINESS"
}
```

Perform the following in `transaction.atomic()`:
1. Validate unique email, unique business slug, active seeded plan.
2. Create User (hashed password).
3. Create Business with **server-generated unique `business_code`**.
4. Create this User's `OWNER` Membership for that Business.
5. Create active Subscription for selected Plan.
6. Commit together or roll back everything on any failure.

Return **201**, for example:

```json
{
  "id": 42,
  "email": "owner@example.com",
  "business": {
    "id": 19,
    "name": "CarePoint Diagnostics",
    "slug": "carepoint-diagnostics",
    "business_code": "QB-7F8A2B91",
    "status": "ACTIVE"
  },
  "subscription": {"id": 32, "business": 19, "plan_code": "BUSINESS", "status": "ACTIVE"},
  "plan_code": "BUSINESS"
}
```

The frontend **shows the business code once immediately after signup** and owners can retrieve it again in Workspace/Team Members. If the endpoint does not create a session, the frontend attempts `/auth/login/` with email/password/new business code.

## 4. Login — `POST /api/v1/auth/login/` (CHANGED)

```json
{"business_code":"QB-7F8A2B91","email":"staff@example.com","password":"temporary-password"}
```

- Normalize case and whitespace of `business_code` and email.
- Resolve the Business by its unique code.
- Validate User password AND **active Membership in that exact Business** (Owner, Manager, or Staff) AND active user. Do not authorize from business code alone.
- Scope the authenticated session to a business context or return `business_id`. Continue checking membership/tenant/branch permissions on every resource request.
- If no valid match, respond with a generic `401 INVALID_CREDENTIALS` (avoid exposing whether user, code or password exists). Use throttling/lockouts to prevent credential stuffing.
- Return `{ "id": ..., "email": ..., "business_id": ..., "must_change_password": false }` when authenticated; `true` for new team users.
- Keep same-origin HttpOnly Django sessions and CSRF as before.

Update `GET /auth/me/` to return `must_change_password` alongside email and memberships, e.g.:

```json
{"id":55,"email":"staff@example.com","must_change_password":true,"memberships":[{"business":19,"role":"STAFF","branch":1,"is_active":true}]}
```

For Owner-created staff, block access to private business APIs while `must_change_password=true` (except auth, logout and change-password); frontend redirects to `/change-password`.

## 5. Team creation — `POST /api/v1/memberships/?business=19` (CHANGED)

Only an OWNER of the specified Business may call this endpoint. The email **must be new** (do not overwrite or hijack an existing user's password).

```json
{
  "email": "staff@example.com",
  "temporary_password": "NewTempPass123",
  "role": "STAFF",
  "branch": 1
}
```

- `role` only `STAFF` or `MANAGER`; reject attempting to create `OWNER` here.
- `branch` can be null (all tenant branches) or an authorized branch ID of the current Business.
- Under `transaction.atomic()`, lock relevant quota scope; enforce plan active membership limit (owner counts). Create hashed User with `must_change_password=True` plus Membership.
- Return membership data **without** a password (the frontend has the entered temporary password locally to show the owner immediately, once). Do not echo or log raw credentials.
- If email exists anywhere, respond with `409 EMAIL_EXISTS`. In the future, inviting existing verified accounts to additional businesses would require a different, consent-based flow.
- `GET /memberships/`, `PATCH /memberships/{id}/`, and `DELETE /memberships/{id}/` remain, with tenant, role and owner protection.
- **Security**: Owner shares the one-time temporary credentials through a secure channel; require staff to change the password on first login.

## 6. First-login password change — NEW `POST /api/v1/auth/change-password/`

Session + CSRF required; request:

```json
{"current_password":"NewTempPass123","new_password":"MyPrivatePassword123"}
```

Backend checks current password and validates new one; calls `set_password` and clears `must_change_password` atomically; preferably rotates Django auth session hash so existing session can continue safely. Return `200 {"detail":"Password changed."}`. The frontend sends user to `/app` after success. Never expose `must_change_password` bypass via client-chosen data.

## 7. Create another business — existing `POST /api/v1/businesses/`

Owner who already has an account can create another Business from setup using `{name,slug,plan_code}`. Generate a *different* `business_code`, new OWNER membership, new Subscription. Return `business_code` and persisted `plan_code`; UI uses the same business switcher. Owner must use the selected business code next time they log in.

## 8. GET business list (CHANGED response)

`GET /api/v1/businesses/` returns business objects including `business_code` **for authorized owners only** (staff need not receive it in this listing; Owner shares code separately). Example: `{id,name,slug,business_code,role}`. The frontend displays this code in Owner Workspace sidebar and Team Members page.

## 9. Other APIs / frontend data-loading behavior

**No queue, tickets, tracking, reporting or subscriptions endpoints changed** by this request. The frontend's `useLive` hook uses `useEffect` for read requests, polling and cleanup; one-time clicks/forms send POST/PATCH/DELETE from event handlers, not effects. Auth profile loads through `useEffect` in `auth-context.jsx`. CSRF continues through `src/lib/api.js`. These are ordinary React patterns, not server-side authorization.

## 10. Backend acceptance tests

1. Owner-only signup creates User + Business + generated unique code + OWNER Membership + selected Subscription atomically.
2. Plain `POST /auth/register/` no longer provisions staff. It may return `403 REGISTRATION_DISABLED`, or be removed.
3. Wrong code, inactive membership, wrong password or cross-business combination fails login generically.
4. Owner can provision STAFF or MANAGER as a new user and optional branch-scoped membership; untrusted role `OWNER` fails.
5. Quota exceeded rolls back User and Membership together.
6. Existing email cannot be overwritten; branch scope must belong to same Business.
7. First staff login reports `must_change_password=true`, private APIs are blocked, successful password change clears flag.
8. Plan change owner-only; over-limit downgrade fails atomically; per-business subscriptions remain isolated.
9. Existing businesses get backfilled distinct codes safely via additive migrations; old queue data untouched.
10. Customers still join only by public slug-based QR, never by business login code.

**Important:** There is no payment gateway, plan price, or automatic billing in this frontend. Configure any monetization and payment authorization separately before production.
