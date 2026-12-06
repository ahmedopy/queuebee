"""Real PostgreSQL API concurrency; no SQLite fallback, no retry wrapper."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase, override_settings
from django.contrib.auth import get_user_model
from accounts.models import Membership
from businesses.models import Branch, Counter, CounterService
from queues.models import Ticket, TicketEvent, QueueDay
from queues.services import join_queue
from queues.tasks import expire_called_tickets
from qa_tests.test_api import SeededWorkspace, TEST_CACHE, PASSWORD
from django.utils import timezone
from datetime import timedelta

@override_settings(CACHES=TEST_CACHE)
class PostgresRaceTests(SeededWorkspace, TransactionTestCase):
    def setUp(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires dedicated PostgreSQL audit settings; SQLite is not evidence')
        if not str(connection.settings_dict['NAME']).startswith('test_qb_audit_'):
            self.fail('Refusing to run outside the dedicated audit test database')
        type(self).setUpTestData()
        super().setUp()

    def parallel(self, n, fn):
        gate=Barrier(n)
        def run(i):
            close_old_connections()
            try:
                gate.wait(timeout=30)
                return fn(i)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=n) as pool:
            return [future.result(timeout=120) for future in [pool.submit(run,i) for i in range(n)]]

    def public_join(self, client, rid, offering=None):
        offering=offering or self.offering
        return self.api('POST', f'public/{self.business.slug}/{offering.branch.slug}/join/',
            {'branch_service_id':offering.pk,'request_id':str(rid)},client=client)

    def owner_clients(self,n=2):
        clients=[self.fresh_client(user=self.owner,business=self.business) for _ in range(n)]
        for c in clients: self.csrf(c)
        return clients

    def guest_clients(self,n):
        clients=[self.fresh_client() for _ in range(n)]
        for c in clients: self.csrf(c)
        return clients

    def test_C01_25_simultaneous_public_joins(self):
        clients=self.guest_clients(25); ids=[uuid.uuid4() for _ in clients]
        results=self.parallel(25,lambda i:self.public_join(clients[i],ids[i]))
        self.assertEqual([r.status_code for r in results],[201]*25)
        self.assertEqual(list(Ticket.objects.order_by('number').values_list('number',flat=True)),list(range(1,26)))
        self.assertEqual(QueueDay.objects.get().last_number,25)
        self.assertEqual(TicketEvent.objects.filter(reason='JOINED').count(),25)

    def test_C02_two_counters_one_last_waiting_ticket(self):
        ticket=self.new_ticket(); desk2=Counter.objects.create(business=self.business,branch=self.branch,number=2,label='Second',is_open=True)
        CounterService.objects.create(counter=desk2,branch_service=self.offering)
        clients=self.owner_clients(); desks=[self.counter,desk2]
        results=self.parallel(2,lambda i:self.api('POST',f'counters/{desks[i].pk}/call-next/',client=clients[i]))
        self.assertEqual(sorted(r.status_code for r in results),[200,409]); ticket.refresh_from_db()
        self.assertEqual(ticket.status,'CALLED'); self.assertEqual(ticket.events.filter(to_status='CALLED').count(),1)

    def test_C03_concurrent_identical_request_replays_original(self):
        # Two independent clients share an already-established signed session.
        from django.conf import settings
        guest=self.guest_clients(1)[0]; session=guest.session
        session['queuebee_browser_uuid']=str(uuid.uuid4()); session.save()
        other=self.fresh_client(); other.cookies.update(guest.cookies)
        rid=uuid.uuid4(); clients=[guest,other]
        results=self.parallel(2,lambda i:self.public_join(clients[i],rid))
        self.assertEqual(sorted(r.status_code for r in results),[200,201])
        self.assertEqual(len({r.json()['tracking_token'] for r in results}),1)
        self.assertEqual(Ticket.objects.count(),1); self.assertEqual(QueueDay.objects.get().last_number,1)

    def test_C04_two_same_browser_requests_only_one_active_in_branch(self):
        guest=self.guest_clients(1)[0]; session=guest.session
        session['queuebee_browser_uuid']=str(uuid.uuid4()); session.save()
        other=self.fresh_client(); other.cookies.update(guest.cookies)
        clients=[guest,other]; ids=[uuid.uuid4(),uuid.uuid4()]
        results=self.parallel(2,lambda i:self.public_join(clients[i],ids[i]))
        self.assertEqual(sorted(r.status_code for r in results),[201,409]); self.assertEqual(Ticket.objects.count(),1)

    def test_T08_two_concurrent_queue_day_closes(self):
        self.expect(self.public_join(self.guest_clients(1)[0],uuid.uuid4()),201)
        day=QueueDay.objects.get(); clients=self.owner_clients()
        results=self.parallel(2,lambda i:self.api('POST',f'queue-days/{day.pk}/close/',client=clients[i]))
        self.assertEqual([r.status_code for r in results],[200,200])
        self.assertEqual(sorted(r.json()['expired_count'] for r in results),[0,1]); self.assertEqual(TicketEvent.objects.filter(to_status='EXPIRED').count(),1)

    def test_U06_call_cancel_race(self):
        guest=self.guest_clients(1)[0]; self.expect(self.public_join(guest,uuid.uuid4()),201); ticket=Ticket.objects.get()
        owner=self.owner_clients(1)[0]
        def attempt(i):
            return self.api('POST',f'counters/{self.counter.pk}/call-next/',client=owner) if i==0 else self.api('POST',f'public/tickets/{ticket.tracking_token}/cancel/',client=guest)
        responses=self.parallel(2,attempt)
        self.assertEqual(sorted(r.status_code for r in responses),[200,409]); ticket.refresh_from_db()
        self.assertIn(ticket.status,('CALLED','CANCELLED')); self.assertEqual(ticket.events.count(),2)

    def test_C08_D04_concurrent_complete_and_no_show(self):
        ticket=self.new_ticket(counter=self.counter,state=Ticket.Status.SERVING); clients=self.owner_clients()
        actions=['complete','no-show']
        results=self.parallel(2,lambda i:self.api('POST',f'tickets/{ticket.pk}/{actions[i]}/',client=clients[i]))
        self.assertEqual([r.status_code for r in results],[200,409]); ticket.refresh_from_db(); self.assertEqual(ticket.status,'COMPLETED')
        self.assertEqual(ticket.events.count(),1); self.assertEqual(ticket.events.get().actor_id,self.owner.pk)

    def test_P01_concurrent_final_branch_slot(self):
        clients=self.owner_clients()
        results=self.parallel(2,lambda i:self.api('POST','branches/',{'name':f'Extra {i}','slug':f'extra-{i}'},client=clients[i]))
        self.assertEqual(sorted(r.status_code for r in results),[201,409]); self.assertEqual(Branch.objects.filter(business=self.business,is_active=True).count(),3)

    def test_P01_concurrent_final_counter_slot(self):
        # Existing active counters = 2; plan reduced to 3 for this fixture.
        self.business_plan.max_counters=3; self.business_plan.save(update_fields=['max_counters'])
        clients=self.owner_clients()
        results=self.parallel(2,lambda i:self.api('POST','counters/',{'branch':self.branch.pk,'number':i+2,'label':f'Extra {i}'},client=clients[i]))
        self.assertEqual(sorted(r.status_code for r in results),[201,409]); self.assertEqual(Counter.objects.filter(business=self.business,is_active=True).count(),3)

    def test_P01_concurrent_final_member_slot(self):
        self.business_plan.max_members=4; self.business_plan.save(update_fields=['max_members']); clients=self.owner_clients()
        emails=[f'race-new-{i}@queuebee.test' for i in range(2)]
        results=self.parallel(2,lambda i:self.api('POST','memberships/',{'email':emails[i],'temporary_password':PASSWORD,'role':'STAFF','branch':self.branch.pk},client=clients[i]))
        self.assertEqual(sorted(r.status_code for r in results),[201,409]); self.assertEqual(Membership.objects.filter(business=self.business,is_active=True).count(),4)
        self.assertEqual(get_user_model().objects.filter(email__in=emails).count(),1)

    def test_T04_start_at_4m59_races_no_show_at_cutoff(self):
        from unittest.mock import patch
        from threading import local
        called=timezone.now()
        ticket=self.new_ticket(counter=self.counter,state=Ticket.Status.CALLED)
        Ticket.objects.filter(pk=ticket.pk).update(called_at=called)
        client=self.owner_clients(1)[0]; clock=local()
        original_now=timezone.now
        def now():
            return getattr(clock,'value',None) or original_now()
        def attempt(i):
            clock.value=called+timedelta(seconds=299 if i==0 else 300)
            return self.api('POST',f'tickets/{ticket.pk}/start/',client=client) if i==0 else expire_called_tickets.run()
        with patch('django.utils.timezone.now',side_effect=now):
            started,expired=self.parallel(2,attempt)
        ticket.refresh_from_db()
        if ticket.status=='SERVING':
            self.assertEqual((started.status_code,expired),(200,0))
        else:
            self.assertEqual(ticket.status,'NO_SHOW'); self.assertEqual((started.status_code,expired),(409,1))
        self.assertEqual(ticket.events.count(),1)
