from pathlib import Path
from datetime import datetime
import shutil

services_path = Path("queues/services.py")
views_path = Path("queues/views.py")

originals = {
    services_path: services_path.read_text(
        encoding="utf-8-sig"
    ),
    views_path: views_path.read_text(
        encoding="utf-8-sig"
    ),
}

fixed = originals.copy()


def replace(path, old, new):

    count = fixed[path].count(old)

    if count != 1:
        raise RuntimeError(
            f"Source mismatch in {path}. "
            f"Expected 1 match, found {count}. "
            "No source files changed."
        )

    fixed[path] = fixed[path].replace(
        old,
        new,
        1,
    )


# =====================================================
# FIX 01: CENTRALIZED COUNTER ELIGIBILITY RULE
# =====================================================

replace(
    services_path,

    """@transaction.atomic
def join_queue(""",

    '''def eligible_counter_mappings(
    *,
    branch_id,
    business_id,
):
    """
    Return active mappings to active counters in the
    same business and branch.

    A temporarily closed counter remains eligible.
    Opening/closing counters is an operational state,
    not a service configuration state.
    """

    return CounterService.objects.filter(
        is_active=True,
        counter__is_active=True,
        counter__branch_id=branch_id,
        counter__business_id=business_id,
        branch_service__branch_id=branch_id,
        branch_service__service__business_id=business_id,
    )


@transaction.atomic
def join_queue(''',
)


# =====================================================
# FIX 02: BLOCK UNSERVICEABLE NEW TICKETS
# =====================================================

replace(
    services_path,

    """    if not offering.is_active or not offering.service.is_active:
        fail(
            "SERVICE_INACTIVE",
            "This service is not accepting new tickets.",
        )""",

    '''    if not offering.is_active or not offering.service.is_active:
        fail(
            "SERVICE_INACTIVE",
            "This service is not accepting new tickets.",
        )

    # Do not issue a new ticket unless at least one
    # active counter is configured to serve the offering.
    #
    # This validation deliberately runs after the
    # existing request_id retry check, preserving
    # idempotent ticket recovery.

    has_eligible_counter = eligible_counter_mappings(
        branch_id=branch.id,
        business_id=business.id,
    ).filter(
        branch_service_id=offering.id,
    ).exists()

    if not has_eligible_counter:
        fail(
            "SERVICE_UNAVAILABLE",
            "This service is temporarily unavailable. "
            "Please choose another service or ask reception.",
        )''',
)


# =====================================================
# FIX 03: PUBLIC SERVICE DISCOVERY
# =====================================================

replace(
    views_path,

    """class PublicServices(APIView):""",

    '''from django.db.models import Exists, OuterRef
from .services import eligible_counter_mappings


class PublicServices(APIView):''',
)


replace(
    views_path,

    """        offerings = (
            BranchService.objects
            .select_related("service")
            .filter(
                branch=branch,
                is_active=True,
                service__is_active=True,
            )
            .order_by("id")
        )""",

    '''        eligible_mappings = eligible_counter_mappings(
            branch_id=branch.id,
            business_id=branch.business_id,
        )

        offerings = (
            BranchService.objects
            .select_related("service")
            .filter(
                branch=branch,
                is_active=True,
                service__is_active=True,
                service__business_id=branch.business_id,
            )
            .filter(
                Exists(
                    eligible_mappings.filter(
                        branch_service_id=OuterRef("pk"),
                    )
                )
            )
            .order_by("id")
        )''',
)


# =====================================================
# FIX 04: ACCURATE OPEN COUNTER WARNING
# =====================================================

replace(
    views_path,

    """        counters_open = Counter.objects.filter(
            branch=branch,
            is_active=True,
            is_open=True,
        ).exists()""",

    '''        counters_open = eligible_mappings.filter(
            branch_service_id__in=[
                item["id"] for item in services
            ],
            counter__is_open=True,
        ).exists()''',
)


# =====================================================
# VALIDATE BEFORE WRITING
# =====================================================

for path, content in fixed.items():

    compile(
        content,
        str(path),
        "exec",
    )


stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

for path in fixed:

    backup = path.with_name(
        f"{path.name}.pre_service_availability_{stamp}.bak"
    )

    shutil.copy2(path, backup)

    path.write_text(
        fixed[path],
        encoding="utf-8",
    )

    print(f"Updated: {path}")
    print(f"Backup: {backup}")


print()
print("SERVICE_AVAILABILITY_FIX: SUCCESS")
print("Python syntax verification: PASS")
print("Existing ticket records: UNCHANGED")
print("Idempotent retry logic: PRESERVED")
print("Closed counter joining policy: PRESERVED")
print("RBAC permissions: UNCHANGED")
print("Database migrations: NOT REQUIRED")

