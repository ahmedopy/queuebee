
import ast
import shutil

from pathlib import Path
from datetime import datetime


ROOT = Path(__file__).resolve().parent

views_path = ROOT / "queues" / "views.py"

readiness_path = (
    ROOT / "queues" / "counter_readiness.py"
)

frontend_path = (
    ROOT.parent
    / "frontend"
    / "src"
    / "app"
    / "app"
    / "queue"
    / "page.jsx"
)

if readiness_path.exists():
    raise RuntimeError(
        "Counter readiness module already exists."
    )

views = views_path.read_text(
    encoding="utf-8-sig"
)

frontend = frontend_path.read_text(
    encoding="utf-8-sig"
)


# =====================================================
# 01. BACKEND COUNTER READINESS CALCULATION
# =====================================================

readiness = '''"""
Counter-level queue readiness for authorized operators.

This module is read-only.
The call-next transaction remains authoritative.
"""

from functools import wraps
from collections import defaultdict

from django.db.models import Count

from rest_framework.exceptions import ValidationError

from businesses.models import Counter
from queues.models import Ticket

from queues.services import (
    eligible_counter_mappings,
    today_dhaka,
)


def get_counter_readiness(*, business_id, branch_id):

    counters = list(
        Counter.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
        ).values(
            "id",
            "is_active",
            "is_open",
            "branch__is_active",
        )
    )

    mappings = eligible_counter_mappings(
        branch_id=branch_id,
        business_id=business_id,
    ).values(
        "counter_id",
        "branch_service_id",
        "branch_service__service__name",
    )

    offering_ids = defaultdict(set)
    service_names = defaultdict(set)

    for mapping in mappings:

        counter_id = mapping["counter_id"]

        offering_ids[counter_id].add(
            mapping["branch_service_id"]
        )

        service_names[counter_id].add(
            mapping["branch_service__service__name"]
        )

    waiting_counts = dict(
        Ticket.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
            queue_date=today_dhaka(),
            status=Ticket.Status.WAITING,
        )
        .values("branch_service_id")
        .annotate(total=Count("id"))
        .values_list(
            "branch_service_id",
            "total",
        )
    )

    occupied_counters = set(
        Ticket.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
            status__in=(
                Ticket.COUNTER_OCCUPIED_STATUSES
            ),
            counter_id__isnull=False,
        ).values_list(
            "counter_id",
            flat=True,
        )
    )

    result = {}

    for counter in counters:

        counter_id = counter["id"]

        assigned = offering_ids[counter_id]

        waiting = sum(
            waiting_counts.get(offering_id, 0)
            for offering_id in assigned
        )

        occupied = counter_id in occupied_counters

        active = (
            counter["is_active"]
            and counter["branch__is_active"]
        )

        opened = counter["is_open"]

        if not active:

            state = "INACTIVE"

        elif occupied:

            state = "BUSY"

        elif not opened:

            state = "CLOSED"

        elif not assigned:

            state = "UNCONFIGURED"

        elif waiting == 0:

            state = "NO_ELIGIBLE_TICKETS"

        else:

            state = "READY"

        result[str(counter_id)] = {
            "counter_id": counter_id,
            "state": state,
            "eligible_waiting_count": waiting,
            "has_eligible_mapping": bool(assigned),
            "eligible_services": sorted(
                service_names[counter_id]
            ),
            "occupied": occupied,
            "can_call_next": state == "READY",
        }

    return result


def with_counter_readiness(original_get):
    """
    Extend the existing QueueSummary response.

    Existing authentication, RBAC and branch scope
    checks run before any readiness data is calculated.
    """

    @wraps(original_get)
    def wrapped(self, request, *args, **kwargs):

        response = original_get(
            self,
            request,
            *args,
            **kwargs,
        )

        if response.status_code != 200:
            return response

        if (
            request.query_params.get(
                "counter_readiness"
            ) != "1"
        ):
            return response

        requested_branch = request.query_params.get(
            "branch"
        )

        requested_business = request.query_params.get(
            "business"
        )

        # Only use the scope returned by the
        # authorized QueueSummary implementation.
        # Never trust request parameters alone.

        business_id = response.data.get(
            "business_id"
        )

        branch_id = response.data.get(
            "branch_id"
        )

        if (
            business_id is None
            or branch_id is None
            or requested_branch is None
            or str(branch_id) != requested_branch
            or (
                requested_business is not None
                and str(business_id)
                != requested_business
            )
        ):
            raise ValidationError(
                "A verified branch scope is required "
                "for counter readiness."
            )

        response.data["counter_readiness"] = (
            get_counter_readiness(
                business_id=business_id,
                branch_id=branch_id,
            )
        )

        response["Cache-Control"] = (
            "private, no-store"
        )

        return response

    return wrapped
'''


# =====================================================
# 02. EXTEND EXISTING AUTHORIZED QUEUE SUMMARY
# =====================================================

tree = ast.parse(views)

classes = [
    node
    for node in tree.body
    if isinstance(node, ast.ClassDef)
    and node.name == "QueueSummary"
]

if len(classes) != 1:
    raise RuntimeError(
        "QueueSummary source mismatch."
    )

summary_class = classes[0]

methods = [
    node
    for node in summary_class.body
    if isinstance(node, ast.FunctionDef)
    and node.name == "get"
]

if len(methods) != 1:
    raise RuntimeError(
        "QueueSummary.get source mismatch."
    )

method = methods[0]

method_source = ast.get_source_segment(
    views,
    method,
)

if (
    '"business_id"' not in method_source
    and "'business_id'" not in method_source
):
    raise RuntimeError(
        "QueueSummary business scope contract "
        "requires source review."
    )

if (
    '"branch_id"' not in method_source
    and "'branch_id'" not in method_source
):
    raise RuntimeError(
        "QueueSummary branch scope contract "
        "requires source review."
    )

lines = views.splitlines(keepends=True)

method_start = min(
    [method.lineno]
    + [
        decorator.lineno
        for decorator in method.decorator_list
    ]
) - 1

lines.insert(
    method_start,
    "    @with_counter_readiness\n",
)

class_start = min(
    [summary_class.lineno]
    + [
        decorator.lineno
        for decorator in summary_class.decorator_list
    ]
) - 1

lines.insert(
    class_start,
    (
        "from .counter_readiness import "
        "with_counter_readiness\n\n\n"
    ),
)

views = "".join(lines)


# =====================================================
# 03. FRONTEND SOURCE-AWARE PATCH
# =====================================================

def replace(source, old, new):

    count = source.count(old)

    if count != 1:
        raise RuntimeError(
            f"Frontend source mismatch: {old[:100]} "
            f"Expected 1, found {count}. "
            "No files changed."
        )

    return source.replace(old, new, 1)


# Request counter readiness in the same polling cycle.

frontend = replace(
    frontend,
    "const [counters,todayTickets,servingTickets,days]",
    (
        "const [counters,todayTickets,"
        "servingTickets,days,readiness]"
    ),
)

frontend = replace(
    frontend,
    "local_date:todayDhaka()})]);",
    (
        "local_date:todayDhaka()}),"
        "api('/queue/summary/',"
        "{params:{business:id,"
        "branch:selected.id,"
        "counter_readiness:1}})"
        ".then(result=>"
        "result?.counter_readiness??null)"
        ".catch(()=>null)]);"
    ),
)

frontend = replace(
    frontend,
    "return {branches,counters,tickets,days,selected};",
    (
        "return {branches,counters,tickets,"
        "days,selected,readiness};"
    ),
)


# Add a presentation helper.
# No change to global styles or components.

marker = "export default function Queue(){"

helper = '''
function readinessLabel(counter, info, loadError) {

  if (!counter.is_active) {
    return 'Counter inactive';
  }

  if (!counter.is_open) {
    return 'Counter closed';
  }

  if (!info || loadError) {
    return 'Eligibility unavailable — refresh';
  }

  if (info.state === 'INACTIVE') {
    return 'Counter or branch inactive';
  }

  if (info.state === 'BUSY') {
    return 'Counter occupied';
  }

  if (!info.has_eligible_mapping) {
    return 'No active service assignment';
  }

  const count = info.eligible_waiting_count;

  if (count === 0) {
    return 'No eligible waiting tickets';
  }

  return `${count} eligible waiting ${count === 1 ? 'ticket' : 'tickets'}`;
}

'''

frontend = replace(
    frontend,
    marker,
    helper + marker,
)


# Retrieve readiness for each counter.

frontend = replace(
    frontend,
    "const current=activeByCounter(c.id);return",
    (
        "const current=activeByCounter(c.id);"
        "const info=data?.readiness?.[String(c.id)];"
        "return"
    ),
)


# Replace misleading "Ready for next ticket" status.

frontend = replace(
    frontend,
    "<span>{c.is_open?'Ready for next ticket':'Counter closed'}</span>",
    (
        "<span aria-live=\"polite\">"
        "{readinessLabel(c,info,loadError)}"
        "</span>"
        "{!!info?.eligible_services?.length&&"
        "<span className=\"cell-sub\">"
        "{info.eligible_services.join(', ')}"
        "</span>}"
    ),
)


# Prevent Call next without confirmed readiness.
# The backend still revalidates on every actual call.

frontend = replace(
    frontend,
    "disabled={!c.is_open||!c.is_active||!!current}",
    (
        "disabled={!c.is_open||!c.is_active"
        "||!!current||!!busy||!!loadError"
        "||info?.can_call_next!==true}"
    ),
)


# =====================================================
# 04. PRE-WRITE VERIFICATION AND BACKUPS
# =====================================================

changes = {
    views_path: views,
    readiness_path: readiness,
    frontend_path: frontend,
}

for path, content in changes.items():

    if path.suffix == ".py":

        compile(
            content,
            str(path),
            "exec",
        )

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

for path in changes:

    if path.exists():

        backup = path.with_name(
            f"{path.name}.pre_readiness_{stamp}.bak"
        )

        shutil.copy2(path, backup)

        print(f"Backup: {backup}")


for path, content in changes.items():

    path.write_text(
        content,
        encoding="utf-8",
    )

    print(f"Updated: {path}")


print()
print("INTELLIGENT_LIVE_QUEUE_FIX: SUCCESS")
print("Backend Python syntax: PASS")
print("Original RBAC checks: PRESERVED")
print("Original Call next logic: PRESERVED")
print("Existing data: UNCHANGED")
print("Database migrations: NOT REQUIRED")
print("Frontend build verification: PENDING")
