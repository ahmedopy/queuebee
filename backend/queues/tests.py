import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase

from rest_framework.test import APIClient

from businesses.models import (
    SaaSPlan,
    Branch,
    Service,
    BranchService,
    Counter,
    CounterService,
)

from businesses.services import build_business
from queues.models import Ticket, TicketEvent


class TicketFlowTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.owner = User.objects.create_user(
            email="owner@queueflow.test",
            password="X7!mR4#vK9@pT2",
        )

        SaaSPlan.objects.get_or_create(
            code="BUSINESS",
            defaults={
                "name": "Business",
                "max_branches": 3,
                "max_counters": 10,
                "max_members": 15,
            },
        )

        self.business = build_business(
            self.owner,
            name="Test Salon",
            slug="test-salon",
            plan_code="BUSINESS",
        )

        self.branch = Branch.objects.create(
            business=self.business,
            name="Main Branch",
            slug="main-branch",
        )

        self.service = Service.objects.create(
            business=self.business,
            name="Haircut",
            slug="haircut",
        )

        self.offering = BranchService.objects.create(
            branch=self.branch,
            service=self.service,
            token_prefix="A",
            is_active=True,
        )

        self.counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=1,
            label="Counter 1",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=self.counter,
            branch_service=self.offering,
            is_active=True,
        )

        self.customer = APIClient()

        self.client = APIClient()
        self.client.force_login(self.owner)

        session = self.client.session
        session["business_id"] = self.business.pk
        session.save()

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    def test_join_retry_call_complete(self):

        join_url = (
            f"/api/v1/public/"
            f"{self.business.slug}/"
            f"{self.branch.slug}/join/"
        )

        payload = {
            "branch_service_id": self.offering.pk,
            "request_id": str(uuid.uuid4()),
        }

        # 1. Customer joins the queue.

        response = self.customer.post(
            join_url,
            payload,
            format="json",
        )

        self.assert_status(response, 201)

        ticket_id = response.data["id"]
        tracking_token = response.data["tracking_token"]

        self.assertEqual(
            response.data["status"],
            "WAITING",
        )

        self.assertEqual(
            response.data["display_token"],
            "A-001",
        )

        # 2. Retrying the same request must not
        # create another ticket.

        retry = self.customer.post(
            join_url,
            payload,
            format="json",
        )

        self.assert_status(retry, 200)

        self.assertEqual(
            retry.data["id"],
            ticket_id,
        )

        self.assertEqual(
            retry.data["tracking_token"],
            tracking_token,
        )

        self.assertEqual(
            Ticket.objects.filter(
                business=self.business,
            ).count(),
            1,
        )

        # 3. Public customer tracking.

        tracking_url = (
            f"/api/v1/public/tickets/"
            f"{tracking_token}/"
        )

        response = self.customer.get(tracking_url)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            "WAITING",
        )

        # 4. Owner calls the next eligible ticket.

        response = self.client.post(
            f"/api/v1/counters/"
            f"{self.counter.pk}/call-next/",
            {},
            format="json",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["id"],
            ticket_id,
        )

        self.assertEqual(
            response.data["status"],
            "CALLED",
        )

        # 5. Start serving.

        response = self.client.post(
            f"/api/v1/tickets/{ticket_id}/start/",
            {},
            format="json",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            "SERVING",
        )

        # 6. Complete service.

        response = self.client.post(
            f"/api/v1/tickets/{ticket_id}/complete/",
            {},
            format="json",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            "COMPLETED",
        )

        # 7. Verify persisted database state.

        ticket = Ticket.objects.get(pk=ticket_id)

        self.assertEqual(
            ticket.status,
            Ticket.Status.COMPLETED,
        )

        self.assertEqual(
            ticket.business_id,
            self.business.pk,
        )

        self.assertEqual(
            ticket.branch_id,
            self.branch.pk,
        )

        self.assertEqual(
            ticket.branch_service_id,
            self.offering.pk,
        )

        self.assertEqual(
            ticket.counter_id,
            self.counter.pk,
        )

        self.assertIsNotNone(ticket.called_at)
        self.assertIsNotNone(ticket.started_at)
        self.assertIsNotNone(ticket.completed_at)

        # 8. Verify transition history.

        statuses = set(
            TicketEvent.objects.filter(
                ticket=ticket,
            ).values_list(
                "to_status",
                flat=True,
            )
        )

        self.assertTrue(
            {
                Ticket.Status.CALLED,
                Ticket.Status.SERVING,
                Ticket.Status.COMPLETED,
            }.issubset(statuses)
        )

        # 9. Public tracking reflects final status.

        response = self.customer.get(tracking_url)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            "COMPLETED",
        )