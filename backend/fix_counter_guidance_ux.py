from pathlib import Path
from datetime import datetime
import shutil

path = Path(
    "../frontend/src/app/app/counters/page.jsx"
)

source = path.read_text(
    encoding="utf-8-sig"
)

old = """  const guidance = getCounterGuidance({role: canConfigure ? (role === 'OWNER' ? 'OWNER' : 'MANAGER') : 'STAFF', branches:visibleBranches, services:data?.services || [], offerings, counters, mappings});"""

new = """  // Missing service permissions do not mean missing services.
  // Never infer configuration state from inaccessible resources.
  const guidance = canSeeServiceConfig
    ? getCounterGuidance({
        role: canConfigure
          ? (role === 'OWNER' ? 'OWNER' : 'MANAGER')
          : 'STAFF',
        branches: visibleBranches,
        services: data?.services || [],
        offerings,
        counters,
        mappings,
      })
    : (() => {
        if (!visibleBranches.length) {
          return {
            key: 'staff-wait',
            title: 'No authorized branches',
            description:
              'Contact your business owner to confirm your branch access.',
            actionLabel: 'Refresh counters',
            steps: [],
          };
        }

        if (!counters.length) {
          return canConfigure
            ? {
                key: 'counter',
                title: 'Create your first counter',
                description:
                  'Add a counter in an authorized branch. Ask your team lead to configure its service eligibility.',
                actionLabel: 'Create counter',
                steps: [],
              }
            : {
                key: 'staff-wait',
                title: 'No counters available',
                description:
                  'Ask your owner or manager to configure a counter.',
                actionLabel: 'Refresh counters',
                steps: [],
              };
        }

        const activeCounters = counters.filter(
          counter => counter.is_active !== false
        );

        if (!activeCounters.length) {
          return canConfigure
            ? {
                key: 'activate',
                title: 'Activate a counter',
                description:
                  'Activate an assigned counter before opening it.',
                actionLabel: 'Activate counter',
                steps: [],
              }
            : {
                key: 'staff-wait',
                title: 'Your counters are inactive',
                description:
                  'Ask your owner or manager to activate a counter.',
                actionLabel: 'Refresh counters',
                steps: [],
              };
        }

        if (!activeCounters.some(counter => counter.is_open)) {
          return canConfigure
            ? {
                key: 'open',
                title: 'Your counters are closed',
                description:
                  'Open an active counter to prepare for serving customers.',
                actionLabel: 'Open counter',
                steps: [],
              }
            : {
                key: 'staff-wait',
                title: 'Your counters are closed',
                description:
                  'Ask an authorized team member to open a counter.',
                actionLabel: 'Refresh counters',
                steps: [],
              };
        }

        // Counters are open, but service eligibility is unknown.
        // Let the queue dashboard and backend validate eligibility.
        return {
          key: 'ready',
          title: 'Counters are open',
          description:
            'Use the live queue to serve eligible tickets.',
          actionLabel: 'Open live queue',
          steps: [],
        };
      })();"""

if source.count(old) != 1:
    raise RuntimeError(
        "Source mismatch. No files changed."
    )

fixed = source.replace(old, new)

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

backup = path.with_name(
    f"{path.name}.pre_ux_fix_{stamp}.bak"
)

shutil.copy2(path, backup)

path.write_text(
    fixed,
    encoding="utf-8",
)

print("COUNTER_GUIDANCE_UX_FIX: SUCCESS")
print(f"Backup: {backup}")
print("Backend permissions: UNCHANGED")
print("API contracts: UNCHANGED")
print("Database: UNCHANGED")
print("Existing owner guidance: PRESERVED")

