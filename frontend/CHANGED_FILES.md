# Changed-file manifest — new(1).zip baseline

All paths relative to the frontend root. New or updated files are listed below. This is a complete source archive, not a patch. See FE_COMPLETION_LEDGER.md for exact task coverage and unfinished work.

| Path | Change |
|---|---|
| `BACKEND_DEPENDENCIES.md` | Modified |
| `CHANGED_FILES.md` | Modified |
| `CHANGELOG.md` | Modified |
| `FE_COMPLETION_LEDGER.md` | Added |
| `README.md` | Modified |
| `README_FIRST.md` | Modified |
| `VERIFICATION.md` | Modified |
| `docs/QueueBee_Final_Frontend_Completion_Handoff.docx` | Added |
| `src/app/app/page.jsx` | Modified |
| `src/app/q/[businessSlug]/[branchSlug]/page.jsx` | Modified |
| `src/app/t/[trackingToken]/page.jsx` | Modified |
| `src/components/analytics-preview.jsx` | Modified |
| `src/components/appointment-calendar.jsx` | Modified |
| `src/components/branch-create-preview.jsx` | Modified |
| `src/components/branch-policy.jsx` | Modified |
| `src/components/branch-resources.jsx` | Modified |
| `src/components/branch-workspace.jsx` | Modified |
| `src/components/business-settings-preview.jsx` | Modified |
| `src/components/counters-workspace.jsx` | Modified |
| `src/components/customer-appointment-preview.jsx` | Modified |
| `src/components/customer-language-switch.jsx` | Added |
| `src/components/customer-preview.jsx` | Modified |
| `src/components/overview-branches.jsx` | Modified |
| `src/components/queue-exception-preview.jsx` | Modified |
| `src/components/queue-operations.jsx` | Modified |
| `src/components/resource-previews.jsx` | Modified |
| `src/components/service-previews.jsx` | Modified |
| `src/components/services-workspace.jsx` | Modified |
| `src/hooks/use-customer-language.js` | Added |
| `src/hooks/use-preview-state.js` | Added |
| `src/lib/analytics-preview.mjs` | Modified |
| `src/lib/appointment-preview.mjs` | Modified |
| `src/lib/branch-policy.mjs` | Modified |
| `src/lib/customer-language.mjs` | Added |
| `src/lib/customer-preview.mjs` | Modified |
| `src/lib/operation-preview.mjs` | Added |
| `src/lib/queue-presentation.mjs` | Modified |
| `src/lib/service-workspace.mjs` | Modified |
| `tests/appointment-display.test.mjs` | Modified |
| `tests/final-completion.test.mjs` | Added |
| `tests/service-workspace.test.mjs` | Modified |
| `tests/ux-refinements.test.mjs` | Modified |
| `verification/FE05-registry-check.txt` | Added |
| `verification/FE17-baseline-tests.txt` | Added |
| `verification/FE17-final-tests.txt` | Added |
| `verification/FE17-source-validation.txt` | Added |

## Delivery-only exclusions

- `.env.local` (retain your local copy).
- Three historical `.bak` source copies (excluded from delivery only).
- `.git`, `node_modules`, `.next`, caches and local backup artifacts.

No source deletion or rename. Existing package.json, package-lock.json, API helper, shell, global styles, middleware and live queue/TV routes are unchanged.
