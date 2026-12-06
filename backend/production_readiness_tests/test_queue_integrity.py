"""API/service regression for retry, eligibility, configuration and reporting edges."""
import uuid
from django.test import TestCase, override_settings
from django.utils import timezone
from businesses.models import BranchService, CounterService, Service, Counter
from queues.models import Ticket, QueueDay, TicketEvent
from queues.services import call_next, join_queue
from qa_tests.test_api import SeededWorkspace, TEST_CACHE

@override_settings(CACHES=TEST_CACHE)
class QueueIntegrityTests(SeededWorkspace, TestCase):
    def join_api(self, guest=None, offering=None, request_id=None):
        guest=guest or self.fresh_client(); offering=offering or self.offering
        return self.api('POST', f'public/{offering.branch.business.slug}/{offering.branch.slug}/join/',
             {'branch_service_id':offering.pk,'request_id':str(request_id or uuid.uuid4())},client=guest)

    def test_C03_C06_replay_and_foreign_browser_request_id(self):
        guest=self.fresh_client(); rid=uuid.uuid4()
        first=self.json_data(self.expect(self.join_api(guest,request_id=rid),201))
        replay=self.json_data(self.expect(self.join_api(guest,request_id=rid),200))
        self.assertEqual(first['tracking_token'],replay['tracking_token'])
        for offering in [self.offering,self.foreign_offering]:
            r=self.expect(self.join_api(self.fresh_client(),offering,rid),409)
            self.assertNotIn(first['tracking_token'],str(r.content))
        self.assertEqual(Ticket.objects.count(),1)
        self.assertEqual(QueueDay.objects.get().last_number,1)
        self.assertEqual(TicketEvent.objects.filter(reason='JOINED').count(),1)

    def test_C04_browser_single_active_per_branch_not_business(self):
        guest=self.fresh_client(); service=Service.objects.create(business=self.business,name='Billing',slug='billing')
        other=BranchService.objects.create(branch=self.branch,service=service,token_prefix='B')
        self.expect(self.join_api(guest),201)
        self.expect(self.join_api(guest,other),409)
        # Current model constraint explicitly permits another branch in the same business.
        self.expect(self.join_api(guest,self.offering_other),201)
        self.assertEqual(Ticket.objects.count(),2)

    def test_C07_Q05_double_call_and_busy_counter_guards(self):
        self.expect(self.join_api(),201); self.expect(self.join_api(),201)
        path=f'counters/{self.counter.pk}/'
        called=self.json_data(self.expect(self.api('POST',path+'call-next/'),200))
        self.expect(self.api('POST',path+'call-next/'),409)
        self.expect(self.api('POST',path+'close/'),409)
        self.expect(self.api('PATCH',path,{'is_active':False,'is_open':False}),409)
        self.counter.refresh_from_db(); self.assertTrue(self.counter.is_open and self.counter.is_active)
        self.assertEqual(Ticket.objects.filter(status='WAITING').count(),1)
        self.assertEqual(TicketEvent.objects.filter(to_status='CALLED').count(),1)
        self.expect(self.api('POST',f"tickets/{called['id']}/start/"),200)
        self.expect(self.api('POST',f"tickets/{called['id']}/complete/"),200)

    def test_Q05_Q10_direct_patch_cannot_close_occupied_counter(self):
        self.expect(self.join_api(),201); call_next(self.counter,self.owner)
        self.expect(self.api('PATCH',f'counters/{self.counter.pk}/',{'is_open':False}),409)
        self.counter.refresh_from_db(); self.assertTrue(self.counter.is_open)

    def test_C09_sequence_beyond_999(self):
        # Boundary fixture, not 1,000 real Join requests.
        QueueDay.objects.create(branch_service=self.offering,local_date=timezone.localdate(),last_number=998)
        a=self.json_data(self.expect(self.join_api(),201)); b=self.json_data(self.expect(self.join_api(),201))
        self.assertEqual([a['display_token'],b['display_token']],['H-999','H-1000'])

    def test_Q01_Q02_interleaved_fifo_only_eligible(self):
        service=Service.objects.create(business=self.business,name='Billing',slug='billing')
        billing=BranchService.objects.create(branch=self.branch,service=service,token_prefix='B')
        first=self.new_ticket(offering=billing); second=self.new_ticket(); third=self.new_ticket(offering=billing)
        self.assertEqual(call_next(self.counter,self.owner).pk,second.pk)
        desk2=Counter.objects.create(business=self.business,branch=self.branch,number=2,label='Billing desk',is_open=True)
        CounterService.objects.create(counter=desk2,branch_service=billing)
        self.assertEqual(call_next(desk2,self.owner).pk,first.pk)
        third.refresh_from_db(); self.assertEqual(third.status,'WAITING')

    def test_Q03_P06_last_mapping_cannot_be_removed_with_active_ticket(self):
        self.expect(self.join_api(),201); ticket=call_next(self.counter,self.owner)
        mapping=CounterService.objects.get(counter=self.counter,branch_service=self.offering)
        self.expect(self.api('DELETE',f'counter-services/{mapping.pk}/'),409)
        self.expect(self.api('PATCH',f'counter-services/{mapping.pk}/',{'is_active':False}),409)
        self.expect(self.api('POST',f'tickets/{ticket.pk}/start/'),200)
        self.expect(self.api('POST',f'tickets/{ticket.pk}/complete/'),200)
        self.expect(self.api('DELETE',f'counter-services/{mapping.pk}/'),204)

    def test_Q04_disabled_service_existing_waiting_ticket_can_still_be_served(self):
        waiting=self.json_data(self.expect(self.join_api(),201))
        self.expect(self.api('PATCH',f'services/{self.service.pk}/',{'is_active':False}),200)
        self.expect(self.join_api(),409)
        # Audit requirement: disabling stops admission, not service of existing waiting tickets.
        called=self.json_data(self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/'),200))
        self.assertEqual(called['id'],waiting['id'])
        self.expect(self.api('POST',f"tickets/{called['id']}/start/"),200)
        self.expect(self.api('POST',f"tickets/{called['id']}/complete/"),200)

    def test_Q06_no_mapping_cannot_claim_ticket(self):
        CounterService.objects.filter(counter=self.counter).delete()
        self.expect(self.join_api(),201)
        r=self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/'),409)
        self.assertEqual(self.json_data(r)['code'],'QUEUE_EMPTY')
        self.assertEqual(Ticket.objects.get().status,'WAITING')

    def test_Q07_all_counters_closed_join_then_reopen(self):
        self.expect(self.api('POST',f'counters/{self.counter.pk}/close/'),200)
        self.expect(self.join_api(),201)
        self.expect(self.api('POST',f'counters/{self.counter.pk}/open/'),200)
        self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/'),200)

    def test_P04_history_prevents_branch_deletion(self):
        self.expect(self.join_api(),201); ticket=call_next(self.counter,self.owner)
        self.expect(self.api('POST',f'tickets/{ticket.pk}/start/'),200)
        self.expect(self.api('POST',f'tickets/{ticket.pk}/complete/'),200)
        self.expect(self.api('DELETE',f'branches/{self.branch.pk}/'),(400,409))
        self.assertTrue(Ticket.objects.filter(pk=ticket.pk,status='COMPLETED').exists())

    def test_D05_token_search_and_invalid_page(self):
        self.expect(self.join_api(),201)
        for search in ('h-001','%20H-001%20','001'):
            self.assertEqual(len(self.rows(self.expect(self.api('GET',f'tickets/?search={search}'),200))),1)
        self.assertEqual(self.rows(self.expect(self.api('GET','tickets/?search=H-invalid'),200)),[])
        self.expect(self.api('GET','tickets/?page=9999'),404)

    def test_Q04_disabled_offering_existing_waiting_ticket_can_still_be_served(self):
        waiting=self.json_data(self.expect(self.join_api(),201))
        self.expect(self.api('PATCH',f'branch-services/{self.offering.pk}/',{'is_active':False}),200)
        self.expect(self.join_api(),409)
        called=self.json_data(self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/'),200))
        self.assertEqual(called['id'],waiting['id'])
        self.expect(self.api('POST',f"tickets/{called['id']}/start/"),200)
        self.expect(self.api('POST',f"tickets/{called['id']}/complete/"),200)

    def test_P05_prefix_snapshot_survives_change_or_safe_rejection(self):
        ticket=self.json_data(self.expect(self.join_api(),201))
        r=self.expect(self.api('PATCH',f'branch-services/{self.offering.pk}/',{'token_prefix':'Z'}),(200,400,409))
        self.assertEqual(Ticket.objects.get(pk=ticket['id']).display_token,'H-001')
        # If rejected, persisted configuration must be unchanged.
        self.offering.refresh_from_db()
        self.assertEqual(self.offering.token_prefix,'Z' if r.status_code==200 else 'H')

    def test_D02_renamed_service_preserves_historical_ticket_and_counts(self):
        ticket=self.json_data(self.expect(self.join_api(),201))
        self.expect(self.api('PATCH',f'services/{self.service.pk}/',{'name':'Haircut renamed'}),200)
        row=self.json_data(self.expect(self.api('GET',f"public/tickets/{ticket['tracking_token']}/",client=self.fresh_client()),200))
        self.assertEqual(row['display_token'],'H-001')
        self.assertEqual(row['status'],'WAITING')
        report=self.json_data(self.expect(self.api('GET',f'reports/overview/?branch={self.branch.pk}'),200))
        self.assertEqual(report['total'],1); self.assertEqual(report['waiting'],1)
