> **Historical P0 checkpoint (03 December 2026).** Restored into the latest uploaded 112-test baseline, then extended by the remaining-corrections checkpoint. For the actual current file inventory and verification, see CHANGED_FILES.md and VERIFICATION.md. The authoritative backend DOCX is included in docs/.

# QueueBee — P0 implementation manifest

**Date:** 03 December 2026  
**Source:** supplied QueueBee frontend source ZIP  
**Authority:** `QueueBee_Frontend_Gap_Closure_and_Correction_Handoff(2).docx`  
**Boundary:** P0 correction checkpoint only. The handoff explicitly requires review of these affected screens before P1 begins.

## Implemented

1. **Unified Services workflow**
   - One primary Services list; no separate primary Branch offerings / Counter eligibility tabs.
   - Global list shows authorized branch relationships and eligible counter counts.
   - Branch context is locked to the selected branch, lists existing offered services and offers Add existing service without creating a duplicate master Service.
   - Service detail contains overview, branch availability, token-prefix editing, contextual counter eligibility, package/offers preview entry and collapsible advanced settings preview.
   - Service, BranchService and CounterService remain distinct resources. Existing single-record endpoints and payload shapes are retained.
   - Relationship progress is shown as saved/pending/failed. Unsupported multi-record operations are not simulated.

2. **Counter-context eligibility**
   - Removed active navigation to the retired `/app/services?tab=mappings` destination.
   - Counter details provide a contextual eligibility editor limited to active offerings in the counter's branch.
   - Individual add/remove/reactivate operations use existing CounterService operations and refresh the current data source.
   - Multi-change selection produces an explicit PREVIEW ONLY impact summary; no mutation loop or false success.
   - Existing individual CounterService edit and active-state operations remain available from service detail.
   - Users without `services.edit` see read-only assignments.

3. **Counter configuration preview**
   - Staff and resource requirements are labelled preview-only; no staff assignment or resource reservation is claimed.
   - Current `is_active` configuration lifecycle and `is_open` operating switch are shown separately.
   - Future operational states remain a separate preview; open is not treated as available/busy.

4. **Shared bulk-selection UX**
   - Visible selected count and Clear action.
   - Current-page header selection and explicit “Select all N loaded matches” option.
   - Action-specific preview fields: action, scope, selected, known eligible, blocked, unknown and preview-only result.
   - Preview components do not call production mutation APIs.

## Changed files

| File | Reason |
|---|---|
| `src/components/services-workspace.jsx` | Unified service list/detail, branch relationships, single-record relationship operations and safe preview boundaries |
| `src/components/service-workspace.module.css` | Scoped compact styling for the new contextual workspace |
| `src/components/counters-workspace.jsx` | Counter-context eligibility entry and existing single-record mapping handlers |
| `src/components/resource-previews.jsx` | Counter detail eligibility editor and operational/configuration previews |
| `src/components/service-previews.jsx` | Completed advanced service preview fields; still local-only |
| `src/components/bulk-selection.jsx` | Shared selected count and visible Clear control |
| `src/components/management-selection.jsx` | Shared action/scope/eligibility/blocked/unknown preview summary |
| `src/components/branch-workspace.module.css` | Compact selected-count/Clear presentation for shared bulk controls |
| `src/lib/service-workspace.mjs` | Pure branch-scope and active mapping-count helpers |
| `src/lib/setup-guidance.mjs` | Removed stale links to retired Services tabs |
| `tests/service-workspace.test.mjs` | Branch isolation, unified workflow, counter context and fail-closed state tests |
| `tests/bulk-selection.test.mjs` | Selected count/Clear and preview safety tests |
| `README.md`, `VERIFICATION.md`, `CHANGELOG.md` | Current setup, verification and change record |
| `BACKEND_HANDOFF.md`, `BACKEND_FLOW_CHANGES.md`, `BACKEND_PLAN_CONTRACT.md`, `README_FIRST.md` | Marked older focused handoffs as historical; current backend handoff identified |
| `.env.example` | Safe environment template; no machine-specific values |

## Backend and integration boundary

- No Django source, models, migrations, database, API client, endpoint names, payload fields, session/CSRF handling, queue lifecycle or polling interval changed.
- No new backend endpoint is assumed. Multi-counter/multi-branch bulk relationship writes remain preview-only because no atomic bulk contract is supplied.
- `docs/QueueBee_Backend_Developer_Handoff.docx` is included as the single current backend integration authority. Older focused Markdown handoffs are retained as historical context.

## Verification

- `npm test`: **120 passed, 0 failed** (112 existing baseline tests plus 8 new focused tests).
- All source and test `.jsx`, `.js` and `.mjs` files passed the TypeScript parser as a syntax-only validation.
- `npm run build`: not verified. The extracted environment did not contain the Next.js executable (`next: not found`); `npm ci` attempts timed out.
- Browser viewport screenshots, native Next runtime, full accessibility checks and live Django integration: pending.

## Deliberately not started

P1 is held until the P0 Services, Counter Details and bulk-selection screens are reviewed, following the handoff's final instruction. P1 includes the role-aware queue views, Branch Control Tower, branch policy inheritance/lifecycle and truthful setup resume, XLSX import preview, expanded package/bonus/reviews preview and advanced analytics sections.
