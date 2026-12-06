
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings

from accounts.models import (
    BusinessRole,
    Membership,
)

from businesses.models import (
    Branch,
    BranchService,
    Counter,
    CounterService,
    Service,
)

from queues.models import Ticket

from queues import (
    test_active_customer_protection as fixtures
)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends."
                "locmem.LocMemCache"
            ),
            "LOCATION": "counter-readiness-tests",
        }
    },
)
class CounterReadinessTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        fixtures.ActiveCustomerProtectionTests\
            .setUpTestData.__func__(cls)

    def setUp(self):

        fixtures.ActiveCustomerProtectionTests\
            .setUp(self)

    def create_waiting_ticket(self, offering=None):

        return fixtures.ActiveCustomerProtectionTests\
            .create_waiting_ticket(
                self,
                offering,
            )

    def summary(
        self,
        *,
        client=None,
        branch_id=None,
        readiness=True,
    ):

        client = client or self.client

        params = {
            "business": self.business.pk,
            "branch": (
                self.branch.pk
                if branch_id is None
                else branch_id
            ),
        }

        if readiness:
            params["counter_readiness"] = "1"

        return client.get(
            "/api/v1/queue/summary/",
            params,
        )

    def get_readiness(self, counter=None):

        counter = counter or self.counter

        response = self.summary()

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        return response.json()[
            "counter_readiness"
        ][str(counter.pk)]

    def make_staff_client(self):

        user = get_user_model().objects.create_user(
            email="readiness-staff@queuebee.test",
            password="QueueBeeReadiness!2026",
        )

        role = BusinessRole.objects.get(
            business=self.business,
            code="STAFF",
        )

        member = Membership.objects.create(
            user=user,
            business=self.business,
            role="STAFF",
            role_config=role,
            all_branches=False,
        )

        member.allowed_branches.add(
            self.branch
        )

        client = Client()

        client.force_login(user)

        session = client.session

        session["business_id"] = (
            self.business.pk
        )

        session.save()

        return client, role


    # -------------------------------------------------
    # 01. NO ELIGIBLE WAITING TICKETS
    # -------------------------------------------------

    def test_01_empty_queue_disables_call(self):

        result = self.get_readiness()

        self.assertEqual(
            result["eligible_waiting_count"],
            0,
        )

        self.assertEqual(
            result["state"],
            "NO_ELIGIBLE_TICKETS",
        )

        self.assertFalse(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 02. ELIGIBLE WAITING TICKETS ENABLE CALL
    # -------------------------------------------------

    def test_02_waiting_tickets_counted(self):

        for _ in range(3):
            self.create_waiting_ticket()

        result = self.get_readiness()

        self.assertEqual(
            result["eligible_waiting_count"],
            3,
        )

        self.assertEqual(
            result["eligible_services"],
            [self.service.name],
        )

        self.assertEqual(
            result["state"],
            "READY",
        )

        self.assertTrue(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 03. UNRELATED SERVICE EXCLUDED
    # -------------------------------------------------

    def test_03_unrelated_waiting_tickets_excluded(self):

        another_service = Service.objects.create(
            business=self.business,
            name="Hair Trimming",
            slug="hair-trimming",
        )

        another_offering = BranchService.objects.create(
            branch=self.branch,
            service=another_service,
            token_prefix="H",
        )

        another_counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Hair Trimming Desk",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=another_counter,
            branch_service=another_offering,
        )

        self.create_waiting_ticket(
            another_offering
        )

        first = self.get_readiness(
            self.counter
        )

        second = self.get_readiness(
            another_counter
        )

        self.assertEqual(
            first["eligible_waiting_count"],
            0,
        )

        self.assertFalse(
            first["can_call_next"]
        )

        self.assertEqual(
            second["eligible_waiting_count"],
            1,
        )

        self.assertTrue(
            second["can_call_next"]
        )


    # -------------------------------------------------
    # 04. INACTIVE MAPPING
    # -------------------------------------------------

    def test_04_inactive_mapping_disables_call(self):

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        result = self.get_readiness()

        self.assertEqual(
            result["state"],
            "UNCONFIGURED",
        )

        self.assertFalse(
            result["has_eligible_mapping"]
        )

        self.assertFalse(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 05. CLOSED COUNTER
    # -------------------------------------------------

    def test_05_closed_counter_retains_count(self):

        self.create_waiting_ticket()

        self.counter.is_open = False

        self.counter.save(
            update_fields=["is_open"]
        )

        result = self.get_readiness()

        self.assertEqual(
            result["state"],
            "CLOSED",
        )

        self.assertEqual(
            result["eligible_waiting_count"],
            1,
        )

        self.assertFalse(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 06. INACTIVE COUNTER
    # -------------------------------------------------

    def test_06_inactive_counter_disabled(self):

        self.counter.is_active = False
        self.counter.is_open = False

        self.counter.save(
            update_fields=[
                "is_active",
                "is_open",
            ]
        )

        result = self.get_readiness()

        self.assertEqual(
            result["state"],
            "INACTIVE",
        )

        self.assertFalse(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 07. BUSY COUNTER CANNOT CALL AGAIN
    # -------------------------------------------------

    def test_07_busy_counter_disables_call(self):

        self.create_waiting_ticket()
        self.create_waiting_ticket()

        response = self.client.post(
            (
                f"/api/v1/counters/{self.counter.pk}/"
                "call-next/"
                f"?business={self.business.pk}"
            ),
            data={},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        result = self.get_readiness()

        self.assertEqual(
            result["state"],
            "BUSY",
        )

        self.assertEqual(
            result["eligible_waiting_count"],
            1,
        )

        self.assertFalse(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 08. EXISTING CUSTOMERS SURVIVE SERVICE DISABLING
    # -------------------------------------------------

    def test_08_existing_waiting_ticket_stays_eligible(self):

        self.create_waiting_ticket()

        self.service.is_active = False

        self.service.save(
            update_fields=["is_active"]
        )

        result = self.get_readiness()

        self.assertEqual(
            result["eligible_waiting_count"],
            1,
        )

        self.assertTrue(
            result["can_call_next"]
        )


    # -------------------------------------------------
    # 09. STAFF WITH VALID BRANCH ACCESS
    # -------------------------------------------------

    def test_09_staff_can_read_authorized_readiness(self):

        client, role = self.make_staff_client()

        self.create_waiting_ticket()

        response = self.summary(
            client=client
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        result = response.json()[
            "counter_readiness"
        ][str(self.counter.pk)]

        self.assertEqual(
            result["eligible_waiting_count"],
            1,
        )


    # -------------------------------------------------
    # 10. CROSS-BRANCH DATA PROTECTION
    # -------------------------------------------------

    def test_10_staff_cannot_read_other_branch(self):

        client, role = self.make_staff_client()

        other_branch = Branch.objects.create(
            business=self.business,
            name="Other Branch",
            slug="other-branch",
        )

        response = self.summary(
            client=client,
            branch_id=other_branch.pk,
        )

        self.assertIn(
            response.status_code,
            [403, 404],
            response.content,
        )

        self.assertNotIn(
            "counter_readiness",
            response.json(),
        )


    # -------------------------------------------------
    # 11. QUEUE VIEW PERMISSION REQUIRED
    # -------------------------------------------------

    def test_11_queue_permission_required(self):

        client, role = self.make_staff_client()

        permissions = role.permissions.copy()

        permissions["queue"] = {
            "view": False,
            "edit": False,
            "delete": False,
        }

        role.permissions = permissions
        role.save()

        response = self.summary(
            client=client
        )

        self.assertEqual(
            response.status_code,
            403,
            response.content,
        )


    # -------------------------------------------------
    # 12. EXISTING SUMMARY API CONTRACT PRESERVED
    # -------------------------------------------------

    def test_12_normal_summary_unchanged(self):

        response = self.summary(
            readiness=False
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.assertNotIn(
            "counter_readiness",
            response.json(),
        )


    # -------------------------------------------------
    # 13. ANONYMOUS ACCESS DENIED
    # -------------------------------------------------

    def test_13_anonymous_access_denied(self):

        response = self.summary(
            client=Client()
        )

        self.assertIn(
            response.status_code,
            [401, 403],
            response.content,
        )
