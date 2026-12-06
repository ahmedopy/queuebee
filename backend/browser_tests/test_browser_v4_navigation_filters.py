"""Chunk 8E: deep-link tabs, search and branch-filtered counter guidance.

Run using backend.browser_test_settings (isolated test database).
"""
import re
import uuid

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import (
    Branch, BranchService, Business, Counter, CounterService,
    SaaSPlan, Service, Subscription,
)
from browser_tests import test_browser_journey as journey


class V4NavigationFiltersBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_service_tabs_search_and_branch_counter_filter(self):
        suffix = uuid.uuid4().hex[:9]
        email = f'nav-{suffix}@queuebee.test'
        password = 'QueueBeeNavigationTest!2026'
        owner = get_user_model().objects.create_user(email=email, password=password)
        business = Business.objects.create(name='V4 Navigation', slug=f'v4-nav-{suffix}', owner=owner)
        plan = SaaSPlan.objects.create(code='BUSINESS', name='Business', max_branches=3, max_counters=10, max_members=15)
        Subscription.objects.create(business=business, plan=plan)
        Membership.objects.create(user=owner, business=business, role='OWNER')
        north = Branch.objects.create(business=business, name='North Branch', slug='north')
        south = Branch.objects.create(business=business, name='South Branch', slug='south')
        east = Branch.objects.create(business=business, name='East Branch', slug='east')
        haircut = Service.objects.create(business=business, name='Haircut', slug='haircut')
        billing = Service.objects.create(business=business, name='Billing', slug='billing')
        north_offering = BranchService.objects.create(branch=north, service=haircut, token_prefix='N')
        south_offering = BranchService.objects.create(branch=south, service=billing, token_prefix='S')
        BranchService.objects.create(branch=east, service=haircut, token_prefix='E')
        north_desk = Counter.objects.create(business=business, branch=north, number=1, label='North Desk', is_active=True, is_open=True)
        south_desk = Counter.objects.create(business=business, branch=south, number=1, label='South Desk', is_active=True, is_open=False)
        CounterService.objects.create(counter=north_desk, branch_service=north_offering)
        code, north_id, south_id, east_id = business.business_code, north.pk, south.pk, east.pk

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(base_url=self._frontend_url)
                page.goto('/login')
                expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                page.get_by_label('Business code').fill(code)
                page.get_by_label('Email address').fill(email)
                page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                page.get_by_role('button', name='Sign in', exact=True).click()
                page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                nav = page.get_by_role('navigation', name='Main navigation')
                step = page.get_by_role('region', name='Recommended next step')
                tabs = ('Services', 'Branch offerings', 'Counter eligibility')

                def assert_tab(active):
                    for name in tabs:
                        expect(page.get_by_role('button', name=name, exact=True)).to_have_attribute(
                            'aria-pressed', 'true' if name == active else 'false', timeout=30000)

                # Direct links, refresh, and safe fallback for unknown tab values.
                page.goto('/app/services?tab=offerings')
                assert_tab('Branch offerings')
                for branch_name, token in [('North Branch', 'N-001'), ('South Branch', 'S-001'), ('East Branch', 'E-001')]:
                    expect(page.get_by_role('row').filter(has_text=branch_name).get_by_text(token, exact=True)).to_be_visible(timeout=30000)
                page.reload()
                assert_tab('Branch offerings')
                expect(page.get_by_role('row').filter(has_text='South Branch')).to_be_visible(timeout=30000)
                page.goto('/app/services?tab=mappings')
                assert_tab('Counter eligibility')
                expect(page.get_by_role('row').filter(has_text='North Desk').get_by_role('cell', name='Haircut', exact=True)).to_be_visible(timeout=30000)
                expect(page.get_by_role('row').filter(has_text='South Desk')).to_have_count(0)
                page.goto('/app/services?tab=invalid')
                assert_tab('Services')
                expect(page.get_by_role('row').filter(has_text='Haircut')).to_be_visible(timeout=30000)
                expect(page.get_by_role('row').filter(has_text='Billing')).to_be_visible(timeout=30000)

                # Case-insensitive search, empty results, clear action, and tab reset.
                search = page.get_by_role('textbox', name='Search', exact=True)
                search.fill('bIlLiNg')
                expect(page.get_by_role('row').filter(has_text='Billing')).to_be_visible()
                expect(page.get_by_role('row').filter(has_text='Haircut')).to_have_count(0)
                search.fill('nonexistent-service')
                expect(step.get_by_role('heading', name='No matching results', exact=True)).to_be_visible()
                step.get_by_role('button', name='Clear search', exact=True).click()
                expect(search).to_have_value('')
                expect(page.get_by_role('row').filter(has_text='Haircut')).to_be_visible()
                search.fill('nonexistent-service')
                page.get_by_role('button', name='Branch offerings', exact=True).click()
                assert_tab('Branch offerings')
                expect(search).to_have_value('')
                search.fill('South Branch')
                expect(page.get_by_role('row').filter(has_text='South Branch')).to_be_visible()
                expect(page.get_by_role('row').filter(has_text='North Branch')).to_have_count(0)
                expect(page.get_by_role('row').filter(has_text='East Branch')).to_have_count(0)
                page.get_by_role('button', name='Counter eligibility', exact=True).click()
                assert_tab('Counter eligibility')
                expect(search).to_have_value('')
                expect(page.get_by_role('row').filter(has_text='North Desk')).to_be_visible()

                # Counter filtering: same counter number in two different branches.
                nav.get_by_role('link', name='Counters', exact=True).click()
                branch_filter = page.get_by_role('combobox', name='Filter branch')
                north_row = page.get_by_role('row').filter(has_text='North Desk')
                south_row = page.get_by_role('row').filter(has_text='South Desk')
                expect(north_row).to_be_visible(timeout=30000)
                expect(south_row).to_be_visible(timeout=30000)
                expect(branch_filter).to_have_value('')
                branch_filter.select_option(str(north_id))
                expect(north_row).to_be_visible()
                expect(south_row).to_have_count(0)
                expect(north_row.get_by_role('link', name='Live queue', exact=True)).to_have_attribute('href', f'/app/queue?branch={north_id}')
                expect(step).to_have_count(0)  # Ready branch needs no setup guidance.
                branch_filter.select_option(str(south_id))
                expect(north_row).to_have_count(0)
                expect(south_row).to_be_visible()
                expect(step.get_by_role('heading', name='Connect a counter to a service', exact=True)).to_be_visible()
                expect(south_row.get_by_role('link', name='Live queue', exact=True)).to_have_attribute('href', f'/app/queue?branch={south_id}')

                # Empty branch has its own next step and the create form selects it.
                branch_filter.select_option(str(east_id))
                expect(north_row).to_have_count(0)
                expect(south_row).to_have_count(0)
                expect(step.get_by_role('heading', name='Create your first counter', exact=True)).to_be_visible()
                step.get_by_role('button', name='Create counter', exact=True).click()
                dialog = page.get_by_role('dialog', name='Create counter')
                expect(dialog.get_by_label('Branch', exact=False)).to_have_value(str(east_id))
                dialog.get_by_role('button', name='Cancel', exact=True).click()
                expect(dialog).to_have_count(0)
                branch_filter.select_option('')
                expect(north_row).to_be_visible()
                expect(south_row).to_be_visible()

                # Guidance link selects mappings tab; modal only offers same-branch services.
                branch_filter.select_option(str(south_id))
                step.get_by_role('link', name='Configure eligibility', exact=True).click()
                page.wait_for_url(re.compile(r'/app/services\?tab=mappings$'), timeout=30000)
                assert_tab('Counter eligibility')
                expect(page.get_by_role('row').filter(has_text='North Desk')).to_be_visible(timeout=30000)
                page.locator('.page-heading').get_by_role('button', name='Link counter to service', exact=True).click()
                dialog = page.get_by_role('dialog', name='Add counter mapping')
                counter_input = dialog.get_by_label('Counter', exact=False)
                offering_input = dialog.get_by_label('Eligible branch offering')
                counter_input.select_option(label='North Branch · North Desk')
                expect(offering_input.locator('option')).to_have_text(['Choose a service', 'Haircut (N)'])
                counter_input.select_option(label='South Branch · South Desk')
                expect(offering_input.locator('option')).to_have_text(['Choose a service', 'Billing (S)'])
                expect(offering_input).to_have_value('')
                offering_input.select_option(label='Billing (S)')
                dialog.get_by_role('button', name='Create', exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(page.get_by_role('row').filter(has_text='South Desk').get_by_role('cell', name='Billing', exact=True)).to_be_visible(timeout=30000)

                # Mapping updates the selected branch guidance without affecting north.
                nav.get_by_role('link', name='Counters', exact=True).click()
                expect(south_row).to_be_visible(timeout=30000)
                branch_filter.select_option(str(south_id))
                expect(step.get_by_role('heading', name='Ready to start serving', exact=True)).to_be_visible(timeout=30000)
                expect(south_row.get_by_text('Billing', exact=True)).to_be_visible()
                branch_filter.select_option(str(north_id))
                expect(north_row).to_be_visible()
                expect(step).to_have_count(0)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                if 'page' in locals():
                    try:
                        page.screenshot(path=str(journey.ARTIFACTS / 'v4-navigation-filters-failure.png'), full_page=True)
                    except Exception:
                        pass
                raise
            finally:
                browser.close()

        # Database checks outside Playwright's synchronous context.
        self.assertTrue(CounterService.objects.get(counter=south_desk, branch_service=south_offering).is_active)
        self.assertTrue(CounterService.objects.get(counter=north_desk, branch_service=north_offering).is_active)
        self.assertEqual(CounterService.objects.filter(counter__business=business).count(), 2)
        self.assertFalse(Counter.objects.filter(branch=east).exists())
        north_desk.refresh_from_db()
        south_desk.refresh_from_db()
        self.assertTrue(north_desk.is_open)
        self.assertFalse(south_desk.is_open)
