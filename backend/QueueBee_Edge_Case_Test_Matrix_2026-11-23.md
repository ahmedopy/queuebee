# QueueBee — Production readiness edge-case test matrix

**Prepared:** 2026-11-23  
**Evidence:** user-reported 110 backend + 5 browser PASS; historical archive and named test files inspected.  
**Important:** U/P/E/D = missing explicit evidence, partial, environment unverified, or decision needed; not confirmed defects.

**Inventory:** 95 scenarios (23 P0, 55 P1, 17 P2).

## Priority gates

- [ ] **01 Real PostgreSQL concurrency:** Prove join numbering, duplicate prevention, counter claiming and quota creation under simultaneous requests.
- [ ] **02 Real scheduled operations:** Run Celery Worker + Beat; verify five-minute no-show, cross-midnight expiry, job restart and 500-record batches.
- [ ] **03 Dhaka day boundary:** Prove queue sequence resets exactly by local date, while older CALLED expires and SERVING remains completable.
- [ ] **04 Client-network retry semantics:** Commit succeeded but response lost must not issue a second ticket; two tabs and repeated action clicks remain safe.
- [ ] **05 Business and branch integrity under reconfiguration:** Test eligibility/fairness when services, mappings and counters are changed while queue is active.
- [ ] **06 Session/permission freshness:** Verify revoked/reassigned staff are rejected in existing tabs across multiple app workers.
- [ ] **07 Production staging deployment:** Configure tested PostgreSQL/Redis/TLS/proxy/cookies, real worker scheduler and graceful restarts.
- [ ] **08 Data recovery:** Complete isolated backup/restore rehearsal and deployment rollback without touching production data.
- [ ] **09 Abuse protection:** Rate-limit authentication and public joins, check staff/tenant IDOR paths and request payload robustness.
- [ ] **10 Recovery from dependency failures:** Verify behavior during Redis, database and worker interruptions; no silent ticket corruption.

## Gap inventory

### 01 — Clock, queue-day lifecycle & automation

- [ ] **T01 · P0 · U** — At 23:59:59 / 00:00:01 Asia/Dhaka, customers join the same offering on consecutive dates.
  - **Pass:** New day starts at 001; yesterday’s sequence/history remains unchanged; no cross-day ahead count.
  - **Method:** freeze clock + PostgreSQL integration
- [ ] **T02 · P0 · U** — At midnight, a CALLED ticket becomes previous-day while another ticket is SERVING.
  - **Pass:** CALLED is expired by the background policy; SERVING can still complete safely.
  - **Method:** time-travel + worker integration
- [ ] **T03 · P0 · P** — Run Celery worker and Beat continuously for the 5-minute called-ticket timeout.
  - **Pass:** Ticket becomes NO_SHOW once (not before threshold); TicketEvent is single and accurate.
  - **Method:** real Redis/Celery/Beat smoke
- [ ] **T04 · P0 · U** — Begin service at 4m59s and race against the no-show job at the cutoff.
  - **Pass:** Exactly one terminal outcome, no NO_SHOW for a valid SERVING ticket; counter state consistent.
  - **Method:** PostgreSQL race + worker
- [ ] **T05 · P0 · U** — Stop Beat for 30 minutes, then restart with 1,200 overdue tickets.
  - **Pass:** Backlog drains across runs; none remains permanently CALLED/WAITING; no duplicate events.
  - **Method:** worker downtime + >500 fixture
- [ ] **T06 · P1 · U** — Queue day is closed while a ticket is already SERVING; serving finishes afterwards.
  - **Pass:** Closing does not interrupt in-progress service; completion and counters remain correct.
  - **Method:** browser + API
- [ ] **T07 · P1 · P** — Close one offering/branch while another offering/branch in the same business stays open.
  - **Pass:** Only targeted queue is blocked/expired; unaffected offerings still admit customers.
  - **Method:** multi-branch browser
- [ ] **T08 · P1 · U** — Owner and manager click Close Queue Day at nearly the same moment.
  - **Pass:** Close is idempotent; expired_count/events not doubled; status remains CLOSED.
  - **Method:** PostgreSQL concurrent requests
- [ ] **T09 · P1 · D** — Attempt to reopen a queue day already CLOSED; also try next-day reopening.
  - **Pass:** Product policy is explicit, enforced by API/UI, and preserves number sequence and audit trail.
  - **Method:** requirements decision + API
- [ ] **T10 · P1 · U** — A ticket issued 00:01 Dhaka time is checked by server running in UTC on Dec 31/Jan 1.
  - **Pass:** Date boundaries use Asia/Dhaka consistently regardless of server/container timezone.
  - **Method:** timezone matrix
- [ ] **T11 · P2 · U** — Repeat scheduled expiry jobs against already expired/no-show records.
  - **Pass:** No new events/timestamp changes; job is safe to retry.
  - **Method:** worker idempotency
- [ ] **T12 · P1 · U** — Redis connection is lost during scheduled updates and event cache invalidation.
  - **Pass:** No lost DB transition or silent permanent stale status; recovery is documented.
  - **Method:** fault injection

### 02 — Simultaneous joins, idempotency & retries

- [ ] **C01 · P0 · P** — Launch 25–100 truly simultaneous Join requests against PostgreSQL for one offering.
  - **Pass:** One unique monotonic number per committed ticket; no deadlock/data loss; predictable conflicts.
  - **Method:** PostgreSQL load/concurrency
- [ ] **C02 · P0 · P** — Two counters call the last eligible waiting ticket at the exact same time on PostgreSQL.
  - **Pass:** Exactly one call claims it; the other returns queue empty/conflict, never duplicate assignment.
  - **Method:** PostgreSQL race
- [ ] **C03 · P0 · P** — Browser sends Join, server commits, response is lost, browser retries the same request ID.
  - **Pass:** Returns the original ticket and tracking URL; no extra Ticket/QueueDay increment.
  - **Method:** network interception + DB
- [ ] **C04 · P0 · P** — Same browser taps Join in two separate tabs for different services/branches.
  - **Pass:** Documented single-active-ticket rule is enforced consistently across tabs/scopes.
  - **Method:** 2-tab browser + PostgreSQL
- [ ] **C05 · P1 · U** — Browser refreshes mid-Join then restarts form or reconnects in a new tab.
  - **Pass:** Idempotency key survives within intended lifetime; ticket is recoverable, not duplicated.
  - **Method:** browser network recovery
- [ ] **C06 · P1 · U** — Two Join retries share request_id but different browser cookies or businesses.
  - **Pass:** No ticket/link leakage to other browser/tenant; conflict is deterministic.
  - **Method:** negative API + security
- [ ] **C07 · P1 · U** — Call Next is double-clicked or retried after a timeout on an already occupied counter.
  - **Pass:** No second claim; caller sees current ticket/conflict rather than misleading success.
  - **Method:** browser click race + API
- [ ] **C08 · P1 · U** — Complete and No-show are sent concurrently for the same CALLED/SERVING ticket.
  - **Pass:** Only legal transition commits; single audit event; no counter misallocation.
  - **Method:** PostgreSQL state race
- [ ] **C09 · P1 · U** — A rapid sequence of >999 tickets is issued for the same prefix/day.
  - **Pass:** Ticket numbers remain unique and readable (e.g., 1000), with no display truncation.
  - **Method:** boundary + UI
- [ ] **C10 · P2 · U** — Clock skew between browser and server during join/retry.
  - **Pass:** Server alone determines queue date and ordering; client timestamps cannot change priority.
  - **Method:** API tampering

### 03 — Queue fairness, counters & eligibility

- [ ] **Q01 · P0 · U** — Two services interleave in one branch; counters support different subsets.
  - **Pass:** Call Next selects the oldest eligible WAITING ticket, never jumps ahead among eligible tickets.
  - **Method:** deterministic FIFO + browser
- [ ] **Q02 · P0 · U** — Oldest ticket has no compatible open counter; a later compatible ticket is waiting.
  - **Pass:** Counter calls next eligible ticket without stealing or starving incompatible ticket; UI explains case.
  - **Method:** eligibility matrix
- [ ] **Q03 · P1 · U** — Owner removes CounterService mapping while that counter has CALLED/SERVING ticket.
  - **Pass:** Active ticket remains resolvable; future eligibility follows updated policy.
  - **Method:** API + browser
- [ ] **Q04 · P1 · U** — Service/BranchService is disabled after customers have already joined.
  - **Pass:** Existing tickets can finish or be handled; new joins blocked with human-readable message.
  - **Method:** live browser + API
- [ ] **Q05 · P1 · P** — A busy counter is closed/deactivated via both UI and direct API.
  - **Pass:** Backend refuses, UI restores correct state; ticket and queue remain unchanged.
  - **Method:** browser + API
- [ ] **Q06 · P1 · U** — Call Next on a counter configured for zero eligible active offerings.
  - **Pass:** No ticket taken; safe empty/unconfigured feedback, no 500 error.
  - **Method:** configuration + browser
- [ ] **Q07 · P1 · U** — All counters are closed but queue joining is allowed by policy.
  - **Pass:** Customer receives clear warning; staff can reopen and serve existing ticket.
  - **Method:** browser journey
- [ ] **Q08 · P1 · U** — Staff manually marks CALLED ticket no-show while customer page is polling.
  - **Pass:** Tracking converges to NO_SHOW; counter freed; next ticket call works.
  - **Method:** 2-browser flow
- [ ] **Q09 · P2 · U** — Two branches reuse H-001 simultaneously and display on public TV.
  - **Pass:** Every view clearly names branch and counter; no ambiguity or cross-branch leak.
  - **Method:** TV + customer visual audit
- [ ] **Q10 · P1 · U** — Counter is in CLOSED state, but stale browser still presses Start/Complete.
  - **Pass:** Only permitted actions succeed; API rejects invalid state, frontend refreshes.
  - **Method:** stale-tab browser

### 04 — Roles, memberships & business switching

- [ ] **R01 · P0 · P** — Owner revokes logged-in staff in another open tab during an ongoing shift.
  - **Pass:** Next private read/write fails immediately; forbidden data is removed from UI.
  - **Method:** multi-context browser + API
- [ ] **R02 · P0 · U** — Staff moves from North to South while holding stale North tab and active ticket.
  - **Pass:** Old branch actions denied immediately; new scope applied; in-flight ticket ownership resolved safely.
  - **Method:** branch reassignment race
- [ ] **R03 · P1 · U** — Manager is demoted to Staff while editing a service form.
  - **Pass:** Save is rejected; no unauthorized configuration mutation.
  - **Method:** stale-form browser
- [ ] **R04 · P1 · P** — Multiple businesses have memberships for the same user; user switches workspace rapidly.
  - **Pass:** Every query/mutation is scoped to current authorized business; no cross-tenant cache bleed.
  - **Method:** 2-business browser
- [ ] **R05 · P1 · U** — Same login used in two sessions; change password/log out in one session.
  - **Pass:** Session invalidation follows documented policy; no unauthorized use remains.
  - **Method:** session lifecycle test
- [ ] **R06 · P1 · U** — Owner disables then reactivates staff and changes branch assignment.
  - **Pass:** Access and quota counts recalculate; previous session permissions do not linger.
  - **Method:** membership lifecycle
- [ ] **R07 · P1 · U** — First-login temporary password: staff attempts private endpoint directly before reset.
  - **Pass:** All protected business actions blocked until required password change.
  - **Method:** direct API + browser
- [ ] **R08 · P1 · U** — Login with correct email/password but wrong business code for another tenant.
  - **Pass:** Fail without revealing whether user belongs elsewhere; no business session context set.
  - **Method:** auth negative matrix
- [ ] **R09 · P2 · U** — Browser Back after logout and refreshed privileged pages.
  - **Pass:** No fresh privileged data returned; protected routes redirect/forbid.
  - **Method:** browser history + cache
- [ ] **R10 · P2 · U** — Owner opens several tabs with different selected branches/businesses.
  - **Pass:** Actions are scoped by explicit target and server permission, never accidental shared session state.
  - **Method:** multi-tab operator test

### 05 — Plans, setup & configuration boundaries

- [ ] **P01 · P0 · P** — Create two final allowed branches/counters/members simultaneously near a plan limit.
  - **Pass:** At most the permitted active count persists; one request conflicts with no partial creation.
  - **Method:** PostgreSQL quota race
- [ ] **P02 · P1 · P** — Downgrade while usage exceeds target branch, counter or member limits.
  - **Pass:** Reject atomically with unchanged subscription and explanatory over-limit counts.
  - **Method:** all-quota API matrix
- [ ] **P03 · P1 · U** — Deactivate, delete and reactivate resources across plan limit boundaries.
  - **Pass:** Only active items count; reactivation blocked when quota full; no accidental access.
  - **Method:** API + browser
- [ ] **P04 · P1 · U** — Owner attempts to delete branch with ticket history, active queue day or assignments.
  - **Pass:** Historical referential integrity kept; safe refusal or archived policy enforced.
  - **Method:** CRUD historical integrity
- [ ] **P05 · P1 · U** — Edit a service prefix after historical tickets exist; duplicate prefix across offerings.
  - **Pass:** Old display tokens remain correct; uniqueness and immutability rules enforced consistently.
  - **Method:** API + history
- [ ] **P06 · P1 · U** — Remove last eligible service from a busy counter, then re-enable service.
  - **Pass:** Existing service not lost; no orphaned active ticket; safe configuration warnings.
  - **Method:** operator flow
- [ ] **P07 · P2 · U** — Owner signs up using duplicate slug, unusual Unicode, leading/trailing spaces or long name.
  - **Pass:** Validation is deterministic; safe slug generation; clear field errors.
  - **Method:** registration boundaries
- [ ] **P08 · P2 · U** — Create a second business under one owner; check code uniqueness and plan independence.
  - **Pass:** Unique immutable code; plan and team changes in one business do not affect the other.
  - **Method:** multi-business E2E
- [ ] **P09 · P1 · D** — Cancel/suspend/expire subscription while customers are queued.
  - **Pass:** Written policy defines whether to join, serve existing tickets, view history and restore access.
  - **Method:** product decision + test

### 06 — Customer mobile experience & failure recovery

- [ ] **U01 · P0 · U** — On unstable 3G, Join spinner times out after backend creates the ticket.
  - **Pass:** Customer can recover the same ticket without buying a second place or losing URL.
  - **Method:** throttled Playwright
- [ ] **U02 · P1 · U** — Public QR page opened offline then internet returns.
  - **Pass:** Displays last known safe state, explicit reconnect; does not invent queue position.
  - **Method:** offline browser
- [ ] **U03 · P1 · U** — Tracking page loses connection after ticket becomes CALLED.
  - **Pass:** Reconnected page shows correct called counter promptly; stale UI is visibly labelled.
  - **Method:** browser connection drop
- [ ] **U04 · P1 · U** — Customer shares tracking link to another phone/incognito, attempts cancellation.
  - **Pass:** Read-by-link allowed as designed; cancellation denied without origin browser session.
  - **Method:** multi-device test
- [ ] **U05 · P1 · U** — Cookies disabled, private browsing restarted, third-party policy changes, or session is lost.
  - **Pass:** Cancellation restriction remains secure; customer gets clear explanation of limitation.
  - **Method:** browser/storage matrix
- [ ] **U06 · P1 · U** — Customer clicks Cancel just as staff calls the ticket.
  - **Pass:** Only one transition wins; cancelled customer not called; called ticket cannot be cancelled.
  - **Method:** PostgreSQL + browser race
- [ ] **U07 · P2 · U** — Scan QR with invalid business/branch, inactive offering, or obsolete saved QR.
  - **Pass:** Correct 404/409/empty state without information leak or server error.
  - **Method:** public QR negative paths
- [ ] **U08 · P2 · U** — Open tracker on 320px screen, rotate, long business/service names.
  - **Pass:** Token, status, button and counter remain visible; no clipped modal or broken scroll.
  - **Method:** responsive visual inspection
- [ ] **U09 · P1 · U** — Customer reads two identical visible H-001 tokens from two different branches.
  - **Pass:** Branch context is unambiguous in confirmation/tracking/printed QR and public display.
  - **Method:** real-device scenario

### 07 — Ticket records, reports & audit integrity

- [ ] **D01 · P1 · U** — Export or browse months of tickets across branches with more than 2,000 rows.
  - **Pass:** Pagination complete, stable ordering, no missing/duplicate rows.
  - **Method:** seeded large dataset + UI
- [ ] **D02 · P1 · P** — Service/branch is renamed or deactivated after tickets close.
  - **Pass:** Reports/history preserve correct historical meaning, status counts and dates.
  - **Method:** historical regression
- [ ] **D03 · P1 · U** — Select date ranges spanning midnight/timezone boundary in reporting.
  - **Pass:** Daily counts match Dhaka local date and ticket status at reporting time.
  - **Method:** time-range integration
- [ ] **D04 · P1 · U** — Two actors update ticket near same moment; inspect TicketEvent history.
  - **Pass:** Exactly one event per committed state change; actor, reason and timestamps accurate.
  - **Method:** audit invariants
- [ ] **D05 · P2 · U** — Search token with lowercase, leading zeros, spaces, malformed input and large page number.
  - **Pass:** Predictable search/pagination, safe validation, no SQL error.
  - **Method:** query fuzzing
- [ ] **D06 · P2 · U** — Queue summary cached, then ticket is joined/called/cancelled in another worker.
  - **Pass:** Cache invalidated after commit; all workers converge without mixing branch/tenant.
  - **Method:** Redis + multi-worker test
- [ ] **D07 · P1 · U** — Restore a backup, then verify reports, TicketEvents and sequences.
  - **Pass:** Reconciliation totals match pre-backup checkpoint; new joins continue without duplicates.
  - **Method:** restore rehearsal

### 08 — Authentication, security & privacy threats

- [ ] **S01 · P0 · P** — Directly request every foreign business/branch/counter/ticket ID via authenticated API.
  - **Pass:** Every read/write is forbidden/not found; no identifying metadata or state changes leak.
  - **Method:** systematic IDOR matrix
- [ ] **S02 · P0 · U** — Run attack simulation against login, Join and tracking endpoints at elevated rate.
  - **Pass:** Appropriate 429/lockout/rate policy, stable service, no easy resource exhaustion.
  - **Method:** rate-limit & abuse load
- [ ] **S03 · P1 · P** — Send CSRF-less and cross-site POSTs for login-related and queue mutations.
  - **Pass:** Sensitive mutations reject forged requests; SameSite/Secure cookie flags appropriate.
  - **Method:** browser security + API
- [ ] **S04 · P1 · U** — Test XSS payloads in business/branch/service/counter labels across UI and TV.
  - **Pass:** Untrusted labels rendered as text; no script execution; output safe everywhere.
  - **Method:** input/output security
- [ ] **S05 · P1 · U** — Guess, reuse or brute-force public tracking URLs; inspect serialized response fields.
  - **Pass:** UUIDs high entropy; no directory listing; response exposes no staff/private internals.
  - **Method:** anonymous data exposure
- [ ] **S06 · P1 · U** — Rotate SECRET_KEY or restart across multi-worker instances during active sessions.
  - **Pass:** Session invalidation/recovery policy documented; no silent cross-worker 403.
  - **Method:** session/secret ops
- [ ] **S07 · P1 · U** — Verify production security headers, HTTPS proxy/cookie flags, hosts and redirect settings.
  - **Pass:** Django deployment checks pass; cookies Secure/HttpOnly; TLS and proxy trusted correctly.
  - **Method:** staging config review
- [ ] **S08 · P2 · U** — Send malformed UUIDs, negative IDs, unexpected JSON types and very large strings.
  - **Pass:** Controlled 400/404/429 errors; no stack traces, 500, or unexpected writes.
  - **Method:** API input fuzz
- [ ] **S09 · P1 · D** — Review data retention and deletion of anonymous tickets, session cookies, logs and backups.
  - **Pass:** Published policy reflects actual practice; restricted data and retention are enforced.
  - **Method:** privacy decision + security review

### 09 — Infrastructure, scaling & operational recovery

- [ ] **O01 · P0 · E** — Boot staging stack with intended PostgreSQL, Redis, Django, Next, Worker and Beat.
  - **Pass:** Every component healthy; migrations applied once; queue workflow passes end to end.
  - **Method:** production-like staging
- [ ] **O02 · P0 · E** — Shut down Redis for 2–5 minutes while users join, call and track tickets.
  - **Pass:** DB remains consistent; alerts fire; UI gives honest degraded state; recovery reconciles cache.
  - **Method:** fault-injection drill
- [ ] **O03 · P0 · E** — Kill/restart one Django worker during in-flight Join or Call Next.
  - **Pass:** Transaction outcome recoverable; retry safe; never duplicate token/call.
  - **Method:** kill/restart test
- [ ] **O04 · P0 · E** — Run two or more application workers/instances behind same origin/load balancer.
  - **Pass:** Login sessions/CSRF survive routing changes; staff permissions remain consistent.
  - **Method:** multi-instance session test
- [ ] **O05 · P0 · E** — Backup database, delete nothing in production, restore into isolated QA environment.
  - **Pass:** Recovery documented and measured; tickets, users, events and constraints preserved.
  - **Method:** backup/restore exercise
- [ ] **O06 · P0 · E** — Deploy new migration and roll back app version while queue is active.
  - **Pass:** Compatible rollout/rollback, no lost records, and a documented maintenance decision.
  - **Method:** staging deployment rehearsal
- [ ] **O07 · P1 · E** — Sustain realistic traffic (e.g., 20 joins/s, 10 staff actions/s plus polling).
  - **Pass:** Proposed latency/error budgets met, DB/Redis CPU sane; define actual SLO with business.
  - **Method:** load test + observability
- [ ] **O08 · P1 · E** — Run system for 24h including job intervals, token generation and polling.
  - **Pass:** No stuck jobs, memory growth, unbounded logs or stale counters; alerts work.
  - **Method:** staging soak test
- [ ] **O09 · P1 · E** — Database goes read-only, loses network or reports deadlock.
  - **Pass:** No partial records; users get retryable errors; staff/customer states reconcile.
  - **Method:** DB fault injection
- [ ] **O10 · P1 · E** — Add 1,000+ overdue records; scheduled task processes them in 500-row batches.
  - **Pass:** Beat runs enough cycles to drain backlog, with monitoring of remaining overdue age.
  - **Method:** high-volume job test
- [ ] **O11 · P1 · E** — Exercise monitoring and incident response for worker stopped, 5xx surge and queue age.
  - **Pass:** Actionable alerts + runbook + dashboards available; responsible responder defined.
  - **Method:** ops drill
- [ ] **O12 · P1 · E** — Serve frontend and API behind actual reverse proxy/domain and TLS.
  - **Pass:** Correct forwarded host/proto, CSRF trusted origin, same-origin cookie semantics and secure redirects.
  - **Method:** deployment smoke

### 10 — Accessibility, usability & field operation

- [ ] **X01 · P1 · U** — Customer completes QR → Join → Track → Cancel on Android Chrome and iPhone Safari.
  - **Pass:** Workflow succeeds on real devices; cookie, focus and responsive behaviour correct.
  - **Method:** real-device UAT
- [ ] **X02 · P1 · U** — Owner/staff finish keyboard-only setup, opening counter and serving customer.
  - **Pass:** All controls, dialogs, forms operable by keyboard with visible focus.
  - **Method:** a11y manual + axe
- [ ] **X03 · P2 · U** — Screen-reader user checks ticket status change and queue position.
  - **Pass:** Labels, status updates and dialog announcements are understandable and timely.
  - **Method:** NVDA/VoiceOver UAT
- [ ] **X04 · P2 · U** — Operator sees expired/called/no-show labels under poor lighting or 200% zoom.
  - **Pass:** Contrast/readability and information hierarchy remain clear; no color-only meanings.
  - **Method:** visual audit
- [ ] **X05 · P2 · U** — Queue has no tickets, no services, all counters closed and invalid branch links.
  - **Pass:** Helpful empty/error/next-action messages, no dead-end page.
  - **Method:** empty-state browser matrix
- [ ] **X06 · P2 · U** — Long queue: staff scrolls, filters branches, presses action while auto-refresh runs.
  - **Pass:** Selection/action remains stable; no wrong-ticket action due to list rerender.
  - **Method:** stress UX browser
- [ ] **X07 · P2 · D** — Decide customer-facing language expectations for Bangladesh (English/Bangla) and number formats.
  - **Pass:** Chosen language policy tested for QR/status/error messages; no implicit localization promise.
  - **Method:** product decision + UAT

## Evidence and caveats

Known passing 115 tests are reported from the user’s local environment. The latest local code was not executed in this review. Review the source of truth before treating a risk as a bug. See the DOCX for persona walkthroughs, roadmap, detailed evidence and release checklist.
