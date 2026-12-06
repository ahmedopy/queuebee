"""QueueDay integration regressions for QueueBee Chunk 8B.

Place in backend/qa_tests/test_queue_days.py and run:
    python manage.py test qa_tests.test_queue_days --verbosity 2

Uses the disposable Django test database only.
"""
import uuid

from django.core.cache import cache
from django.test import TestCase, override_settings

from businesses.models import Counter, CounterService
from queues.models import QueueDay, Ticket, TicketEvent
from queues.services import today_dhaka
from qa_tests.test_api import SeededWorkspace, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class QueueDayTests(SeededWorkspace, TestCase):
    def setUp(self):
        cache.clear()  # Before force_login: don't erase cache-backed sessions.
        super().setUp()

    def start_day(self, offering=None):
        offering = offering or self.offering
        return self.api("POST", "queue-days/", {"branch_service_id": offering.pk})

    def test_01_list_200_and_read_only(self):
        r = self.expect(self.api("GET", f"queue-days/?branch={self.branch.pk}"), 200)
        self.assertEqual(self.rows(r), [])
        self.assertEqual(QueueDay.objects.count(), 0)

    def test_02_explicit_open_and_list(self):
        r = self.expect(self.start_day(), 201)
        body = self.json_data(r)
        self.assertEqual(body["status"], "OPEN")
        self.assertEqual(body["branch_service"], self.offering.pk)
        self.assertEqual(body["last_number"], 0)
        again = self.expect(self.start_day(), 200)
        self.assertEqual(self.json_data(again)["id"], body["id"])
        rows = self.rows(self.expect(self.api(
            "GET", f"queue-days/?branch={self.branch.pk}&local_date={today_dhaka()}"
        ), 200))
        self.assertEqual([row["id"] for row in rows], [body["id"]])

    def test_03_close_expires_waiting_and_called_but_not_serving(self):
        day_id = self.json_data(self.expect(self.start_day(), 201))["id"]
        waiting = self.new_ticket()
        called = self.new_ticket(counter=self.counter, state=Ticket.Status.CALLED)
        counter_two = Counter.objects.create(
            business=self.business, branch=self.branch, number=2,
            label="Backup desk", is_open=True,
        )
        CounterService.objects.create(counter=counter_two, branch_service=self.offering)
        serving = self.new_ticket(counter=counter_two, state=Ticket.Status.SERVING)

        response = self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 200)
        self.assertEqual(self.json_data(response)["expired_count"], 2)
        for ticket in (waiting, called):
            ticket.refresh_from_db()
            self.assertEqual(ticket.status, Ticket.Status.EXPIRED)
            self.assertTrue(ticket.events.filter(to_status=Ticket.Status.EXPIRED).exists())
        serving.refresh_from_db()
        self.assertEqual(serving.status, Ticket.Status.SERVING)
        day = QueueDay.objects.get(pk=day_id)
        self.assertEqual(day.status, QueueDay.Status.CLOSED)
        self.assertIsNotNone(day.closed_at)

        previous_events = TicketEvent.objects.count()
        second = self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 200)
        self.assertEqual(self.json_data(second)["expired_count"], 0)
        self.assertEqual(TicketEvent.objects.count(), previous_events)

    def test_04_close_blocks_new_public_joins(self):
        day_id = self.json_data(self.expect(self.start_day(), 201))["id"]
        self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 200)
        guest = self.fresh_client()
        path = f"public/{self.business.slug}/{self.branch.slug}/join/"
        response = self.api(
            "POST", path,
            {"branch_service_id": self.offering.pk, "request_id": str(uuid.uuid4())},
            client=guest,
        )
        self.expect(response, 409)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_05_staff_cannot_open_or_close(self):
        day_id = self.json_data(self.expect(self.start_day(), 201))["id"]
        self.as_staff()
        self.expect(self.start_day(), 403)
        self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 403)
        self.assertEqual(QueueDay.objects.get(pk=day_id).status, QueueDay.Status.OPEN)

    def test_06_manager_cannot_close_other_branch(self):
        day_id = self.json_data(self.expect(self.start_day(self.offering_other), 201))["id"]
        self.client = self.fresh_client(user=self.manager, business=self.business)
        self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 403)
        self.assertEqual(QueueDay.objects.get(pk=day_id).status, QueueDay.Status.OPEN)

    def test_07_join_creates_day_and_updates_number(self):
        guest = self.fresh_client()
        path = f"public/{self.business.slug}/{self.branch.slug}/join/"
        request_id = str(uuid.uuid4())
        r = self.expect(self.api("POST", path, {
            "branch_service_id": self.offering.pk,
            "request_id": request_id,
        }, client=guest), 201)
        day = QueueDay.objects.get(branch_service=self.offering, local_date=today_dhaka())
        self.assertEqual(day.last_number, 1)
        again = self.expect(self.api("POST", path, {
            "branch_service_id": self.offering.pk,
            "request_id": request_id,
        }, client=guest), 200)
        self.assertEqual(self.json_data(again)["id"], self.json_data(r)["id"])
        day.refresh_from_db()
        self.assertEqual(day.last_number, 1)

    def test_08_foreign_business_cannot_close(self):
        day_id = self.json_data(self.expect(self.start_day(), 201))["id"]
        self.as_owner_two()
        self.expect(self.api("POST", f"queue-days/{day_id}/close/"), 404)
        self.assertFalse(self.rows(self.expect(self.api("GET", "queue-days/"), 200)))
        self.assertEqual(QueueDay.objects.get(pk=day_id).status, QueueDay.Status.OPEN)
