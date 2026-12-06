# QueueBee — Next.js Frontend

The QueueBee SaaS frontend, updated through the **06 December 2026 FE-01–FE-17 implementation checkpoint** and the owner-only registration + business-code team login flow. Built with Next.js App Router and **JavaScript/JSX** (not TypeScript). This folder is the frontend only; the Django/DRF backend is separate. The final handoff retains SQLite as the current development database.

## Current checkpoint

Read [FE_COMPLETION_LEDGER.md](FE_COMPLETION_LEDGER.md), [CHANGED_FILES.md](CHANGED_FILES.md), [VERIFICATION.md](VERIFICATION.md) and [BACKEND_DEPENDENCIES.md](BACKEND_DEPENDENCIES.md). The latest owner instruction is in `docs/QueueBee_Final_Frontend_Completion_Handoff.docx`. All 132 baseline tests and 19 new tests pass. This is an implementation checkpoint with documented remaining frontend gaps, not a fully completed or production-certified release. Excel parsing is blocked; build/start and screenshots are deferred at owner request. Retain your existing `.env.local`.

## Quick start

Requirements: Node.js 20+ and npm.

```bash
npm ci
# Only if you do not already have a local environment file:
cp .env.example .env.local
npm run dev
```

Open http://localhost:3000. The archive includes a safe `.env.example` only; it does not include a machine-specific `.env.local`. Demo mode is opt-in: set `NEXT_PUBLIC_DEMO_MODE=true` in your local `.env.local` to use fabricated browser-local preview data. **Demo data is stored in the browser's localStorage and is not production data.** A yellow notice is displayed in the UI. Demo accounts:

| Business code | Email | Password | Role |
| --- | --- | --- | --- |
| `QB-BRIGHT1` | `owner@queuebee.demo` | `password123` | OWNER |
| `QB-BRIGHT1` | `manager@queuebee.demo` | `password123` | MANAGER |
| `QB-BRIGHT1` | `staff@queuebee.demo` | `password123` | STAFF (Dhanmondi branch) |

A second demo business is `QB-LITTLE2`, owned by `owner@queuebee.demo`. New preview users/codes are generated locally. This release uses `queuebee_demo_db_v3` storage, so older preview data is not automatically imported; real databases are unaffected.

Demo supports workspace selection, registration, setup, CRUD, counter mappings, queue call/start/complete/no-show, joining, tracking, cancellation (same browser session), close day, reporting, plan selection during business registration, and plan switching. It is **not a replacement for Django or server-enforced authorization**, not a concurrency simulation, and does not run Celery/automatic no-show or midnight close.

## Connect the Django backend

Set `.env.local`:

```dotenv
NEXT_PUBLIC_DEMO_MODE=false
DJANGO_API_ORIGIN=http://127.0.0.1:8000
```

Then restart Next.js. Every browser API call uses same-origin `/api/v1/*` paths, rewritten on the Next server to `DJANGO_API_ORIGIN/api/v1/*`. **Do not set Django session cookies on a different origin in the browser.** Use HTTPS in production and configure Django secure/SameSite session cookies, CSRF trusted origins as appropriate. No auth token is stored in localStorage.

### CSRF contract

`GET /api/v1/auth/csrf/` is called before the first unsafe mutation. Django must set `csrftoken` readable from `document.cookie` **or** return JSON `{"csrfToken":"..."}` if CSRF_COOKIE_HTTPONLY is true. The session cookie itself stays HttpOnly. Every unsafe request sends `X-CSRFToken` and same-origin credentials. A first-party anonymous signed session cookie is set by Django when visiting the public services endpoint; the frontend does not read this HttpOnly cookie. If Django's response is an empty object *and* the CSRF cookie is HttpOnly, the frontend cannot obtain the CSRF header; return the token explicitly. Backend login/register/logout follow the same CSRF convention.

### Minimum API response shape assumptions

- `GET /auth/me/` returns a user object (`{id,email,must_change_password,memberships:[{business,role,branch,is_active}]}`), or wraps it as `{user:{...}}`. This lets the UI build correct role-specific navigation. Server-side permissions remain authoritative.
- `GET /businesses/` returns the DRF paginated list; business objects include `id,name,slug,business_code` for owners, optionally `role` and `branch` for fallback role display.
- Private list responses use `{count,next,previous,results}`. This frontend requests `page_size=100` and iterates pages (max 20) for configuration screens. Real large-scale ticket queues should use server pagination/filters; for the seven-day MVP, 2,000 most recent matching ticket records are a demonstration cap. The UI should not be interpreted as an exhaustive report if a queue exceeds that cap.
- Private endpoint requests include `?business={id}`; additional `branch`, `date`, `local_date` and similar filters follow Section 7.
- `GET /public/{businessSlug}/{branchSlug}/services/` returns `{business,branch,services:[{id,service,name,description,token_prefix,...}],counters_open:boolean}`. `counters_open` is a **recommended response addition** to support the mandated “Counters currently closed” notice; the source specifies the notice, but not this field. `id` should represent `branch_service_id` (or provide `branch_service_id` explicitly). Alternative `{results:[...]}` arrays are accepted.
- `GET /reports/overview/` returns the sample headline metrics. To show the required service counts, return `service_counts:[{service,count}]` (or `services`). **The provided sample report response does not include this breakdown.** The frontend shows an honest empty state if omitted.
- Staff tickets need `id,status,created_at,display_token,service_name (or service),counter,counter_number`, and preferably `branch,branch_service,local_date`. The document details query relationships but does not supply a full list serializer shape.
- Backend conflict errors: `{code,detail,fields}`; `ACTIVE_TICKET_EXISTS` can additionally return `tracking_url` for the original browser session.
- Subscription responses can represent plan as code or nested object (`{plan:{code,max_branches,max_counters,max_staff},status,starts_at,ends_at}`); frontend supports both plus limit fields at root.

**Backend coordination note:** The 03 December 2026 [`QueueBee_Backend_Developer_Handoff.docx`](docs/QueueBee_Backend_Developer_Handoff.docx) is the single current backend implementation/integration authority. The older focused Markdown handoffs remain as historical context only and are superseded wherever they conflict.

## Owner-only registration, business code and owner-created team accounts (2026-11-19)

The user changed the previous self-registering staff flow. Use the current 03 December 2026 backend developer handoff for exact API payloads, permissions and acceptance criteria; the focused Markdown notes are historical.

1. `/register` has **no role choice**. Every successful public signup creates **User + Business + OWNER membership + selected business plan** atomically. The backend also generates a **unique `business_code`**, returned to the new owner after signup.
2. `/login` requires **business code + email + password** for **every role**. Django checks all three plus active business membership before issuing its session.
3. Owner opens `/app/staff` and creates a **new User + STAFF/MANAGER membership** using email, temporary password, role and optional branch. Staff/Manager **never create their own public account** in this flow.
4. Owner can copy the code and one-time credentials to share privately. The team member logs in with code/email/temp password, then uses `/change-password` to set a personal password at first login.
5. Owner continues to use `/app/plan` to change the business subscription (not the user's personal plan), with resource-quota and role checks. No prices or payment features are assumed.
6. Public QR check-in stays **slug-based**; the login code is not used in ticket URLs.

### UI layout at 512px desktop viewport height

Registration uses a shorter heading, two-column compact fields, three compact plan choices, smaller controls, and scroll limited to the right panel if needed. The decorative left-side hero remains unchanged. No role selector, `QUEUEBEE WORKSPACE` eyebrow, or extra registration subtitle is rendered. The login and change-password forms use the same compact auth layout.

### React API loading and mutations

`src/lib/api.js` handles Django `fetch()`, same-origin API proxy, CSRF, errors and session cookies. `src/components/auth-context.jsx` uses `useEffect` to load `/auth/me/` and `/businesses/`. Data pages call `useLive`, whose internal `useEffect` handles initial GET requests, dependency changes, optional polling, visibility, and cleanup. **POST/PATCH/DELETE are sent from button/form event handlers**, not `useEffect`, to avoid accidental duplicate writes. All queue decisions remain backend-authoritative.

## Route inventory (all document-required pages plus one convenience page)

| Route | Function | Actor |
| --- | --- | --- |
| `/register` | Create owner + business + plan + unique business code | Public |
| `/login` | Code + email + password login for owner, staff and manager | Public |
| `/change-password` | Force new team member to replace temporary password | Authenticated team user |
| `/app` | Workspace dashboard, tenant switcher | Owner/Manager/Staff |
| `/app/setup` | Business→branch→service→offering→counter→mapping→QR | Owner |
| `/app/branches` | Branch CRUD, active status, customer QR | Owner/Manager read |
| `/app/services` | Unified master services with contextual branch availability and counter eligibility; packages/offers remain preview-only | Owner/Manager |
| `/app/counters` | **Additional** dedicated counter CRUD/open/close page | Owner/Manager/Staff open/close |
| `/app/staff` | Owner creates team accounts, assigns roles/branch; share business code | Owner |
| `/app/queue?branch=ID` | Tickets, counter operations, call and transitions, day close | Owner/Manager/Staff |
| `/app/reports` | Daily totals, wait/service averages, service breakdown when available | Owner/Manager |
| `/app/plan` | Subscription and limits, plan comparison and self-service change | Owner |
| `/q/[businessSlug]/[branchSlug]` | Anonymous join page, UUIDv4 idempotency key | Public |
| `/t/[trackingToken]` | Token status, position, session-bound cancellation | Public |
| `/display/[businessSlug]/[branchSlug]` | TV display called/serving and next five/service | Public |

## Functional constraints honored in frontend

- No customer account, PII field, OTP, appointment booking, priorities, payments, WebSocket, or voice announcements.
- Customer tracking refreshes every **8 seconds**; TV and staff queue refresh every **5 seconds**, only while page is visible, with no overlapping refresh. Last known data stays shown if connectivity fails; refetch after successful operations.
- The client creates UUIDv4 `request_id` on join and persists it in sessionStorage until successful submission. Retries use the same UUID. The Django server allocates ticket numbers and validates idempotency and one active ticket per QueueDay per browser session.
- Staff action buttons send requests; Django validates tenant, branch and role, locks rows and performs atomic state transitions. The frontend does not simulate ticket assignment in real mode.
- Closing a day is restricted to owner/manager UI and cannot be reversed. `CALLED`→`NO_SHOW` after five minutes and midnight expiry are performed only by Celery backend.
- Subscription limits and deletion restrictions are enforced server-side. UI surfaces exact error codes/messages and does not delete history.
- Mobile friendly tables are horizontally scrollable, operational cards stack, modals are usable on phones. Visual enhancement is beyond minimum requirements but no animation-heavy interface is introduced.

## Verification

```bash
npm test
npm run build
npm run start
```

After connecting Django, manually verify separate business login isolation, setup, two anonymous browsers joining, simultaneous Call Next, start/complete, no-show, cancellation with/without original session, polling, TV, reports, quotas and staff permissions. **This frontend alone cannot prove PostgreSQL concurrency, CSRF configuration, Celery jobs or backend security.** The current frontend checkpoint has 132 passing Node tests. The complete backend/integration acceptance matrix in the 03 December 2026 backend handoff remains a separate obligation.

## Notes

- The original extended route table lists **13 routes**; `/app/counters` is the 14th. The new `/change-password` page is the 15th, added to secure owner-provisioned temporary team passwords.
- `/q/[businessSlug]/[branchSlug]` is intentional: the source requires the branch slug. A business-only QR URL would be ambiguous for multiple branches.
- The frontend has no admin page for SaaS plan edits: Django admin owns this capability.
- This artifact does not overwrite or delete a Django database, migration history or backend files.
- The demo mode is flagged prominently; never enable it in a production deployment.


## Registering a staff or manager account — latest policy

Staff/Manager **must not** self-register. Owner creates their account within `/app/staff` and shares the unique business code + email + temporary password securely. Team member signs in at `/login`, changes their temporary password on `/change-password`, then uses the permitted workspace. Backend must enforce this exact workflow even if a malicious client bypasses the UI. See `docs/QueueBee_Backend_Developer_Handoff.docx` for the authoritative current integration contract; the older focused Markdown handoffs are historical references.
