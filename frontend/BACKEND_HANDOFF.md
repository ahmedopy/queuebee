> **Historical reference only.** The current backend integration authority is [QueueBee_Backend_Developer_Handoff.docx](docs/QueueBee_Backend_Developer_Handoff.docx). Follow the latest approved contract and current backend source when historical notes conflict.

> **2026-11-19 latest auth/team specification:** Read [`BACKEND_FLOW_CHANGES.md`](BACKEND_FLOW_CHANGES.md) FIRST. Owner-only registration, server-generated business code, code+email+password login, owner-provisioned staff and first-login password reset supersede prior self-registration.

> **NEW SCOPE CHANGE:** See `BACKEND_PLAN_CONTRACT.md` for atomic owner signup with plan_code, plan selection on business create, and Owner self-service plan changes. The original document defaulted new businesses to STARTER and had read-only subscription management; those requirements are now superseded by the user request.

# QueueBee frontend ↔ Django backend handoff

This is a focused API compatibility sheet for the developer building the Django/DRF backend in a separate chat/repository. It is **not** a modification to the source requirements: requirements remain authoritative. Frontend contains all 13 required routes plus an additional `/app/counters` route.

## Must match (from Sections 3, 5, 7, 8)

1. **URL prefix:** `/api/v1/`; paths include trailing slash. Frontend proxies this path same-origin using Next `rewrites()` to `DJANGO_API_ORIGIN`.
2. **Auth:** Django session cookie, CSRF for POST/PATCH/PUT/DELETE. Frontend reads a non-HttpOnly `csrftoken` cookie, or a `csrfToken` JSON value from `GET /auth/csrf/` if Django is configured with `CSRF_COOKIE_HTTPONLY=True`. Do not make the session cookie JS-readable.
3. **User profile:** `GET /auth/me/` should return `{id,email,must_change_password,memberships:[{business,role,branch,is_active}]}` (or `{user:{...}}`). This lets the frontend enforce role-aware navigation and determine which tenant branch applies. The backend is always authoritative.
4. **Staff branch listing gap:** Section 7.2 names OWNER/MANAGER for branch reads, while Section 3.1 requires `/app` and staff queue screens to list authorized branches. If STAFF cannot GET `/branches/`, please include `{id,name,slug}` as the `branch` object in `/auth/me/` membership, or permit staff a strictly scoped branch read. The UI has a fallback showing `Branch #ID` but cannot open the public TV route without the slug. Unrestricted STAFF requires a safe way to enumerate their tenant's branches.
5. **Tenant resolution:** Private calls include `?business=ID`. Server must check active business membership AND optional branch scope on every read/write. Frontend role navigation is not security.
6. **List format:** `{count,next,previous,results}`. UI uses `page_size=100` for configuration and staff lists; max 20 pages per batch. Filters align with spec (`branch`, `status`, `local_date`, `date`, `is_active`, etc.).
7. **Models used in forms:** Branch `{name,slug,address,is_active}`; Service `{name,slug,description,is_active}`; BranchService `{branch,service,token_prefix,is_active}`; Counter `{branch,number,label,is_active,is_open}`; CounterService `{counter,branch_service,is_active}`; Membership creation `{email,temporary_password,role,branch}`; existing membership edits `{role,branch,is_active}`.
8. **Public services:** Page requires branch display name, active offerings with BranchService numeric `id` or `branch_service_id`, service name, description, prefix. The specification requires displaying “Counters currently closed” while still allowing joins; consider returning `counters_open:boolean` without exposing private counter details.
9. **Public join:** `{branch_service_id,request_id: UUIDv4}`. Return `{tracking_token,display_token,status,number_ahead,tracking_url}`. Repeated request ID returns same token; `ACTIVE_TICKET_EXISTS` should include `tracking_url` only to original signed browser session, as stated in Section 5.4.
10. **Public ticket:** `{display_token,service,status,number_ahead,counter_number,created_at,can_cancel}`. Never leak other tickets or session IDs. Cancellation is server-cookie-authenticated.
11. **Staff ticket list:** Recommend `{id,display_token,service_name,branch,branch_service,local_date,counter,counter_number,status,created_at}`. Staff queue merges today's tickets with all prior-day `SERVING` tickets so staff can complete service after midnight. Do not require open QueueDay to complete old SERVING.
12. **Staff actions:** `POST /counters/{id}/call-next/`, `POST /tickets/{id}/start/`, `/complete/`, `/no-show/`, `POST /queue-days/{id}/close/`, `PATCH /counters/{id}/` for `is_open`. `call-next` must use the atomic locking service; frontend never decides FIFO or counter eligibility.
13. **TV response:** `{branch,now_serving:[{token,counter,state}],up_next:[{service,tokens:[...up to 5]}],updated_at}`. No names, emails, internal ticket IDs, tracking tokens or PII.
14. **Reports:** `GET /reports/overview/?business=ID&branch=ID&date=YYYY-MM-DD`. Sample headline metrics include `total,waiting,called,serving,completed,no_show,cancelled,expired,average_wait_seconds,average_service_seconds`. Section 3.1 also mandates service counts; consider `service_counts:[{service,count}]`, which is **not shown** in the Section 7.3 sample response. Null averages stay null.
15. **Subscription:** `GET /subscription/?business=ID` with plan code/limits, start/end dates and status. Seed Starter/Business/Enterprise. Signup and Owner plan-change endpoints now apply; see BACKEND_PLAN_CONTRACT.md. No checkout.
16. **Error payloads:** `{code,detail,fields:{}}` with documented codes. Frontend will display backend errors and not fabricate a successful state.
17. **Background work:** Celery timeout/midnight close/daily summary/welcome email have **no frontend simulation in real mode**. UI polling naturally reflects those changes.

## Before integration sign-off

Test real Django sessions and CSRF from both `/app` and public `/q`, per-branch scopes, 50 simultaneous joins, two concurrent calls, same signed-cookie cancellation, midnight SERVING completion, and expiry/read-only behavior. Mock mode is *only* for frontend interaction preview and must be disabled in integration/production.
