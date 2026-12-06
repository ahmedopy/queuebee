"""Chunk 8H: short desktop and mobile interaction. Run with backend.browser_test_settings; test database only."""
import re
import uuid

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import (Branch, BranchService, Business, Counter,
                               CounterService, SaaSPlan, Service, Subscription)
from browser_tests import test_browser_journey as journey


class V4ResponsiveBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_short_desktop_and_mobile_layout(self):
        suffix = uuid.uuid4().hex[:9]
        email = f'{suffix}@queuebee.test'
        password = 'QueueBeeV4Browser!2026'
        owner = get_user_model().objects.create_user(email=email, password=password)
        business = Business.objects.create(name='V4 Regression', slug=f'v4-regression-{suffix}', owner=owner)
        plan = SaaSPlan.objects.create(code='BUSINESS', name='Business', max_branches=3,
                                       max_counters=10, max_members=15)
        Subscription.objects.create(business=business, plan=plan)
        Membership.objects.create(
            user=owner,
            business=business,
            role='OWNER',
            all_branches=True,
        )
        north = Branch.objects.create(business=business, name='North Branch', slug='north')
        south = Branch.objects.create(business=business, name='South Branch', slug='south')
        service = Service.objects.create(business=business, name='Haircut', slug='haircut')
        offering = BranchService.objects.create(branch=north, service=service, token_prefix='N')
        BranchService.objects.create(branch=south, service=service, token_prefix='S')
        desk = Counter.objects.create(business=business, branch=north, number=1,
                                      label='North Desk', is_active=True, is_open=True)
        CounterService.objects.create(counter=desk, branch_service=offering)
        code, slug, north_id, desk_id = business.business_code, business.slug, north.pk, desk.pk

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = customer = None
            try:
                page = browser.new_page(base_url=self._frontend_url, viewport={'width':1280, 'height':512})
                page.goto('/login')
                expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                page.get_by_label('Business code').fill(code)
                page.get_by_label('Email address').fill(email)
                page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                page.get_by_role('button', name='Sign in', exact=True).click()
                page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                nav = page.get_by_role('navigation', name='Main navigation')
                account_menu = page.get_by_role(
                    'button',
                    name='Open account menu',
                    exact=True,
                )

                signout = page.get_by_role(
                    'button',
                    name='Sign out',
                    exact=True,
                )
                def assert_inside(locator):
                    expect(locator).to_be_visible(timeout=30000)
                    bounds = locator.bounding_box()
                    self.assertIsNotNone(bounds)
                    viewport = page.viewport_size
                    self.assertGreaterEqual(bounds['x'], -1)
                    self.assertGreaterEqual(bounds['y'], -1)
                    self.assertLessEqual(bounds['x'] + bounds['width'], viewport['width'] + 1)
                    self.assertLessEqual(bounds['y'] + bounds['height'], viewport['height'] + 1)
                def assert_no_page_overflow():
                    dimensions = page.evaluate("""() => ({ width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth })""")
                    self.assertLessEqual(dimensions['scroll'], dimensions['width'] + 1, dimensions)
                # All owner links remain reachable at 512px.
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

                assert_no_page_overflow()
                nav.get_by_role('link', name='Counters', exact=True).click()
                expect(page.get_by_role('heading', name='Counters', exact=True, level=1)).to_be_visible(timeout=30000)
                expect(page.get_by_role('row').filter(has_text='North Desk')).to_be_visible(timeout=30000)
                page.get_by_role('combobox', name='Filter branch').select_option(label='South Branch')
                step = page.get_by_role('region', name='Recommended next step')
                cta = step.get_by_role('button', name='Create counter', exact=True)
                cta.scroll_into_view_if_needed()
                assert_inside(cta)
                assert_no_page_overflow()
                cta.click()
                dialog = page.get_by_role('dialog', name='Create counter')
                assert_inside(dialog)
                cancel = dialog.get_by_role('button', name='Cancel', exact=True)
                cancel.scroll_into_view_if_needed()
                assert_inside(cancel)
                cancel.click()
                expect(dialog).to_have_count(0)

                # Mobile: sidebar is off-canvas initially, opens and closes on navigation.
                page.set_viewport_size({'width':390, 'height':844})
                page.goto('/app/counters')
                expect(page.get_by_role('heading', name='Counters', exact=True, level=1)).to_be_visible(timeout=30000)
                assert_account_menu_accessible()

                sidebar = page.locator('.sidebar')
                expect(sidebar).not_to_have_class(re.compile(r'\bsidebar-open\b'))
                page.wait_for_function('() => document.querySelector(".sidebar").getBoundingClientRect().right <= 1')
                page.get_by_role(
                    'button',
                    name='Open navigation menu',
                    exact=True,
                ).click()
                expect(sidebar).to_have_class(re.compile(r'\bsidebar-open\b'))
                page.wait_for_function('() => Math.abs(document.querySelector(".sidebar").getBoundingClientRect().left) <= 1')
                nav.get_by_role('link', name='Team members', exact=True).click()
                expect(page.get_by_role('heading', name='Team members', exact=True, level=1)).to_be_visible(timeout=30000)
                expect(sidebar).not_to_have_class(re.compile(r'\bsidebar-open\b'))
                page.locator('.page-heading').get_by_role('button', name='Create team account', exact=True).click()
                modal = page.get_by_role('dialog', name='Create team account')
                assert_inside(modal)
                create = modal.get_by_role('button', name='Create login', exact=True)
                create.scroll_into_view_if_needed()
                assert_inside(create)
                modal.get_by_role('button', name='Cancel', exact=True).click()
                expect(modal).to_have_count(0)
                assert_no_page_overflow()
                # Empty-state guidance remains usable at mobile width.
                page.goto('/app/counters')
                expect(page.get_by_role('row').filter(has_text='North Desk')).to_be_visible(timeout=30000)
                page.get_by_role('combobox', name='Filter branch').select_option(label='South Branch')
                expect(cta).to_be_visible(timeout=30000)
                cta.scroll_into_view_if_needed()
                assert_inside(cta)
                assert_no_page_overflow()
                cta.click()
                expect(dialog).to_be_visible()
                dialog.get_by_role('button', name='Close dialog', exact=True).click()
                expect(dialog).to_have_count(0)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, failed_page in [('owner', page), ('customer', customer)]:
                    if failed_page is not None:
                        try:
                            failed_page.screenshot(path=str(journey.ARTIFACTS / f'v4-responsive-{label}-failure.png'), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        self.assertEqual(Counter.objects.filter(business=business).count(), 1)
        self.assertEqual(Membership.objects.filter(business=business).count(), 1)
