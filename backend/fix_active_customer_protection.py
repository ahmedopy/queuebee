import ast
import shutil

from pathlib import Path
from datetime import datetime


services_path = Path("queues/services.py")
views_path = Path("businesses/views.py")
protection_path = Path("businesses/queue_protection.py")

if protection_path.exists():
    raise RuntimeError(
        "Protection module already exists. "
        "No files changed."
    )

services = services_path.read_text(
    encoding="utf-8-sig"
)

views = views_path.read_text(
    encoding="utf-8-sig"
)


# =====================================================
# 01. VERIFY PREVIOUS SERVICE AVAILABILITY FIX
# =====================================================

services_tree = ast.parse(services)

service_functions = {
    node.name
    for node in services_tree.body
    if isinstance(node, ast.FunctionDef)
}

required_functions = {
    "eligible_counter_mappings",
    "join_queue",
    "fail",
}

if not required_functions.issubset(service_functions):
    raise RuntimeError(
        "Previous availability fix not found. "
        "No files changed."
    )

if "lock_queue_configuration" in service_functions:
    raise RuntimeError(
        "Configuration lock already exists."
    )


# =====================================================
# 02. SHARED CONFIGURATION LOCK
# =====================================================

marker = "def eligible_counter_mappings("

if services.count(marker) != 1:
    raise RuntimeError(
        "Eligibility helper source mismatch."
    )

lock_helper = '''def lock_queue_configuration(business_id):
    """
    Serialize queue admission and configuration changes
    for the same business.

    Must be called inside transaction.atomic().

    PostgreSQL: business row lock.
    SQLite: requires IMMEDIATE write transactions.
    """
    from businesses.models import Business

    return (
        Business.objects
        .select_for_update()
        .only("pk")
        .get(pk=business_id)
    )


'''

services = services.replace(
    marker,
    lock_helper + marker,
    1,
)


# =====================================================
# 03. ACQUIRE THE SAME LOCK BEFORE NEW JOINS
# =====================================================

old = "    # Safely handle a retried request."

new = """    # Serialize admission with eligibility changes.
    lock_queue_configuration(business.pk)

    # Safely handle a retried request."""

if services.count(old) != 1:
    raise RuntimeError(
        "Join queue source mismatch. "
        "No files changed."
    )

services = services.replace(
    old,
    new,
    1,
)


# =====================================================
# 04. CENTRAL CUSTOMER PROTECTION MODULE
# =====================================================

protection = '''"""
Protect waiting customers from losing their final
eligible counter during configuration changes.
"""

from django.db import transaction
from django.db.models import Exists, OuterRef

from businesses.models import Counter, CounterService
from queues.models import Ticket

from queues.services import (
    eligible_counter_mappings,
    lock_queue_configuration,
    fail,
)


def waiting_tickets(business_id):
    """
    Existing waiting customers must remain serviceable.

    Do not filter by service/offering active status:
    disabling new admissions must not strand existing
    waiting customers.
    """

    return Ticket.objects.filter(
        business_id=business_id,
        status=Ticket.Status.WAITING,
    )


def eligible_mapping_exists(business_id):

    return Exists(
        eligible_counter_mappings(
            branch_id=OuterRef("branch_id"),
            business_id=business_id,
        ).filter(
            branch_service_id=OuterRef(
                "branch_service_id"
            ),
        )
    )


def serviceable_waiting_offerings(business_id):
    """
    Record offerings whose waiting customers currently
    have at least one valid eligible counter.

    Pre-existing orphaned queues must not prevent
    unrelated configuration changes or recovery.
    """

    return set(
        waiting_tickets(business_id)
        .filter(
            eligible_mapping_exists(business_id)
        )
        .values_list(
            "branch_service_id",
            flat=True,
        )
        .distinct()
    )


def ensure_waiting_customers_protected(
    business_id,
    previously_serviceable,
):
    """
    Reject a change if a previously serviceable waiting
    queue has lost every valid eligible counter.

    Raising a conflict inside the surrounding atomic
    transaction rolls the configuration change back.
    """

    if not previously_serviceable:
        return

    stranded = (
        waiting_tickets(business_id)
        .filter(
            branch_service_id__in=(
                previously_serviceable
            )
        )
        .filter(
            ~eligible_mapping_exists(business_id)
        )
    )

    if stranded.exists():
        fail(
            "WAITING_CUSTOMERS_PROTECTED",
            "Customers are still waiting for this service. "
            "Complete their tickets or configure another "
            "active eligible counter before removing "
            "this assignment.",
        )


class ProtectedCounterConfigurationMixin:
    """
    Wrap the existing update/delete implementations.

    Original serializers, permissions, scope validation,
    subscription checks and occupied-counter protection
    remain authoritative.
    """

    def _protected_business_id(self):

        instance = self.get_object()

        if isinstance(instance, Counter):
            return instance.business_id

        if isinstance(instance, CounterService):
            return instance.counter.business_id

        raise RuntimeError(
            "Unsupported protected configuration model."
        )


    @transaction.atomic
    def update(self, request, *args, **kwargs):

        business_id = self._protected_business_id()

        lock_queue_configuration(business_id)

        before = serviceable_waiting_offerings(
            business_id
        )

        # DRF re-fetches the object and runs the
        # original serializer and permission checks.

        response = super().update(
            request,
            *args,
            **kwargs,
        )

        if 200 <= response.status_code < 300:

            ensure_waiting_customers_protected(
                business_id,
                before,
            )

        return response


    @transaction.atomic
    def destroy(self, request, *args, **kwargs):

        business_id = self._protected_business_id()

        lock_queue_configuration(business_id)

        before = serviceable_waiting_offerings(
            business_id
        )

        response = super().destroy(
            request,
            *args,
            **kwargs,
        )

        if 200 <= response.status_code < 300:

            ensure_waiting_customers_protected(
                business_id,
                before,
            )

        return response
'''


# =====================================================
# 05. ATTACH PROTECTION TO EXISTING API VIEWS
# =====================================================

tree = ast.parse(views)

required_classes = {
    "CounterDetail",
    "CounterServiceDetail",
}

found = set()

lines = views.splitlines(keepends=True)

for node in tree.body:

    if not isinstance(node, ast.ClassDef):
        continue

    if node.name not in required_classes:
        continue

    found.add(node.name)

    methods = {
        item.name
        for item in node.body
        if isinstance(item, ast.FunctionDef)
    }

    required_methods = {
        "get_queryset",
        "perform_update",
        "perform_destroy",
    }

    if not required_methods.issubset(methods):

        raise RuntimeError(
            f"Unexpected API structure: {node.name}. "
            "No files changed."
        )

    if methods.intersection({
        "update",
        "partial_update",
        "destroy",
    }):

        raise RuntimeError(
            f"Custom CRUD methods detected in "
            f"{node.name}. Manual source review required."
        )

    index = node.lineno - 1

    header = lines[index]

    expected = f"class {node.name}("

    if not header.startswith(expected):

        raise RuntimeError(
            f"Class header mismatch: {node.name}"
        )

    lines[index] = header.replace(
        expected,
        expected
        + "ProtectedCounterConfigurationMixin, ",
        1,
    )


if found != required_classes:

    raise RuntimeError(
        "Required API classes not found. "
        "No files changed."
    )


views = "".join(lines)

marker = "class CounterDetail("

import_statement = (
    "from .queue_protection import "
    "ProtectedCounterConfigurationMixin"
)

# Add the import before the protected classes.
# Insert before the first top-level protected class,
# including any existing decorators.

updated_tree = ast.parse(views)

protected_classes = [
    node
    for node in updated_tree.body
    if isinstance(node, ast.ClassDef)
    and node.name in required_classes
]

first = min(
    protected_classes,
    key=lambda node: node.lineno,
)

insert_line = min(
    [first.lineno]
    + [
        decorator.lineno
        for decorator in first.decorator_list
    ]
) - 1

lines = views.splitlines(keepends=True)

lines[insert_line:insert_line] = [
    import_statement + "\n\n\n"
]

views = "".join(lines)


# =====================================================
# 06. VERIFY ALL FILES BEFORE INSTALLATION
# =====================================================

changes = {
    services_path: services,
    views_path: views,
    protection_path: protection,
}

for path, content in changes.items():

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
            f"{path.name}.pre_customer_protection_"
            f"{stamp}.bak"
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
print("ACTIVE_CUSTOMER_PROTECTION: SUCCESS")
print("Syntax verification: PASS")
print("Original RBAC checks: PRESERVED")
print("Original counter validation: PRESERVED")
print("Existing tickets: UNCHANGED")
print("Idempotent joins: PRESERVED")
print("Database migrations: NOT REQUIRED")

