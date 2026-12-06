"""QueueBee / Chunk 11: concurrent queue integrity checks (SQLite + PostgreSQL).

Place at: backend/qa_tests/test_queue_concurrency.py
Run: python manage.py test qa_tests.test_queue_concurrency --verbosity 2

SQLite mode: runs genuine concurrent operations using different DB connections.
SQLite has database-wide write contention and does NOT implement Django's
select_for_update row locking. When SQLite reports a transient database lock,
the *test harness* retries the COMPLETE service operation (simulates a client
retry). A PASS therefore checks eventual data integrity with caller retries,
NOT that a live API gracefully handles a first-attempt SQLite lock error.

PostgreSQL mode: original parallel tests execute without retries, testing
row-level locking behavior.

Django runs these against an isolated disposable TEST database. Never point
these tests at a production database.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep

from django.contrib.auth import get_user_model
from django.db import connection, connections, close_old_connections, OperationalError
from django.test import TransactionTestCase
from rest_framework.exceptions import APIException

from businesses.models import (
    Branch, BranchService, Business, Counter, CounterService, Service,
)
from queues.models import QueueDay, Ticket, TicketEvent
from queues.services import call_next, join_queue, today_dhaka


class QueueConcurrencyTests(TransactionTestCase):
    # TransactionTestCase is necessary: TestCase wraps each test in a transaction,
    # making other thread connections unable to observe uncommitted seed records.

    def setUp(self):
        if connection.vendor not in ("postgresql", "sqlite"):
            self.skipTest("This suite supports SQLite and PostgreSQL")

        user = get_user_model().objects.create_user(
            email="concurrent-qa@queuebee.test", password="QueueBee-Test-2026!",
        )
        self.business = Business.objects.create(
            name="Concurrency QA", slug="concurrency-qa", owner=user,
        )
        self.branch = Branch.objects.create(
            business=self.business, name="North", slug="north",
        )
        self.service = Service.objects.create(
            business=self.business, name="Help Desk", slug="help-desk",
        )
        self.offering = BranchService.objects.create(
            branch=self.branch, service=self.service, token_prefix="H",
        )
        self.counter1 = Counter.objects.create(
            business=self.business, branch=self.branch,
            number=1, label="Desk 1", is_open=True,
        )
        self.counter2 = Counter.objects.create(
            business=self.business, branch=self.branch,
            number=2, label="Desk 2", is_open=True,
        )
        CounterService.objects.create(
            counter=self.counter1, branch_service=self.offering,
        )
        CounterService.objects.create(
            counter=self.counter2, branch_service=self.offering,
        )

    def parallel(self, count, worker):
        """Start independent DB connections at approximately the same instant.

        SQLite note: lock errors abort the current atomic transaction. A retry
        must start a NEW service call / transaction; sleeping inside the old
        transaction cannot resolve the write-lock upgrade conflict.
        """
        gate = Barrier(count)
        sqlite_mode = connection.vendor == "sqlite"

        def run(index):
            close_old_connections()
            try:
                gate.wait(timeout=15)
                max_attempts = 30 if sqlite_mode else 1
                for attempt in range(max_attempts):
                    try:
                        return worker(index)
                    except OperationalError as exc:
                        # Only transient SQLite lock contention is retried.
                        # Other DB exceptions (including IntegrityError) must
                        # surface as real test failures.
                        locked = "locked" in str(exc).lower() or "busy" in str(exc).lower()
                        if not sqlite_mode or not locked:
                            raise
                        connections.close_all()  # discard rolled-back connection
                        if attempt == max_attempts - 1:
                            raise AssertionError(
                                f"SQLite operation could not finish after "
                                f"{max_attempts} attempts: {exc}"
                            ) from exc
                        # Deterministic backoff/jitter prevents workers from
                        # repeatedly colliding on the same SQLite write lock.
                        sleep(min(0.015 * (attempt + 1) + 0.007 * index, 0.25))
                raise AssertionError("Unexpected exhausted retry loop")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=count) as pool:
            futures = [pool.submit(run, i) for i in range(count)]
            return [future.result(timeout=60) for future in futures]

    def join(self, browser_id, request_id):
        return join_queue(
            business=self.business,
            branch=self.branch,
            branch_service_id=self.offering.pk,
            browser_id=browser_id,
            request_id=request_id,
        )

    def make_waiting_ticket(self, number):
        return Ticket.objects.create(
            business=self.business,
            branch=self.branch,
            service=self.service,
            branch_service=self.offering,
            queue_date=today_dhaka(),
            number=number,
            prefix_snapshot=self.offering.token_prefix,
            browser_session_id=uuid.uuid4(),
            request_id=uuid.uuid4(),
        )

    def test_01_parallel_joins_issue_unique_sequential_numbers(self):
        people = 6

        def worker(_):
            ticket, created = self.join(uuid.uuid4(), uuid.uuid4())
            return ticket.pk, ticket.number, created

        results = self.parallel(people, worker)
        self.assertEqual(sorted(number for _, number, _ in results), list(range(1, people + 1)))
        self.assertTrue(all(created for _, _, created in results))
        self.assertEqual(len({pk for pk, _, _ in results}), people)
        self.assertEqual(Ticket.objects.count(), people)
        self.assertEqual(TicketEvent.objects.filter(reason="JOINED").count(), people)
        day = QueueDay.objects.get(branch_service=self.offering, local_date=today_dhaka())
        self.assertEqual(day.last_number, people)

    def test_02_two_counters_cannot_call_same_waiting_ticket(self):
        first = self.make_waiting_ticket(1)
        second = self.make_waiting_ticket(2)
        counters = [self.counter1, self.counter2]

        def worker(index):
            ticket = call_next(counters[index], actor=None)
            return ticket.pk, ticket.counter_id

        results = self.parallel(2, worker)
        self.assertEqual({pk for pk, _ in results}, {first.pk, second.pk})
        self.assertEqual({counter_id for _, counter_id in results},
                         {self.counter1.pk, self.counter2.pk})
        self.assertEqual(Ticket.objects.filter(status=Ticket.Status.CALLED).count(), 2)
        self.assertEqual(TicketEvent.objects.filter(to_status=Ticket.Status.CALLED).count(), 2)

    def test_03_same_browser_cannot_join_twice_at_once(self):
        browser = uuid.uuid4()

        def worker(_):
            try:
                ticket, created = self.join(browser, uuid.uuid4())
                return ("created", ticket.pk) if created else ("reused", ticket.pk)
            except APIException as exc:
                return ("rejected", exc.status_code)

        results = self.parallel(2, worker)
        self.assertEqual(sum(outcome == "created" for outcome, _ in results), 1)
        self.assertEqual(sum(outcome == "rejected" for outcome, _ in results), 1)
        self.assertEqual(Ticket.objects.count(), 1)

    def test_04_simultaneous_identical_retry_returns_same_ticket(self):
        """Expected one create + one replay of the same request ID.

        On SQLite, the test harness retries transient database-lock errors.
        IntegrityError is NOT swallowed; it signals an unresolved race.
        """
        browser = uuid.uuid4()
        request_id = uuid.uuid4()

        def worker(_):
            ticket, created = self.join(browser, request_id)
            return ticket.pk, created

        results = self.parallel(2, worker)
        self.assertEqual(len({pk for pk, _ in results}), 1)
        self.assertEqual(sorted(created for _, created in results), [False, True])
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(TicketEvent.objects.filter(reason="JOINED").count(), 1)
