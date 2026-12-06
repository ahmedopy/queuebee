import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import (
    Client,
    TestCase,
    override_settings,
)

from businesses.models import (
    Branch,
    BranchService,
    Counter,
    CounterService,
    SaaSPlan,
    Service,
)

from businesses.services import build_business

from queues.models import Ticket, TicketEvent
from queues.services import join_queue


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends."
                "locmem.LocMemCache"
            ),
            "LOCATION": "queuebee-customer-protection",
        }
    },
)
class ActiveCustomerProtectionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        SaaSPlan.objects.create(
            code="BUSINESS",
            name="Business",
            max_branches=3,
            max_counters=10,
            max_members=15,
        )

        cls.owner = get_user_model().objects.create_user(
            email="protection-owner@queuebee.test",
            password="QueueBeeProtection!2026",
        )

        cls.business = build_business(
            cls.owner,
            name="Customer Protection Test",
            slug="customer-protection",
            plan_code="BUSINESS",
        )

        cls.branch = Branch.objects.create(
            business=cls.business,
            name="Dhanmondi",
            slug="dhanmondi",
        )

        cls.service = Service.objects.create(
            business=cls.business,
            name="Scaling",
            slug="scaling",
        )

        cls.offering = BranchService.objects.create(
            branch=cls.branch,
            service=cls.service,
            token_prefix="T",
        )

        cls.counter = Counter.objects.create(
            business=cls.business,
            branch=cls.branch,
            number=1,
            label="Scaling Desk",
            is_active=True,
            is_open=True,
        )

        cls.mapping = CounterService.objects.create(
            counter=cls.counter,
            branch_service=cls.offering,
            is_active=True,
        )


    def setUp(self):

        cache.clear()

        self.client = Client(
            enforce_csrf_checks=True
        )

        self.client.force_login(self.owner)

        session = self.client.session
        session["business_id"] = self.business.pk
        session.save()

        response = self.client.get(
            "/api/v1/auth/csrf/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.csrf = self.client.cookies[
            "csrftoken"
        ].value


    def url(self, resource, pk):

        return (
            f"/api/v1/{resource}/{pk}/"
            f"?business={self.business.pk}"
        )


    def patch(self, resource, pk, data):

        return self.client.patch(
            self.url(resource, pk),
            data=data,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )


    def delete(self, resource, pk):

        return self.client.delete(
            self.url(resource, pk),
            HTTP_X_CSRFTOKEN=self.csrf,
        )


    def create_waiting_ticket(self, offering=None):

        offering = offering or self.offering

        ticket, created = join_queue(
            business=self.business,
            branch=self.branch,
            branch_service_id=offering.pk,
            browser_id=uuid.uuid4(),
            request_id=uuid.uuid4(),
        )

        self.assertTrue(created)

        return ticket


    def add_alternative(
        self,
        active=True,
        opened=True,
        mapping_active=True,
    ):

        counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Alternative Desk",
            is_active=active,
            is_open=opened if active else False,
        )

        mapping = CounterService.objects.create(
            counter=counter,
            branch_service=self.offering,
            is_active=mapping_active,
        )

        return counter, mapping


    def assert_conflict(self, response):

        self.assertEqual(
            response.status_code,
            409,
            response.content,
        )


    def assert_waiting_preserved(self, ticket):

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.WAITING,
        )

        self.assertIsNone(ticket.counter_id)

        self.assertEqual(
            TicketEvent.objects.filter(
                ticket=ticket
            ).count(),
            1,
        )


    def assert_original_mapping_active(self):

        self.mapping.refresh_from_db()

        self.assertTrue(
            self.mapping.is_active
        )


    def assert_original_counter_active(self):

        self.counter.refresh_from_db()

        self.assertTrue(
            self.counter.is_active
        )

        self.assertTrue(
            self.counter.is_open
        )


    # -------------------------------------------------
    # 01. LAST MAPPING DEACTIVATION BLOCKED
    # -------------------------------------------------

    def test_01_block_last_mapping_deactivation(self):

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counter-services",
            self.mapping.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_mapping_active()
        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 02. LAST MAPPING DELETION BLOCKED
    # -------------------------------------------------

    def test_02_block_last_mapping_deletion(self):

        ticket = self.create_waiting_ticket()

        response = self.delete(
            "counter-services",
            self.mapping.pk,
        )

        self.assert_conflict(response)

        self.assert_original_mapping_active()
        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 03. INACTIVE COUNTER IS NOT AN ALTERNATIVE
    # -------------------------------------------------

    def test_03_inactive_alternative_does_not_count(self):

        self.add_alternative(
            active=False,
            opened=False,
        )

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counter-services",
            self.mapping.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_mapping_active()
        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 04. ACTIVE ALTERNATIVE ALLOWS DEACTIVATION
    # -------------------------------------------------

    def test_04_alternative_allows_mapping_deactivation(self):

        self.add_alternative()

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counter-services",
            self.mapping.pk,
            {"is_active": False},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.mapping.refresh_from_db()

        self.assertFalse(
            self.mapping.is_active
        )

        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 05. ACTIVE ALTERNATIVE ALLOWS MAPPING DELETION
    # -------------------------------------------------

    def test_05_alternative_allows_mapping_deletion(self):

        self.add_alternative()

        ticket = self.create_waiting_ticket()

        response = self.delete(
            "counter-services",
            self.mapping.pk,
        )

        self.assertEqual(
            response.status_code,
            204,
            response.content,
        )

        self.assertFalse(
            CounterService.objects.filter(
                pk=self.mapping.pk
            ).exists()
        )

        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 06. LAST ACTIVE COUNTER CANNOT BE DEACTIVATED
    # -------------------------------------------------

    def test_06_block_last_counter_deactivation(self):

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_counter_active()
        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 07. TEMPORARILY CLOSED COUNTERS REMAIN SUPPORTED
    # -------------------------------------------------

    def test_07_idle_counter_can_be_closed(self):

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_open": False},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.counter.refresh_from_db()

        self.assertTrue(
            self.counter.is_active
        )

        self.assertFalse(
            self.counter.is_open
        )

        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 08. CLOSED ACTIVE ALTERNATIVE STILL COUNTS
    # -------------------------------------------------

    def test_08_closed_active_alternative_is_valid(self):

        self.add_alternative(
            active=True,
            opened=False,
        )

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.counter.refresh_from_db()

        self.assertFalse(
            self.counter.is_active
        )

        self.assertFalse(
            self.counter.is_open
        )

        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 09. EMPTY QUEUE ALLOWS CONFIGURATION CHANGES
    # -------------------------------------------------

    def test_09_empty_queue_allows_changes(self):

        response = self.patch(
            "counter-services",
            self.mapping.pk,
            {"is_active": False},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        response = self.delete(
            "counter-services",
            self.mapping.pk,
        )

        self.assertEqual(
            response.status_code,
            204,
            response.content,
        )

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.counter.refresh_from_db()

        self.assertFalse(
            self.counter.is_active
        )

        self.assertFalse(
            Ticket.objects.exists()
        )


    # -------------------------------------------------
    # 10. OCCUPIED COUNTER PROTECTION PRESERVED
    # -------------------------------------------------

    def test_10_busy_counter_protection_preserved(self):

        ticket = self.create_waiting_ticket()

        response = self.client.post(
            (
                f"/api/v1/counters/{self.counter.pk}/"
                f"call-next/?business={self.business.pk}"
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

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_counter_active()

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.CALLED,
        )

        self.assertEqual(
            ticket.counter_id,
            self.counter.pk,
        )


    # -------------------------------------------------
    # 11. EXISTING ORPHAN DOES NOT BLOCK RECOVERY
    # -------------------------------------------------

    def test_11_existing_orphan_can_be_recovered(self):

        ticket = self.create_waiting_ticket()

        # Simulate pre-fix legacy data.
        # Direct ORM mutation only within test fixture.

        CounterService.objects.filter(
            pk=self.mapping.pk
        ).update(
            is_active=False
        )

        response = self.patch(
            "counters",
            self.counter.pk,
            {"label": "Updated Desk"},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        response = self.patch(
            "counter-services",
            self.mapping.pk,
            {"is_active": True},
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        self.assert_original_mapping_active()
        self.assert_waiting_preserved(ticket)


    # -------------------------------------------------
    # 12. MULTIPLE SERVICES PROTECTED AT ONE COUNTER
    # -------------------------------------------------

    def test_12_all_assigned_services_are_protected(self):

        self.add_alternative()

        first = self.create_waiting_ticket()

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

        CounterService.objects.create(
            counter=self.counter,
            branch_service=another_offering,
            is_active=True,
        )

        second = self.create_waiting_ticket(
            another_offering
        )

        # Scaling has an alternative counter.
        # Hair Trimming does not.

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_counter_active()
        self.assert_waiting_preserved(first)
        self.assert_waiting_preserved(second)


    # -------------------------------------------------
    # 13. INACTIVE ALTERNATIVE MAPPING DOES NOT COUNT
    # -------------------------------------------------

    def test_13_inactive_alternative_mapping_rejected(self):

        self.add_alternative(
            active=True,
            mapping_active=False,
        )

        ticket = self.create_waiting_ticket()

        response = self.patch(
            "counters",
            self.counter.pk,
            {"is_active": False},
        )

        self.assert_conflict(response)

        self.assert_original_counter_active()
        self.assert_waiting_preserved(ticket)
