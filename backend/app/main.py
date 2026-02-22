"""
HCP Campaign Agent — FastAPI Application
"""
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import engine, Base
from app.core.logging import configure_logging
from app.core.metrics import instrument_app
from app.workers.celery_app import celery_app  # noqa: F401 — ensures tasks are registered

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    configure_logging()
    log.info("starting_up", app=settings.APP_NAME, env=settings.APP_ENV)

    # Verify DB connection
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.execute(text("SELECT 1"))
    log.info("database_connected")

    # Seed ChromaDB collections if empty
    from app.services.vector_store import ensure_collections
    await ensure_collections()
    log.info("vector_store_ready")

    yield

    log.info("shutting_down")
    await engine.dispose()


def create_application() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="Autonomous multi-channel HCP marketing campaign platform",
        version="1.0.0",
        openapi_url="/api/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
    )

    # ── Middleware ────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Sentry ────────────────────────────────────────────────────────────────
    if settings.SENTRY_DSN:
        import sentry_sdk
        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
            environment=settings.APP_ENV,
        )

    # ── Prometheus metrics ────────────────────────────────────────────────────
    if settings.METRICS_ENABLED:
        instrument_app(app)

    # ── Routes ────────────────────────────────────────────────────────────────
    app.include_router(api_router, prefix="/api/v1")

    # ── Health check (no auth required) ──────────────────────────────────────
    @app.get("/health", tags=["health"])
    async def health():
        return {"status": "ok", "version": "1.0.0", "env": settings.APP_ENV}

    return app


app = create_application()
