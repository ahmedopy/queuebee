"""QueueBee Chunk 13A: complete registration-to-completion API journey.

Install in: backend/qa_tests/test_full_journey.py
Run: python manage.py test qa_tests.test_full_journey --verbosity 2

Uses Django TestCase's isolated disposable database. All application writes are
issued through the real Django URL router, middleware, and API views (not ORM
fixtures), except SaaSPlan required to make the registration plan selectable.
This verifies the Django API journey, NOT browser rendering or Playwright E2E.
"""
import uuid

from django.core.cache import cache
from django.test import TestCase, override_settings

from businesses.models import (
    Branch, BranchService, Business, Counter, CounterService,
    SaaSPlan, Service, Subscription,
)
from accounts.models import Membership
from queues.models import QueueDay, Ticket
from queues.services import today_dhaka

from .test_api import APIHelpers, PASSWORD, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class FullCustomerJourneyTests(APIHelpers, TestCase):
    @classmethod
    def setUpTestData(cls):
        # The seed_plans management command is not automatically called in
        # Django's fresh test database. Create only the plan we need here.
        SaaSPlan.objects.create(
            code="STARTER", name="Starter",
            max_branches=1, max_counters=2, max_members=3,
        )

    def setUp(self):
        # Clear throttling counters before any authenticated session is made.
        cache.clear()
        self.client = self.fresh_client()

    def test_01_owner_registration_to_customer_completed_ticket(self):
        # 1. Owner registers and receives an authenticated workspace session.
        signup = self.expect(self.api("POST", "auth/register-business/", {
            "email": "journey-owner@queuebee.test",
            "password": PASSWORD,
            "business_name": "Journey Hair Studio",
            "business_slug": "journey-hair-studio",
            "plan_code": "STARTER",
        }), 201)
        signup_data = self.json_data(signup)
        business = Business.objects.get(slug="journey-hair-studio")
        self.assertEqual(signup_data["business"]["id"], business.id)
        self.assertTrue(Membership.objects.filter(
            user=business.owner, business=business,
            role=Membership.Role.OWNER, is_active=True,
        ).exists())
        self.assertEqual(Subscription.objects.get(business=business).plan.code, "STARTER")
        me = self.json_data(self.expect(self.api("GET", "auth/me/"), 200))
        self.assertEqual(me["business_id"], business.id)

        # 2. Owner creates complete branch/service/counter configuration through APIs.
        branch_response = self.expect(self.api("POST", "branches/", {
            "name": "Main Branch", "slug": "main", "address": "Dhaka",
        }), 201)
        branch = Branch.objects.get(pk=self.json_data(branch_response)["id"])
        self.assertEqual(branch.business_id, business.id)

        service_response = self.expect(self.api("POST", "services/", {
            "name": "Haircut", "slug": "haircut", "description": "Hair service",
        }), 201)
        service = Service.objects.get(pk=self.json_data(service_response)["id"])
        self.assertEqual(service.business_id, business.id)

        offering_response = self.expect(self.api("POST", "branch-services/", {
            "branch": branch.id, "service": service.id, "token_prefix": "H",
        }), 201)
        offering = BranchService.objects.get(pk=self.json_data(offering_response)["id"])

        counter_response = self.expect(self.api("POST", "counters/", {
            "branch": branch.id, "number": 1,
            "label": "Desk 1", "is_open": False,
        }), 201)
        counter = Counter.objects.get(pk=self.json_data(counter_response)["id"])

        self.expect(self.api("POST", "counter-services/", {
            "counter": counter.id, "branch_service": offering.id,
        }), 201)
        self.assertTrue(CounterService.objects.filter(
            counter=counter, branch_service=offering, is_active=True,
        ).exists())
        self.expect(self.api("POST", f"counters/{counter.pk}/open/"), 200)
        counter.refresh_from_db()
        self.assertTrue(counter.is_open)

        # 3. An anonymous customer discovers the specific branch's public QR services.
        customer = self.fresh_client()
        public_prefix = f"public/{business.slug}/{branch.slug}/"
        available = self.json_data(self.expect(self.api(
            "GET", public_prefix + "services/", client=customer,
        ), 200))
        offering_ids = {item["branch_service_id"] for item in available["services"]}
        self.assertIn(offering.pk, offering_ids)

        # 4. Customer joins; ticket, queue day and initial event must be persisted.
        request_id = str(uuid.uuid4())
        joined = self.json_data(self.expect(self.api(
            "POST", public_prefix + "join/", {
                "branch_service_id": offering.pk,
                "request_id": request_id,
            }, client=customer,
        ), 201))
        ticket = Ticket.objects.get(tracking_token=joined["tracking_token"])
        self.assertEqual(ticket.business_id, business.id)
        self.assertEqual(ticket.branch_id, branch.id)
        self.assertEqual(ticket.branch_service_id, offering.id)
        self.assertEqual(ticket.number, 1)
        self.assertEqual(ticket.status, Ticket.Status.WAITING)
        self.assertEqual(ticket.display_token, "H-001")
        self.assertEqual(list(ticket.events.values_list("to_status", flat=True)), ["WAITING"])
        day = QueueDay.objects.get(branch_service=offering, local_date=today_dhaka())
        self.assertEqual(day.last_number, 1)
        self.assertEqual(day.status, QueueDay.Status.OPEN)

        # Customer can track their ticket; owner sees it in branch-scoped queue.
        tracked = self.json_data(self.expect(self.api(
            "GET", f"public/tickets/{ticket.tracking_token}/", client=customer,
        ), 200))
        self.assertEqual(tracked["status"], "WAITING")
        owner_tickets = self.rows(self.expect(self.api(
            "GET", f"tickets/?branch={branch.id}",
        ), 200))
        self.assertIn(ticket.id, {row["id"] for row in owner_tickets})

        # 5. Counter calls next, and TV display reflects the active token.
        self.expect(self.api("POST", f"counters/{counter.id}/call-next/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CALLED)
        self.assertEqual(ticket.counter_id, counter.id)
        display = self.json_data(self.expect(self.api(
            "GET", public_prefix + "display/", client=customer,
        ), 200))
        self.assertEqual(display["branch"]["slug"], "main")
        self.assertIn(ticket.display_token, [x["token"] for x in display["now_serving"]])

        # 6. Employee progresses ticket through its allowed states.
        self.expect(self.api("POST", f"tickets/{ticket.id}/start/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.SERVING)
        self.expect(self.api("POST", f"tickets/{ticket.id}/complete/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertIsNotNone(ticket.completed_at)
        self.assertEqual(
            list(ticket.events.values_list("to_status", flat=True)),
            ["WAITING", "CALLED", "SERVING", "COMPLETED"],
        )

        # 7. Customer tracking, owner summary and reports agree with DB state.
        final_customer = self.json_data(self.expect(self.api(
            "GET", f"public/tickets/{ticket.tracking_token}/", client=customer,
        ), 200))
        self.assertEqual(final_customer["status"], "COMPLETED")
        summary = self.json_data(self.expect(self.api(
            "GET", f"queue/summary/?branch={branch.id}",
        ), 200))
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["waiting"], 0)
        report = self.json_data(self.expect(self.api(
            "GET", f"reports/overview/?branch={branch.id}&date={today_dhaka()}",
        ), 200))
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["service_counts"][0]["service_id"], service.id)

        # 8. Closing the queue day prevents a new customer from joining.
        closed = self.json_data(self.expect(self.api(
            "POST", f"queue-days/{day.id}/close/",
        ), 200))
        self.assertEqual(closed["status"], QueueDay.Status.CLOSED)
        second_customer = self.fresh_client()
        self.expect(self.api("POST", public_prefix + "join/", {
            "branch_service_id": offering.id,
            "request_id": str(uuid.uuid4()),
        }, client=second_customer), 409)
        self.assertEqual(Ticket.objects.filter(business=business).count(), 1)
