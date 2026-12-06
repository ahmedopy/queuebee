"""Dedicated, file-backed SQLite configuration for QueueBee browser E2E tests.

Save as: backend/backend/browser_test_settings.py
Run: python manage.py test browser_tests.test_browser_journey \
    --settings=backend.browser_test_settings --verbosity 2

This only changes where Django creates its disposable TEST database.
It does not change the development db.sqlite3 or application session/security logic.
"""

from copy import deepcopy
from pathlib import Path
import tempfile
import uuid

from .settings import *  # noqa: F403,F401 - import the normal project settings

DATABASES = deepcopy(DATABASES)  # noqa: F405

if DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
    raise RuntimeError("This browser test settings module is for SQLite only.")

# Django normally selects a shared in-memory SQLite test database. A dedicated
# file avoids the special shared-connection behavior of LiveServerTestCase.
# A fresh random name prevents accidental reuse of a real database file.
unique_test_name = f"queuebee_browser_test_{uuid.uuid4().hex}.sqlite3"
DATABASES["default"]["TEST"] = {
    **DATABASES["default"].get("TEST", {}),
    "NAME": str(Path(tempfile.gettempdir()) / unique_test_name),
}
