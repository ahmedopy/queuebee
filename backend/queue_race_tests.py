
import os
import sys
import tempfile
import uuid

from pathlib import Path
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor


# =====================================================
# ISOLATED TEST RUNNER
# =====================================================

if __name__ == "__main__":

    os.environ["DJANGO_SETTINGS_MODULE"] = "backend.settings"

    import django

    from django.conf import settings

    db = settings.DATABASES["default"]

    if db["ENGINE"] != "django.db.backends.sqlite3":
        raise RuntimeError(
            "This test runner is designed for SQLite."
        )

    mode = db.get("OPTIONS", {}).get(
        "transaction_mode", ""
    )

    if str(mode).upper() != "IMMEDIATE":
        raise RuntimeError(
            "SQLite IMMEDIATE transaction mode required. "
            f"Current mode: {mode!r}"
        )

    if len(settings.DATABASES) != 1:
        raise RuntimeError(
            "Unexpected multiple database configuration."
        )

    original_db = str(db["NAME"])

    with tempfile.TemporaryDirectory(
        prefix="queuebee_race_"
    ) as temp_dir:

        test_db = str(
            Path(temp_dir) / "race_test.sqlite3"
        )

        db.setdefault("TEST", {})["NAME"] = test_db

        settings.CACHES = {
            "default": {
                "BACKEND": (
                    "django.core.cache.backends."
                    "locmem.LocMemCache"
                ),
                "LOCATION": "queuebee-race-tests",
            }
        }

        settings.ALLOWED_HOSTS = ["testserver"]

        django.setup()

        from django.db import connections
        from django.test.utils import get_runner

        print("\n=== QUEUEBEE CONCURRENCY TEST ===")
        print(f"Original DB: {original_db}")
        print(f"Isolated test DB: {test_db}")
        print(f"Transaction mode: {mode}")
        print("Production code changes: NONE")
        print("Existing database writes: NOT ALLOWED")
        print()

        runner_class = get_runner(settings)

        runner = runner_class(
            verbosity=2,
            interactive=False,
            keepdb=False,
            parallel=1,
        )

        try:

            failures = runner.run_tests(
                ["queue_race_tests.QueueRaceTests"]
            )

        finally:

            connections.close_all()

    print("\nTemporary test directory cleaned.")

    sys.exit(1 if failures else 0)


# =====================================================
# TEST IMPORTS
# =====================================================

from django.contrib.auth import get_user_model
from django.core.cache import cache

from django.db import (
    connection,
    connections,
    close_old_connections,
)

from django.test import (
    Client,
    TransactionTestCase,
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

from queues.services import eligible_counter_mappings


ROUNDS = 5


# =====================================================
# CONCURRENCY TEST SUITE
# =====================================================

class QueueRaceTests(TransactionTestCase):

    def setUp(self):

        db_name = Path(
            str(connection.settings_dict["NAME"])
        )

        # Fail closed if the isolated database is
        # not actually being used.

        if (
            db_name.name != "race_test.sqlite3"
            or not db_name.parent.name.startswith(
                "queuebee_race_"
            )
        ):
            raise RuntimeError(
                f"Unsafe test database: {db_name}"
            )

        mode = connection.settings_dict.get(
            "OPTIONS", {}
        ).get("transaction_mode")

        self.assertEqual(
            str(mode).upper(),
            "IMMEDIATE",
        )

        cache.clear()

        SaaSPlan.objects.get_or_create(
            code="BUSINESS",
            defaults={
                "name": "Business",
                "max_branches": 3,
                "max_counters": 10,
                "max_members": 15,
            },
        )

        self.owner = (
            get_user_model().objects.create_user(
                email=(
                    f"race-{uuid.uuid4().hex[:12]}"
                    "@queuebee.test"
                ),
                password="QueueBeeRaceTest!2026",
            )
        )


    # -------------------------------------------------
    # CREATE INDEPENDENT FIXTURE FOR EVERY ROUND
    # -------------------------------------------------

    def workspace(self, second_counter=False):

        cache.clear()

        suffix = uuid.uuid4().hex[:12]

        business = build_business(
            self.owner,
            name=f"Race Test {suffix}",
            slug=f"race-{suffix}",
            plan_code="BUSINESS",
        )

        branch = Branch.objects.create(
            business=business,
            name="Dhanmondi",
            slug="dhanmondi",
        )

        service = Service.objects.create(
            business=business,
            name="Scaling",
            slug="scaling",
        )

        offering = BranchService.objects.create(
            branch=branch,
            service=service,
            token_prefix="T",
        )

        counter = Counter.objects.create(
            business=business,
            branch=branch,
            number=1,
            label="Desk 1",
            is_active=True,
            is_open=True,
        )

        mapping = CounterService.objects.create(
            counter=counter,
            branch_service=offering,
            is_active=True,
        )

        result = {
            "business": business,
            "branch": branch,
            "offering": offering,
            "counter": counter,
            "mapping": mapping,
        }

        if second_counter:

            counter2 = Counter.objects.create(
                business=business,
                branch=branch,
                number=2,
                label="Desk 2",
                is_active=True,
                is_open=True,
            )

            mapping2 = CounterService.objects.create(
                counter=counter2,
                branch_service=offering,
                is_active=True,
            )

            result["counter2"] = counter2
            result["mapping2"] = mapping2

        return result


    # -------------------------------------------------
    # REAL AUTHENTICATION AND CSRF CLIENTS
    # -------------------------------------------------

    def make_client(self, workspace, owner=False):

        client = Client(
            enforce_csrf_checks=True
        )

        if owner:

            client.force_login(self.owner)

            session = client.session

            session["business_id"] = (
                workspace["business"].pk
            )

            session.save()

        response = client.get(
            "/api/v1/auth/csrf/"
        )

        self.assertEqual(
            response.status_code,
            200,
            response.content,
        )

        return (
            client,
            client.cookies["csrftoken"].value,
        )


    def join_operation(self, workspace):

        client, csrf = self.make_client(
            workspace
        )

        business = workspace["business"]
        branch = workspace["branch"]

        url = (
            f"/api/v1/public/{business.slug}/"
            f"{branch.slug}/join/"
        )

        payload = {
            "branch_service_id": (
                workspace["offering"].pk
            ),
            "request_id": str(uuid.uuid4()),
        }

        def execute():

            return client.post(
                url,
                data=payload,
                content_type="application/json",
                HTTP_X_CSRFTOKEN=csrf,
            )

        return execute


    def config_operation(
        self,
        workspace,
        resource,
        object_id,
        method="PATCH",
    ):

        client, csrf = self.make_client(
            workspace,
            owner=True,
        )

        business_id = workspace["business"].pk

        url = (
            f"/api/v1/{resource}/{object_id}/"
            f"?business={business_id}"
        )

        def execute():

            if method == "DELETE":

                return client.delete(
                    url,
                    HTTP_X_CSRFTOKEN=csrf,
                )

            return client.patch(
                url,
                data={"is_active": False},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=csrf,
            )

        return execute


    # -------------------------------------------------
    # RUN REQUESTS SIMULTANEOUSLY
    # -------------------------------------------------

    def race(self, operations):

        barrier = Barrier(len(operations))

        def worker(operation):

            close_old_connections()

            try:

                barrier.wait(timeout=30)

                response = operation()

                return {
                    "status": response.status_code,
                    "body": response.content.decode(
                        "utf-8",
                        errors="replace",
                    ),
                }

            finally:

                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=len(operations)
        ) as pool:

            futures = [
                pool.submit(worker, operation)
                for operation in operations
            ]

            results = [
                future.result(timeout=90)
                for future in futures
            ]

        return results


    # -------------------------------------------------
    # DATABASE INTEGRITY ASSERTIONS
    # -------------------------------------------------

    def eligible_count(self, workspace):

        return eligible_counter_mappings(
            branch_id=workspace["branch"].pk,
            business_id=workspace["business"].pk,
        ).filter(
            branch_service_id=workspace["offering"].pk,
        ).count()


    def assert_integrity(
        self,
        workspace,
        expected_tickets,
    ):

        tickets = list(
            Ticket.objects.filter(
                business=workspace["business"],
                branch_service=workspace["offering"],
            ).order_by("number")
        )

        self.assertEqual(
            len(tickets),
            expected_tickets,
        )

        numbers = [
            ticket.number for ticket in tickets
        ]

        self.assertEqual(
            len(numbers),
            len(set(numbers)),
            "Duplicate ticket numbers detected.",
        )

        self.assertEqual(
            numbers,
            list(range(1, expected_tickets + 1)),
            "Ticket sequence is inconsistent.",
        )

        for ticket in tickets:

            self.assertEqual(
                ticket.status,
                Ticket.Status.WAITING,
            )

            self.assertIsNone(
                ticket.counter_id
            )

            self.assertEqual(
                TicketEvent.objects.filter(
                    ticket=ticket
                ).count(),
                1,
            )

        if tickets:

            self.assertGreater(
                self.eligible_count(workspace),
                0,
                "STRANDED CUSTOMERS DETECTED",
            )


    def assert_join_config_race(
        self,
        workspace,
        results,
        config_success=200,
    ):

        join = results[0]["status"]
        config = results[1]["status"]

        allowed = [
            (201, 409),
            (409, config_success),
        ]

        self.assertIn(
            (join, config),
            allowed,
            results,
        )

        if join == 201:

            self.assert_integrity(
                workspace,
                expected_tickets=1,
            )

            self.assertEqual(
                self.eligible_count(workspace),
                1,
            )

            return "CUSTOMER_WON"

        self.assert_integrity(
            workspace,
            expected_tickets=0,
        )

        self.assertEqual(
            self.eligible_count(workspace),
            0,
        )

        return "CONFIGURATION_WON"


    # -------------------------------------------------
    # TEST 01: JOIN VS MAPPING DEACTIVATION
    # -------------------------------------------------

    def test_01_join_vs_mapping_deactivation(self):

        outcomes = []

        for i in range(ROUNDS):

            w = self.workspace()

            results = self.race([
                self.join_operation(w),
                self.config_operation(
                    w,
                    "counter-services",
                    w["mapping"].pk,
                ),
            ])

            outcome = self.assert_join_config_race(
                w, results
            )

            outcomes.append(outcome)

            print(
                f"Race 01 / Round {i + 1}: "
                f"PASS - {outcome}"
            )

        print("Outcomes:", outcomes)


    # -------------------------------------------------
    # TEST 02: JOIN VS MAPPING DELETION
    # -------------------------------------------------

    def test_02_join_vs_mapping_deletion(self):

        for i in range(ROUNDS):

            w = self.workspace()

            results = self.race([
                self.join_operation(w),
                self.config_operation(
                    w,
                    "counter-services",
                    w["mapping"].pk,
                    method="DELETE",
                ),
            ])

            outcome = self.assert_join_config_race(
                w,
                results,
                config_success=204,
            )

            print(
                f"Race 02 / Round {i + 1}: "
                f"PASS - {outcome}"
            )


    # -------------------------------------------------
    # TEST 03: JOIN VS COUNTER DEACTIVATION
    # -------------------------------------------------

    def test_03_join_vs_counter_deactivation(self):

        for i in range(ROUNDS):

            w = self.workspace()

            results = self.race([
                self.join_operation(w),
                self.config_operation(
                    w,
                    "counters",
                    w["counter"].pk,
                ),
            ])

            outcome = self.assert_join_config_race(
                w, results
            )

            print(
                f"Race 03 / Round {i + 1}: "
                f"PASS - {outcome}"
            )


    # -------------------------------------------------
    # TEST 04: TWO MAPPINGS DEACTIVATED TOGETHER
    # -------------------------------------------------

    def test_04_two_mapping_deactivations(self):

        for i in range(ROUNDS):

            w = self.workspace(
                second_counter=True
            )

            initial = self.join_operation(w)()

            self.assertEqual(
                initial.status_code,
                201,
                initial.content,
            )

            results = self.race([
                self.config_operation(
                    w,
                    "counter-services",
                    w["mapping"].pk,
                ),
                self.config_operation(
                    w,
                    "counter-services",
                    w["mapping2"].pk,
                ),
            ])

            statuses = sorted(
                item["status"]
                for item in results
            )

            self.assertEqual(
                statuses,
                [200, 409],
                results,
            )

            self.assertEqual(
                self.eligible_count(w),
                1,
            )

            self.assert_integrity(
                w,
                expected_tickets=1,
            )

            print(
                f"Race 04 / Round {i + 1}: "
                "PASS - One mapping protected"
            )


    # -------------------------------------------------
    # TEST 05: TWO COUNTERS DEACTIVATED TOGETHER
    # -------------------------------------------------

    def test_05_two_counter_deactivations(self):

        for i in range(ROUNDS):

            w = self.workspace(
                second_counter=True
            )

            initial = self.join_operation(w)()

            self.assertEqual(
                initial.status_code,
                201,
                initial.content,
            )

            results = self.race([
                self.config_operation(
                    w,
                    "counters",
                    w["counter"].pk,
                ),
                self.config_operation(
                    w,
                    "counters",
                    w["counter2"].pk,
                ),
            ])

            statuses = sorted(
                item["status"]
                for item in results
            )

            self.assertEqual(
                statuses,
                [200, 409],
                results,
            )

            self.assertEqual(
                self.eligible_count(w),
                1,
            )

            self.assert_integrity(
                w,
                expected_tickets=1,
            )

            print(
                f"Race 05 / Round {i + 1}: "
                "PASS - One counter protected"
            )


    # -------------------------------------------------
    # TEST 06: FIVE CUSTOMERS VS LAST MAPPING
    # -------------------------------------------------

    def test_06_five_joins_vs_deactivation(self):

        for i in range(ROUNDS):

            w = self.workspace()

            operations = [
                self.join_operation(w)
                for _ in range(5)
            ]

            operations.append(
                self.config_operation(
                    w,
                    "counter-services",
                    w["mapping"].pk,
                )
            )

            results = self.race(
                operations
            )

            joins = [
                item["status"]
                for item in results[:5]
            ]

            config = results[5]["status"]

            if config == 200:

                self.assertEqual(
                    joins,
                    [409] * 5,
                    results,
                )

                self.assert_integrity(
                    w,
                    expected_tickets=0,
                )

                self.assertEqual(
                    self.eligible_count(w),
                    0,
                )

                outcome = "CONFIGURATION_WON"

            else:

                self.assertEqual(
                    config,
                    409,
                    results,
                )

                self.assertEqual(
                    joins,
                    [201] * 5,
                    results,
                )

                self.assert_integrity(
                    w,
                    expected_tickets=5,
                )

                self.assertEqual(
                    self.eligible_count(w),
                    1,
                )

                outcome = "ALL_CUSTOMERS_ADMITTED"

            print(
                f"Race 06 / Round {i + 1}: "
                f"PASS - {outcome}"
            )
