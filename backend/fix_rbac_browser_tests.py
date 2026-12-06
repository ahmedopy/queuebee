
import ast
from pathlib import Path
from datetime import datetime
import shutil

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "rbac_phase10_fixed"

REAL = ROOT / "browser_tests/test_real_life_acceptance.py"
ACCOUNT = ROOT / "browser_tests/test_account_acceptance.py"


def replace(source, old, new, count=1):
    actual = source.count(old)

    if actual != count:
        raise RuntimeError(
            f"Source mismatch: expected {count}, "
            f"found {actual}\n{old[:200]}"
        )

    return source.replace(old, new)


def replace_method(source, class_name, method_name, replacement):
    tree = ast.parse(source)

    cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == class_name
    )

    method = next(
        node for node in cls.body
        if isinstance(node, ast.FunctionDef)
        and node.name == method_name
    )

    lines = source.splitlines(keepends=True)

    lines[method.lineno - 1:method.end_lineno] = [
        replacement.strip("\n") + "\n"
    ]

    return "".join(lines)


def count_tests(source):
    return sum(
        isinstance(node, ast.FunctionDef)
        and node.name.startswith("test_")
        for node in ast.walk(ast.parse(source))
    )


# =====================================================
# REAL-LIFE ACCEPTANCE
# =====================================================

original_real = REAL.read_text(encoding="utf-8-sig")
real = original_real


# 1. Replace obsolete single-branch dropdown.

real = replace(
    real,
    '''        dialog.get_by_label(
            "Branch access"
        ).select_option(label=branch)''',
    '''        dialog.get_by_role(
            "checkbox",
            name="All branches (including new branches)",
            exact=True,
        ).uncheck()

        for checkbox in dialog.locator(
            ".branch-access-fieldset input[type=checkbox]"
        ).all()[1:]:
            checkbox.uncheck()

        dialog.get_by_role(
            "checkbox",
            name=branch,
            exact=True,
        ).check()''',
)


real = replace(
    real,
    '''            dialog.get_by_label(
                "Branch access"
            ).select_option(label=branch)''',
    '''            dialog.get_by_role(
                "checkbox",
                name="All branches (including new branches)",
                exact=True,
            ).uncheck()

            for checkbox in dialog.locator(
                ".branch-access-fieldset input[type=checkbox]"
            ).all()[1:]:
                checkbox.uncheck()

            dialog.get_by_role(
                "checkbox",
                name=branch,
                exact=True,
            ).check()''',
)


# 2. Role names are display labels, not uppercase codes.

real = replace(
    real,
    "expect(member).to_contain_text(role)",
    "expect(member).to_contain_text("
    "re.compile(re.escape(role), re.I))",
)

real = replace(
    real,
    '''                role,
                timeout=TIMEOUT,
            )

        if branch is not None:''',
    '''                re.compile(re.escape(role), re.I),
                timeout=TIMEOUT,
            )

        if branch is not None:''',
)


# 3. Staff counter configuration is permission-driven.

real = replace(
    real,
    '''                    self.button(staff_b, "Add counter")
                ).to_have_count(0)''',
    '''                    self.button(staff_b, "Add counter")
                ).to_be_visible(timeout=TIMEOUT)

                expect(
                    self.button(
                        self.row(staff_b, "South Desk"),
                        "Edit",
                    )
                ).to_be_visible(timeout=TIMEOUT)''',
)


# 4. Centralized route authorization.

real = replace(
    real,
    '''                        "Reports are available to owners "
                        "and managers.",''',
    '''                        "Access restricted",''',
    count=2,
)

real = replace(
    real,
    '''                        "Only the business owner can "
                        "create and manage team accounts.",''',
    '''                        "Access restricted",''',
)

real = replace(
    real,
    '''                        "Only the business owner can view "
                        "or change subscription details.",''',
    '''                        "Access restricted",''',
)


# 5. Verify report scope without relying on old
#    "My branch" placeholder wording.

real = replace(
    real,
    '''                    ).locator("option")
                ).to_have_text(
                    ["My branch", "South Branch"],
                    timeout=TIMEOUT,
                )''',
    '''                    ).locator("option")
                ).to_have_count(2, timeout=TIMEOUT)

                report_selector = manager.get_by_role(
                    "combobox",
                    name="Report branch",
                )

                expect(
                    report_selector.locator('option[value=""]')
                ).to_have_count(1)

                expect(
                    report_selector.locator("option").nth(1)
                ).to_have_text("South Branch")''',
)


# 6. Sign out through the account dropdown.

real = replace_method(
    real,
    "RealLifeAcceptanceTests",
    "logout",
    '''
    def logout(self, page):
        page.bring_to_front()

        signout = self.button(page, "Sign out")

        if not signout.is_visible():
            self.button(
                page,
                "Open account menu",
            ).click()

        expect(signout).to_be_visible(timeout=TIMEOUT)

        signout.click()

        page.wait_for_url(
            re.compile(r"/login(?:\\?.*)?$"),
            timeout=TIMEOUT,
        )

        self.heading(page, "Welcome back")
''',
)


# 7. Verify authoritative persisted membership scope.

real = replace(
    real,
    '''            self.assertEqual(member.role, role)
            self.assertTrue(member.is_active)''',
    '''            self.assertEqual(member.role, role)
            self.assertTrue(member.is_active)

            self.assertIsNotNone(member.role_config_id)

            self.assertEqual(
                member.role_config.code,
                role,
            )

            self.assertEqual(
                member.role_config.business_id,
                business.pk,
            )

            self.assertFalse(member.all_branches)

            self.assertEqual(
                set(member.allowed_branches.values_list(
                    "pk", flat=True,
                )),
                {branch.pk},
            )''',
)


# =====================================================
# ACCOUNT ACCEPTANCE
# =====================================================

original_account = ACCOUNT.read_text(encoding="utf-8-sig")
account = original_account


# 8. Import RBAC models and default permissions.

account = replace(
    account,
    "from accounts.models import Membership\n",
    '''from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions
''',
)


# 9. Replace outdated membership fixtures.

account = replace(
    account,
    '''        Membership.objects.create(
            user=self.owner,
            business=self.business,
            role="OWNER",
        )

        Membership.objects.create(
            user=self.manager,
            business=self.business,
            branch=self.south,
            role="MANAGER",
        )

        Membership.objects.create(
            user=self.staff,
            business=self.business,
            branch=self.north,
            role="STAFF",
        )''',
    '''        Membership.objects.create(
            user=self.owner,
            business=self.business,
            role="OWNER",
            all_branches=True,
        )

        for user, code, name, branch in (
            (self.manager, "MANAGER", "Manager", self.south),
            (self.staff, "STAFF", "Staff", self.north),
        ):

            role = BusinessRole.objects.create(
                business=self.business,
                code=code,
                name=name,
                is_system=True,
                permissions=default_permissions(code),
            )

            member = Membership.objects.create(
                user=user,
                business=self.business,
                role=code,
                role_config=role,
                branch=branch,
                all_branches=False,
            )

            MembershipBranch.objects.create(
                membership=member,
                branch=branch,
            )''',
)


# 10. Email changes may update membership metadata.
#     Authorization fields must remain unchanged.

account = replace(
    account,
    '''        self.assertEqual(
            after["memberships"],
            before["memberships"],
        )''',
    '''        def authorization_snapshot(memberships):
            return [
                {
                    key: value
                    for key, value in member.items()
                    if key not in ("email", "user_email")
                }
                for member in memberships
            ]

        self.assertEqual(
            authorization_snapshot(after["memberships"]),
            authorization_snapshot(before["memberships"]),
        )

        for member in after["memberships"]:
            for key in ("email", "user_email"):
                if key in member:
                    self.assertEqual(
                        member[key],
                        updated_email,
                    )''',
)


# 11. Include authoritative role/scope fields in
#     before-and-after database snapshots.

account = replace(
    account,
    '''                "role",
                "branch_id",
                "is_active",''',
    '''                "role",
                "branch_id",
                "role_config_id",
                "all_branches",
                "is_active",''',
)

account = replace(
    account,
    '''                    "role",
                    "branch_id",
                    "is_active",''',
    '''                    "role",
                    "branch_id",
                    "role_config_id",
                    "all_branches",
                    "is_active",''',
)


# 12. Capture explicit branch assignment records.

account = replace(
    account,
    '''        self.counters_before = list(''',
    '''        self.assignments_before = list(
            MembershipBranch.objects.filter(
                membership__business=self.business
            ).order_by("pk").values(
                "membership_id", "branch_id",
            )
        )

        self.counters_before = list(''',
)

account = replace(
    account,
    '''        self.assertEqual(
            list(
                Counter.objects.filter(''',
    '''        self.assertEqual(
            list(
                MembershipBranch.objects.filter(
                    membership__business=self.business
                ).order_by("pk").values(
                    "membership_id", "branch_id",
                )
            ),
            self.assignments_before,
        )

        self.assertEqual(
            list(
                Counter.objects.filter(''',
)


# =====================================================
# VALIDATE AND GENERATE COMPLETE FIXED FILES
# =====================================================

files = [
    (REAL, original_real, real),
    (ACCOUNT, original_account, account),
]

for target, original, fixed in files:

    compile(fixed, str(target), "exec")

    if count_tests(original) != count_tests(fixed):
        raise RuntimeError(
            f"Test count changed: {target}"
        )


stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

for target, original, fixed in files:

    destination = OUTPUT / target.relative_to(ROOT)

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination.write_text(
        fixed,
        encoding="utf-8",
    )

    backup = target.with_name(
        f"{target.name}.pre_v9_{stamp}.bak"
    )

    shutil.copy2(target, backup)

    print(f"Generated: {destination}")
    print(f"Backup: {backup}")


print("\nRBAC_BROWSER_FILES_GENERATED: SUCCESS")
print("Original source files unchanged.")
print("Database and migrations unchanged.")
