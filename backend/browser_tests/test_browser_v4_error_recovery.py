"""Chunk 8G: injected HTTP errors, real API retry and polling recovery. Run with backend.browser_test_settings; test database only."""
import re
import uuid

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import (Branch, BranchService, Business, Counter,
                               CounterService, SaaSPlan, Service, Subscription)
from browser_tests import test_browser_journey as journey

from urllib.parse import urlsplit
from queues.models import Ticket, TicketEvent

class V4ErrorRecoveryBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_live_queue_errors_and_customer_polling_recovery(self):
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
                page = browser.new_page(base_url=self._frontend_url)
                page.goto('/login')
                expect(page.get_by_role('heading', name='Welcome back')).to_be_visible(timeout=30000)
                page.get_by_label('Business code').fill(code)
                page.get_by_label('Email address').fill(email)
                page.get_by_label(re.compile(r'^Password\s*\*?$')).fill(password)
                page.get_by_role('button', name='Sign in', exact=True).click()
                page.wait_for_url(re.compile(r'/app(?:\?.*)?$'), timeout=30000)
                page.goto(f'/app/queue?branch={north_id}')
                card = page.locator('.counter-card').filter(has_text='North Desk')
                call = card.get_by_role('button', name='Call next', exact=True)
                expect(call).to_be_enabled(timeout=30000)
                customer = browser.new_page(base_url=self._frontend_url)
                customer.goto(f'/q/{slug}/north')
                expect(customer.get_by_text('Haircut', exact=True).first).to_be_visible(timeout=30000)
                customer.get_by_role('button', name=re.compile('Join this queue')).click()
                customer.wait_for_url(re.compile(r'/t/[0-9a-f-]{36}'), timeout=30000)
                tracking_path = f'/api/v1/public/tickets/{urlsplit(customer.url).path.split("/")[-1]}/'
                expect(customer.locator('.ticket-hero h1')).to_have_text('N-001', timeout=30000)
                page.bring_to_front()
                waiting = page.locator('.queue-column.is-waiting .ticket-card').filter(has_text='N-001')
                called = page.locator('.queue-column.is-called .ticket-card').filter(has_text='N-001')
                expect(waiting).to_be_visible(timeout=30000)
                alert = page.locator('main .notice-error')
                # Inject errors only on the exact mutation; all reads are real Django responses.
                call_path = f'/api/v1/counters/{desk_id}/call-next/'
                call_pattern = re.compile(re.escape(call_path) + r'(?:\?.*)?$')
                failure = {'status': 403, 'hits': 0}
                def fail_call(route):
                    if route.request.method != 'POST':
                        route.continue_()
                        return
                    failure['hits'] += 1
                    status = failure['status']
                    route.fulfill(status=status, json={'code': f'TEST_HTTP_{status}', 'detail': f'Injected request failure {status}'})
                page.route(call_pattern, fail_call)
                for index, status in enumerate((403, 409, 500), 1):
                    failure['status'] = status
                    call.click()
                    expect(alert).to_contain_text(f'Injected request failure {status}', timeout=30000)
                    expect(call).to_be_enabled(timeout=30000)
                    expect(waiting).to_be_visible()
                    expect(called).to_have_count(0)
                    self.assertEqual(failure['hits'], index)
                page.unroute(call_pattern, fail_call)

                # Successful real mutation clears the action error. Temporarily break tracking GETs.
                tracking_pattern = re.compile(re.escape(tracking_path) + r'(?:\?.*)?$')
                tracking_failures = {'count': 0}
                def fail_tracking(route):
                    if route.request.method == 'GET':
                        tracking_failures['count'] += 1
                        route.abort('failed')
                    else:
                        route.continue_()
                customer.route(tracking_pattern, fail_tracking)
                customer.bring_to_front()
                expect(customer.locator('.notice-error')).to_contain_text('Connection issue', timeout=30000)
                expect(customer.locator('.ticket-hero h1')).to_have_text('N-001')
                expect(customer.get_by_role('heading', name="You're in the queue!")).to_be_visible()
                expect(customer.get_by_text('Connection interrupted — last known status shown', exact=True)).to_be_visible()
                self.assertGreater(tracking_failures['count'], 0)
                page.bring_to_front()
                call.click()
                expect(called).to_be_visible(timeout=30000)
                expect(waiting).to_have_count(0)
                expect(call).to_be_disabled()
                expect(alert).to_have_count(0)
                customer.bring_to_front()
                expect(customer.get_by_role('heading', name="You're in the queue!")).to_be_visible()
                # Recover automatically on next polling request, without refresh or reload.
                customer.unroute(tracking_pattern, fail_tracking)
                expect(customer.get_by_role('heading', name="It's your turn!")).to_be_visible(timeout=30000)
                expect(customer.locator('.notice-error')).to_have_count(0)
                expect(customer.get_by_text('Counter 1', exact=True)).to_be_visible()
                expect(customer.get_by_text('Automatically checking for updates every 8 seconds', exact=True)).to_be_visible()

                # Staff-side GET failure must retain the active queue, then recover via Retry.
                page.bring_to_front()
                list_pattern = re.compile(r'/api/v1/tickets/\?.*$')
                list_failures = {'count': 0}
                def fail_list(route):
                    if route.request.method == 'GET':
                        list_failures['count'] += 1
                        route.fulfill(status=500, content_type='text/html', body='<html>Test server error</html>')
                    else:
                        route.continue_()
                page.route(list_pattern, fail_list)
                expect(alert).to_contain_text('Unexpected server response', timeout=30000)
                expect(called).to_be_visible()
                expect(call).to_be_disabled()
                self.assertGreater(list_failures['count'], 0)
                page.unroute(list_pattern, fail_list)
                if alert.is_visible():
                    alert.get_by_role('button', name='Retry', exact=True).click()
                expect(alert).to_have_count(0, timeout=30000)
                expect(called).to_be_visible()
                called.get_by_role('button', name='Start service', exact=True).click()
                serving = page.locator('.queue-column.is-serving .ticket-card').filter(has_text='N-001')
                expect(serving).to_be_visible(timeout=30000)
                serving.get_by_role('button', name='Complete service', exact=True).click()
                expect(serving).to_have_count(0, timeout=30000)
                expect(call).to_be_enabled(timeout=30000)
                customer.bring_to_front()
                expect(customer.get_by_role('heading', name='All done. Thank you!')).to_be_visible(timeout=30000)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, failed_page in [('owner', page), ('customer', customer)]:
                    if failed_page is not None:
                        try:
                            failed_page.screenshot(path=str(journey.ARTIFACTS / f'v4-error-recovery-{label}-failure.png'), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        ticket = Ticket.objects.get(business=business)
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertEqual(list(TicketEvent.objects.filter(ticket=ticket).order_by('id').values_list('to_status', flat=True)),
                         ['WAITING', 'CALLED', 'SERVING', 'COMPLETED'])
