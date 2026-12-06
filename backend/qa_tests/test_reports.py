"""QueueBee Chunk 9 reporting API regressions.

Copy to backend/qa_tests/test_reports.py.
Run: python manage.py test qa_tests.test_reports --verbosity 2
Uses an isolated Django test database and does not mutate development data.
"""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from queues.models import Ticket
from queues.services import today_dhaka
from qa_tests.test_api import SeededWorkspace, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class ReportsTests(SeededWorkspace, TestCase):
    def setUp(self):
        cache.clear()
        super().setUp()

    def report(self, query=""):
        return self.api("GET", f"reports/overview/{query}")

    def test_01_empty_report_has_correct_frontend_contract(self):
        response = self.expect(self.report(f"?business={self.business.pk}"), 200)
        data = self.json_data(response)
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["date"], str(today_dhaka()))
        for field in (
            "waiting", "called", "serving", "completed",
            "no_show", "cancelled", "expired",
        ):
            self.assertEqual(data[field], 0)
        self.assertIsNone(data["average_wait_seconds"])
        self.assertIsNone(data["average_service_seconds"])
        self.assertEqual(data["service_counts"], [])

    def test_02_aggregates_all_statuses_and_service_breakdown(self):
        states = [
            Ticket.Status.WAITING, Ticket.Status.CALLED,
            Ticket.Status.SERVING, Ticket.Status.COMPLETED,
            Ticket.Status.NO_SHOW, Ticket.Status.CANCELLED,
            Ticket.Status.EXPIRED,
        ]
        for state in states:
            ticket = self.new_ticket(state=state)
            Ticket.objects.filter(pk=ticket.pk).update(queue_date=today_dhaka())
        data = self.json_data(self.expect(self.report(
            f"?business={self.business.pk}&date={today_dhaka()}&branch={self.branch.pk}"
        ), 200))
        self.assertEqual(data["total"], 7)
        for field in (
            "waiting", "called", "serving", "completed",
            "no_show", "cancelled", "expired",
        ):
            self.assertEqual(data[field], 1, field)
        self.assertEqual(len(data["service_counts"]), 1)
        self.assertEqual(data["service_counts"][0]["service_id"], self.service.pk)
        self.assertEqual(data["service_counts"][0]["count"], 7)

    def test_03_branch_and_business_isolation(self):
        first = self.new_ticket()
        second = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        Ticket.objects.filter(pk__in=[first.pk, second.pk]).update(queue_date=today_dhaka())
        own = self.json_data(self.expect(self.report(
            f"?branch={self.branch.pk}"
        ), 200))
        self.assertEqual(own["total"], 1)
        all_branches = self.json_data(self.expect(self.report(), 200))
        self.assertEqual(all_branches["total"], 2)
        self.expect(self.report(f"?branch={self.foreign_branch.pk}"), 404)
        self.expect(self.report(f"?business={self.business_two.pk}"), 403)
        self.as_owner_two()
        foreign = self.json_data(self.expect(self.report(), 200))
        self.assertEqual(foreign["total"], 0)

    def test_04_manager_scoped_and_staff_forbidden(self):
        first = self.new_ticket()
        second = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        Ticket.objects.filter(pk__in=[first.pk, second.pk]).update(queue_date=today_dhaka())
        self.client = self.fresh_client(user=self.manager, business=self.business)
        manager = self.json_data(self.expect(self.report(), 200))
        self.assertEqual(manager["total"], 1)
        self.expect(self.report(f"?branch={self.branch_other.pk}"), 403)
        self.as_staff()
        self.expect(self.report(), 403)

    def test_05_bad_date_rejected(self):
        self.expect(self.report("?date=not-a-date"), 400)
        self.expect(self.report("?date=2026-02-30"), 400)

    def test_06_average_wait_and_service_seconds(self):
        ticket = self.new_ticket(state=Ticket.Status.COMPLETED)
        now = timezone.now()
        Ticket.objects.filter(pk=ticket.pk).update(
            queue_date=today_dhaka(),
            created_at=now - timedelta(minutes=12),
            called_at=now - timedelta(minutes=10),
            started_at=now - timedelta(minutes=8),
            completed_at=now - timedelta(minutes=6),
        )
        data = self.json_data(self.expect(self.report(), 200))
        self.assertEqual(data["total"], 1)
        self.assertAlmostEqual(data["average_wait_seconds"], 120, delta=0.1)
        self.assertAlmostEqual(data["average_service_seconds"], 120, delta=0.1)
