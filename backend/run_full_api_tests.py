"""Run QueueBee's all-app functional tests without touching the development DB.

Usage from the QueueBee backend directory:
    python run_full_api_tests.py
"""
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

try:
    import django
    django.setup()
    from django.conf import settings
    from qa_tests.runner import QueueBeeReportRunner
except Exception as exc:
    print(f"Unable to initialize Django test runner: {exc}")
    sys.exit(2)

if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
    print("Safety stop: This runner is configured only for SQLite development projects.")
    sys.exit(2)

# No live Redis or Celery required. Django test runner creates a separate test DB.
runner = QueueBeeReportRunner(verbosity=2, interactive=False, keepdb=False, parallel=1)
failures = runner.run_tests(["qa_tests"])
sys.exit(1 if failures else 0)
