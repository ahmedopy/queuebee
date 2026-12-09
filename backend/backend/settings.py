"""QueueBee SaaS MVP v3 settings. Same-origin Django session + CSRF."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is required. Copy .env.example to .env.")
DEBUG = os.getenv("DEBUG", "False").lower() in ("1", "true", "yes")
ALLOWED_HOSTS = [s.strip() for s in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if s.strip()]
CSRF_TRUSTED_ORIGINS = [s.strip() for s in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if s.strip()]

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "django_filters", "drf_spectacular",
    "coreauth", "accounts", "businesses", "queues",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "backend.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.debug", "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "backend.wsgi.application"
ASGI_APPLICATION = "backend.asgi.application"
AUTH_USER_MODEL = "coreauth.User"


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
    "anon": "60/min",
    "public_services": "300/min",
    "public_tracking": "1200/min",
    "public_display": "300/min",
    "public_join": "60/min",
    "public_cancel": "60/min",
},
    "EXCEPTION_HANDLER": "backend.exceptions.api_exception_handler",
}
SPECTACULAR_SETTINGS = {"TITLE": "QueueBee API", "VERSION": "3.0.0", "SERVE_INCLUDE_SCHEMA": False}
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "queuebee-development",
    }
}

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TIMEZONE = "Asia/Dhaka"
CELERY_BEAT_SCHEDULE = {
    "queuebee-no-show": {"task": "queues.tasks.expire_called_tickets", "schedule": 60},
    "queuebee-old-day": {"task": "queues.tasks.expire_previous_day_tickets", "schedule": 300},
}


# SQLite concurrency configuration
if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
    DATABASES["default"].setdefault("OPTIONS", {})

    DATABASES["default"]["OPTIONS"].update({
        "timeout": 30,
        "transaction_mode": "IMMEDIATE",
    })

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(BASE_DIR) / "media"

# Explicit rollout of the managed journey UI; the existing QR flow remains the default.
QUEUEBEE_ENABLE_MANAGED_JOURNEYS = os.getenv("QUEUEBEE_ENABLE_MANAGED_JOURNEYS", "false").lower() == "true"


# Explicitly configured SMS delivery adapter and stable, separate HMAC key.
# Do not expose either secret in frontend or source archives.
QUEUEBEE_OTP_SENDER = os.getenv("QUEUEBEE_OTP_SENDER", "")
QUEUEBEE_IDENTITY_KEY = os.getenv("QUEUEBEE_IDENTITY_KEY", "")

# Remote admission requires a configured proof verifier, not untrusted browser coordinates.
QUEUEBEE_LOCATION_VERIFIER = os.getenv("QUEUEBEE_LOCATION_VERIFIER", "")
QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES = os.getenv("QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES", "")

CELERY_BEAT_SCHEDULE["queuebee-remote-arrivals"] = {"task":"queues.tasks.expire_remote_arrivals","schedule":60}
QUEUEBEE_TRAVEL_ESTIMATOR = os.getenv("QUEUEBEE_TRAVEL_ESTIMATOR", "")


# Explicit manual receipt recording, not a payment gateway.
QUEUEBEE_ENABLE_MANUAL_PAYMENTS = os.getenv("QUEUEBEE_ENABLE_MANUAL_PAYMENTS", "false").lower() == "true"
CELERY_BEAT_SCHEDULE["queuebee-appointments"] = {"task":"queues.tasks.expire_appointment_reservations","schedule":60}
CELERY_BEAT_SCHEDULE["queuebee-appointment-reminders"] = {"task":"queues.tasks.appointment_reminders","schedule":60}
