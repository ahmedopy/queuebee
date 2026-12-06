"""Chunk 8F: branch QR rendering, download and public navigation. Run with backend.browser_test_settings; test database only."""
import re
import uuid

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import (Branch, BranchService, Business, Counter,
                               CounterService, SaaSPlan, Service, Subscription)
from browser_tests import test_browser_journey as journey

from pathlib import Path
from tempfile import TemporaryDirectory
from struct import unpack
from queues.models import Ticket

class V4QRBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_branch_qr_render_download_and_join(self):
        suffix = uuid.uuid4().hex[:9]
        email = f'{suffix}@queuebee.test'
        password = 'QueueBeeV4Browser!2026'
        owner = get_user_model().objects.create_user(email=email, password=password)
        business = Business.objects.create(name='V4 Regression', slug=f'v4-regression-{suffix}', owner=owner)
        plan = SaaSPlan.objects.create(code='BUSINESS', name='Business', max_branches=3,
                                       max_counters=10, max_members=15)
        Subscription.objects.create(business=business, plan=plan)
        Membership.objects.create(user=owner, business=business, role='OWNER')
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
                context = browser.new_context(base_url=self._frontend_url, accept_downloads=True,
                                              permissions=['clipboard-read', 'clipboard-write'])
                page = context.new_page()
                page.goto('/login')
                expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                page.get_by_label('Business code').fill(code)
                page.get_by_label('Email address').fill(email)
                page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                page.get_by_role('button', name='Sign in', exact=True).click()
                page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                page.get_by_role('navigation', name='Main navigation').get_by_role('link', name='Branches', exact=True).click()
                png_payloads = []
                with TemporaryDirectory() as tmp:
                    for branch_name, branch_slug in [('North Branch', 'north'), ('South Branch', 'south')]:
                        row = page.get_by_role('row').filter(has_text=branch_name)
                        expect(row).to_be_visible(timeout=30000)
                        row.get_by_role('button', name='QR code', exact=True).click()
                        dialog = page.get_by_role('dialog', name=f'{branch_name} · Customer QR')
                        expect(dialog).to_be_visible()
                        url = f'{self._frontend_url}/q/{slug}/{branch_slug}'
                        expect(dialog.locator('.qr-url')).to_have_text(url, timeout=30000)
                        image = dialog.get_by_role('img', name=f'QR code for {branch_name}', exact=True)
                        expect(image).to_be_visible(timeout=30000)
                        page.wait_for_function("""name => { const img = Array.from(document.images).find(i => i.alt === name); return img && img.complete && img.naturalWidth > 0; }""", arg=f'QR code for {branch_name}', timeout=30000)
                        expect(image).to_have_attribute('src', re.compile(r'^data:image/png;base64,'))
                        download_button = dialog.get_by_role('button', name='Download PNG', exact=True)
                        expect(download_button).to_be_enabled()
                        with page.expect_download(timeout=30000) as event:
                            download_button.click()
                        download = event.value
                        expected_name = f'queuebee-{branch_name.lower().replace(" ", "-")}-qr.png'
                        self.assertEqual(download.suggested_filename, expected_name)
                        target = Path(tmp) / expected_name
                        download.save_as(target)
                        payload = target.read_bytes()
                        self.assertEqual(payload[:8], b'\x89PNG\r\n\x1a\n')
                        self.assertEqual(payload[12:16], b'IHDR')
                        self.assertEqual(unpack('>II', payload[16:24]), (360, 360))
                        png_payloads.append(payload)
                        dialog.get_by_role('button', name='Copy link', exact=True).click()
                        page.wait_for_function('async expected => (await navigator.clipboard.readText()) === expected', arg=url, timeout=10000)
                        link = dialog.get_by_role('link', name='Open', exact=True)
                        expect(link).to_have_attribute('href', f'/q/{slug}/{branch_slug}')
                        with page.expect_popup() as popup_event:
                            link.click()
                        popup = popup_event.value
                        popup.wait_for_url(url, timeout=30000)
                        expect(popup.get_by_text('Haircut', exact=True).first).to_be_visible(timeout=30000)
                        popup.close()
                        page.bring_to_front()
                        dialog.get_by_role('button', name='Close dialog').click()
                        expect(dialog).to_have_count(0)
                self.assertNotEqual(png_payloads[0], png_payloads[1], 'Distinct branches must not share a QR image')
                # The public URL also works in an anonymous browser context.
                customer = browser.new_page(base_url=self._frontend_url)
                customer.goto(f'/q/{slug}/south')
                expect(customer.get_by_text('Haircut', exact=True).first).to_be_visible(timeout=30000)
                customer.get_by_role('button', name=re.compile('Join this queue')).click()
                customer.wait_for_url(re.compile(r'/t/[0-9a-f-]{36}'), timeout=30000)
                expect(customer.locator('.ticket-hero h1')).to_have_text('S-001', timeout=30000)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, failed_page in [('owner', page), ('customer', customer)]:
                    if failed_page is not None:
                        try:
                            failed_page.screenshot(path=str(journey.ARTIFACTS / f'v4-qr-{label}-failure.png'), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        ticket = Ticket.objects.get(business=business)
        self.assertEqual(ticket.branch_id, south.pk)
        self.assertEqual(ticket.status, Ticket.Status.WAITING)
