"""T01, T02, T03 (task only), T05 (batch only), T06, T07, T09, T10, T11/O10 (task only)."""
import uuid
from datetime import datetime, timedelta, timezone as utc_timezone
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.utils import timezone
from businesses.models import Counter, CounterService
from queues.models import Ticket, TicketEvent, QueueDay
from queues.services import join_queue, call_next, transition_ticket, ticket_ahead
from queues.tasks import expire_called_tickets, expire_previous_day_tickets
from qa_tests.test_api import SeededWorkspace, TEST_CACHE

@override_settings(CACHES=TEST_CACHE)
class ClockTaskTests(SeededWorkspace, TestCase):
    def join(self, offering=None):
        offering = offering or self.offering
        return join_queue(business=self.business, branch=offering.branch,
                          branch_service_id=offering.pk, browser_id=uuid.uuid4(), request_id=uuid.uuid4())[0]

    def test_T01_T10_dhaka_midnight_and_year_boundary(self):
        # 17:59:59 UTC = 23:59:59 Dhaka; 18:00:01 UTC = next day 00:00:01.
        before = datetime(2026, 12, 31, 17, 59, 59, tzinfo=utc_timezone.utc)
        after = before + timedelta(seconds=2)
        with timezone.override('UTC'):
            with patch('django.utils.timezone.now', return_value=before):
                old = self.join(); self.assertEqual(self.join().number, 2)
            with patch('django.utils.timezone.now', return_value=after):
                new = self.join()
                self.assertEqual(new.display_token, 'H-001')
                self.assertEqual(ticket_ahead(new), 0)
        self.assertEqual(str(old.queue_date), '2026-12-31')
        self.assertEqual(str(new.queue_date), '2027-01-01')
        self.assertEqual(list(QueueDay.objects.filter(branch_service=self.offering).order_by('local_date').values_list('last_number', flat=True)), [2,1])

    
    def test_T02_previous_day_called_expires_serving_completes(self):
        before = datetime(
            2026, 12, 31, 17, 59, 59,
            tzinfo=utc_timezone.utc
        )

        desk2 = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label='Second',
            is_open=True
        )

        CounterService.objects.create(
            counter=desk2,
            branch_service=self.offering
        )

        with patch('django.utils.timezone.now', return_value=before):
            first, second = self.join(), self.join()

            call_next(self.counter, self.owner)
            call_next(desk2, self.owner)

            transition_ticket(
                second.pk,
                Ticket.Status.SERVING,
                actor=self.owner
            )

        with patch(
            'django.utils.timezone.now',
            return_value=before + timedelta(seconds=2)
        ):
            self.assertEqual(
                expire_previous_day_tickets.run(), 1
            )

            # Create a valid session within the mocked date.
            self.as_owner()

            self.expect(
                self.api(
                    'POST',
                    f'tickets/{second.pk}/complete/'
                ),
                200
            )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertEqual(first.status, Ticket.Status.EXPIRED)
        self.assertEqual(second.status, Ticket.Status.COMPLETED)

        self.assertEqual(
            first.events.filter(reason='AUTO_EXPIRED').count(),
            1
        )

    def test_T03_T11_no_show_threshold_and_repeat(self):
        # Fixed daytime clock avoids accidental midnight rollover.
        at = datetime(
            2026, 12, 30, 10, 0, 0,
            tzinfo=utc_timezone.utc
        )

        # Create the ticket using the actual queue lifecycle,
        # keeping QueueDay and BranchService numbering synchronized.
        with patch('django.utils.timezone.now', return_value=at):
            ticket = self.join()
            called = call_next(self.counter, self.owner)

            self.assertEqual(called.pk, ticket.pk)
            self.assertEqual(called.status, Ticket.Status.CALLED)
            self.assertEqual(ticket.number, 1)

        # Before five minutes: must not expire.
        with patch(
            'django.utils.timezone.now',
            return_value=at + timedelta(minutes=4, seconds=59)
        ):
            self.assertEqual(expire_called_tickets.run(), 0)

            ticket.refresh_from_db()
            self.assertEqual(ticket.status, Ticket.Status.CALLED)

        # Exactly five minutes: must expire.
        with patch(
            'django.utils.timezone.now',
            return_value=at + timedelta(minutes=5)
        ):
            self.assertEqual(expire_called_tickets.run(), 1)

            ticket.refresh_from_db()
            self.assertEqual(ticket.status, Ticket.Status.NO_SHOW)
            closed = ticket.closed_at

            self.assertIsNotNone(closed)

        # Repeated execution must not create duplicate events.
        with patch(
            'django.utils.timezone.now',
            return_value=at + timedelta(minutes=10)
        ):
            self.assertEqual(expire_called_tickets.run(), 0)

            ticket.refresh_from_db()
            self.assertEqual(ticket.closed_at, closed)

            self.assertEqual(
                ticket.events.filter(reason='AUTO_NO_SHOW').count(),
                1
            )

            # Counter must be available for the next customer.
            next_ticket = self.join()

            self.assertEqual(next_ticket.number, 2)

            next_called = call_next(self.counter, self.owner)

            self.assertEqual(next_called.pk, next_ticket.pk)
            self.assertEqual(
                next_called.status,
                Ticket.Status.CALLED
            )

    def test_T05_O10_T11_1200_previous_day_batch_drains(self):
        yesterday=timezone.localdate()-timedelta(days=1)
        # Waiting backlog: 1,200 tickets on one offering, unique browser/request UUIDs.
        Ticket.objects.bulk_create([Ticket(business=self.business,branch=self.branch,service=self.service,
            branch_service=self.offering,queue_date=yesterday,number=i,prefix_snapshot='H',
            request_id=uuid.uuid4(),browser_session_id=uuid.uuid4()) for i in range(1,1201)],batch_size=200)
        today=self.join()
        self.assertEqual([expire_previous_day_tickets.run() for _ in range(4)],[500,500,200,0])
        self.assertEqual(Ticket.objects.filter(queue_date=yesterday,status='EXPIRED').count(),1200)
        self.assertEqual(TicketEvent.objects.filter(reason='AUTO_EXPIRED').count(),1200)
        today.refresh_from_db(); self.assertEqual(today.status,'WAITING')

    def test_T06_T07_close_offering_keeps_serving_and_other_branch(self):
        first=self.join(); self.join()
        call_next(self.counter,self.owner); transition_ticket(first.pk,Ticket.Status.SERVING,actor=self.owner)
        day=QueueDay.objects.get(branch_service=self.offering)
        result=self.json_data(self.expect(self.api('POST',f'queue-days/{day.pk}/close/'),200))
        self.assertEqual(result['expired_count'],1)
        self.expect(self.api('POST',f'tickets/{first.pk}/complete/'),200)
        first.refresh_from_db(); self.assertEqual(first.status,'COMPLETED')
        self.assertEqual(self.join(self.offering_other).number,1)

    def test_T09_closed_day_cannot_reopen_next_day_can(self):
        day=self.json_data(self.expect(self.api('POST','queue-days/',{'branch_service_id':self.offering.pk}),201))
        self.expect(self.api('POST',f"queue-days/{day['id']}/close/"),200)
        self.expect(self.api('POST','queue-days/',{'branch_service_id':self.offering.pk}),409)
        with patch('django.utils.timezone.now', return_value=timezone.now()+timedelta(days=1)):
            new=self.json_data(self.expect(self.api('POST','queue-days/',{'branch_service_id':self.offering.pk}),201))
        self.assertNotEqual(day['id'],new['id']); self.assertEqual(new['last_number'],0)
