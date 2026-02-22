# =============================================================================
# HCP Campaign Agent — Backend Dockerfile
# Multi-stage: development (hot reload) + production (optimised)
# =============================================================================

# ── Base ──────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libpq-dev \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Dependencies ──────────────────────────────────────────────────────────────
FROM base AS dependencies

COPY pyproject.toml ./
RUN pip install hatch && hatch dep show requirements > requirements.txt \
    && pip install --no-cache-dir -r requirements.txt

# ── Development ───────────────────────────────────────────────────────────────
FROM dependencies AS development

# Dev extras
RUN pip install pytest pytest-asyncio pytest-cov pytest-mock httpx factory-boy faker ruff mypy

COPY . .
EXPOSE 8000

# ── Production ────────────────────────────────────────────────────────────────
FROM dependencies AS production

COPY . .

RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
