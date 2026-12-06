import ast
import shutil

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent

VIEWS = ROOT / "queues" / "views.py"
SERVICES = ROOT / "queues" / "services.py"

original_views = VIEWS.read_text(encoding="utf-8-sig")
original_services = SERVICES.read_text(encoding="utf-8-sig")

source = original_views


def once(text, old, new):

    if text.count(old) != 1:
        raise RuntimeError(
            f"Expected exactly one occurrence: {old!r}"
        )

    return text.replace(old, new, 1)


def between(text, start, end, replacement):

    if text.count(start) != 1:
        raise RuntimeError(
            f"Unexpected start marker: {start!r}"
        )

    a = text.index(start)
    b = text.index(end, a)

    return text[:a] + replacement + text[b:]


def find_node(name, class_name=None):

    body = ast.parse(source).body

    if class_name:

        matches = [
            n for n in body
            if isinstance(n, ast.ClassDef)
            and n.name == class_name
        ]

        if len(matches) != 1:
            raise RuntimeError(
                f"Class not found: {class_name}"
            )

        body = matches[0].body

    matches = [
        n for n in body
        if isinstance(n, ast.FunctionDef)
        and n.name == name
    ]

    if len(matches) != 1:
        raise RuntimeError(
            f"Function not found: {class_name}.{name}"
        )

    return matches[0]


def replace_node(node, replacement):

    global source

    lines = source.splitlines(keepends=True)

    lines[node.lineno - 1:node.end_lineno] = [
        replacement.rstrip() + "\n"
    ]

    source = "".join(lines)


def edit(class_name, method, transform):

    node = find_node(method, class_name)

    old = "".join(
        source.splitlines(keepends=True)[
            node.lineno - 1:node.end_lineno
        ]
    )

    new = transform(old)

    if new == old:
        raise RuntimeError(
            f"No changes: {class_name}.{method}"
        )

    replace_node(node, new)


def change(class_name, method, old, new):

    edit(
        class_name,
        method,
        lambda text: once(text, old, new),
    )


# ======================================================
# 1. New centralized imports
# ======================================================

source = once(
    source,
    (
        "from accounts.models import Membership\n"
        "from accounts.permissions import "
        "WorkspaceAccess, authorized_membership"
    ),
    """from accounts.permissions import (
    WorkspaceAccess,
    RBACDenied,
    require_queue_day_control,
)
from .rbac_access import (
    PrivateQueueMixin,
    get_queue_scope,
    require_target_branch,
    scoped_ticket_queryset,
    scoped_day_queryset,
)""",
)

source = once(
    source,
    "from .serializers import JoinSerializer, TicketSerializer",
    """from .serializers import (
    JoinSerializer,
    TicketSerializer,
    WorkspaceTicketSerializer,
)""",
)

# Remove the original single-branch helper.
replace_node(
    find_node("get_queue_scope"),
    "",
)


# ======================================================
# 2. Attach session authentication to private views
# ======================================================

private_classes = {
    "QueueSummary": "APIView",
    "TicketList": "ListAPIView",
    "CounterAction": "APIView",
    "TicketAction": "APIView",
    "QueueDayListCreate": "GenericAPIView",
    "QueueDayClose": "GenericAPIView",
    "ReportsOverview": "GenericAPIView",
}

for class_name, base in private_classes.items():

    source = once(
        source,
        f"class {class_name}({base}):",
        f"class {class_name}(PrivateQueueMixin, {base}):",
    )


# ======================================================
# 3. Queue summary
# ======================================================

change(
    "QueueSummary",
    "get",
    "business_id, branch_id = get_queue_scope(request)",
    (
        "access, branch_id = get_queue_scope(request)\n"
        "        business_id = access.business_id"
    ),
)

change(
    "QueueSummary",
    "get",
    "qs = Ticket.objects.filter(",
    "qs = scoped_ticket_queryset(access, branch_id).filter(",
)


# ======================================================
# 4. Ticket list and date filter compatibility
# ======================================================

source = once(
    source,
    "serializer_class = TicketSerializer",
    "serializer_class = WorkspaceTicketSerializer",
)

change(
    "TicketList",
    "get_queryset",
    (
        "business_id, branch_id = "
        "get_queue_scope(self.request)"
    ),
    (
        "access, branch_id = get_queue_scope(self.request)\n"
        "        business_id = access.business_id"
    ),
)

change(
    "TicketList",
    "get_queryset",
    (
        "Ticket.objects\n"
        "            .filter(business_id=business_id)"
    ),
    (
        "scoped_ticket_queryset(access, branch_id)\n"
        "            .filter(business_id=business_id)"
    ),
)

def patch_date_filter(text):

    return between(
        text,
        "        # Date filter with input validation",
        "        # Service filter with input validation",
        """        # Support both the original date filter and
        # the v9 frontend's local_date parameter.
        raw_date = params.get("date")
        local_date = params.get("local_date")

        if raw_date and local_date and raw_date != local_date:
            raise ValidationError({
                "date": "Conflicting date filters."
            })

        selected_date = raw_date or local_date

        if selected_date:
            validated_date = drf_serializers.DateField().run_validation(
                selected_date
            )
            qs = qs.filter(queue_date=validated_date)

""",
    )


edit(
    "TicketList",
    "get_queryset",
    patch_date_filter,
)


# ======================================================
# 5. Counter operations
# ======================================================

def patch_counter_action(text):

    text = between(
        text,
        "        with transaction.atomic():",
        '            if action == "call-next":',
        """        if action not in ("call-next", "open", "close"):
            raise NotFound("Unknown counter action.")

        with transaction.atomic():

            page = (
                "queue"
                if action == "call-next"
                else "counters"
            )

            access, branch_id = get_queue_scope(
                request,
                page=page,
                action="edit",
            )

            counter = get_object_or_404(
                Counter.objects.select_for_update().select_related(
                    "branch"
                ),
                pk=counter_id,
                business_id=access.business_id,
                branch__business_id=access.business_id,
            )

            require_target_branch(
                access,
                branch_id,
                counter.branch_id,
            )

""",
    )

    return once(
        text,
        "TicketSerializer(ticket).data",
        "WorkspaceTicketSerializer(ticket).data",
    )


edit(
    "CounterAction",
    "post",
    patch_counter_action,
)


# ======================================================
# 6. Ticket state transitions
# ======================================================

def patch_ticket_action(text):

    text = between(
        text,
        "        ticket = get_object_or_404(",
        "        actions = {",
        """        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        ticket = get_object_or_404(
            Ticket.objects.select_for_update(),
            pk=ticket_id,
            business_id=access.business_id,
        )

        require_target_branch(
            access,
            branch_id,
            ticket.branch_id,
        )

        if not scoped_ticket_queryset(
            access, branch_id
        ).filter(pk=ticket.pk).exists():

            raise RBACDenied(
                "Invalid ticket resource scope.",
                code="TENANT_FORBIDDEN",
            )

""",
    )

    text = once(
        text,
        "    def post(self, request, ticket_id, action):",
        (
            "    @transaction.atomic\n"
            "    def post(self, request, ticket_id, action):"
        ),
    )

    return once(
        text,
        "TicketSerializer(updated).data",
        "WorkspaceTicketSerializer(updated).data",
    )


edit(
    "TicketAction",
    "post",
    patch_ticket_action,
)


# ======================================================
# 7. QueueDay list
# ======================================================

change(
    "QueueDayListCreate",
    "get",
    "business_id, branch_id = get_queue_scope(request)",
    (
        "access, branch_id = get_queue_scope(request)\n"
        "        business_id = access.business_id"
    ),
)

change(
    "QueueDayListCreate",
    "get",
    "qs = QueueDay.objects.filter(",
    "qs = scoped_day_queryset(access, branch_id).filter(",
)


# ======================================================
# 8. QueueDay creation
# ======================================================

def patch_day_create(text):

    text = between(
        text,
        "        business_id, branch_id = get_queue_scope(request)",
        "        try:",
        """        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        require_queue_day_control(access)

        business_id = access.business_id

""",
    )

    text = once(
        text,
        "            branch__business_id=business_id,",
        (
            "            branch__business_id=business_id,\n"
            "            service__business_id=business_id,"
        ),
    )

    return between(
        text,
        "        if (\n            branch_id is not None",
        "        today = today_dhaka()",
        """        require_target_branch(
            access,
            branch_id,
            offering.branch_id,
        )

""",
    )


edit(
    "QueueDayListCreate",
    "post",
    patch_day_create,
)


# ======================================================
# 9. QueueDay close
# ======================================================

def patch_day_close(text):

    text = between(
        text,
        "        business_id, branch_id = get_queue_scope(request)",
        "        day = get_object_or_404(",
        """        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        require_queue_day_control(access)

        business_id = access.business_id

""",
    )

    text = once(
        text,
        "            branch_service__branch__business_id=business_id,",
        (
            "            branch_service__branch__business_id=business_id,\n"
            "            branch_service__service__business_id=business_id,"
        ),
    )

    text = between(
        text,
        "        if (\n            branch_id is not None",
        "        # Lock offering first",
        """        require_target_branch(
            access,
            branch_id,
            day.branch_service.branch_id,
        )

""",
    )

    # Keep the existing lock order and expiration logic,
    # but also validate the ticket's tenant relationships.
    return once(
        text,
        "                branch_service_id=day.branch_service_id,",
        (
            "                business_id=business_id,\n"
            "                branch_id=day.branch_service.branch_id,\n"
            "                service_id=day.branch_service.service_id,\n"
            "                branch_service_id=day.branch_service_id,"
        ),
    )


edit(
    "QueueDayClose",
    "post",
    patch_day_close,
)


# ======================================================
# 10. Reports authorization
# ======================================================

def patch_reports(text):

    text = between(
        text,
        "        business_id, branch_id = get_queue_scope(request)",
        "        raw_date =",
        """        access, branch_id = get_queue_scope(
            request,
            page="reports",
            action="view",
        )

        business_id = access.business_id

""",
    )

    return once(
        text,
        "tickets = Ticket.objects.filter(",
        "tickets = scoped_ticket_queryset(access, branch_id).filter(",
    )


edit(
    "ReportsOverview",
    "get",
    patch_reports,
)


# ======================================================
# 11. Validate related tenant records in Call Next
# ======================================================

services = once(
    original_services,
    "from django.db.models import Q\n",
    "from django.db.models import F, Q\n",
)

services = once(
    services,
    "        branch_service__branch_id=counter.branch_id,",
    (
        "        branch_service__branch_id=counter.branch_id,\n"
        "        branch_service__service__business_id=counter.business_id,"
    ),
)

services = once(
    services,
    "            branch_service_id__in=eligible_services,",
    (
        "            branch_service_id__in=eligible_services,\n"
        "            service__business_id=counter.business_id,\n"
        "            service_id=F('branch_service__service_id'),"
    ),
)


# ======================================================
# 12. Verify public classes were not changed
# ======================================================

def public_nodes(text):

    return {
        n.name: ast.dump(n)
        for n in ast.parse(text).body
        if isinstance(n, ast.ClassDef)
        and n.name.startswith("Public")
    }


if public_nodes(source) != public_nodes(original_views):

    raise RuntimeError(
        "Public queue code unexpectedly changed."
    )

if "authorized_membership(" in source:

    raise RuntimeError(
        "Legacy authorization remains."
    )

compile(source, str(VIEWS), "exec")
compile(services, str(SERVICES), "exec")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

# All source transformations and syntax checks completed
# before either original source file is overwritten.

for target, content in (
    (VIEWS, source),
    (SERVICES, services),
):

    backup = target.with_name(
        f"{target.name}.pre_rbac_{stamp}.bak"
    )

    shutil.copy2(target, backup)

    print(f"Backup: {backup}")

    temporary = target.with_name(
        f"{target.name}.rbac.tmp"
    )

    temporary.write_text(
        content,
        encoding="utf-8",
    )

    temporary.replace(target)

    print(f"Updated: {target}")

print("RBAC_QUEUE_PATCH: SUCCESS")