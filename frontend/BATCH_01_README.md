# QueueBee — implementation batch 01: Branch workspace and shared selection

Baseline: the supplied frontend(3).zip. This is a merge patch, not a replacement project.

## Apply
Extract the archive and merge its `frontend/` folder into your existing `frontend/` folder, preserving all files not included here. Replace the existing `src/app/app/branches/page.jsx`; add the other eight files at their listed paths. Do not replace your whole frontend directory. No package installation or backend migration is required by this patch.

## Implemented
- Compact branch list with branch links, existing search/filter, individual actions, QR and permission-gated resource counts.
- Shared checkbox selection with mixed, clear and select-all-loaded behavior; selection resets on scope/filter changes and removes unavailable records. The existing API helper caps pagination, so this explicitly selects loaded matching records, not every server record.
- Branch workspace route `/app/branches/[branchId]`: overview, configuration snapshot, branch-scoped service/counter/team views, report snapshot, settings edit, QR and existing live queue/display shortcuts (permission gated).
- Bulk activation/deactivation impact preview only. No backend bulk write or simulated success. Existing individual actions remain real and unchanged.

## Preserved
Existing auth, effective permissions, tenant switching, API helper, existing branch mutation handlers and payloads, other routes, global CSS, layout, navbar/sidebar, environment files, dependencies, queue polling and lifecycle. Original save/change/remove functions checked verbatim. Other existing source/test files byte-identical.

## Verification
- Original tests: 65/65 passed. Added four selection tests; total 69/69 passed.
- Babel parser syntax check over source; isolated webpack bundle of branch components compiled.
- Chromium isolated fixture: individual/select all/mixed selection, impact preview (no writes), filter reset, route link, branch detail, permission-denied reads, scoped listing, selected-section fetch, and local overflow at 1366x512, 1280x512 and 390x844.
- Fixture uses sample API responses, simplified shell and substitute Next Link/Image; no live Django end-to-end verification, production Next.js build, Lighthouse, axe or pixel-perfect comparison. Native Linux SWC absent and npm registry unavailable in this environment.

## Next batches / outstanding dependencies
Contextual editing for services, counters and staff; full branch create/import/clone and policies; package/resource/shift management; universal selection across all other applicable screens; operations, customer flows and appointments; reports/settings expansions. New backend-dependent actions remain preview until backend integration. Existing branch list selects loaded records only; server-wide batch selection and mutation require a permission-checked backend contract and protected-record impact validation. The branch overview is a snapshot, not an additional live poll. Appointment navigation is not added until the approved feature is available. The approved visual direction is implemented for this first slice, but full visual parity needs real app review.

## Files
- `src/app/app/branches/[branchId]/page.jsx`
- `src/app/app/branches/page.jsx`
- `src/components/branch-management.jsx`
- `src/components/branch-resources.jsx`
- `src/components/branch-workspace.jsx`
- `src/components/branch-workspace.module.css`
- `src/components/bulk-selection.jsx`
- `src/lib/selection.mjs`
- `tests/bulk-selection.test.mjs`
