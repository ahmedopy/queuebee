
import ast
from pathlib import Path
from datetime import datetime
import shutil


ROOT = Path(__file__).resolve().parent

SOURCE = ROOT / "browser_tests"

OUTPUT = ROOT / "rbac_phase10e_fixed"


FILES = [
    "test_browser_staff_scope.py",
    "test_browser_v4_counter_eligibility.py",
    "test_browser_v4_owner_guidance.py",
    "test_browser_v4_responsive.py",
    "test_browser_v4_role_permissions.py",
    "test_browser_v4_scoped_manager.py",
]


originals = {
    name: (SOURCE / name).read_text(
        encoding="utf-8-sig"
    )
    for name in FILES
}

fixed = originals.copy()


def replace(source, old, new, count=1):

    actual = source.count(old)

    if actual != count:
        raise RuntimeError(
            f"Source mismatch: expected {count}, "
            f"found {actual}\n{old[:400]}"
        )

    return source.replace(old, new)


def patch(name, old, new, count=1):

    print(f"Checking: {name}")

    fixed[name] = replace(
        fixed[name],
        old,
        new,
        count,
    )


def test_names(source):

    return sorted(
        node.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef)
        and node.name.startswith("test_")
    )


# =====================================================
# FILE 01
# Staff Branch Scope
# =====================================================

name = "test_browser_staff_scope.py"

patch(
    name,
    'dialog.get_by_label("Role").select_option(label="Staff — queue operations")',
    'dialog.get_by_label("Role").select_option("STAFF")',
)


patch(
    name,
    '''                dialog.get_by_label("Branch access").select_option(label="North Branch")''',
    '''                dialog.get_by_role(
                    "checkbox",
                    name="All branches (including new branches)",
                    exact=True,
                ).uncheck()

                dialog.get_by_role(
                    "checkbox",
                    name="North Branch",
                    exact=True,
                ).check()

                dialog.get_by_role(
                    "checkbox",
                    name="South Branch",
                    exact=True,
                ).uncheck()

                expect(
                    dialog.get_by_role(
                        "checkbox",
                        name="North Branch",
                        exact=True,
                    )
                ).to_be_checked()

                expect(
                    dialog.get_by_role(
                        "checkbox",
                        name="South Branch",
                        exact=True,
                    )
                ).not_to_be_checked()''',
)


# Strengthen persisted RBAC assertions.

patch(
    name,
    '''        self.assertEqual(member.branch_id, north.id)''',
    '''        self.assertEqual(member.branch_id, north.id)

        self.assertIsNotNone(member.role_config_id)

        self.assertEqual(
            member.role_config.code,
            "STAFF",
        )

        self.assertEqual(
            member.role_config.business_id,
            business.pk,
        )

        self.assertFalse(member.all_branches)

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk", flat=True
                )
            ),
            {north.pk},
        )''',
)


# =====================================================
# FILE 02 AND FILE 03
# Owner Guidance and Counter Eligibility
# =====================================================

for name in (
    "test_browser_v4_counter_eligibility.py",
    "test_browser_v4_owner_guidance.py",
):

    patch(
        name,
        '''expect(page.locator(".page-heading").get_by_role("link", name="Create branch", exact=True)).to_have_attribute("href", "/app/branches")''',
        '''expect(
                    step.get_by_role(
                        "link",
                        name="Create branch",
                        exact=True,
                    )
                ).to_have_attribute(
                    "href",
                    "/app/branches",
                    timeout=30000,
                )''',
    )

    patch(
        name,
        '''expect(page.locator(".page-heading").get_by_role("link", name="Set up counters", exact=True)).to_have_attribute("href", "/app/counters")''',
        '''expect(
                    step.get_by_role(
                        "link",
                        name="Set up counters",
                        exact=True,
                    )
                ).to_have_attribute(
                    "href",
                    "/app/counters",
                    timeout=30000,
                )''',
    )


# =====================================================
# FILE 04
# Responsive Browser Regression
# =====================================================

name = "test_browser_v4_responsive.py"

patch(
    name,
    "Membership.objects.create(user=owner, business=business, role='OWNER')",
    """Membership.objects.create(
            user=owner,
            business=business,
            role='OWNER',
            all_branches=True,
        )""",
)


# Account dropdown replaces old persistent Sign out.

patch(
    name,
    """                signout = page.get_by_role('button', name='Sign out', exact=True)""",
    """                account_menu = page.get_by_role(
                    'button',
                    name='Open account menu',
                    exact=True,
                )

                signout = page.get_by_role(
                    'button',
                    name='Sign out',
                    exact=True,
                )""",
)


# Keep the original viewport geometry assertions.
# Verify that the account menu AND its sign-out action
# are reachable before and after sidebar scrolling.

patch(
    name,
    '''                # All owner links must be reachable at 512px without losing sign out.
                assert_inside(signout)
                last_link = nav.get_by_role('link', name='Setup guide', exact=True)
                last_link.scroll_into_view_if_needed()
                assert_inside(last_link)
                assert_inside(signout)
                page.wait_for_function('() => document.querySelector(".sidebar-scroll").scrollHeight > document.querySelector(".sidebar-scroll").clientHeight')''',
    '''                # All owner links remain reachable at 512px.
                # Sign out is now inside the topbar account menu.

                def assert_account_menu_accessible():
                    assert_inside(account_menu)

                    account_menu.click()

                    expect(account_menu).to_have_attribute(
                        'aria-expanded', 'true'
                    )

                    assert_inside(signout)

                    assert_inside(
                        page.get_by_role(
                            'button',
                            name='Account details',
                            exact=True,
                        )
                    )

                    page.keyboard.press('Escape')

                    expect(account_menu).to_have_attribute(
                        'aria-expanded', 'false'
                    )

                    expect(signout).to_have_count(0)

                assert_account_menu_accessible()

                expected_links = [
                    'Overview',
                    'Live queue',
                    'Branches',
                    'Services',
                    'Counters',
                    'Team members',
                    'Reports',
                    'My plan',
                    'Setup guide',
                ]

                expect(
                    nav.get_by_role('link')
                ).to_have_text(
                    expected_links,
                    timeout=30000,
                )

                for link_name in expected_links:
                    link = nav.get_by_role(
                        'link',
                        name=link_name,
                        exact=True,
                    )

                    link.scroll_into_view_if_needed()

                    assert_inside(link)

                assert_account_menu_accessible()

                assert_no_page_overflow()''',
)


# Mobile menu accessible name changed.

patch(
    name,
    """page.get_by_role('button', name='Open menu', exact=True).click()""",
    """page.get_by_role(
                    'button',
                    name='Open navigation menu',
                    exact=True,
                ).click()""",
)


# Additional mobile account-dropdown verification.

patch(
    name,
    """                sidebar = page.locator('.sidebar')""",
    """                assert_account_menu_accessible()

                sidebar = page.locator('.sidebar')""",
)


# =====================================================
# FILE 05
# Owner / Manager / Staff Role Permissions
# =====================================================

name = "test_browser_v4_role_permissions.py"


patch(
    name,
    "from accounts.models import Membership",
    """from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions""",
)


# Seed real v9 system roles.
# Manager explicitly has all branches.
# Staff explicitly has North only.

patch(
    name,
    '''        for role, user in users.items():
            Membership.objects.create(user=user, business=business, role=role,
                                      branch=north if role == 'STAFF' else None)''',
    '''        system_roles = {}

        for code, label in (
            ('MANAGER', 'Manager'),
            ('STAFF', 'Staff'),
        ):
            system_roles[code] = (
                BusinessRole.objects.create(
                    business=business,
                    code=code,
                    name=label,
                    is_system=True,
                    permissions=default_permissions(code),
                )
            )

        Membership.objects.create(
            user=users['OWNER'],
            business=business,
            role='OWNER',
            all_branches=True,
        )

        Membership.objects.create(
            user=users['MANAGER'],
            business=business,
            role='MANAGER',
            role_config=system_roles['MANAGER'],
            all_branches=True,
        )

        staff_member = Membership.objects.create(
            user=users['STAFF'],
            business=business,
            role='STAFF',
            role_config=system_roles['STAFF'],
            branch=north,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=staff_member,
            branch=north,
        )''',
)


# Central route permission guard.
# Preserve all original forbidden-network-read assertions.

for previous_message in (
    "Only the business owner can create and manage team accounts.",
    "Only the business owner can view or change subscription details.",
    "Only business owners can create and configure a workspace.",
    "Configuration is managed by your team lead",
    "Reports are available to owners and managers.",
    "Ask your owner to configure branch access.",
):

    patch(
        name,
        repr(previous_message),
        repr("Access restricted"),
    )


# Denied pages no longer expose the old guidance component.
# Verify the actual safe navigation action instead.

patch(
    name,
    """                expect(staff.get_by_role('region', name='Recommended next step').get_by_role('link', name='Go to counters', exact=True)).to_be_visible()""",
    """                expect(
                    staff.get_by_role(
                        'link',
                        name='Go to overview',
                        exact=True,
                    )
                ).to_have_attribute(
                    'href',
                    '/app',
                )""",
)


# Staff counter permissions now follow the matrix.

patch(
    name,
    """                # Staff may open a permitted desk, not configure it.""",
    """                # Staff has counters.view and counters.edit.
                # Configuration is permitted within assigned branches.
                # Deletion and services configuration remain restricted.""",
)


patch(
    name,
    """                expect(staff.get_by_role('button', name='Add counter', exact=True)).to_have_count(0)""",
    """                expect(
                    staff.get_by_role(
                        'button',
                        name='Add counter',
                        exact=True,
                    )
                ).to_be_visible(timeout=30000)""",
)


patch(
    name,
    """                expect(row.get_by_role('button', name='Edit', exact=True)).to_have_count(0)""",
    """                expect(
                    row.get_by_role(
                        'button',
                        name='Edit',
                        exact=True,
                    )
                ).to_be_visible()""",
)


patch(
    name,
    """                expect(row.get_by_role('switch', name='Activate North Desk', exact=True)).to_have_count(0)""",
    """                expect(
                    row.get_by_role(
                        'switch',
                        name='Activate North Desk',
                        exact=True,
                    )
                ).to_be_visible()""",
)


# Verify Staff cannot select another branch when editing.

patch(
    name,
    """                expect(row.get_by_text('Configured by manager', exact=True)).to_be_visible()""",
    """                expect(
                    row.get_by_text(
                        'Configured by manager',
                        exact=True,
                    )
                ).to_be_visible()

                row.get_by_role(
                    'button',
                    name='Edit',
                    exact=True,
                ).click()

                dialog = staff.get_by_role(
                    'dialog',
                    name='Edit counter',
                )

                expect(
                    dialog.get_by_label('Branch').locator('option')
                ).to_have_text(
                    ['North Branch'],
                    timeout=30000,
                )

                dialog.get_by_role(
                    'button',
                    name='Cancel',
                    exact=True,
                ).click()

                expect(dialog).to_have_count(0)""",
)


# Operate the actual authorized counter switch.
# The old STAFF-specific recommendation is no longer
# guaranteed when counters.edit is enabled.

patch(
    name,
    """                step = staff.get_by_role('region', name='Recommended next step')
                expect(step.get_by_role('heading', name='Your counters are closed', exact=True)).to_be_visible(timeout=30000)
                step.get_by_role('button', name='Open counter', exact=True).click()""",
    """                switch.click()""",
)


# =====================================================
# Replace old negative counter edit assertion with:
#
# 1. Allowed assigned counter edit.
# 2. Denied unassigned counter edit.
# 3. Denied assigned counter deletion.
# 4. Positive session and CSRF verification.
# =====================================================

old_api = """                # Verify the real API authorization with a valid session and CSRF.
                denied = staff.evaluate('''async ({businessId, counterId}) => {
                    const me = await fetch('/api/v1/auth/me/', {credentials:'include'});
                    const csrfResponse = await fetch('/api/v1/auth/csrf/', {credentials:'include'});
                    const body = await csrfResponse.json();
                    const cookie = document.cookie.split('; ').find(x => x.startsWith('csrftoken='));
                    const csrf = cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : (body.csrfToken || body.csrf_token || body.token);
                    if (!csrf) throw new Error('Missing CSRF token');
                    const response = await fetch(`/api/v1/counters/${counterId}/?business=${businessId}`, {
                        method:'PATCH', credentials:'include', headers:{'Content-Type':'application/json','X-CSRFToken':csrf},
                        body:JSON.stringify({label:'Unauthorized edit'})
                    });
                    return {meStatus:me.status, status:response.status, body:await response.text()};
                }''', {'businessId': business_id, 'counterId': desks['North Desk']})
                self.assertEqual(denied['meStatus'], 200, denied)
                self.assertEqual(denied['status'], 403, denied)
                self.assertNotIn('csrf', denied['body'].lower(), denied)"""


new_api = """                # Verify v9 authorization through the real Staff session.
                result = staff.evaluate('''async ({businessId, northId, southId}) => {

                    const me = await fetch('/api/v1/auth/me/', {
                        credentials:'include'
                    });

                    const accessResponse = await fetch(
                        `/api/v1/permissions/effective/?business=${businessId}`,
                        {credentials:'include', cache:'no-store'}
                    );

                    const access = await accessResponse.json();

                    const csrfResponse = await fetch(
                        '/api/v1/auth/csrf/',
                        {credentials:'include'}
                    );

                    const csrfBody = await csrfResponse.json();

                    const cookie = document.cookie.split('; ').find(
                        x => x.startsWith('csrftoken=')
                    );

                    const csrf = cookie
                        ? decodeURIComponent(cookie.slice('csrftoken='.length))
                        : (
                            csrfBody.csrfToken ||
                            csrfBody.csrf_token ||
                            csrfBody.token
                        );

                    if (!csrf) {
                        throw new Error('Missing CSRF token');
                    }

                    const request = async (counterId, method, data) => {

                        const response = await fetch(
                            `/api/v1/counters/${counterId}/?business=${businessId}`,
                            {
                                method,
                                credentials:'include',
                                headers:{
                                    'Content-Type':'application/json',
                                    'X-CSRFToken':csrf
                                },
                                ...(data ? {
                                    body:JSON.stringify(data)
                                } : {})
                            }
                        );

                        return {
                            status:response.status,
                            body:await response.text()
                        };
                    };

                    return {
                        meStatus:me.status,
                        accessStatus:accessResponse.status,
                        access,

                        allowedEdit:await request(
                            northId,
                            'PATCH',
                            {label:'North Desk Updated'}
                        ),

                        deniedEdit:await request(
                            southId,
                            'PATCH',
                            {label:'Unauthorized South edit'}
                        ),

                        deniedDelete:await request(
                            northId,
                            'DELETE'
                        )
                    };
                }''', {
                    'businessId': business_id,
                    'northId': desks['North Desk'],
                    'southId': desks['South Desk'],
                })

                self.assertEqual(result['meStatus'], 200, result)

                self.assertEqual(
                    result['accessStatus'],
                    200,
                    result,
                )

                access = result['access']

                self.assertEqual(access['role_code'], 'STAFF')

                self.assertFalse(access['all_branches'])

                self.assertEqual(
                    access['branch_ids'],
                    [north_id],
                )

                self.assertTrue(
                    access['permissions']['counters']['edit']
                )

                self.assertFalse(
                    access['permissions']['counters']['delete']
                )

                self.assertEqual(
                    result['allowedEdit']['status'],
                    200,
                    result,
                )

                self.assertIn(
                    result['deniedEdit']['status'],
                    (403, 404),
                    result,
                )

                self.assertEqual(
                    result['deniedDelete']['status'],
                    403,
                    result,
                )

                for action in ('deniedEdit', 'deniedDelete'):
                    self.assertNotIn(
                        'csrf',
                        result[action]['body'].lower(),
                        result,
                    )"""


patch(
    name,
    old_api,
    new_api,
)


# Strengthen database checks.

patch(
    name,
    """        self.assertEqual(north_desk.label, 'North Desk')""",
    """        self.assertEqual(
            north_desk.label,
            'North Desk Updated',
        )

        self.assertEqual(
            Counter.objects.get(
                pk=desks['South Desk']
            ).label,
            'South Desk',
        )

        self.assertEqual(
            Counter.objects.filter(
                business_id=business_id
            ).count(),
            2,
        )""",
)


patch(
    name,
    """        self.assertEqual(Membership.objects.get(business_id=business_id, user__email=emails['STAFF']).branch_id, north_id)""",
    """        staff_member = Membership.objects.get(
            business_id=business_id,
            user__email=emails['STAFF'],
        )

        self.assertEqual(
            staff_member.branch_id,
            north_id,
        )

        self.assertEqual(
            staff_member.role_config.code,
            'STAFF',
        )

        self.assertFalse(
            staff_member.all_branches
        )

        self.assertEqual(
            set(
                staff_member.allowed_branches.values_list(
                    'pk', flat=True
                )
            ),
            {north_id},
        )

        manager_member = Membership.objects.get(
            business_id=business_id,
            user__email=emails['MANAGER'],
        )

        self.assertEqual(
            manager_member.role_config.code,
            'MANAGER',
        )

        self.assertTrue(
            manager_member.all_branches
        )

        self.assertIsNone(
            manager_member.branch_id
        )

        self.assertFalse(
            manager_member.allowed_branches.exists()
        )""",
)


# =====================================================
# FILE 06
# Scoped Manager
# =====================================================

name = "test_browser_v4_scoped_manager.py"

patch(
    name,
    "from accounts.models import Membership",
    """from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions""",
)


patch(
    name,
    """        Membership.objects.create(user=owner, business=business, role='OWNER')
        Membership.objects.create(user=manager, business=business, role='MANAGER', branch=north)""",
    """        for code, label in (
            ('MANAGER', 'Manager'),
            ('STAFF', 'Staff'),
        ):
            BusinessRole.objects.create(
                business=business,
                code=code,
                name=label,
                is_system=True,
                permissions=default_permissions(code),
            )

        Membership.objects.create(
            user=owner,
            business=business,
            role='OWNER',
            all_branches=True,
        )

        manager_role = BusinessRole.objects.get(
            business=business,
            code='MANAGER',
        )

        manager_member = Membership.objects.create(
            user=manager,
            business=business,
            role='MANAGER',
            role_config=manager_role,
            branch=north,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=manager_member,
            branch=north,
        )""",
)


# Store authoritative branch ID outside Playwright.

patch(
    name,
    """        manager_email = manager.email""",
    """        manager_email = manager.email
        north_id = north.pk""",
)


# Verify the effective role independently before
# attempting forbidden global service operations.

patch(
    name,
    """                # Establish authorization independently of what the UI displays.""",
    """                access_response = page.request.get(
                    f'/api/v1/permissions/effective/?business={business_id}'
                )

                self.assertEqual(
                    access_response.status,
                    200,
                )

                access = access_response.json()

                self.assertEqual(
                    access['role_code'],
                    'MANAGER',
                )

                self.assertFalse(
                    access['all_branches']
                )

                self.assertEqual(
                    access['branch_ids'],
                    [north_id],
                )

                self.assertTrue(
                    access['permissions']['services']['view']
                )

                self.assertTrue(
                    access['permissions']['services']['edit']
                )

                self.assertFalse(
                    access['permissions']['services']['delete']
                )

                # Establish authorization independently of what the UI displays.""",
)


# Global service create/edit are denied by branch scope.
# Delete is also independently denied by services.delete.

patch(
    name,
    """                for action in ('create', 'edit', 'remove'):
                    self.assertEqual(result[action]['status'], 403, result)
                    self.assertIn('business-wide access', result[action]['body'].lower(), result)""",
    """                for action in ('create', 'edit', 'remove'):

                    self.assertEqual(
                        result[action]['status'],
                        403,
                        result,
                    )

                    self.assertNotIn(
                        'csrf',
                        result[action]['body'].lower(),
                        result,
                    )

                for action in ('create', 'edit'):

                    self.assertIn(
                        'business-wide',
                        result[action]['body'].lower(),
                        result,
                    )""",
)


# Preserve all existing positive tests:
# - North offering creation
# - North counter eligibility
# - South isolation
# - Disabled global service controls
# - Persisted service data verification


patch(
    name,
    """        service.refresh_from_db()""",
    """        manager_member.refresh_from_db()

        self.assertEqual(
            manager_member.role_config.code,
            'MANAGER',
        )

        self.assertEqual(
            manager_member.role_config.business_id,
            business.pk,
        )

        self.assertFalse(
            manager_member.all_branches
        )

        self.assertEqual(
            manager_member.branch_id,
            north_id,
        )

        self.assertEqual(
            set(
                manager_member.allowed_branches.values_list(
                    'pk', flat=True
                )
            ),
            {north_id},
        )

        service.refresh_from_db()""",
)


# =====================================================
# VALIDATE ALL SIX FILES BEFORE WRITING ANY FILES
# =====================================================

print("\nValidating all replacement files...")

for name in FILES:

    compile(
        fixed[name],
        str(SOURCE / name),
        "exec",
    )

    old_tests = test_names(originals[name])

    new_tests = test_names(fixed[name])

    if old_tests != new_tests:

        raise RuntimeError(
            f"Test names changed: {name}\n"
            f"Before: {old_tests}\n"
            f"After: {new_tests}"
        )

    if fixed[name] == originals[name]:

        raise RuntimeError(
            f"No changes generated: {name}"
        )

    print(
        f"Syntax PASS | "
        f"Test names preserved | {name}"
    )


# =====================================================
# GENERATE COMPLETE REPLACEMENT FILES
# =====================================================

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

destination = OUTPUT / "browser_tests"

destination.mkdir(
    parents=True,
    exist_ok=True,
)

for name in FILES:

    target = SOURCE / name

    backup = target.with_name(
        f"{name}.pre_phase10e_{stamp}.bak"
    )

    shutil.copy2(
        target,
        backup,
    )

    output_file = destination / name

    output_file.write_text(
        fixed[name],
        encoding="utf-8",
    )

    print(f"\nGenerated: {output_file}")

    print(f"Backup: {backup}")


print("\n" + "=" * 60)

print("PHASE10E_BROWSER_FILES_GENERATED: SUCCESS")

print("=" * 60)

print("Complete fixed files: 6/6")

print("All original test names preserved.")

print("Original source files have not been overwritten.")

print("Shared browser infrastructure unchanged.")

print("Production code, database and migrations unchanged.")
