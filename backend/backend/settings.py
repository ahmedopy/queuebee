"""
QueueBee SaaS MVP v3 — Django Settings.

Supports:
- Local development using local.env or fallback values.
- Production using .env or Docker Compose environment variables.
- PostgreSQL in production.
- SQLite in local development.
- WhiteNoise for static files.
- Redis caching and Celery background tasks.
- Gunicorn behind a trusted Nginx HTTPS reverse proxy.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured


# ==================== BASE DIRECTORY ====================

BASE_DIR = Path(__file__).resolve().parent.parent


# ==================== ENVIRONMENT ====================

PRODUCTION_ENV = BASE_DIR / ".env"
LOCAL_ENV = BASE_DIR / "local.env"

# Production must explicitly set APP_ENV=production
# through Docker Compose or system environment variables.

APP_ENV = os.getenv(
    "APP_ENV",
    "production" if PRODUCTION_ENV.is_file() else "local"
).strip().lower()

if APP_ENV not in {"local", "production"}:
    raise ImproperlyConfigured(
        "APP_ENV must be local or production"
    )

IS_PRODUCTION = APP_ENV == "production"

# System and Docker environment variables have highest priority.
# Never load local.env in production.

load_dotenv(
    PRODUCTION_ENV if IS_PRODUCTION else LOCAL_ENV,
    override=False
)


# ==================== ENVIRONMENT HELPERS ====================

def env_bool(name, default=False):
    value = os.getenv(name)

    if value is None:
        return default

    value = value.strip().lower()

    if value in {"true", "1", "yes", "on"}:
        return True

    if value in {"false", "0", "no", "off"}:
        return False

    raise ImproperlyConfigured(
        f"Invalid boolean value for {name}"
    )


def env_list(name, default=""):
    return [
        item.strip()
        for item in os.getenv(name, default).split(",")
        if item.strip()
    ]


def required_env(name):
    value = os.getenv(name)

    if not value or not value.strip():
        raise ImproperlyConfigured(
            f"Missing required environment variable: {name}"
        )

    return value


# ==================== SECURITY ====================

SECRET_KEY = (
    required_env("SECRET_KEY")
    if IS_PRODUCTION
    else os.getenv(
        "SECRET_KEY",
        "django-insecure-local-development-only"
    )
)

if not SECRET_KEY.strip():
    raise ImproperlyConfigured(
        "SECRET_KEY cannot be empty"
    )


DEBUG = env_bool("DEBUG", not IS_PRODUCTION)


ALLOWED_HOSTS = env_list(
    "ALLOWED_HOSTS",
    "" if IS_PRODUCTION else "localhost,127.0.0.1"
)


# ==================== PRODUCTION VALIDATION ====================

if IS_PRODUCTION:

    if DEBUG:
        raise ImproperlyConfigured(
            "DEBUG must be False in production"
        )

    if (
        len(SECRET_KEY) < 50
        or len(set(SECRET_KEY)) < 5
        or SECRET_KEY.startswith("django-insecure-")
    ):
        raise ImproperlyConfigured(
            "Use a strong, randomly generated production SECRET_KEY"
        )

    if not ALLOWED_HOSTS or any(
        "*" in host or host.startswith(".")
        for host in ALLOWED_HOSTS
    ):
        raise ImproperlyConfigured(
            "Set explicit ALLOWED_HOSTS in production"
        )


# ==================== HTTPS SECURITY ====================

SECURE_SSL_REDIRECT = env_bool(
    "SECURE_SSL_REDIRECT",
    IS_PRODUCTION
)

SECURE_HSTS_SECONDS = int(
    os.getenv("SECURE_HSTS_SECONDS", "0")
)

if SECURE_HSTS_SECONDS < 0:
    raise ImproperlyConfigured(
        "SECURE_HSTS_SECONDS cannot be negative"
    )

SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    False
)

SECURE_HSTS_PRELOAD = env_bool(
    "SECURE_HSTS_PRELOAD",
    False
)

# Enable only behind a trusted reverse proxy that overwrites
# X-Forwarded-Proto and prevents direct public Gunicorn access.

SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https")
    if env_bool("TRUST_PROXY_SSL_HEADER", False)
    else None
)

SECURE_CONTENT_TYPE_NOSNIFF = True

X_FRAME_OPTIONS = "DENY"


# ==================== COOKIE SECURITY ====================

SESSION_COOKIE_SECURE = env_bool(
    "SESSION_COOKIE_SECURE",
    IS_PRODUCTION
)

CSRF_COOKIE_SECURE = env_bool(
    "CSRF_COOKIE_SECURE",
    IS_PRODUCTION
)

SESSION_COOKIE_HTTPONLY = True

# QueueBee frontend reads the CSRF cookie and sends X-CSRFToken.
CSRF_COOKIE_HTTPONLY = False

SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

if IS_PRODUCTION and not (
    SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE
):
    raise ImproperlyConfigured(
        "Secure session and CSRF cookies are required in production"
    )


# ==================== FRONTEND CONFIGURATION ====================

# QueueBee uses same-origin frontend proxy authentication.

FRONTEND_URL = (
    required_env("FRONTEND_URL")
    if IS_PRODUCTION
    else os.getenv(
        "FRONTEND_URL",
        "http://localhost:3000"
    )
).rstrip("/")


# Validate frontend origin.

try:
    frontend = urlsplit(FRONTEND_URL)

    if (
        frontend.scheme not in (
            {"https"} if IS_PRODUCTION else {"http", "https"}
        )
        or not frontend.hostname
        or frontend.username is not None
        or frontend.password is not None
        or frontend.path
        or frontend.query
        or frontend.fragment
        or "*" in FRONTEND_URL
    ):
        raise ValueError

    # Validate supplied port.
    frontend.port

except ValueError:
    raise ImproperlyConfigured(
        "FRONTEND_URL must be a valid origin "
        "(HTTPS in production)"
    ) from None


# ==================== CSRF CONFIGURATION ====================

CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS",
    FRONTEND_URL
    if IS_PRODUCTION
    else "http://localhost:3000,http://127.0.0.1:3000"
)

if IS_PRODUCTION and any(
    not origin.startswith("https://")
    or "*" in origin
    for origin in CSRF_TRUSTED_ORIGINS
):
    raise ImproperlyConfigured(
        "Use explicit HTTPS CSRF_TRUSTED_ORIGINS in production"
    )


# ==================== APPLICATION DEFINITION ====================

INSTALLED_APPS = [

    # Django core applications
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party applications
    "rest_framework",
    "django_filters",
    "drf_spectacular",

    # QueueBee applications
    "coreauth",
    "accounts",
    "businesses",
    "queues",
]


# ==================== MIDDLEWARE ====================

MIDDLEWARE = [

    # Security middleware
    "django.middleware.security.SecurityMiddleware",

    # WhiteNoise production static file serving
    "whitenoise.middleware.WhiteNoiseMiddleware",

    # Django middleware
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ==================== URL CONFIGURATION ====================

ROOT_URLCONF = "backend.urls"


# ==================== TEMPLATES ====================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",

        "DIRS": [],

        "APP_DIRS": True,

        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ==================== APPLICATION SERVERS ====================

WSGI_APPLICATION = "backend.wsgi.application"

ASGI_APPLICATION = "backend.asgi.application"


# ==================== CUSTOM USER MODEL ====================

AUTH_USER_MODEL = "coreauth.User"


# ==================== DATABASE ====================

# Production: PostgreSQL required.
# Local: SQLite by default or PostgreSQL if configured.

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    ""
).strip()

DB_SSL_REQUIRE = env_bool(
    "DB_SSL_REQUIRE",
    False
)

DB_ENGINE = os.getenv(
    "DB_ENGINE",
    "postgresql"
    if IS_PRODUCTION
    or DATABASE_URL
    or any(
        os.getenv(name)
        for name in (
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_HOST",
            "POSTGRES_PASSWORD",
        )
    )
    else "sqlite"
).strip().lower()


# Validate database engine.

if DB_ENGINE not in {"sqlite", "postgresql"}:
    raise ImproperlyConfigured(
        "DB_ENGINE must be sqlite or postgresql"
    )

if IS_PRODUCTION and DB_ENGINE != "postgresql":
    raise ImproperlyConfigured(
        "Production requires PostgreSQL"
    )

if DATABASE_URL and DB_ENGINE != "postgresql":
    raise ImproperlyConfigured(
        "DATABASE_URL requires DB_ENGINE=postgresql"
    )


# ==================== POSTGRESQL ====================

if DB_ENGINE == "postgresql":

    # Option 1: PostgreSQL DATABASE_URL.

    if DATABASE_URL:

        from psycopg.conninfo import conninfo_to_dict

        if not DATABASE_URL.startswith(
            ("postgresql://", "postgres://")
        ):
            raise ImproperlyConfigured(
                "DATABASE_URL must be a PostgreSQL URL"
            )

        try:
            connection = conninfo_to_dict(DATABASE_URL)

        except Exception:
            raise ImproperlyConfigured(
                "Invalid PostgreSQL DATABASE_URL"
            ) from None

        if IS_PRODUCTION and any(
            not connection.get(key, "").strip()
            for key in (
                "dbname",
                "user",
                "password",
                "host",
            )
        ):
            raise ImproperlyConfigured(
                "DATABASE_URL must include database, "
                "user, password and host"
            )

        database = {
            "ENGINE": "django.db.backends.postgresql",

            "NAME": connection.pop("dbname", ""),

            "USER": connection.pop("user", ""),

            "PASSWORD": connection.pop("password", ""),

            "HOST": connection.pop("host", ""),

            "PORT": connection.pop("port", "5432"),

            "OPTIONS": connection,
        }

    # Option 2: Individual PostgreSQL environment variables.

    else:

        database = {

            "ENGINE": "django.db.backends.postgresql",

            "NAME": (
                required_env("POSTGRES_DB")
                if IS_PRODUCTION
                else os.getenv("POSTGRES_DB", "queuebee")
            ),

            "USER": (
                required_env("POSTGRES_USER")
                if IS_PRODUCTION
                else os.getenv("POSTGRES_USER", "queuebee")
            ),

            "PASSWORD": (
                required_env("POSTGRES_PASSWORD")
                if IS_PRODUCTION
                else os.getenv("POSTGRES_PASSWORD", "")
            ),

            "HOST": (
                required_env("POSTGRES_HOST")
                if IS_PRODUCTION
                else os.getenv("POSTGRES_HOST", "localhost")
            ),

            "PORT": os.getenv("POSTGRES_PORT", "5432"),

            "OPTIONS": {},
        }

    if not database["NAME"]:
        raise ImproperlyConfigured(
            "PostgreSQL database name is required"
        )

    # Database SSL configuration.
    # External managed databases may require verify-full.

    if (
        DB_SSL_REQUIRE
        and database["OPTIONS"].get("sslmode")
        not in {"require", "verify-ca", "verify-full"}
    ):
        database["OPTIONS"]["sslmode"] = "require"

    # Database connection management.

    database["CONN_MAX_AGE"] = int(
        os.getenv("DB_CONN_MAX_AGE", "0")
    )

    if database["CONN_MAX_AGE"] < 0:
        raise ImproperlyConfigured(
            "DB_CONN_MAX_AGE cannot be negative"
        )

    database["CONN_HEALTH_CHECKS"] = (
        database["CONN_MAX_AGE"] > 0
    )

    database["OPTIONS"].setdefault(
        "connect_timeout",
        10
    )

    DATABASES = {
        "default": database
    }


# ==================== SQLITE LOCAL FALLBACK ====================

else:

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",

            "NAME": BASE_DIR / "db.sqlite3",

            "OPTIONS": {
                "timeout": 30,
                "transaction_mode": "IMMEDIATE",
            },
        }
    }


# ==================== PASSWORD VALIDATION ====================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]


# ==================== REST FRAMEWORK ====================

REST_FRAMEWORK = {

    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],

    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],

    "DEFAULT_PAGINATION_CLASS": (
        "rest_framework.pagination.PageNumberPagination"
    ),

    "PAGE_SIZE": 20,

    "DEFAULT_SCHEMA_CLASS": (
        "drf_spectacular.openapi.AutoSchema"
    ),

    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
    ],

    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "public_services": "300/min",
        "public_tracking": "1200/min",
        "public_display": "300/min",
        "public_join": "60/min",
        "public_cancel": "60/min",
    },

    "EXCEPTION_HANDLER": (
        "backend.exceptions.api_exception_handler"
    ),
}


# ==================== API DOCUMENTATION ====================

SPECTACULAR_SETTINGS = {

    "TITLE": "QueueBee API",

    "VERSION": "3.0.0",

    "SERVE_INCLUDE_SCHEMA": False,
}


# ==================== INTERNATIONALIZATION ====================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Dhaka"

USE_I18N = True

USE_TZ = True


# ==================== STATIC FILES ====================

STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

# Static files are generated using:
# python manage.py collectstatic --noinput


# ==================== MEDIA FILES ====================

MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"

# MEDIA_ROOT must use persistent storage in production.
# WhiteNoise does not serve user-uploaded media.


# ==================== STORAGE CONFIGURATION ====================

STORAGES = {

    "default": {
        "BACKEND": (
            "django.core.files.storage.FileSystemStorage"
        ),
    },

    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedStaticFilesStorage"
        ),
    },
}


DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ==================== REDIS ====================

REDIS_URL = (
    required_env("REDIS_URL")
    if IS_PRODUCTION
    else os.getenv(
        "REDIS_URL",
        "redis://127.0.0.1:6379/0"
    )
)


# ==================== CACHE CONFIGURATION ====================

# Production uses shared Redis caching across Gunicorn workers.
# Local development uses Django local-memory cache.

if IS_PRODUCTION:

    CACHE_REDIS_URL = required_env(
        "CACHE_REDIS_URL"
    )

    # Keep cache storage separate from the Celery broker.

    if CACHE_REDIS_URL == REDIS_URL:
        raise ImproperlyConfigured(
            "Use a separate Redis database for CACHE_REDIS_URL"
        )

    CACHES = {

        "default": {

            "BACKEND": (
                "django.core.cache.backends.redis.RedisCache"
            ),

            "LOCATION": CACHE_REDIS_URL,

            "KEY_PREFIX": "queuebee",
        },
    }

else:

    CACHES = {

        "default": {

            "BACKEND": (
                "django.core.cache.backends.locmem.LocMemCache"
            ),

            "LOCATION": "queuebee-development",
        },
    }


# ==================== CELERY CONFIGURATION ====================

CELERY_BROKER_URL = REDIS_URL

CELERY_RESULT_BACKEND = REDIS_URL

CELERY_TIMEZONE = "Asia/Dhaka"


# ==================== CELERY BEAT SCHEDULE ====================

CELERY_BEAT_SCHEDULE = {

    # Expire called tickets.
    "queuebee-no-show": {

        "task": "queues.tasks.expire_called_tickets",

        "schedule": 60,
    },

    # Expire previous-day tickets.
    "queuebee-old-day": {

        "task": "queues.tasks.expire_previous_day_tickets",

        "schedule": 300,
    },

    # Expire remote arrivals.
    "queuebee-remote-arrivals": {

        "task": "queues.tasks.expire_remote_arrivals",

        "schedule": 60,
    },

    # Expire appointment reservations.
    "queuebee-appointments": {

        "task": "queues.tasks.expire_appointment_reservations",

        "schedule": 60,
    },

    # Appointment reminders.
    "queuebee-appointment-reminders": {

        "task": "queues.tasks.appointment_reminders",

        "schedule": 60,
    },
}


# ==================== QUEUEBEE FEATURE FLAGS ====================

# Managed journeys remain disabled until explicitly enabled.

QUEUEBEE_ENABLE_MANAGED_JOURNEYS = env_bool(
    "QUEUEBEE_ENABLE_MANAGED_JOURNEYS",
    False
)


# Manual receipt recording, not a payment gateway.

QUEUEBEE_ENABLE_MANUAL_PAYMENTS = env_bool(
    "QUEUEBEE_ENABLE_MANUAL_PAYMENTS",
    False
)


# ==================== QUEUEBEE OTP / SMS ====================

QUEUEBEE_OTP_SENDER = os.getenv(
    "QUEUEBEE_OTP_SENDER",
    ""
)

# Stable and separate HMAC identity key.
# Never expose this key to the frontend.

QUEUEBEE_IDENTITY_KEY = os.getenv(
    "QUEUEBEE_IDENTITY_KEY",
    ""
)


# ==================== REMOTE ARRIVAL ====================

QUEUEBEE_LOCATION_VERIFIER = os.getenv(
    "QUEUEBEE_LOCATION_VERIFIER",
    ""
)

QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES = os.getenv(
    "QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES",
    ""
)

QUEUEBEE_TRAVEL_ESTIMATOR = os.getenv(
    "QUEUEBEE_TRAVEL_ESTIMATOR",
    ""
)


# ==================== LOGGING ====================

# Logs are sent to stdout/stderr.
# Docker Compose handles log collection and rotation.

LOGGING = {

    "version": 1,

    "disable_existing_loggers": False,

    "handlers": {

        "console": {
            "class": "logging.StreamHandler",
        },
    },

    "root": {

        "handlers": ["console"],

        "level": os.getenv(
            "DJANGO_LOG_LEVEL",
            "INFO"
        ),
    },
}
# Optional integration service; enable each contract explicitly.
QUEUEBEE_PROVIDER_URL = os.getenv("QUEUEBEE_PROVIDER_URL", "")
QUEUEBEE_PROVIDER_TOKEN = os.getenv("QUEUEBEE_PROVIDER_TOKEN", "")
QUEUEBEE_PROVIDER_CAPABILITIES = set(filter(None, (v.strip() for v in os.getenv("QUEUEBEE_PROVIDER_CAPABILITIES", "").split(","))))
QUEUEBEE_PUBLIC_ORIGIN = os.getenv("QUEUEBEE_PUBLIC_ORIGIN", "")
QUEUEBEE_PAYMENT_WEBHOOK_SECRET = os.getenv("QUEUEBEE_PAYMENT_WEBHOOK_SECRET", "")
if QUEUEBEE_PROVIDER_URL and QUEUEBEE_PROVIDER_TOKEN:
    if "otp" in QUEUEBEE_PROVIDER_CAPABILITIES and not QUEUEBEE_OTP_SENDER:
        QUEUEBEE_OTP_SENDER = "queues.providers.send_otp"
    if "location" in QUEUEBEE_PROVIDER_CAPABILITIES and not QUEUEBEE_LOCATION_VERIFIER:
        QUEUEBEE_LOCATION_VERIFIER = "queues.providers.verify_location"
    if "travel" in QUEUEBEE_PROVIDER_CAPABILITIES and not QUEUEBEE_TRAVEL_ESTIMATOR:
        QUEUEBEE_TRAVEL_ESTIMATOR = "queues.providers.travel_estimate"
CELERY_BEAT_SCHEDULE["queuebee-notification-delivery"] = {"task":"queues.tasks.deliver_notifications","schedule":60}
