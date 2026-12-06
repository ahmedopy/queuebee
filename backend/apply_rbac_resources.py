
import ast
import shutil
import textwrap

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "businesses" / "views.py"

source = TARGET.read_text(encoding="utf-8-sig")


def find_node(name, class_name=None):

    tree = ast.parse(source)

    body = tree.body

    if class_name:

        classes = [
            node for node in body
            if isinstance(node, ast.ClassDef)
            and node.name == class_name
        ]

        if len(classes) != 1:
            raise RuntimeError(
                f"Expected one class: {class_name}"
            )

        body = classes[0].body

    matches = [
        node for node in body
        if isinstance(
            node,
            (ast.ClassDef, ast.FunctionDef),
        )
        and node.name == name
    ]

    if len(matches) != 1:
        raise RuntimeError(
            f"Unexpected source: {class_name}.{name}"
        )

    return matches[0]


def node_source(node):

    lines = source.splitlines(keepends=True)

    return "".join(
        lines[node.lineno - 1:node.end_lineno]
    )


def replace_node(node, new_code):

    global source

    lines = source.splitlines(keepends=True)

    lines[node.lineno - 1:node.end_lineno] = [
        new_code.rstrip() + "\n"
    ]

    source = "".join(lines)


def replace_once(text, old, new):

    count = text.count(old)

    if count != 1:
        raise RuntimeError(
            f"Expected exactly one occurrence: "
            f"{old!r}; found {count}"
        )

    return text.replace(old, new, 1)


def edit_method(class_name, method_name, transform):

    node = find_node(
        method_name,
        class_name,
    )

    old = node_source(node)

    new = transform(old)

    if old == new:
        raise RuntimeError(
            f"No changes made to "
            f"{class_name}.{method_name}"
        )

    replace_node(node, new)


def replace_method(class_name, method_name, code):

    node = find_node(
        method_name,
        class_name,
    )

    replacement = textwrap.indent(
        textwrap.dedent(code).strip(),
        "    ",
    )

    replace_node(node, replacement)


def replace_in_method(
    class_name,
    method_name,
    old,
    new,
):

    edit_method(
        class_name,
        method_name,
        lambda text: replace_once(
            text, old, new
        ),
    )


def set_policy(class_name, page, lookup=None):

    global source

    node = find_node(class_name)

    lines = source.splitlines(keepends=True)

    attributes = [
        f'    permission_page = "{page}"\n',
    ]

    if lookup:
        attributes.append(
            f'    lookup_kind = "{lookup}"\n'
        )

    attributes.append("\n")

    lines[node.lineno:node.lineno] = attributes

    source = "".join(lines)


# ======================================================
# 1. Add centralized authorization imports
# ======================================================

source = replace_once(
    source,
    (
        "from accounts.permissions import "
        "WorkspaceAccess, authorized_membership"
    ),
    """from accounts.permissions import (
    WorkspaceAccess,
    resolve_access,
    require_owner,
    require_branch,
    require_business_wide_scope,
    normalize_branch_id,
)
from django.db.models import F
from .resource_access import ResourceScopeMixin""",
)


# ======================================================
# 2. Remove outdated hardcoded permission helpers
# ======================================================

replace_node(
    find_node("can_manage"),
    "",
)

replace_node(
    find_node("BusinessScopeMixin"),
    "BusinessScopeMixin = ResourceScopeMixin",
)


# ======================================================
# 3. Attach page policies to resource endpoints
# ======================================================

policies = (
    ("SubscriptionDetail", "plan", None),
    ("ChangePlan", "plan", None),

    ("BranchListCreate", "branches", "branch"),
    ("BranchDetail", "branches", "branch"),

    ("ServiceListCreate", "services", None),
    ("ServiceDetail", "services", None),

    ("BranchServiceListCreate", "services", None),
    ("BranchServiceDetail", "services", None),

    ("CounterListCreate", "counters", "counter"),
    ("CounterDetail", "counters", None),

    ("CounterServiceListCreate", "services", None),
    ("CounterServiceDetail", "services", None),
)

for class_name, page, lookup in policies:

    set_policy(
        class_name,
        page,
        lookup,
    )


# ======================================================
# 4. Business creation and plan permissions
# ======================================================

def patch_business_create(text):

    start = text.index(
        "        if not Membership.objects.filter("
    )

    end = text.index(
        "        serializer =",
        start,
    )

    return (
        text[:start]
        + "        require_owner(resolve_access(request))\n"
        + text[end:]
    )


edit_method(
    "BusinessListCreate",
    "create",
    patch_business_create,
)

# Avoid exposing a business code through a malformed
# OWNER membership that does not match Business.owner.

replace_in_method(
    "BusinessListCreate",
    "list",
    "            b = member.business",
    (
        "            b = member.business\n"
        "            if (\n"
        "                member.role == Membership.Role.OWNER\n"
        "                and b.owner_id != request.user.pk\n"
        "            ):\n"
        "                continue"
    ),
)

# Plan reads follow plan.view.
# The mixin already checks that permission.

replace_in_method(
    "SubscriptionDetail",
    "get",
    "        can_manage(member, owner_only=True)\n",
    "",
)

# Subscription changes remain OWNER-only.

replace_in_method(
    "ChangePlan",
    "post",
    "can_manage(member, owner_only=True)",
    "require_owner(member)",
)


# ======================================================
# 5. Branch authorization
# ======================================================

replace_in_method(
    "BranchListCreate",
    "perform_create",
    "can_manage(member, owner_only=True)",
    "require_business_wide_scope(member)",
)

replace_in_method(
    "BranchDetail",
    "perform_update",
    "can_manage(member, owner_only=True)",
    "require_branch(member, branch.pk)",
)

replace_in_method(
    "BranchDetail",
    "perform_destroy",
    "can_manage(member, owner_only=True)",
    "require_branch(member, instance.pk)",
)


# ======================================================
# 6. Business-wide shared service catalog
# ======================================================

replace_method(
    "ServiceListCreate",
    "get_queryset",
    """
    def get_queryset(self):
        business, access = self.workspace()
        qs = Service.objects.filter(
            business=business,
        ).order_by("id")
        return self.restrict_catalog(qs, access)
    """,
)

replace_method(
    "ServiceDetail",
    "get_queryset",
    """
    def get_queryset(self):
        business, access = self.workspace()
        qs = Service.objects.filter(
            business=business,
        )
        return self.restrict_catalog(qs, access)
    """,
)

for class_name, method_name in (
    ("ServiceListCreate", "perform_create"),
    ("ServiceDetail", "perform_update"),
    ("ServiceDetail", "perform_destroy"),
):

    replace_in_method(
        class_name,
        method_name,
        "can_manage(member, global_resource=True)",
        "require_business_wide_scope(member)",
    )


# ======================================================
# 7. Branch service offerings
# ======================================================

for class_name in (
    "BranchServiceListCreate",
    "BranchServiceDetail",
):

    replace_in_method(
        class_name,
        "get_queryset",
        "BranchService.objects.filter(branch__business=business)",
        (
            "BranchService.objects.filter("
            "branch__business=business, "
            "service__business=business)"
        ),
    )

for class_name, method_name, branch_expression in (
    (
        "BranchServiceListCreate",
        "perform_create",
        "branch.id",
    ),
    (
        "BranchServiceDetail",
        "perform_update",
        "serializer.instance.branch_id",
    ),
    (
        "BranchServiceDetail",
        "perform_destroy",
        "instance.branch_id",
    ),
):

    replace_in_method(
        class_name,
        method_name,
        f"can_manage(member, branch_id={branch_expression})",
        f"require_branch(member, {branch_expression})",
    )


# ======================================================
# 8. Counter authorization
# ======================================================

replace_method(
    "CounterListCreate",
    "get_queryset",
    """
    def get_queryset(self):
        business, access = self.workspace()

        qs = Counter.objects.filter(
            business=business,
        ).order_by("branch_id", "number")

        qs = self.restrict_branch(
            qs, access, "branch_id"
        )

        branch_id = self.request.query_params.get(
            "branch"
        )

        if branch_id is not None:
            qs = qs.filter(
                branch_id=normalize_branch_id(branch_id)
            )

        return qs
    """,
)

replace_in_method(
    "CounterListCreate",
    "perform_create",
    "can_manage(member, branch_id=branch.id)",
    "require_branch(member, branch.id)",
)


def patch_counter_update(text):

    start = text.index(
        "        # Preserve existing role and branch permissions."
    )

    end = text.index(
        "        with transaction.atomic():",
        start,
    )

    return (
        text[:start]
        + "        require_branch(member, counter.branch_id)\n\n"
        + text[end:]
    )


edit_method(
    "CounterDetail",
    "perform_update",
    patch_counter_update,
)

replace_in_method(
    "CounterDetail",
    "perform_destroy",
    "can_manage(member, branch_id=instance.branch_id)",
    "require_branch(member, instance.branch_id)",
)


# ======================================================
# 9. Counter eligibility mappings
# ======================================================

for class_name in (
    "CounterServiceListCreate",
    "CounterServiceDetail",
):

    replace_in_method(
        class_name,
        "get_queryset",
        "CounterService.objects.filter(counter__business=business)",
        (
            "CounterService.objects.filter("
            "counter__business=business, "
            "branch_service__branch__business=business, "
            "branch_service__service__business=business, "
            "branch_service__branch_id=F('counter__branch_id'))"
        ),
    )

for class_name, method_name, branch_expression in (
    (
        "CounterServiceListCreate",
        "perform_create",
        "counter.branch_id",
    ),
    (
        "CounterServiceDetail",
        "perform_update",
        "serializer.instance.counter.branch_id",
    ),
    (
        "CounterServiceDetail",
        "perform_destroy",
        "instance.counter.branch_id",
    ),
):

    replace_in_method(
        class_name,
        method_name,
        f"can_manage(member, branch_id={branch_expression})",
        f"require_branch(member, {branch_expression})",
    )


# ======================================================
# 10. Validate and save patched source
# ======================================================

if "can_manage(" in source:
    raise RuntimeError(
        "Unmigrated can_manage() call remains."
    )

if "authorized_membership(" in source:
    raise RuntimeError(
        "Unmigrated authorized_membership() call remains."
    )

compile(
    source,
    str(TARGET),
    "exec",
)

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

backup = TARGET.with_name(
    f"views.py.pre_rbac_{stamp}.bak"
)

shutil.copy2(
    TARGET,
    backup,
)

temporary = TARGET.with_name(
    "views.py.rbac.tmp"
)

temporary.write_text(
    source,
    encoding="utf-8",
)

temporary.replace(TARGET)

print(f"Original backup: {backup}")
print(f"Updated file: {TARGET}")
print("RBAC_RESOURCE_PATCH: SUCCESS")
