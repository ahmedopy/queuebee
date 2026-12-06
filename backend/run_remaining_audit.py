
import os
import sys
import time
import uuid
import sqlite3
import tempfile
import subprocess

from pathlib import Path
from contextlib import closing
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor


# =========================================================
# CONSOLIDATED AUDIT RUNNER
# =========================================================

def run_audit():
    root = Path(__file__).resolve().parent
    python = sys.executable

    groups = [
        (
            "Backend Regression + PR-01 + PR-02 + PR-03",
            [
                python, "manage.py", "test",
                "qa_tests",
                "production_readiness_tests.test_clock_tasks",
                "production_readiness_tests.test_queue_integrity",
                "production_readiness_tests.test_access_security",
                "--verbosity", "2"
            ]
        ),
        (
            "PR-04: Browser Retry",
            [
                python, "manage.py", "test",
                "production_readiness_tests.test_browser_retry",
                "--settings=backend.browser_test_settings",
                "--verbosity", "2"
            ]
        ),
        (
            "PR-05 + PR-08 + PR-09: SQLite Audit",
            [
                python,
                str(Path(__file__).resolve()),
                "--sqlite-only"
            ]
        )
    ]

    results = []

    for title, command in groups:
        print("\n" + "=" * 70, flush=True)
        print(title, flush=True)
        print("=" * 70, flush=True)

        started = time.perf_counter()

        result = subprocess.run(
            command,
            cwd=root,
            check=False
        )

        elapsed = time.perf_counter() - started

        results.append(
            (title, result.returncode, elapsed)
        )

    print("\n" + "=" * 70)
    print("QUEUEBEE FINAL AUDIT SUMMARY")
    print("=" * 70)

    for title, code, elapsed in results:
        status = "PASS" if code == 0 else "FAIL"
        print(f"[{status}] {title} ({elapsed:.2f}s)")

    failed = sum(
        code != 0 for _, code, _ in results
    )

    print("-" * 70)
    print(f"Groups passed: {len(results) - failed}/{len(results)}")
    print(f"Groups failed: {failed}")

    return 1 if failed else 0


# =========================================================
# ISOLATED FILE-BASED SQLITE TEST RUNNER
# =========================================================

def run_sqlite_tests():
    os.environ.setdefault(
        "DJANGO_SETTINGS_MODULE",
        "backend.settings"
    )

    import django
    from django.conf import settings
    from django.test.utils import get_runner

    database = settings.DATABASES["default"]

    if database["ENGINE"] != "django.db.backends.sqlite3":
        raise RuntimeError(
            "This audit requires SQLite."
        )

    # Never run concurrency or recovery tests on db.sqlite3.
    with tempfile.TemporaryDirectory(
        prefix="queuebee_audit_"
    ) as directory:

        database.setdefault("TEST", {})
        database["TEST"]["NAME"] = str(
            Path(directory) / "audit.sqlite3"
        )

        django.setup()

        runner_class = get_runner(settings)

        runner = runner_class(
            verbosity=2,
            interactive=False
        )

        failures = runner.run_tests([
            "run_remaining_audit.SQLiteAuditTests"
        ])

        return 1 if failures else 0


if __name__ == "__main__":
    if "--sqlite-only" in sys.argv:
        sys.exit(run_sqlite_tests())

    sys.exit(run_audit())


# =========================================================
# SQLITE TEST CASES
# =========================================================

from django.core.cache import cache
from django.db import connection
from django.db import connections
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings

from businesses.models import Counter, CounterService

from queues.models import Ticket, TicketEvent, QueueDay

from queues.services import (
    join_queue,
    call_next,
    transition_ticket,
    QueueConflict
)

from qa_tests.test_api import (
    SeededWorkspace,
    TEST_CACHE
)


@override_settings(CACHES=TEST_CACHE)
class SQLiteAuditTests(
    SeededWorkspace,
    TransactionTestCase
):

    def setUp(self):
        type(self).setUpTestData()
        cache.clear()

    def join(
        self,
        browser_id=None,
        request_id=None
    ):
        return join_queue(
            business=self.business,
            branch=self.branch,
            branch_service_id=self.offering.pk,
            browser_id=browser_id or uuid.uuid4(),
            request_id=request_id or uuid.uuid4()
        )

    def join_result(
        self,
        browser_id=None,
        request_id=None
    ):
        ticket, created = self.join(
            browser_id,
            request_id
        )

        return ticket.pk, created

    def race(self, jobs):
        barrier = Barrier(len(jobs))

        def worker(job):
            close_old_connections()

            try:
                barrier.wait(timeout=30)
                return ("ok", job())

            except QueueConflict as exc:
                return ("conflict", exc.get_codes())

            except Exception as exc:
                return (
                    "error",
                    type(exc).__name__,
                    str(exc)
                )

            finally:
                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=len(jobs)
        ) as pool:
            results = list(pool.map(worker, jobs))

        unexpected = [
            item for item in results
            if item[0] == "error"
        ]

        self.assertFalse(
            unexpected,
            f"Unexpected concurrent errors: {unexpected}"
        )

        return results

    # =====================================================
    # PR-05: SQLITE CONCURRENCY
    # =====================================================

    def test_SQL01_25_simultaneous_customer_joins(self):
        results = self.race([
            lambda: self.join_result()
            for _ in range(25)
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            25
        )

        numbers = list(
            Ticket.objects.filter(
                branch_service=self.offering
            ).order_by("number").values_list(
                "number", flat=True
            )
        )

        self.assertEqual(
            numbers,
            list(range(1, 26))
        )

        day = QueueDay.objects.get(
            branch_service=self.offering
        )

        self.assertEqual(day.last_number, 25)

        self.offering.refresh_from_db()

        self.assertEqual(
            self.offering.last_issued_number,
            25
        )

    def test_SQL02_same_request_id_concurrent_retry(self):
        browser = uuid.uuid4()
        request = uuid.uuid4()

        results = self.race([
            lambda: self.join_result(browser, request),
            lambda: self.join_result(browser, request)
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            2
        )

        first = results[0][1]
        second = results[1][1]

        self.assertEqual(first[0], second[0])

        self.assertCountEqual(
            [first[1], second[1]],
            [True, False]
        )

        self.assertEqual(
            Ticket.objects.filter(
                request_id=request
            ).count(),
            1
        )

    def test_SQL03_same_browser_concurrent_requests(self):
        browser = uuid.uuid4()

        results = self.race([
            lambda: self.join_result(browser),
            lambda: self.join_result(browser)
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            1
        )

        conflicts = [
            r[1] for r in results
            if r[0] == "conflict"
        ]

        self.assertEqual(
            conflicts,
            ["ACTIVE_TICKET_EXISTS"]
        )

        self.assertEqual(
            Ticket.objects.filter(
                browser_session_id=browser,
                status__in=Ticket.ACTIVE_STATUSES
            ).count(),
            1
        )

    def test_SQL04_two_counters_claim_one_ticket(self):
        ticket, _ = self.join()

        second_counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            number=2,
            label="Desk 2",
            is_open=True
        )

        CounterService.objects.create(
            counter=second_counter,
            branch_service=self.offering
        )

        results = self.race([
            lambda: call_next(
                self.counter, self.owner
            ).pk,
            lambda: call_next(
                second_counter, self.owner
            ).pk
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            1
        )

        conflicts = [
            r[1] for r in results
            if r[0] == "conflict"
        ]

        self.assertEqual(conflicts, ["QUEUE_EMPTY"])

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.CALLED
        )

        self.assertEqual(
            ticket.events.filter(
                reason="CALLED"
            ).count(),
            1
        )

    def test_SQL05_customer_cancel_vs_counter_call(self):
        ticket, _ = self.join()

        results = self.race([
            lambda: call_next(
                self.counter, self.owner
            ).pk,

            lambda: transition_ticket(
                ticket.pk,
                Ticket.Status.CANCELLED,
                browser_id=ticket.browser_session_id
            ).pk
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            1
        )

        ticket.refresh_from_db()

        self.assertIn(
            ticket.status,
            [
                Ticket.Status.CALLED,
                Ticket.Status.CANCELLED
            ]
        )

        expected_conflict = (
            "INVALID_TRANSITION"
            if ticket.status == Ticket.Status.CALLED
            else "QUEUE_EMPTY"
        )

        conflicts = [
            r[1] for r in results
            if r[0] == "conflict"
        ]

        self.assertEqual(
            conflicts,
            [expected_conflict]
        )

        self.assertEqual(
            ticket.events.filter(
                reason__in=["CALLED", "CANCELLED"]
            ).count(),
            1
        )

    def test_SQL06_concurrent_duplicate_completion(self):
        ticket, _ = self.join()

        call_next(self.counter, self.owner)

        transition_ticket(
            ticket.pk,
            Ticket.Status.SERVING,
            actor=self.owner
        )

        def complete():
            return transition_ticket(
                ticket.pk,
                Ticket.Status.COMPLETED,
                actor=self.owner
            ).pk

        results = self.race([
            complete,
            complete
        ])

        self.assertEqual(
            sum(r[0] == "ok" for r in results),
            1
        )

        conflicts = [
            r[1] for r in results
            if r[0] == "conflict"
        ]

        self.assertEqual(
            conflicts,
            ["INVALID_TRANSITION"]
        )

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.COMPLETED
        )

        self.assertEqual(
            ticket.events.filter(
                reason="COMPLETED"
            ).count(),
            1
        )

    # =====================================================
    # PR-08: SQLITE BACKUP AND RESTORE
    # =====================================================

    def test_SQL07_backup_restore_integrity(self):
        for _ in range(5):
            self.join()

        ticket = call_next(
            self.counter,
            self.owner
        )

        transition_ticket(
            ticket.pk,
            Ticket.Status.SERVING,
            actor=self.owner
        )

        transition_ticket(
            ticket.pk,
            Ticket.Status.COMPLETED,
            actor=self.owner
        )

        models = [
            Ticket,
            TicketEvent,
            QueueDay
        ]

        connection.ensure_connection()

        source_name = Path(
            connection.settings_dict["NAME"]
        )

        self.assertEqual(
            source_name.name,
            "audit.sqlite3"
        )

        with tempfile.TemporaryDirectory() as directory:

            backup_path = str(
                Path(directory) / "backup.sqlite3"
            )

            restored_path = str(
                Path(directory) / "restored.sqlite3"
            )

            with closing(
                sqlite3.connect(backup_path)
            ) as backup:

                connection.connection.backup(backup)

                self.assertEqual(
                    backup.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0],
                    "ok"
                )

                with closing(
                    sqlite3.connect(restored_path)
                ) as restored:

                    backup.backup(restored)

                    self.assertEqual(
                        restored.execute(
                            "PRAGMA integrity_check"
                        ).fetchone()[0],
                        "ok"
                    )

                    self.assertEqual(
                        restored.execute(
                            "PRAGMA foreign_key_check"
                        ).fetchall(),
                        []
                    )

                    for model in models:
                        table = connection.ops.quote_name(
                            model._meta.db_table
                        )

                        restored_count = restored.execute(
                            f"SELECT COUNT(*) FROM {table}"
                        ).fetchone()[0]

                        self.assertEqual(
                            restored_count,
                            model.objects.count()
                        )

                    ticket_table = connection.ops.quote_name(
                        Ticket._meta.db_table
                    )

                    status = restored.execute(
                        f"SELECT status FROM {ticket_table} "
                        "WHERE id = ?",
                        (ticket.pk,)
                    ).fetchone()[0]

                    self.assertEqual(
                        status,
                        "COMPLETED"
                    )

    # =====================================================
    # PR-09: BASELINE PERFORMANCE
    # =====================================================

    def test_SQL08_100_ticket_performance_baseline(self):
        started = time.perf_counter()

        for _ in range(100):
            self.join()

        join_elapsed = (
            time.perf_counter() - started
        )

        started = time.perf_counter()

        for _ in range(100):
            ticket = call_next(
                self.counter,
                self.owner
            )

            transition_ticket(
                ticket.pk,
                Ticket.Status.SERVING,
                actor=self.owner
            )

            transition_ticket(
                ticket.pk,
                Ticket.Status.COMPLETED,
                actor=self.owner
            )

        processing_elapsed = (
            time.perf_counter() - started
        )

        self.assertEqual(
            Ticket.objects.filter(
                branch_service=self.offering,
                status=Ticket.Status.COMPLETED
            ).count(),
            100
        )

        numbers = list(
            Ticket.objects.filter(
                branch_service=self.offering
            ).order_by("number").values_list(
                "number",
                flat=True
            )
        )

        self.assertEqual(
            numbers,
            list(range(1, 101))
        )

        print("\nPERFORMANCE BASELINE")

        print(
            f"100 joins: {join_elapsed:.3f}s"
        )

        print(
            f"100 full service cycles: "
            f"{processing_elapsed:.3f}s"
        )

        print(
            f"Average join time: "
            f"{join_elapsed * 10:.2f}ms"
        )

        print(
            f"Average service cycle: "
            f"{processing_elapsed * 10:.2f}ms"
        )
