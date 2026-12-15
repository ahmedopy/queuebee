
# ==================== BUILDER STAGE ====================

FROM python:3.12-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install build-time system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libjpeg-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Create isolated Python virtual environment
RUN python -m venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /tmp

# Install application dependencies
COPY requirements.txt .

RUN pip install -r requirements.txt && \
    pip check && \
    python -c "import django; import gunicorn"


# ==================== PRODUCTION STAGE ====================

FROM python:3.12-slim-bookworm AS production

LABEL org.opencontainers.image.title="QueueBee Backend" \
      org.opencontainers.image.description="QueueBee Django Production API"

# Environment configuration
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH="/app" \
    DJANGO_SETTINGS_MODULE="backend.settings" \
    APP_ENV="production" \
    PATH="/opt/venv/bin:$PATH"

# Install runtime system dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    libjpeg62-turbo \
    zlib1g \
    gettext \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Create non-root application user
RUN groupadd --gid 1001 django && \
    useradd --uid 1001 \
    --gid django \
    --create-home \
    --shell /usr/sbin/nologin \
    django

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

# Copy application source
COPY . .

# Create writable application directories
RUN mkdir -p \
    /app/media \
    /app/staticfiles \
    /app/logs \
    /app/data \
    && chown -R django:django \
    /app/media \
    /app/staticfiles \
    /app/logs \
    /app/data

# Run application as non-root
USER django

EXPOSE 8000

STOPSIGNAL SIGTERM

# ==================== APPLICATION STARTUP ====================

CMD ["gunicorn", \
    "backend.wsgi:application", \
    "--bind", "0.0.0.0:8000", \
    "--workers", "1", \
    "--worker-class", "gthread", \
    "--threads", "4", \
    "--timeout", "60", \
    "--graceful-timeout", "30", \
    "--keep-alive", "5", \
    "--error-logfile", "-"]
