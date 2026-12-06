"""QueueBee Chunk 12A: public & session security regression tests.

Install as: backend/qa_tests/test_security.py
Run: python manage.py test qa_tests.test_security --verbosity 2

Tests make actual Django Client requests with enforced CSRF checks against a
separate disposable Django test database. They do not modify db.sqlite3.

Scope: anonymous access, CSRF protection, public ticket cancellation,
and public QR branch/tenant checks. This is not a penetration test or
substitute for real-browser, deployment and PostgreSQL security validation.
"""
import json
import uuid

from django.core.cache import cache
from django.test import TestCase, override_settings

from businesses.models import Branch
from queues.models import QueueDay, Ticket
from qa_tests.test_api import SeededWorkspace, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class SecurityTests(SeededWorkspace, TestCase):
    def setUp(self):
        # Clear test-only throttle cache BEFORE creating the authenticated
        # test client (some configurations store sessions in the cache).
        cache.clear()
        super().setUp()

    def test_01_anonymous_cannot_read_private_workspace_apis(self):
        guest = self.fresh_client()
        private_paths = (
            "businesses/",
            "branches/",
            "memberships/",
            "tickets/",
            "queue/summary/",
            "queue-days/",
            "reports/overview/",
        )
        for path in private_paths:
            with self.subTest(path=path):
                self.expect(self.api("GET", path, client=guest), (401, 403))

    def test_02_anonymous_cannot_mutate_workspace(self):
        guest = self.fresh_client()
        initial_branch_count = Branch.objects.count()
        initial_day_count = QueueDay.objects.count()
        self.expect(self.api("POST", "branches/", {
            "name": "Unauthorized", "slug": "unauthorized",
        }, client=guest), (401, 403))
        self.expect(self.api("POST", f"counters/{self.counter.pk}/close/",
                             client=guest), (401, 403))
        self.expect(self.api("POST", "queue-days/", {
            "branch_service_id": self.offering.pk,
        }, client=guest), (401, 403))
        self.counter.refresh_from_db()
        self.assertTrue(self.counter.is_open)
        self.assertEqual(Branch.objects.count(), initial_branch_count)
        self.assertEqual(QueueDay.objects.count(), initial_day_count)

    def test_03_authenticated_owner_mutations_require_csrf(self):
        # Get the CSRF cookie, but deliberately omit the matching header.
        self.csrf()
        initial_branch_count = Branch.objects.count()
        self.expect(self.api("POST", "branches/", {
            "name": "No CSRF", "slug": "no-csrf",
        }, csrf=False), 403)
        self.expect(self.api("POST", f"counters/{self.counter.pk}/close/",
                             csrf=False), 403)
        self.counter.refresh_from_db()
        self.assertTrue(self.counter.is_open)
        self.assertEqual(Branch.objects.count(), initial_branch_count)

    def test_04_public_join_requires_csrf(self):
        guest = self.fresh_client()
        self.csrf(guest)
        path = f"public/{self.business.slug}/{self.branch.slug}/join/"
        response = self.api("POST", path, {
            "branch_service_id": self.offering.pk,
            "request_id": str(uuid.uuid4()),
        }, client=guest, csrf=False)
        self.expect(response, 403)
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertEqual(QueueDay.objects.count(), 0)

    def test_05_public_cancel_requires_csrf_even_from_original_browser(self):
        browser_id = uuid.uuid4()
        ticket = self.new_ticket(browser=browser_id)
        guest = self.fresh_client()
        session = guest.session
        session["queuebee_browser_uuid"] = str(browser_id)
        session.save()
        self.csrf(guest)
        self.expect(self.api(
            "POST", f"public/tickets/{ticket.tracking_token}/cancel/",
            client=guest, csrf=False,
        ), 403)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING)

    def test_06_public_cancel_rejects_another_identified_browser(self):
        ticket = self.new_ticket(browser=uuid.uuid4())
        attacker = self.fresh_client()
        session = attacker.session
        session["queuebee_browser_uuid"] = str(uuid.uuid4())
        session.save()
        self.expect(self.api(
            "POST", f"public/tickets/{ticket.tracking_token}/cancel/",
            client=attacker,
        ), 403)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING)
        self.assertFalse(ticket.events.filter(to_status=Ticket.Status.CANCELLED).exists())

    def test_07_public_routes_reject_mismatched_business_and_branch_slug(self):
        guest = self.fresh_client()
        wrong = f"public/{self.business.slug}/{self.foreign_branch.slug}/"
        self.expect(self.api("GET", wrong + "services/", client=guest), 404)
        self.expect(self.api("GET", wrong + "display/", client=guest), 404)
        self.expect(self.api("POST", wrong + "join/", {
            "branch_service_id": self.foreign_offering.pk,
            "request_id": str(uuid.uuid4()),
        }, client=guest), 404)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_08_public_join_rejects_cross_branch_and_cross_business_offerings(self):
        guest = self.fresh_client()
        path = f"public/{self.business.slug}/{self.branch.slug}/join/"
        for offering_id in (self.offering_other.pk, self.foreign_offering.pk):
            with self.subTest(offering_id=offering_id):
                self.expect(self.api("POST", path, {
                    "branch_service_id": offering_id,
                    "request_id": str(uuid.uuid4()),
                }, client=guest), (400, 403, 404, 409))
        self.assertEqual(Ticket.objects.count(), 0)

