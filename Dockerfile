# ── Stage 1: Builder ──────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

RUN pip install --no-cache-dir --upgrade pip setuptools wheel

COPY pyproject.toml .

# Install only production dependencies into a prefix we can copy later
RUN pip install --no-cache-dir --prefix=/install .

# ── Stage 2: Runtime ─────────────────────────────────
FROM python:3.12-slim AS runtime

# System deps for psycopg (libpq) are included in python:3.12-slim
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid appuser --shell /bin/bash --create-home appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source and migration infrastructure
COPY src/ /app/src/
COPY scripts/ /app/scripts/
COPY migrations/ /app/migrations/
COPY alembic.ini /app/

# Ensure exports directory exists
RUN mkdir -p /tmp/exports && chown appuser:appuser /tmp/exports

ENV PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER appuser

EXPOSE 8000

CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:8000", "wsgi:app"]
