import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from businesses.models import (
    Business,
    Branch,
    BranchService,
    Counter,
    CounterService,
    Service,
)

from queues.models import (
    Ticket,
    TicketEvent,
    QueueDay,
)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends."
                "locmem.LocMemCache"
            ),
            "LOCATION": "queuebee-service-availability-tests",
        }
    },
)
class ServiceAvailabilityTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="availability-owner@queuebee.test",
            password="QueueBeeAvailability!2026",
        )

        cls.business = Business.objects.create(
            owner=cls.owner,
            name="Availability Test",
            slug="availability-test",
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

        cls.services_url = (
            "/api/v1/public/"
            "availability-test/dhanmondi/services/"
        )

        cls.join_url = (
            "/api/v1/public/"
            "availability-test/dhanmondi/join/"
        )


    def setUp(self):

        cache.clear()

        self.customer = Client(
            enforce_csrf_checks=True
        )

        response = self.customer.get(
            "/api/v1/auth/csrf/"
        )

        self.assertEqual(response.status_code, 200)

        self.csrf = self.customer.cookies[
            "csrftoken"
        ].value


    def list_services(self):

        response = self.customer.get(
            self.services_url
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        return response.json()


    def join(self, request_id=None):

        return self.customer.post(
            self.join_url,
            data={
                "branch_service_id": self.offering.pk,
                "request_id": str(
                    request_id or uuid.uuid4()
                ),
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )


    def assert_unavailable(self):

        before = {
            "tickets": Ticket.objects.count(),
            "events": TicketEvent.objects.count(),
            "queue_days": QueueDay.objects.count(),
        }

        self.offering.refresh_from_db()

        previous_number = (
            self.offering.last_issued_number
        )

        previous_date = (
            self.offering.last_issued_date
        )

        data = self.list_services()

        ids = [
            item["id"]
            for item in data["services"]
        ]

        self.assertNotIn(
            self.offering.pk,
            ids,
        )

        response = self.join()

        self.assertEqual(
            response.status_code,
            409,
            response.content,
        )

        self.assertEqual(
            Ticket.objects.count(),
            before["tickets"],
        )

        self.assertEqual(
            TicketEvent.objects.count(),
            before["events"],
        )

        self.assertEqual(
            QueueDay.objects.count(),
            before["queue_days"],
        )

        self.offering.refresh_from_db()

        self.assertEqual(
            self.offering.last_issued_number,
            previous_number,
        )

        self.assertEqual(
            self.offering.last_issued_date,
            previous_date,
        )


    def assert_available(self):

        data = self.list_services()

        self.assertIn(
            self.offering.pk,
            [
                item["id"]
                for item in data["services"]
            ],
        )

        response = self.join()

        self.assertEqual(
            response.status_code,
            201,
            response.content,
        )

        self.assertEqual(
            Ticket.objects.count(),
            1,
        )


    # -------------------------------------------------
    # EXACT REPRODUCTION OF THE REPORTED BUG
    # -------------------------------------------------

    def test_01_inactive_mapping_blocks_join(self):

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        self.assert_unavailable()


    # -------------------------------------------------
    # NO CONFIGURED COUNTER
    # -------------------------------------------------

    def test_02_missing_mapping_blocks_join(self):

        self.mapping.delete()

        self.assert_unavailable()


    # -------------------------------------------------
    # COUNTER EXISTS BUT IS INACTIVE
    # -------------------------------------------------

    def test_03_inactive_counter_blocks_join(self):

        self.counter.is_active = False
        self.counter.is_open = False

        self.counter.save(
            update_fields=[
                "is_active",
                "is_open",
            ]
        )

        self.assert_unavailable()


    # -------------------------------------------------
    # GLOBAL SERVICE IS DISABLED
    # -------------------------------------------------

    def test_04_inactive_service_blocks_join(self):

        self.service.is_active = False

        self.service.save(
            update_fields=["is_active"]
        )

        self.assert_unavailable()


    # -------------------------------------------------
    # BRANCH OFFERING IS DISABLED
    # -------------------------------------------------

    def test_05_inactive_offering_blocks_join(self):

        self.offering.is_active = False

        self.offering.save(
            update_fields=["is_active"]
        )

        self.assert_unavailable()


    # -------------------------------------------------
    # NORMAL AVAILABLE SERVICE
    # -------------------------------------------------

    def test_06_active_mapping_allows_join(self):

        self.assertTrue(
            self.list_services()["counters_open"]
        )

        self.assert_available()


    # -------------------------------------------------
    # CLOSED IS NOT THE SAME AS INACTIVE
    # -------------------------------------------------

    def test_07_closed_active_counter_allows_join(self):

        self.counter.is_open = False

        self.counter.save(
            update_fields=["is_open"]
        )

        self.assertFalse(
            self.list_services()["counters_open"]
        )

        self.assert_available()


    # -------------------------------------------------
    # ANOTHER ACTIVE MAPPING KEEPS SERVICE AVAILABLE
    # -------------------------------------------------

    def test_08_second_active_mapping_allows_join(self):

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        another_counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Second Scaling Desk",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=another_counter,
            branch_service=self.offering,
            is_active=True,
        )

        data = self.list_services()

        self.assertEqual(
            len(data["services"]),
            1,
        )

        self.assert_available()


    # -------------------------------------------------
    # REACTIVATION RESTORES AVAILABILITY
    # -------------------------------------------------

    def test_09_mapping_reactivation_restores_service(self):

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        self.assert_unavailable()

        self.mapping.is_active = True

        self.mapping.save(
            update_fields=["is_active"]
        )

        self.assert_available()


    # -------------------------------------------------
    # EXISTING TICKETS AND RETRIES MUST SURVIVE
    # -------------------------------------------------

    def test_10_existing_ticket_and_retry_preserved(self):

        request_id = uuid.uuid4()

        first = self.join(
            request_id=request_id
        )

        self.assertEqual(
            first.status_code,
            201,
            first.content,
        )

        ticket = Ticket.objects.get(
            request_id=request_id
        )

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        retry = self.join(
            request_id=request_id
        )

        self.assertEqual(
            retry.status_code,
            200,
            retry.content,
        )

        self.assertEqual(
            Ticket.objects.count(),
            1,
        )

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            "WAITING",
        )

        self.assertEqual(
            TicketEvent.objects.filter(
                ticket=ticket
            ).count(),
            1,
        )


    # -------------------------------------------------
    # STALE CUSTOMER PAGE CANNOT BYPASS VALIDATION
    # -------------------------------------------------

    def test_11_stale_service_selection_is_rejected(self):

        data = self.list_services()

        self.assertIn(
            self.offering.pk,
            [
                item["id"]
                for item in data["services"]
            ],
        )

        # Simulate an administrator changing eligibility
        # after the customer has already loaded the page.

        self.mapping.is_active = False

        self.mapping.save(
            update_fields=["is_active"]
        )

        response = self.join()

        self.assertEqual(
            response.status_code,
            409,
            response.content,
        )

        self.assertFalse(
            Ticket.objects.exists()
        )


    # -------------------------------------------------
    # OPEN UNRELATED COUNTER MUST NOT HIDE WARNING
    # -------------------------------------------------

    def test_12_unrelated_open_counter_not_counted(self):

        self.counter.is_open = False

        self.counter.save(
            update_fields=["is_open"]
        )

        Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Unassigned Desk",
            is_active=True,
            is_open=True,
        )

        data = self.list_services()

        self.assertEqual(
            len(data["services"]),
            1,
        )

        self.assertFalse(
            data["counters_open"]
        )


    # -------------------------------------------------
    # MULTIPLE MAPPINGS MUST NOT DUPLICATE SERVICES
    # -------------------------------------------------

    def test_13_multiple_mappings_return_one_offering(self):

        another_counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Second Desk",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=another_counter,
            branch_service=self.offering,
            is_active=True,
        )

        data = self.list_services()

        self.assertEqual(
            [
                item["id"]
                for item in data["services"]
            ],
            [self.offering.pk],
        )

