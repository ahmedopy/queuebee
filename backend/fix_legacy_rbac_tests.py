
import ast
from pathlib import Path
from datetime import datetime
import shutil


ROOT = Path(__file__).resolve().parent

API_FILE = ROOT / "qa_tests" / "test_api.py"

SECURITY_FILE = (
    ROOT
    / "production_readiness_tests"
    / "test_access_security.py"
)


def replace_once(source, old, new):

    count = source.count(old)

    if count != 1:
        raise RuntimeError(
            f"Expected one matching source block, "
            f"found {count}:\n{old[:200]}"
        )

    return source.replace(old, new, 1)


def replace_method(
    source,
    class_name,
    method_name,
    replacement,
):

    tree = ast.parse(source)

    classes = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == class_name
    ]

    if len(classes) != 1:
        raise RuntimeError(
            f"Class not found: {class_name}"
        )

    methods = [
        node
        for node in classes[0].body
        if isinstance(node, ast.FunctionDef)
        and node.name == method_name
    ]

    if len(methods) != 1:
        raise RuntimeError(
            f"Method not found: "
            f"{class_name}.{method_name}"
        )

    method = methods[0]

    lines = source.splitlines(keepends=True)

    lines[
        method.lineno - 1:method.end_lineno
    ] = [
        replacement.rstrip() + "\n"
    ]

    return "".join(lines)


def count_tests(source):

    return sum(
        isinstance(node, ast.FunctionDef)
        and node.name.startswith("test_")
        for node in ast.walk(ast.parse(source))
    )


# =====================================================
# FILE 01: qa_tests/test_api.py
# =====================================================

original_api = API_FILE.read_text(
    encoding="utf-8-sig"
)

api_source = original_api


# -----------------------------------------------------
# 1. Import RBAC models.
# -----------------------------------------------------

api_source = replace_once(
    api_source,

    "from accounts.models import Membership\n",

    """from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions
""",
)


# -----------------------------------------------------
# 2. Seed system roles and valid owner memberships.
# -----------------------------------------------------

api_source = replace_once(
    api_source,

    """        Membership.objects.create(user=cls.owner, business=cls.business, role="OWNER")
        Membership.objects.create(user=cls.owner_two, business=cls.business_two, role="OWNER")""",

    """        # Seed the authoritative v9 system roles.
        for business in (cls.business, cls.business_two):

            for code, name in (
                ("MANAGER", "Manager"),
                ("STAFF", "Staff"),
            ):

                BusinessRole.objects.get_or_create(
                    business=business,
                    code=code,
                    defaults={
                        "name": name,
                        "is_system": True,
                        "permissions": default_permissions(code),
                    },
                )

        Membership.objects.create(
            user=cls.owner,
            business=cls.business,
            role="OWNER",
            all_branches=True,
        )

        Membership.objects.create(
            user=cls.owner_two,
            business=cls.business_two,
            role="OWNER",
            all_branches=True,
        )""",
)


# -----------------------------------------------------
# 3. Configure Manager and Staff fixtures.
# -----------------------------------------------------

api_source = replace_once(
    api_source,

    """        Membership.objects.create(user=cls.staff, business=cls.business, role="STAFF", branch=cls.branch)
        Membership.objects.create(user=cls.manager, business=cls.business, role="MANAGER", branch=cls.branch)""",

    """        # Configure actual roles and explicit branch scope.
        for user, code in (
            (cls.staff, "STAFF"),
            (cls.manager, "MANAGER"),
        ):

            role_config = BusinessRole.objects.get(
                business=cls.business,
                code=code,
            )

            member = Membership.objects.create(
                user=user,
                business=cls.business,
                role=code,
                role_config=role_config,
                branch=cls.branch,
                all_branches=False,
            )

            MembershipBranch.objects.create(
                membership=member,
                branch=cls.branch,
            )""",
)


# -----------------------------------------------------
# 4. Replace outdated Staff counter permission test.
# -----------------------------------------------------

api_source = replace_method(
    api_source,

    "BusinessesTests",

    "test_30_staff_may_only_toggle_assigned_counter",

    '''
    def test_30_staff_counter_edit_respects_assigned_scope(self):

        self.as_staff()

        # Staff can close an assigned counter.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter.pk}/",
                {"is_open": False},
            ),
            200,
        )

        self.counter.refresh_from_db()
        self.assertFalse(self.counter.is_open)

        # counters.edit permits configuration changes.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter.pk}/",
                {"label": "Updated Desk"},
            ),
            200,
        )

        self.counter.refresh_from_db()

        self.assertEqual(
            self.counter.label,
            "Updated Desk",
        )

        # Another branch's counter cannot be operated.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter_other.pk}/",
                {"is_open": False},
            ),
            (403, 404),
        )

        # Another branch's configuration is protected.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter_other.pk}/",
                {"label": "Unauthorized"},
            ),
            (403, 404),
        )

        self.counter_other.refresh_from_db()

        self.assertTrue(
            self.counter_other.is_open
        )

        self.assertEqual(
            self.counter_other.label,
            "Desk 1",
        )

        # Another tenant's counter is protected.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.foreign_counter.pk}/",
                {"label": "Unauthorized"},
            ),
            (403, 404),
        )

        self.foreign_counter.refresh_from_db()

        self.assertEqual(
            self.foreign_counter.label,
            "Desk 1",
        )
'''.lstrip("\n"),
)


# =====================================================
# FILE 02:
# production_readiness_tests/test_access_security.py
# =====================================================

original_security = SECURITY_FILE.read_text(
    encoding="utf-8-sig"
)

security_source = original_security


# -----------------------------------------------------
# 5. Import authoritative role model.
# -----------------------------------------------------

security_source = replace_once(
    security_source,

    "from accounts.models import Membership\n",

    """from accounts.models import (
    BusinessRole,
    Membership,
)

from accounts.rbac_defaults import default_permissions
""",
)


# -----------------------------------------------------
# 6. Replace Manager demotion security test.
# -----------------------------------------------------

security_source = replace_method(
    security_source,

    "AccessSecurityTests",

    "test_R03_demoted_manager_cannot_submit_stale_service_form",

    '''
    def test_R03_demoted_manager_cannot_submit_stale_service_form(self):

        member = Membership.objects.get(
            user=self.manager,
            business=self.business,
        )

        member_path = f"memberships/{member.pk}/"

        service_path = f"services/{self.service.pk}/"

        staff_role = BusinessRole.objects.get(
            business=self.business,
            code="STAFF",
        )

        # 1. Explicitly grant business-wide scope.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": True,
                    "branch_ids": [],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertTrue(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        self.assertFalse(
            member.allowed_branches.exists()
        )

        manager = self.fresh_client(
            user=self.manager,
            business=self.business,
        )

        # 2. Manager initially has service edit access.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Before demotion"},
                client=manager,
            ),
            200,
        )

        self.service.refresh_from_db()

        self.assertEqual(
            self.service.name,
            "Before demotion",
        )

        # 3. Demote Manager without creating a new session.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {"role": "STAFF"},
            ),
            200,
        )

        member.refresh_from_db()

        self.assertEqual(
            member.role,
            Membership.Role.STAFF,
        )

        self.assertEqual(
            member.role_config_id,
            staff_role.pk,
        )

        # Role change preserves the existing scope.

        self.assertTrue(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        # 4. Existing Manager session immediately loses
        # service editing privileges.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Unauthorized"},
                client=manager,
            ),
            403,
        )

        # Default STAFF has no services.view permission.

        self.expect(
            self.api(
                "GET",
                service_path,
                client=manager,
            ),
            403,
        )

        # 5. Remove all branch assignments.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": False,
                    "branch_ids": [],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertFalse(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        self.assertFalse(
            member.allowed_branches.exists()
        )

        # 6. Delegate read-only services permission.

        permissions = default_permissions("STAFF")

        permissions["services"]["view"] = True

        permissions["services"]["edit"] = False

        permissions["services"]["delete"] = False

        self.expect(
            self.api(
                "PATCH",
                f"roles/{staff_role.pk}/",
                {"permissions": permissions},
            ),
            200,
        )

        # Page permission must not bypass empty scope.

        rows = self.rows(
            self.expect(
                self.api(
                    "GET",
                    "services/",
                    client=manager,
                ),
                200,
            )
        )

        self.assertEqual(
            rows,
            [],
        )

        # 7. Assign the demoted member to North.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": False,
                    "branch_ids": [
                        self.branch.pk
                    ],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertFalse(
            member.all_branches
        )

        self.assertEqual(
            member.branch_id,
            self.branch.pk,
        )

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk",
                    flat=True,
                )
            ),
            {
                self.branch.pk
            },
        )

        # 8. Existing session now has service read access.

        self.expect(
            self.api(
                "GET",
                service_path,
                client=manager,
            ),
            200,
        )

        # View permission does not imply Edit permission.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Unauthorized"},
                client=manager,
            ),
            403,
        )

        # 9. Unauthorized attempts must not mutate data.

        self.service.refresh_from_db()

        self.assertEqual(
            self.service.name,
            "Before demotion",
        )
'''.lstrip("\n"),
)


# =====================================================
# 7. Validate both complete replacement files.
# =====================================================

compile(
    api_source,
    str(API_FILE),
    "exec",
)

compile(
    security_source,
    str(SECURITY_FILE),
    "exec",
)

if count_tests(original_api) != count_tests(api_source):

    raise RuntimeError(
        "API test count unexpectedly changed."
    )

if (
    count_tests(original_security)
    != count_tests(security_source)
):

    raise RuntimeError(
        "Security test count unexpectedly changed."
    )


# =====================================================
# 8. Create complete fixed files.
# =====================================================

OUTPUT = ROOT / "rbac_phase09_fixed"

replacements = [
    (
        API_FILE,
        original_api,
        api_source,
    ),
    (
        SECURITY_FILE,
        original_security,
        security_source,
    ),
]

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

for target, original, fixed in replacements:

    relative = target.relative_to(ROOT)

    output_file = OUTPUT / relative

    output_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file.write_text(
        fixed,
        encoding="utf-8",
    )

    backup = target.with_name(
        f"{target.name}.pre_rbac_{stamp}.bak"
    )

    shutil.copy2(
        target,
        backup,
    )

    print(
        f"\nFixed file: {output_file}"
    )

    print(
        f"Original backup: {backup}"
    )

    print(
        f"Tests preserved: "
        f"{count_tests(original)}"
    )


print("\n" + "=" * 60)

print("RBAC_LEGACY_FILES_GENERATED: SUCCESS")

print("=" * 60)

print("\nBoth complete replacement files are ready.")

print("Original source files have not been overwritten.")

print("Database and migrations remain unchanged.")
