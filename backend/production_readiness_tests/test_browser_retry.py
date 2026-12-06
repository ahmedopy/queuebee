"""C03/C05/U01: actual browser, server commits, response lost, same key retry.
Uses pre-established session to isolate lost response from first-cookie loss.
"""
import re
import uuid
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from accounts.models import Membership
from businesses.models import Business, Branch, Service, BranchService, Counter, CounterService, SaaSPlan, Subscription
from queues.models import Ticket, QueueDay, TicketEvent
from browser_tests import test_browser_journey as journey
from playwright.sync_api import sync_playwright, expect

class JoinRetryBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_C03_C05_U01_lost_response_reload_and_retry_same_ticket(self):
        owner=get_user_model().objects.create_user(email='retry-audit@queuebee.test',password='QueueBeeAudit!2026')
        business=Business.objects.create(name='Retry audit',slug='retry-audit',owner=owner)
        plan=SaaSPlan.objects.create(code='BUSINESS',name='Business',max_branches=3,max_counters=10,max_members=15)
        Subscription.objects.create(business=business,plan=plan)
        Membership.objects.create(user=owner,business=business,role='OWNER')
        branch=Branch.objects.create(business=business,name='North',slug='north')
        service=Service.objects.create(business=business,name='Haircut',slug='haircut')
        offering=BranchService.objects.create(branch=branch,service=service,token_prefix='H')
        desk=Counter.objects.create(business=business,branch=branch,number=1,label='Desk',is_open=True)
        CounterService.objects.create(counter=desk,branch_service=offering)
        session=SessionStore(); session['queuebee_browser_uuid']=str(uuid.uuid4()); session.create()
        session_key=session.session_key
        join_path='/api/v1/public/retry-audit/north/join/'
        pattern=re.compile(re.escape(join_path)+r'(?:\?.*)?$')
        seen=[]; committed=[]
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            context=browser.new_context(base_url=self._frontend_url)
            try:
                context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':session_key,'url':self._frontend_url}])
                page=context.new_page(); page.goto('/q/retry-audit/north')
                button=page.get_by_role('button',name=re.compile('Join this queue'))
                expect(button).to_be_enabled(timeout=30000)
                def lost_response(route):
                    seen.append(route.request.post_data_json['request_id'])
                    response=route.fetch()
                    self.assertEqual(response.status,201)
                    committed.append(response.json()['tracking_token'])
                    route.abort('failed')
                page.route(pattern,lost_response)
                button.click(); expect(page.locator('.notice-error')).to_be_visible(timeout=30000)
                self.assertEqual(len(committed),1)
                page.unroute(pattern,lost_response)
                page.reload(); expect(button).to_be_enabled(timeout=30000)
                with page.expect_response(lambda r:join_path in r.url and r.request.method=='POST',timeout=30000) as result:
                    button.click()
                response=result.value; seen.append(response.request.post_data_json['request_id'])
                self.assertEqual(response.status,200)
                self.assertEqual(response.json()['tracking_token'],committed[0]); self.assertEqual(seen[0],seen[1])
                page.wait_for_url(re.compile(r'/t/'+re.escape(committed[0])+r'$'),timeout=30000)
                expect(page.locator('.ticket-hero h1')).to_have_text('H-001',timeout=30000)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True,exist_ok=True)
                try: page.screenshot(path=str(journey.ARTIFACTS/'audit-join-retry-failure.png'),full_page=True)
                except Exception: pass
                raise
            finally:
                browser.close()
        self.assertEqual(Ticket.objects.filter(business=business).count(),1)
        self.assertEqual(QueueDay.objects.get(branch_service=offering).last_number,1)
        self.assertEqual(TicketEvent.objects.filter(ticket__business=business,reason='JOINED').count(),1)
