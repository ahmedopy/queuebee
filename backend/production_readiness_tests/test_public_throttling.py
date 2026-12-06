
import uuid

from django.test import TestCase, override_settings

from qa_tests.test_api import SeededWorkspace


@override_settings(
    CACHES={
        "default": {
            "BACKEND":
                "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "queuebee-public-throttling-test",
        }
    }
)
class PublicThrottlingTests(SeededWorkspace, TestCase):

    def test_public_polling_does_not_block_new_customers(self):
        guest = self.fresh_client()

        base = (
            f"public/{self.business.slug}/"
            f"{self.branch.slug}/"
        )

        # First customer joins normally.
        response = self.expect(
            self.api(
                "POST",
                base + "join/",
                {
                    "branch_service_id": self.offering.pk,
                    "request_id": str(uuid.uuid4()),
                },
                client=guest,
            ),
            201,
        )

        token = response.json()["tracking_token"]

        # Simulate customer tracking traffic exceeding
        # the original global 60/min anonymous limit.
        for _ in range(75):
            response = self.expect(
                self.api(
                    "GET",
                    f"public/tickets/{token}/",
                    client=guest,
                ),
                200,
            )

            self.assertEqual(
                response.json()["service_name"],
                self.service.name,
            )

        # Simulate additional public TV display polling.
        for _ in range(75):
            self.expect(
                self.api(
                    "GET",
                    base + "display/",
                    client=guest,
                ),
                200,
            )

        # A new customer on the same IP must still
        # be able to retrieve available services.
        new_customer = self.fresh_client()

        response = self.expect(
            self.api(
                "GET",
                base + "services/",
                client=new_customer,
            ),
            200,
        )

        self.assertTrue(
            any(
                service["name"] == self.service.name
                for service in response.json()["services"]
            )
        )

        # The new customer must also be able to join.
        second = self.expect(
            self.api(
                "POST",
                base + "join/",
                {
                    "branch_service_id": self.offering.pk,
                    "request_id": str(uuid.uuid4()),
                },
                client=new_customer,
            ),
            201,
        )

        self.assertNotEqual(
            second.json()["tracking_token"],
            token,
        )

    def test_join_rate_limit_does_not_block_service_reads(self):
        guest = self.fresh_client()

        base = (
            f"public/{self.business.slug}/"
            f"{self.branch.slug}/"
        )

        # Invalid writes also consume the write quota.
        # No tickets are created by these requests.
        for _ in range(60):
            self.expect(
                self.api(
                    "POST",
                    base + "join/",
                    {},
                    client=guest,
                ),
                400,
            )

        # The next write must still be throttled.
        self.expect(
            self.api(
                "POST",
                base + "join/",
                {},
                client=guest,
            ),
            429,
        )

        # Exhausting write quota must not prevent reads.
        self.expect(
            self.api(
                "GET",
                base + "services/",
                client=guest,
            ),
            200,
        )

        self.expect(
            self.api(
                "GET",
                base + "display/",
                client=guest,
            ),
            200,
        )
