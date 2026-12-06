# QueueBee Backend — SaaS MVP v3

Runnable **backend implementation starter** based on the **finalized v3 requirements**. It is not a deployed, production-audited application. Includes concrete Django models, API views, auth, tenant permissions, queue transactions, plan quota logic, background tasks and starter tests. The original 4-app architecture is preserved:

| App | Models | Purpose |
| --- | --- | --- |
| `coreauth` | User | Owner-only signup, code+email+password login, forced password reset |
| `accounts` | Membership | Owner-created MANAGER/STAFF users, business-scoped permissions |
| `businesses` | Business, Service, Counter, SaaSPlan, Subscription | Setup, immutable business codes, quotas and subscriptions |
| `queues` | Ticket, TicketEvent | QR joins, FIFO, status tracking, counter assignment, audit trail |

**9 models, 4 Django apps.** `backend/` is the Django project config package. The **business code is not a customer QR URL**. Customers use `/q/{slug}` via the separate frontend.

## Requirements before you start

- Python 3.12+, Docker Compose (or PostgreSQL 15 + Redis 7 installed locally)
- Internet connection to install Python packages
- Next.js frontend should proxy `/api/v1/` requests to the same origin as the Django backend (or configure secure cross-origin CORS/CSRF separately)

## Local setup

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env    # Windows: copy .env.example .env
# Change SECRET_KEY and database password for nonlocal environments.
docker compose up -d postgres redis
python manage.py makemigrations coreauth accounts businesses queues
python manage.py migrate
python manage.py seed_plans
python manage.py createsuperuser  # Optional Django admin account
python manage.py runserver
```

### Background jobs (separate terminals)

```bash
celery -A backend worker -l info
celery -A backend beat -l info
```

`celery -A backend worker` on Windows may need WSL/Linux or a compatible worker pool.

## API surface (`/api/v1/`)

| Area | Endpoints |
| --- | --- |
| Authentication | `POST /auth/register-business/`, `POST /auth/login/`, `POST /auth/change-password/`, `POST /auth/logout/`, `GET /auth/me/`, `GET /auth/csrf/` |
| Business | `GET/POST /businesses/`, `GET/POST /services/`, `PATCH /services/{id}/`, `GET/POST /counters/`, `PATCH /counters/{id}/` |
| Teams | `GET/POST /memberships/?business={id}`, `PATCH/DELETE /memberships/{id}/` |
| Plans | `GET /plans/`, `GET /subscription/?business={id}`, `POST /subscription/change-plan/` |
| Public | `GET /public/{slug}/services/`, `POST /public/{slug}/join/`, `GET /public/tickets/{uuid}/`, `POST /public/tickets/{uuid}/cancel/` |
| Staff/queue | `GET /tickets/`, `GET /queue/summary/`, `POST /counters/{id}/open/`, `/close/`, `/call-next/`, `POST /tickets/{id}/start/`, `/complete/`, `/no-show/` |

Interactive API schema: `http://127.0.0.1:8000/api/docs/`. `/health/` returns JSON.

### Owner signup request

```json
{"email":"owner@example.com","password":"StrongOwnerPass!2026","business_name":"Glow Salon","business_slug":"glow-salon","plan_code":"STARTER"}
```

This atomically creates `User + Business + OWNER Membership + Subscription` and returns a secure, server-generated `business_code`. Only OWNER can provision a NEW STAFF/MANAGER login with `temporary_password`; reused emails are rejected. First-login password change gates private business APIs. Each login requires `{business_code, email, password}`.

### Queue join request

```json
{"service_id": 1, "request_id": "7a316e88-d204-4676-a4c3-1d63e2b5b33d"}
```

Generate a **new UUID once per Join click** on the frontend. Retrying that click must reuse the same UUID. The browser's signed HttpOnly session cookie is required for later cancellation. A tracking link can be viewed by anyone possessing its UUID, but cannot by itself cancel.

## Plan seeds

- STARTER: 1 future branch, 2 active counters, 3 active members (owner counts)
- BUSINESS: 3 future branches, 10 counters, 15 members
- ENTERPRISE: 10 future branches, 50 counters, 100 members

The current MVP supports **one business location**. `Membership.branch` must stay `null` in this version. No payments/prices/invoices are represented.

## Testing and caveats

```bash
python manage.py check
python manage.py test coreauth accounts businesses queues
```

- **Important:** Database migration *directories* are included, but the actual migration files are **not pre-generated**. Generate them with `makemigrations` on first setup. This avoids shipping untested migration files without a local Django runtime.
- **Do not delete existing databases or migrations.** When integrating into an existing project, inspect the current schema and create ADDITIVE migrations. For existing Business rows, assign distinct `business_code` values before enforcing UNIQUE + NOT NULL. Do not blindly apply a new-project initial migration to an existing schema.
- Concurrency and tenant-isolation cases need PostgreSQL integration testing with simultaneous requests before production deployment. The included unit tests are **starter coverage**, not full acceptance testing.
- This package is designed for a same-origin Django/Next setup using Django sessions and CSRF. Fetch `/auth/csrf/` first, send `X-CSRFToken` for POST/PATCH/DELETE, and send cookies with requests.
- Django admin is for trusted admins only; business owners must use APIs, not Django admin.
- This has not been executed under Django in the generation environment (package downloads were unavailable), so install dependencies and run checks/tests after extraction.

## What was intentionally NOT added

Customer login, multi-branch implementation, TV display, online billing, payment success, appointment scheduling, SMS/WhatsApp, ticket transfers, VIP queues, and estimated wait-minutes.

## Authoritative product requirements

`docs/QueueBee_Refined_Original_Requirements_Final_v3.docx` contains the provided finalized requirements. If endpoint payloads conflict with an independently supplied frontend integration contract, review both sides before changing the API.
