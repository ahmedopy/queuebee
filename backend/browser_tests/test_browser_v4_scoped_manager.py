"""Chunk 8D.2: branch-scoped manager service configuration permissions.

Run with backend.browser_test_settings. Uses real API, isolated test data.
"""
import re
import uuid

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


class V4ScopedManagerBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_scoped_manager_can_configure_branch_but_not_global_services(self):
        suffix = uuid.uuid4().hex[:9]
        password = 'QueueBeeScopedTest!2026'
        owner = get_user_model().objects.create_user(email=f'owner-{suffix}@queuebee.test', password=password)
        manager = get_user_model().objects.create_user(email=f'manager-{suffix}@queuebee.test', password=password)
        business = Business.objects.create(name='V4 Scoped Manager', slug=f'v4-scoped-{suffix}', owner=owner)
        plan = SaaSPlan.objects.create(code='BUSINESS', name='Business', max_branches=3, max_counters=10, max_members=15)
        Subscription.objects.create(business=business, plan=plan)
        north = Branch.objects.create(business=business, name='North Branch', slug='north')
        south = Branch.objects.create(business=business, name='South Branch', slug='south')
        for code, label in (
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
        )
        service = Service.objects.create(business=business, name='Haircut', slug='haircut')
        south_offering = BranchService.objects.create(branch=south, service=service, token_prefix='S')
        north_desk = Counter.objects.create(business=business, branch=north, number=1, label='North Desk', is_active=True, is_open=False)
        south_desk = Counter.objects.create(business=business, branch=south, number=1, label='South Desk', is_active=True, is_open=False)
        CounterService.objects.create(counter=south_desk, branch_service=south_offering)
        business_id, business_code, service_id = business.pk, business.business_code, service.pk
        manager_email = manager.email
        north_id = north.pk

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(base_url=self._frontend_url)
                page.goto('/login')
                expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                page.get_by_label('Business code').fill(business_code)
                page.get_by_label('Email address').fill(manager_email)
                page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                page.get_by_role('button', name='Sign in', exact=True).click()
                page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                page.goto('/app/services?tab=services')
                row = page.get_by_role('row').filter(has_text='Haircut')
                expect(row).to_be_visible(timeout=30000)

                access_response = page.request.get(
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

                # Establish authorization independently of what the UI displays.
                result = page.evaluate('''async ({businessId, serviceId}) => {
                    const me = await fetch('/api/v1/auth/me/', {credentials:'include'});
                    const csrfResponse = await fetch('/api/v1/auth/csrf/', {credentials:'include'});
                    const body = await csrfResponse.json();
                    const cookie = document.cookie.split('; ').find(x => x.startsWith('csrftoken='));
                    const csrf = cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : (body.csrfToken || body.csrf_token || body.token);
                    if (!csrf) throw new Error('Missing CSRF token');
                    const request = async (path, method, data) => {
                        const response = await fetch(`/api/v1/${path}?business=${businessId}`, {
                            method, credentials:'include', headers:{'Content-Type':'application/json','X-CSRFToken':csrf},
                            ...(data ? {body:JSON.stringify(data)} : {})
                        });
                        return {status:response.status, body:await response.text()};
                    };
                    return {me:me.status,
                        create:await request('services/', 'POST', {name:'Forbidden service', slug:'forbidden-service'}),
                        edit:await request(`services/${serviceId}/`, 'PATCH', {name:'Forbidden edit'}),
                        remove:await request(`services/${serviceId}/`, 'DELETE')};
                }''', {'businessId':business_id, 'serviceId':service_id})
                self.assertEqual(result['me'], 200, result)
                for action in ('create', 'edit', 'remove'):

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
                    )

                # Positive permission: add a branch offering in the assigned branch.
                page.get_by_role('button', name='Branch offerings', exact=True).click()
                step = page.get_by_role('region', name='Recommended next step')
                expect(step.get_by_role('heading', name='No branch offerings', exact=True)).to_be_visible(timeout=30000)
                step.get_by_role('button', name='Add branch offering', exact=True).click()
                dialog = page.get_by_role('dialog', name='Add branch offering')
                branch = dialog.get_by_label(re.compile(r'^Branch\b'))
                expect(branch.locator('option')).to_have_text(['North Branch'])
                branch.select_option(label='North Branch')
                dialog.get_by_label(re.compile(r'^Service\b')).select_option(label='Haircut')
                dialog.get_by_label('Token prefix').fill('N')
                dialog.get_by_role('button', name='Create', exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(page.get_by_role('row').filter(has_text='North Branch').get_by_text('N-001', exact=True)).to_be_visible(timeout=30000)
                expect(page.get_by_role('row').filter(has_text='South Branch')).to_have_count(0)

                # Positive permission: map the assigned counter to that offering.
                page.get_by_role('button', name='Counter eligibility', exact=True).click()
                expect(step.get_by_role('heading', name='No service mappings yet', exact=True)).to_be_visible(timeout=30000)
                step.get_by_role('button', name='Link service to counter', exact=True).click()
                dialog = page.get_by_role('dialog', name='Add counter mapping')
                counter = dialog.get_by_label('Counter', exact=False)
                expect(counter.locator('option')).to_have_text(['North Branch · North Desk'])
                counter.select_option(label='North Branch · North Desk')
                dialog.get_by_label('Eligible branch offering').select_option(label='Haircut (N)')
                dialog.get_by_role('button', name='Create', exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(page.get_by_role('row').filter(has_text='North Desk').get_by_text('Haircut', exact=True)).to_be_visible(timeout=30000)
                expect(page.get_by_role('row').filter(has_text='South Desk')).to_have_count(0)

                # Global services must remain readable, but not editable.
                # Disabled controls or omitted controls are both acceptable.
                page.get_by_role('button', name='Services', exact=True).click()
                expect(row).to_be_visible(timeout=30000)
                controls = {
                    'Add service': page.get_by_role('button', name='Add service', exact=True),
                    'Edit': row.get_by_role('button', name='Edit', exact=True),
                    'Delete': row.get_by_role('button', name='Delete', exact=True),
                    'Active mapping': row.get_by_role('switch', name='Active mapping', exact=True),
                }
                unexpected = [name for name, locator in controls.items()
                              if any(item.is_visible() and item.is_enabled() for item in locator.all())]
                self.assertEqual(unexpected, [], f'Branch-scoped manager has unauthorized enabled global service controls: {unexpected}')
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                if 'page' in locals():
                    try:
                        page.screenshot(path=str(journey.ARTIFACTS / 'v4-scoped-manager-failure.png'), full_page=True)
                    except Exception:
                        pass
                raise
            finally:
                browser.close()

        # ORM verification outside the synchronous Playwright context.
        manager_member.refresh_from_db()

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

        service.refresh_from_db()
        self.assertEqual(service.name, 'Haircut')
        self.assertTrue(service.is_active)
        self.assertFalse(Service.objects.filter(business=business, slug='forbidden-service').exists())
        offering = BranchService.objects.get(branch=north, service=service)
        self.assertEqual(offering.token_prefix, 'N')
        self.assertTrue(CounterService.objects.get(counter=north_desk, branch_service=offering).is_active)
        self.assertTrue(CounterService.objects.filter(counter=south_desk, branch_service=south_offering).exists())
