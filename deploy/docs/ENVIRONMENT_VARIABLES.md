# Environment reference

Backend env also used by worker/beat; postgres.env injected into Django and database. Values below are templates, not actual credentials. `GENERATE` replaced once by bootstrap. Boolean true/false, lists comma-separated, URLs explicit. Do not change keys on reruns. PostgreSQL URL optional alternative to individual fields; leave blank. Cache and broker URLs must differ. Identity and managed features require separately approved integration settings. HSTS initially zero until HTTPS verified.

| Variable | Service | Required | Timing | Secret | Source | Default / purpose |
|---|---|---|---|---|---|---|
| APP_ENV | backend | Yes | runtime | No | backend/backend/settings.py | production |
| DEBUG | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| SECRET_KEY | backend | Yes | runtime | Yes or may contain credentials | backend/backend/settings.py | GENERATE |
| ALLOWED_HOSTS | backend | Yes | runtime | No | backend/backend/settings.py | queuebee.getlogicgate.com,localhost,127.0.0.1 |
| FRONTEND_URL | backend | Yes | runtime | No | backend/backend/settings.py | https://queuebee.getlogicgate.com |
| CSRF_TRUSTED_ORIGINS | backend | Configured/default | runtime | No | backend/backend/settings.py | https://queuebee.getlogicgate.com |
| TRUST_PROXY_SSL_HEADER | backend | Configured/default | runtime | No | backend/backend/settings.py | true |
| SECURE_SSL_REDIRECT | backend | Configured/default | runtime | No | backend/backend/settings.py | true |
| SESSION_COOKIE_SECURE | backend | Configured/default | runtime | No | backend/backend/settings.py | true |
| CSRF_COOKIE_SECURE | backend | Configured/default | runtime | No | backend/backend/settings.py | true |
| SECURE_HSTS_SECONDS | backend | Configured/default | runtime | No | backend/backend/settings.py | 0 |
| SECURE_HSTS_INCLUDE_SUBDOMAINS | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| SECURE_HSTS_PRELOAD | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| DB_ENGINE | backend | Configured/default | runtime | No | backend/backend/settings.py | postgresql |
| DATABASE_URL | backend | Configured/default | runtime | Yes or may contain credentials | backend/backend/settings.py | optional blank |
| DB_SSL_REQUIRE | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| DB_CONN_MAX_AGE | backend | Configured/default | runtime | No | backend/backend/settings.py | 0 |
| POSTGRES_HOST | backend | Yes | runtime | No | backend/backend/settings.py | postgres |
| POSTGRES_PORT | backend | Configured/default | runtime | No | backend/backend/settings.py | 5432 |
| REDIS_URL | backend | Yes | runtime | Yes or may contain credentials | backend/backend/settings.py | redis://redis:6379/0 |
| CACHE_REDIS_URL | backend | Yes | runtime | Yes or may contain credentials | backend/backend/settings.py | redis://redis:6379/1 |
| QUEUEBEE_ENABLE_MANAGED_JOURNEYS | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| QUEUEBEE_ENABLE_MANUAL_PAYMENTS | backend | Configured/default | runtime | No | backend/backend/settings.py | false |
| QUEUEBEE_IDENTITY_KEY | backend | Configured/default | runtime | Yes or may contain credentials | backend/backend/settings.py | GENERATE |
| QUEUEBEE_OTP_SENDER | backend | Configured/default | runtime | No | backend/backend/settings.py | optional blank |
| QUEUEBEE_LOCATION_VERIFIER | backend | Configured/default | runtime | No | backend/backend/settings.py | optional blank |
| QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES | backend | Configured/default | runtime | No | backend/backend/settings.py | optional blank |
| QUEUEBEE_TRAVEL_ESTIMATOR | backend | Configured/default | runtime | No | backend/backend/settings.py | optional blank |
| DJANGO_LOG_LEVEL | backend | Configured/default | runtime | No | backend/backend/settings.py | INFO |
| POSTGRES_DB | postgres | Yes | runtime | No | backend/backend/settings.py | queuebee |
| POSTGRES_USER | postgres | Yes | runtime | No | backend/backend/settings.py | queuebee |
| POSTGRES_PASSWORD | postgres | Yes | runtime | Yes or may contain credentials | backend/backend/settings.py | GENERATE |
| DJANGO_API_ORIGIN | frontend | Yes | build and runtime | No | next.config.mjs | http://backend:8000 |
| NEXT_PUBLIC_DEMO_MODE | frontend | Yes | build | No | src/lib/api.js | false |
| QUEUEBEE_ENABLE_PUBLIC_PREVIEWS | frontend | No | runtime/build review | No | src/app/preview/layout.jsx | false |
