"""QueueBee Chunk 10: ticket queue-position branch isolation regression tests.

Copy to backend/qa_tests/test_queue_position.py.
Run: python manage.py test qa_tests.test_queue_position --verbosity 2
Tests use Django's disposable test database; development data is untouched.
"""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from queues.models import Ticket
from queues.services import ticket_ahead

from .test_api import SeededWorkspace, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class QueuePositionTests(SeededWorkspace, TestCase):
    def test_01_other_branch_waiting_is_not_ahead(self):
        # Same business, different branch: must not affect a customer's place.
        self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        target = self.new_ticket()
        self.assertEqual(ticket_ahead(target), 0)

    def test_02_earlier_waiting_in_same_branch_is_ahead(self):
        self.new_ticket()
        self.new_ticket()
        target = self.new_ticket()
        self.new_ticket()  # Later arrivals cannot be ahead of the target.
        self.assertEqual(ticket_ahead(target), 2)

    def test_03_non_waiting_tickets_are_not_ahead(self):
        self.new_ticket(state=Ticket.Status.CANCELLED)
        self.new_ticket(state=Ticket.Status.COMPLETED)
        self.new_ticket(state=Ticket.Status.CALLED, counter=self.counter)
        target = self.new_ticket()
        self.assertEqual(ticket_ahead(target), 0)

    def test_04_previous_day_ticket_is_not_ahead(self):
        prior = self.new_ticket()
        Ticket.objects.filter(pk=prior.pk).update(
            queue_date=timezone.localdate() - timedelta(days=1)
        )
        target = self.new_ticket()
        self.assertEqual(ticket_ahead(target), 0)

    def test_05_non_waiting_target_reports_zero(self):
        self.new_ticket()
        target = self.new_ticket(state=Ticket.Status.CALLED, counter=self.counter)
        self.assertEqual(ticket_ahead(target), 0)

    def test_06_same_timestamp_uses_ticket_id_order(self):
        earlier = self.new_ticket()
        target = self.new_ticket()
        same_timestamp = timezone.now()
        Ticket.objects.filter(pk__in=[earlier.pk, target.pk]).update(
            created_at=same_timestamp
        )
        target.refresh_from_db()
        self.assertEqual(ticket_ahead(target), 1)

    def test_07_public_tracking_returns_branch_scoped_number_ahead(self):
        self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        self.new_ticket()
        target = self.new_ticket()
        guest = self.fresh_client()
        response = self.expect(
            self.api(
                "GET",
                f"public/tickets/{target.tracking_token}/",
                client=guest,
            ),
            200,
        )
        self.assertEqual(self.json_data(response)["number_ahead"], 1)

    def test_08_other_business_waiting_is_not_ahead(self):
        self.new_ticket(branch=self.foreign_branch, offering=self.foreign_offering)
        target = self.new_ticket()
        self.assertEqual(ticket_ahead(target), 0)
