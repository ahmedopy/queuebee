# Updated backend dependency ledger — FE-01–FE-17

Frontend scope only. The final frontend completion handoff in `docs/QueueBee_Final_Frontend_Completion_Handoff.docx` supersedes earlier remaining-work instructions. `docs/QueueBee_Backend_Developer_Handoff.docx` is the previous backend reference. Resolve exact current Django contracts before implementing any new API, and preserve the existing endpoints, fields, permissions, idempotency and lifecycle rules. SQLite remains the current development baseline per the final handoff.

| FE | Required server capability |
|---|---|
| 01–02 | Authoritative relationship status, validated single writes, atomic bulk change checks and accurate permission-scoped complete/paginated records. FIFO and qualified eligibility; no priority queue. |
| 03 | Verified branch admission/open state, capacity/load, wait metrics, service/operator coverage, branch readiness, QR/plan checks and isolated test queue; distinguish unknown/denied/partial data from zero. |
| 04–05 | Branch lifecycle and profile metadata, actual hours/holidays/timezone and inherited policy flags, configuration sync with target conflict handling, closure/customer transfer consent, atomic validated import/clone. Never copy live tickets or history. |
| 06 | Staff skills, qualification, shift/break/availability, resource and counter assignment, reservation capacity, safe checkout/handover with customer approval. |
| 07 | Authoritative eligible queue counts, stage times and exceptions: specific call, recall, hold, return, transfer, cancellation, handover; atomic impact/commit and combined-state last-eligible-mapping safety; prior-day SERVING and terminal protection. |
| 08–10 | Advanced service settings, catalog prices/durations, branch applicability, package validation/stacking, immutable price snapshots, bonus recognition across branches, OTP and completed-visit review/moderation. |
| 11–12 | Real branch search/location/remote admission, availability updates, atomic multi-service journeys, master tracking and stage transitions, preferred staff list/eligibility, best-fit and customer consent for all reassignment; actual fallback/alternate reservation and estimates. Legacy QR still only accepts one `branch_service_id` and `request_id`. |
| 13 | Business-wide before/after-service payment policy persistence, actual payment design (not yet approved), event notifications and delivery preferences/retry, no client-side fake production success. |
| 14 | Appointment scheduling policy, staff/resource calendars, slot capacity, atomic booking and rescheduling, verified check-in, cancellation/no-show and conflict checks. No ticket until backend confirms eligible arrival. |
| 15 | Server-authoritative analytics and export, distinct visit/stage counting, operational interval denominators, filtering/pagination, verified feedback. |
| 16 | Real unique TV call/recall IDs, prior-day ongoing ticket inclusion, owner-only persisted business defaults/flags and audit. Feature preview toggles are not subscription entitlements. Server pagination/filtering/bulk snapshots and production-scale performance. |

**Frontend dependency, not backend:** maintained XLSX parsing and template/export library remains blocked by registry DNS resolution. Six-entity CSV continues to be bounded, local, and non-mutating.

**Security:** preserve session/CSRF, RBAC and tenant/branch scoping; no new live roles, auth changes, schema/migrations or production sample writes. Validate every mutation server-side. Real Django and concurrency tests are later work. Remaining frontend interactions are tracked separately in `FE_COMPLETION_LEDGER.md`.
