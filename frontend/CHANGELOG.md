# 2026-12-06 — FE-01–FE-17 implementation checkpoint

- Used `new(1).zip` directly (132 baseline tests); did not restore older checkpoints.
- Shared eligibility status/counts, removed priority-window configuration, extended authorized branch configuration reads and inherited preview settings.
- Added interactive resource, shift, catalog, bonus, staff, payment, journey and appointment sample states; localized major customer labels and guarded QR availability refresh.
- Extended existing analytics fixtures with explicit observation intervals and distinct visit/stage IDs.
- Added 19 tests; final suite 151/151 passed. Updated three existing source assertion files to stronger equivalent checks. No new live endpoints or request payloads, no dependency changes, no backend code.
- XLSX parser blocked by registry resolution. See FE completion ledger for incomplete interactions. Build/start, screenshots and visual approval deferred by owner.

# 2026-12-06 — Remaining frontend corrections checkpoint

- Restored the previously delivered P0 unified service workspace, counter-context relationship editor and shared selection improvements because the latest uploaded source had 112 rather than 120 tests.
- Guarded new assignments/reactivations against inactive master services, paused offerings and inactive counters. Retained safe existing mapping removal; distinguished live single-record edits from preview-only batches.
- Extended the existing overview with Branch Control Tower, known configuration gaps, granular readiness and local branch lifecycle/inheritance/configuration-sync and closure previews.
- Extended branch template and clone destination fields and local CSV validation/templates across six entity types. XLSX remains blocked pending a maintained local parser.
- Added role-aware queue presentation around existing data and live handlers. No new poller or fabricated assignment.
- Extended package pricing/validity, bonus and reviews, sample customer staff modes, per-service assignment and confirmation snapshot.
- Extended sample appointment selection, sequential staff/resource checks, arrival windows and configuration controls.
- Added dedicated sample analytics views. Unknown values remain unknown.
- Added 12 targeted regression tests; 132/132 pass. Dependency installation, native build/start and actual browser visual review remain unverified.
- Preserved protected live routes, API helper, auth, shell, polling, package manifest and lockfile. No backend changes or new live contracts.

# QueueBee frontend changelog

## 2026-11-19 — Owner-only registration and business-code login (LATEST)

- Removed all owner/team role selection from `src/app/register/page.jsx`. Every public signup creates User + Business + OWNER membership + selected Subscription.
- Signup displays the **server-generated unique business code** on success; Owner can also view it in Workspace and Team Members.
- Login now requires `business_code`, `email`, and `password` for **all roles**.
- Owner creates new STAFF/MANAGER accounts in `/app/staff`, choosing a temporary password, role, and optional branch. Existing-email takeovers and creating another OWNER are rejected in Demo Mode.
- Added `/change-password` for initial staff password replacement; private workspaces are blocked while reset is required.
- Compressed auth form styling to prioritize visible fields at **512px desktop viewport height**; removed `QUEUEBEE WORKSPACE` and registration subtitle; preserved left brand hero and other business/queue screens.
- Refreshed Demo API, tests, README, `BACKEND_HANDOFF.md`, and added `BACKEND_FLOW_CHANGES.md` for Django coordination.
- Preserved all previous pages including TV display, reports, setup wizard, QR, tickets, and My Plan.
- No Django source code, migrations or database were touched.

# QueueBee frontend change log

## 2026-11-18 — SaaS plan selection and self-service

- Modified `src/app/register/page.jsx`: owner vs team account entry. Owner must enter business name and select one of three seeded plans.
- Added `src/components/plan-chooser.jsx` and `src/lib/plans.mjs` to centralize plan comparison and limits.
- Modified `src/app/app/setup/page.jsx`: an existing registered user can explicitly select the business plan during setup.
- Modified `src/app/app/plan/page.jsx`: view current plan, usage, compare available plans, confirm a switch; downgrade blocked when current active resources exceed the new quota.
- Modified `src/lib/demo-api.js`: mock atomic owner signup and business-scoped subscription persistence/change operations.
- Updated registration UI styling in `src/app/globals.css`, tests, and backend handoff.
- Included `.env.local` with DEMO MODE only, containing no secret credentials, for immediate preview.
- No Django source, migrations or database touched.

See `BACKEND_PLAN_CONTRACT.md` for the two NEW backend endpoints and the required change to existing `POST /businesses/`.
