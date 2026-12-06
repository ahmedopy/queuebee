import os
import sys
from pathlib import Path
from collections import Counter as Count

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "backend.settings",
)

import django

django.setup()

from django.db import connection
from django.db.models import F, Q, Count as DBCount, Max
from django.core.exceptions import ValidationError

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import (
    validate_permission_matrix,
    SYSTEM_ROLE_CODES,
)

from businesses.models import (
    Business,
    Branch,
    Service,
    BranchService,
    Counter,
    CounterService,
    Subscription,
)

from queues.models import (
    Ticket,
    TicketEvent,
    QueueDay,
)


ERRORS = []
WARNINGS = []
RESULTS = []


def error(code, message):
    ERRORS.append(f"{code}: {message}")


def warning(code, message):
    WARNINGS.append(f"{code}: {message}")


def stage(code, title, callback):

    before = len(ERRORS)
    warning_before = len(WARNINGS)

    print(f"\n[START] {code}: {title}")

    callback()

    found = len(ERRORS) - before
    alerts = len(WARNINGS) - warning_before

    status = "PASS" if found == 0 else "FAIL"

    RESULTS.append((code, status))

    print(
        f"[{status}] {code} | "
        f"Errors: {found} | Warnings: {alerts}"
    )


def check_queryset(queryset, code, message):

    for pk in queryset.values_list(
        "pk", flat=True
    ).iterator():

        error(code, f"{message}; ID={pk}")


# =====================================================
# DATABASE SAFETY
# =====================================================

if connection.vendor != "sqlite":
    raise SystemExit(
        "Audit stopped: expected SQLite database."
    )

database = Path(
    connection.settings_dict["NAME"]
).resolve()

if not database.is_file():
    raise SystemExit(
        f"Audit stopped: database not found: {database}"
    )

if database.name.startswith("queuebee_browser_test_"):
    raise SystemExit(
        "Audit stopped: browser test database selected."
    )

if database.name.startswith("test_"):
    raise SystemExit(
        "Audit stopped: test database selected."
    )

with connection.cursor() as cursor:

    cursor.execute("PRAGMA query_only = ON")

    cursor.execute("PRAGMA query_only")

    if cursor.fetchone()[0] != 1:
        raise SystemExit(
            "Unable to activate database read-only mode."
        )


print("=" * 65)
print("QUEUEBEE V9 - DATABASE INTEGRITY AUDIT")
print("=" * 65)
print(f"Database: {database}")
print("SQLite query_only: ON")
print("Database mutations: DISABLED")


# =====================================================
# AUD-01: SQLite integrity
# =====================================================

def audit_sqlite():

    with connection.cursor() as cursor:

        cursor.execute("PRAGMA integrity_check")

        rows = cursor.fetchall()

        if rows != [("ok",)]:
            error("AUD-01", str(rows))

        cursor.execute("PRAGMA foreign_key_check")

        for row in cursor.fetchall():
            error(
                "AUD-01",
                f"Foreign key violation: {row}",
            )


# =====================================================
# AUD-02: Business ownership
# =====================================================

def audit_owners():

    for business in Business.objects.all().iterator():

        owners = Membership.objects.filter(
            business=business,
            role="OWNER",
        )

        if owners.count() != 1:
            error(
                "AUD-02",
                f"Business {business.pk}: "
                f"expected one owner membership, "
                f"found {owners.count()}",
            )

        actual = owners.filter(
            user_id=business.owner_id,
            is_active=True,
        ).first()

        if actual is None:
            error(
                "AUD-02",
                f"Business {business.pk}: "
                "actual owner has no active owner membership",
            )

            continue

        if actual.role_config_id is not None:
            error(
                "AUD-02",
                f"Owner membership {actual.pk}: "
                "unexpected custom role",
            )

        if actual.branch_id is not None:
            error(
                "AUD-02",
                f"Owner membership {actual.pk}: "
                "unexpected branch restriction",
            )

        if not actual.all_branches:
            error(
                "AUD-02",
                f"Owner membership {actual.pk}: "
                "all_branches is not True",
            )

        if actual.allowed_branches.exists():
            error(
                "AUD-02",
                f"Owner membership {actual.pk}: "
                "unexpected explicit branch assignments",
            )


# =====================================================
# AUD-03: Built-in and custom roles
# =====================================================

def audit_roles():

    for business in Business.objects.all().iterator():

        for code in SYSTEM_ROLE_CODES:

            count = BusinessRole.objects.filter(
                business=business,
                code=code,
                is_system=True,
            ).count()

            if count != 1:
                error(
                    "AUD-03",
                    f"Business {business.pk}: "
                    f"expected one system role {code}, "
                    f"found {count}",
                )

    for role in BusinessRole.objects.all().iterator():

        try:
            validate_permission_matrix(
                role.permissions
            )

            role.full_clean()

        except ValidationError as exc:
            error(
                "AUD-03",
                f"Role {role.pk}: {exc}",
            )

        if role.code == "OWNER":
            error(
                "AUD-03",
                f"Role {role.pk}: "
                "protected OWNER role stored",
            )

        if role.is_system != (
            role.code in SYSTEM_ROLE_CODES
        ):
            error(
                "AUD-03",
                f"Role {role.pk}: "
                "invalid system role classification",
            )


# =====================================================
# AUD-04: Membership role integrity
# =====================================================

def audit_memberships():

    for member in Membership.objects.exclude(
        role="OWNER"
    ).select_related(
        "role_config"
    ).iterator():

        if member.role_config_id is None:

            error(
                "AUD-04",
                f"Membership {member.pk}: "
                "authoritative role missing",
            )

            continue

        if (
            member.role_config.business_id
            != member.business_id
        ):
            error(
                "AUD-04",
                f"Membership {member.pk}: "
                "cross-business role assignment",
            )

        if member.role_config.code == "OWNER":
            error(
                "AUD-04",
                f"Membership {member.pk}: "
                "protected OWNER role assigned",
            )

        try:
            member.full_clean()

        except ValidationError as exc:
            error(
                "AUD-04",
                f"Membership {member.pk}: {exc}",
            )


# =====================================================
# AUD-05: Branch assignment isolation
# =====================================================

def audit_branch_assignments():

    for assignment in MembershipBranch.objects.select_related(
        "membership",
        "branch",
    ).iterator():

        member = assignment.membership
        branch = assignment.branch

        if member.business_id != branch.business_id:
            error(
                "AUD-05",
                f"Assignment {assignment.pk}: "
                "cross-business branch assignment",
            )

        if member.role == "OWNER":
            error(
                "AUD-05",
                f"Assignment {assignment.pk}: "
                "owner has explicit branch assignment",
            )

        if member.all_branches:
            error(
                "AUD-05",
                f"Assignment {assignment.pk}: "
                "all-branch member has explicit assignment",
            )

        if member.is_active and not branch.is_active:
            warning(
                "AUD-05",
                f"Assignment {assignment.pk}: "
                "assigned branch is inactive",
            )


# =====================================================
# AUD-06: Modern vs legacy branch scope
# =====================================================

def audit_scope_consistency():

    for member in Membership.objects.prefetch_related(
        "allowed_branches"
    ).iterator(chunk_size=200):

        ids = list(
            member.allowed_branches.values_list(
                "pk", flat=True
            )
        )

        if member.all_branches:

            if ids:
                error(
                    "AUD-06",
                    f"Membership {member.pk}: "
                    "all_branches=True with explicit assignments",
                )

            if member.branch_id is not None:
                error(
                    "AUD-06",
                    f"Membership {member.pk}: "
                    "all_branches=True with legacy branch",
                )

            continue

        expected_branch = (
            ids[0] if len(ids) == 1 else None
        )

        if member.branch_id != expected_branch:
            error(
                "AUD-06",
                f"Membership {member.pk}: "
                f"legacy branch={member.branch_id}; "
                f"expected={expected_branch}",
            )


# =====================================================
# AUD-07: Explicit unassigned scope
# =====================================================

def audit_unassigned():

    members = Membership.objects.exclude(
        role="OWNER"
    ).filter(
        all_branches=False,
        allowed_branches__isnull=True,
    ).distinct()

    count = members.count()

    print(f"Unassigned memberships: {count}")

    check_queryset(
        members.filter(branch__isnull=False),
        "AUD-07",
        "Unassigned member retains a legacy branch",
    )


# =====================================================
# AUD-08: Subscription and quota integrity
# =====================================================

def audit_subscriptions():

    for business in Business.objects.all().iterator():

        subscription = Subscription.objects.filter(
            business=business
        ).select_related("plan").first()

        if subscription is None:

            error(
                "AUD-08",
                f"Business {business.pk}: "
                "subscription missing",
            )

            continue

        plan = subscription.plan

        usage = {
            "branches": (
                Branch.objects.filter(
                    business=business,
                    is_active=True,
                ).count(),
                plan.max_branches,
            ),

            "counters": (
                Counter.objects.filter(
                    business=business,
                    is_active=True,
                ).count(),
                plan.max_counters,
            ),

            "members": (
                Membership.objects.filter(
                    business=business,
                    is_active=True,
                ).count(),
                plan.max_members,
            ),
        }

        for resource, (used, limit) in usage.items():

            if limit is not None and used > limit:
                warning(
                    "AUD-08",
                    f"Business {business.pk}: "
                    f"{resource} usage {used}/{limit}",
                )


# =====================================================
# AUD-09: Service and branch relationships
# =====================================================

def audit_offerings():

    check_queryset(
        BranchService.objects.exclude(
            branch__business_id=F(
                "service__business_id"
            )
        ),
        "AUD-09",
        "Cross-business branch offering",
    )


# =====================================================
# AUD-10: Counter ownership
# =====================================================

def audit_counters():

    check_queryset(
        Counter.objects.exclude(
            business_id=F("branch__business_id")
        ),
        "AUD-10",
        "Counter belongs to another business",
    )

    check_queryset(
        Counter.objects.filter(
            is_active=False,
            is_open=True,
        ),
        "AUD-10",
        "Inactive counter is open",
    )


# =====================================================
# AUD-11: Counter eligibility
# =====================================================

def audit_counter_mappings():

    check_queryset(
        CounterService.objects.exclude(
            counter__branch_id=F(
                "branch_service__branch_id"
            )
        ),
        "AUD-11",
        "Cross-branch counter eligibility mapping",
    )

    check_queryset(
        CounterService.objects.exclude(
            counter__business_id=F(
                "branch_service__service__business_id"
            )
        ),
        "AUD-11",
        "Cross-business counter eligibility mapping",
    )


# =====================================================
# AUD-12: Ticket tenant and branch integrity
# =====================================================

def audit_tickets():

    invalid = Ticket.objects.exclude(

        Q(
            business_id=F("branch__business_id")
        )

        & Q(
            business_id=F("service__business_id")
        )

        & Q(
            branch_id=F(
                "branch_service__branch_id"
            )
        )

        & Q(
            service_id=F(
                "branch_service__service_id"
            )
        )
    )

    check_queryset(
        invalid,
        "AUD-12",
        "Ticket tenant or offering mismatch",
    )

    check_queryset(
        Ticket.objects.filter(
            counter__isnull=False
        ).exclude(
            counter__branch_id=F("branch_id"),
            counter__business_id=F("business_id"),
        ),
        "AUD-12",
        "Ticket counter belongs to another branch/business",
    )


# =====================================================
# AUD-13: Active queue consistency
# =====================================================

def audit_active_tickets():

    check_queryset(
        Ticket.objects.filter(
            status__in=["CALLED", "SERVING"],
            counter__isnull=True,
        ),
        "AUD-13",
        "Called/serving ticket has no counter",
    )

    check_queryset(
        Ticket.objects.filter(
            status="WAITING",
            counter__isnull=False,
        ),
        "AUD-13",
        "Waiting ticket already has a counter",
    )

    occupied = Ticket.objects.filter(
        status__in=["CALLED", "SERVING"],
        counter__isnull=False,
    ).values(
        "counter_id"
    ).annotate(
        total=DBCount("id")
    ).filter(total__gt=1)

    for row in occupied:
        error(
            "AUD-13",
            f"Counter {row['counter_id']}: "
            "multiple active tickets",
        )

    duplicates = Ticket.objects.filter(
        status__in=[
            "WAITING",
            "CALLED",
            "SERVING",
        ]
    ).values(
        "branch_id",
        "queue_date",
        "browser_session_id",
    ).annotate(
        total=DBCount("id")
    ).filter(total__gt=1)

    for row in duplicates:
        error(
            "AUD-13",
            f"Branch {row['branch_id']}: "
            "duplicate active browser tickets",
        )


# =====================================================
# AUD-14: Ticket event consistency
# =====================================================

def audit_events():

    for ticket in Ticket.objects.iterator():

        events = list(
            TicketEvent.objects.filter(
                ticket_id=ticket.pk
            ).order_by(
                "created_at", "id"
            ).values_list(
                "from_status", "to_status"
            )
        )

        if not events:
            error(
                "AUD-14",
                f"Ticket {ticket.pk}: event history missing",
            )

            continue

        if events[0][1] != "WAITING":
            error(
                "AUD-14",
                f"Ticket {ticket.pk}: "
                "initial event is not WAITING",
            )

        if events[-1][1] != ticket.status:
            error(
                "AUD-14",
                f"Ticket {ticket.pk}: "
                "latest event does not match current status",
            )

        for previous, current in zip(
            events, events[1:]
        ):

            if previous[1] != current[0]:
                error(
                    "AUD-14",
                    f"Ticket {ticket.pk}: "
                    "broken event history chain",
                )

                break


# =====================================================
# AUD-15: Queue day numbering
# =====================================================

def audit_queue_days():

    for day in QueueDay.objects.iterator():

        tickets = Ticket.objects.filter(
            branch_service_id=day.branch_service_id,
            queue_date=day.local_date,
        )

        largest = tickets.aggregate(
            maximum=Max("number")
        )["maximum"] or 0

        if largest > day.last_number:
            error(
                "AUD-15",
                f"QueueDay {day.pk}: "
                f"last_number={day.last_number}; "
                f"largest ticket={largest}",
            )

        if day.status == "CLOSED":

            if day.closed_at is None:
                error(
                    "AUD-15",
                    f"QueueDay {day.pk}: "
                    "closed_at missing",
                )

            if tickets.filter(
                status__in=["WAITING", "CALLED"]
            ).exists():

                error(
                    "AUD-15",
                    f"QueueDay {day.pk}: "
                    "closed queue retains waiting/called tickets",
                )


# =====================================================
# EXECUTE AUDIT
# =====================================================

checks = [

    ("AUD-01", "SQLite integrity", audit_sqlite),

    ("AUD-02", "Business ownership", audit_owners),

    ("AUD-03", "System and custom roles", audit_roles),

    ("AUD-04", "Membership role integrity", audit_memberships),

    ("AUD-05", "Branch assignment isolation", audit_branch_assignments),

    ("AUD-06", "Legacy and modern scope", audit_scope_consistency),

    ("AUD-07", "Unassigned branch scope", audit_unassigned),

    ("AUD-08", "Subscriptions and quotas", audit_subscriptions),

    ("AUD-09", "Branch service relationships", audit_offerings),

    ("AUD-10", "Counter ownership", audit_counters),

    ("AUD-11", "Counter eligibility", audit_counter_mappings),

    ("AUD-12", "Ticket tenant isolation", audit_tickets),

    ("AUD-13", "Active queue consistency", audit_active_tickets),

    ("AUD-14", "Ticket event consistency", audit_events),

    ("AUD-15", "Queue day numbering", audit_queue_days),

]

for code, title, callback in checks:
    stage(code, title, callback)


# =====================================================
# DATABASE INVENTORY
# =====================================================

print("\n" + "=" * 65)
print("DATABASE INVENTORY")
print("=" * 65)

inventory = [
    ("Businesses", Business),
    ("Roles", BusinessRole),
    ("Memberships", Membership),
    ("Branch assignments", MembershipBranch),
    ("Branches", Branch),
    ("Services", Service),
    ("Branch offerings", BranchService),
    ("Counters", Counter),
    ("Counter mappings", CounterService),
    ("Subscriptions", Subscription),
    ("Tickets", Ticket),
    ("Ticket events", TicketEvent),
    ("Queue days", QueueDay),
]

for label, model in inventory:
    print(f"{label}: {model.objects.count()}")


print("\nMembership role distribution:")

for row in Membership.objects.values(
    "role"
).annotate(
    total=DBCount("id")
).order_by("role"):

    print(f"  {row['role']}: {row['total']}")


if not Business.objects.exists():

    warning(
        "INVENTORY",
        "Database has no businesses. "
        "Record-level RBAC checks are not substantive.",
    )


# =====================================================
# FINAL REPORT
# =====================================================

print("\n" + "=" * 65)
print("AUDIT SUMMARY")
print("=" * 65)

passed = sum(
    status == "PASS"
    for _, status in RESULTS
)

print(f"Checks passed: {passed}/{len(checks)}")
print(f"Checks failed: {len(checks) - passed}")
print(f"Integrity errors: {len(ERRORS)}")
print(f"Warnings: {len(WARNINGS)}")

if ERRORS:

    print("\nERROR DETAILS:")

    for item in ERRORS:
        print(f"  [ERROR] {item}")

if WARNINGS:

    print("\nWARNING DETAILS:")

    for item in WARNINGS:
        print(f"  [WARNING] {item}")


with connection.cursor() as cursor:

    cursor.execute("PRAGMA query_only")

    readonly = cursor.fetchone()[0] == 1

if not readonly:
    raise RuntimeError(
        "Read-only database protection was lost."
    )

print("\nDatabase read-only protection: VERIFIED")
print("Database records modified: NO")
print("Migrations modified: NO")

connection.close()

if ERRORS:

    print("\nRBAC_DATABASE_AUDIT: FAIL")

    sys.exit(1)

elif WARNINGS:

    print("\nRBAC_DATABASE_AUDIT: PASS_WITH_WARNINGS")

else:

    print("\nRBAC_DATABASE_AUDIT: PASS")

sys.exit(0)

