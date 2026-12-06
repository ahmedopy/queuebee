"""QueueBee v4 Chunk 8D.1: role-aware navigation, direct routes and API requests.

Run with backend.browser_test_settings. All records are test-only fixtures.
This test uses real Django and Next.js servers, not mocked APIs.
"""
import re
import uuid
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions
from businesses.models import (
    Branch, BranchService, Business, Counter, CounterService,
    SaaSPlan, Service, Subscription,
)
from browser_tests import test_browser_journey as journey


class V4RolePermissionsBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_owner_manager_staff_ui_and_direct_route_permissions(self):
        # Prepare deterministic fixtures before entering sync_playwright.
        # Account provisioning and mandatory password change are covered by
        # the existing Staff Scope E2E test; this test targets the v4 UX.
        suffix = uuid.uuid4().hex[:9]
        password = 'QueueBeeRoleTest!2026'
        users = {
            role: get_user_model().objects.create_user(
                email=f'v4-{role.lower()}-{suffix}@queuebee.test', password=password
            ) for role in ('OWNER', 'MANAGER', 'STAFF')
        }
        business = Business.objects.create(
            name='V4 Role Permissions', slug=f'v4-roles-{suffix}', owner=users['OWNER']
        )
        plan = SaaSPlan.objects.create(code='BUSINESS', name='Business', max_branches=3,
                                       max_counters=10, max_members=15)
        Subscription.objects.create(business=business, plan=plan)
        north = Branch.objects.create(business=business, name='North Branch', slug='north')
        south = Branch.objects.create(business=business, name='South Branch', slug='south')
        system_roles = {}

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
        )
        service = Service.objects.create(business=business, name='Haircut', slug='haircut')
        desks = {}
        for branch, label in ((north, 'North Desk'), (south, 'South Desk')):
            offering = BranchService.objects.create(branch=branch, service=service, token_prefix='H')
            counter = Counter.objects.create(business=business, branch=branch, number=1,
                                             label=label, is_active=True, is_open=False)
            CounterService.objects.create(counter=counter, branch_service=offering)
            desks[label] = counter.pk
        business_id, business_code = business.pk, business.business_code
        north_id, south_id = north.pk, south.pk
        emails = {role: user.email for role, user in users.items()}

        nav_expected = {
            'OWNER': ['Overview', 'Live queue', 'Branches', 'Services', 'Counters',
                      'Team members', 'Reports', 'My plan', 'Setup guide'],
            'MANAGER': ['Overview', 'Live queue', 'Branches', 'Services', 'Counters', 'Reports'],
            'STAFF': ['Overview', 'Live queue', 'Counters'],
        }
        pages = {}
        requests = {role: [] for role in emails}

        def record(role, request):
            path = urlsplit(request.url).path
            if path.startswith('/api/v1/'):
                requests[role].append((request.method, path))

        def assert_no_reads(role, prefixes, start=0):
            unexpected = [(method, path) for method, path in requests[role][start:]
                          if method == 'GET' and any(path.startswith(p) for p in prefixes)]
            self.assertEqual(unexpected, [], f'{role} issued unexpected configuration reads: {unexpected}')

        def denied_page(role, path, message, forbidden):
            page = pages[role]
            page.bring_to_front()
            start = len(requests[role])
            page.goto(path)
            expect(page.get_by_text(message, exact=True)).to_be_visible(timeout=30000)
            # Wait two paint frames so mount effects have a chance to run.
            page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
            assert_no_reads(role, forbidden, start)

        config_reads = ['/api/v1/services/', '/api/v1/branch-services/', '/api/v1/counter-services/']
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                for role in ('OWNER', 'MANAGER', 'STAFF'):
                    context = browser.new_context(base_url=self._frontend_url)
                    page = context.new_page()
                    pages[role] = page
                    page.on('request', lambda request, r=role: record(r, request))
                    page.goto('/login')
                    expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                    page.get_by_label('Business code').fill(business_code)
                    page.get_by_label('Email address').fill(emails[role])
                    page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                    page.get_by_role('button', name='Sign in', exact=True).click()
                    page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                    nav = page.get_by_role('navigation', name='Main navigation')
                    expect(nav.get_by_role('link')).to_have_text(nav_expected[role], timeout=30000)

                owner, manager, staff = (pages[r] for r in ('OWNER', 'MANAGER', 'STAFF'))
                # Owner sees branch management and team account creation.
                owner.goto('/app/branches')
                expect(owner.get_by_role('button', name='Add branch', exact=True)).to_be_visible(timeout=30000)
                expect(owner.get_by_role('row').filter(has_text='South Branch').get_by_role('button', name='Edit', exact=True)).to_be_visible(timeout=30000)
                owner.goto('/app/staff')
                expect(owner.locator('.page-heading').get_by_role('button', name='Create team account', exact=True)).to_be_visible(timeout=30000)

                # Business-wide Manager can configure services and counters,
                # read branches/reports, but cannot manage branches or team/plan.
                manager.goto('/app/branches')
                expect(manager.get_by_role('row').filter(has_text='North Branch')).to_be_visible(timeout=30000)
                expect(manager.get_by_role('row').filter(has_text='South Branch')).to_be_visible()
                expect(manager.get_by_role('button', name='Add branch', exact=True)).to_have_count(0)
                expect(manager.get_by_role('button', name='Edit', exact=True)).to_have_count(0)
                manager.goto('/app/services')
                expect(manager.get_by_role('row').filter(has_text='Haircut')).to_be_visible(timeout=30000)
                expect(manager.get_by_role('button', name='Add service', exact=True)).to_be_enabled()
                manager.goto('/app/counters')
                expect(manager.get_by_role('row').filter(has_text='North Desk').get_by_role('button', name='Edit', exact=True)).to_be_visible(timeout=30000)
                expect(manager.get_by_role('row').filter(has_text='South Desk')).to_be_visible()
                expect(manager.get_by_role('button', name='Add counter', exact=True)).to_be_visible()
                with manager.expect_response(lambda response: urlsplit(response.url).path == '/api/v1/reports/overview/', timeout=30000) as report:
                    manager.goto('/app/reports')
                self.assertEqual(report.value.status, 200)
                expect(manager.get_by_role('heading', name='Queue reports', exact=True)).to_be_visible(timeout=30000)

                # Hidden navigation is not sufficient: visit restricted routes.
                for role in ('MANAGER', 'STAFF'):
                    denied_page(role, '/app/staff', 'Access restricted',
                                ['/api/v1/memberships/'])
                    expect(pages[role].get_by_role('button', name='Create team account', exact=True)).to_have_count(0)
                    denied_page(role, '/app/plan', 'Access restricted',
                                ['/api/v1/subscription/', '/api/v1/memberships/'])
                    denied_page(role, '/app/setup', 'Access restricted',
                                config_reads + ['/api/v1/plans/'])
                    expect(pages[role].get_by_role('button', name='Save and continue', exact=True)).to_have_count(0)

                denied_page('STAFF', '/app/services?tab=mappings',
                            'Access restricted', config_reads)
                expect(
                    staff.get_by_role(
                        'link',
                        name='Go to overview',
                        exact=True,
                    )
                ).to_have_attribute(
                    'href',
                    '/app',
                )
                expect(staff.get_by_role('button', name='Add service', exact=True)).to_have_count(0)
                denied_page('STAFF', '/app/reports', 'Access restricted', ['/api/v1/reports/'])
                denied_page('STAFF', '/app/branches', 'Access restricted', ['/api/v1/branches/'])
                expect(staff.get_by_role('button', name='Add branch', exact=True)).to_have_count(0)
                expect(staff.get_by_role('button', name='QR code', exact=True)).to_have_count(0)

                # Staff has counters.view and counters.edit.
                # Configuration is permitted within assigned branches.
                # Deletion and services configuration remain restricted.
                staff.goto('/app/counters')
                row = staff.get_by_role('row').filter(has_text='North Desk')
                expect(row).to_be_visible(timeout=30000)
                expect(staff.get_by_role('row').filter(has_text='South Desk')).to_have_count(0)
                expect(
                    staff.get_by_role(
                        'button',
                        name='Add counter',
                        exact=True,
                    )
                ).to_be_visible(timeout=30000)
                expect(
                    row.get_by_role(
                        'button',
                        name='Edit',
                        exact=True,
                    )
                ).to_be_visible()
                expect(
                    row.get_by_role(
                        'switch',
                        name='Activate North Desk',
                        exact=True,
                    )
                ).to_be_visible()
                expect(row.get_by_role('button', name='Delete North Desk', exact=True)).to_have_count(0)
                expect(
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

                expect(dialog).to_have_count(0)
                switch = row.get_by_role('switch', name='Open or close North Desk', exact=True)
                expect(switch).to_have_attribute('aria-checked', 'false')
                switch.click()
                expect(switch).to_have_attribute('aria-checked', 'true', timeout=30000)

                # Direct URL to a different branch must still resolve to North.
                staff.goto(f'/app/queue?branch={south_id}')
                selector = staff.get_by_role('combobox', name='Selected branch')
                expect(selector.locator('option')).to_have_text(['North Branch'], timeout=30000)
                expect(staff.locator('.counter-card').filter(has_text='North Desk').get_by_role('button', name='Call next', exact=True)).to_be_enabled(timeout=30000)
                expect(staff.locator('.counter-card').filter(has_text='South Desk')).to_have_count(0)
                expect(staff.get_by_role('heading', name="Today's queue days", exact=True)).to_have_count(0)
                expect(staff.get_by_role('button', name='Close queue', exact=True)).to_have_count(0)
                assert_no_reads('STAFF', config_reads + ['/api/v1/memberships/', '/api/v1/subscription/', '/api/v1/reports/', '/api/v1/queue-days/'])

                # Verify v9 authorization through the real Staff session.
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
                    )
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for role, page in pages.items():
                    try:
                        page.screenshot(path=str(journey.ARTIFACTS / f'v4-role-permissions-{role.lower()}-failure.png'), full_page=True)
                    except Exception:
                        pass
                raise
            finally:
                browser.close()

        # ORM assertions outside Playwright's synchronous event loop.
        north_desk = Counter.objects.get(pk=desks['North Desk'])
        self.assertTrue(north_desk.is_open)
        self.assertTrue(north_desk.is_active)
        self.assertEqual(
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
        )
        self.assertFalse(Counter.objects.get(pk=desks['South Desk']).is_open)
        self.assertEqual(north_desk.branch_id, north_id)
        staff_member = Membership.objects.get(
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
        )
