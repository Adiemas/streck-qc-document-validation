"""FastAPI entry point for the Streck QC Verifier.

Run locally with:
    uvicorn app.main:app --reload --port 8000

The lifespan hook wires up integrations, services, and the rule loader.
Tests typically use `TestClient(app)` with `app.dependency_overrides` to
substitute fakes.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.middleware.context import JobContextMiddleware, configure_logging
from app.middleware.rate_limit import InMemoryRateLimitStore, RateLimitMiddleware
from app.routers import debug, field_results, files, jobs, metrics, uploads, verifications

configure_logging()
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown hooks."""
    log.info("app_starting", env=settings.environment)
    # Lazy imports — keep module import cheap for tests that don't need them
    from app.db import create_engine_and_sessionmaker
    from app.integrations.anthropic_client import AnthropicClient
    from app.integrations.blob_storage import BlobStore
    from app.services.metrics import MetricsRegistry
    from app.services.notifications import build_notification_service
    from app.services.rule_loader import RuleLoader
    from app.services.validation import ValidationEngine
    from app.workers.queue import build_job_queue

    try:
        app.state.rule_loader = RuleLoader("config/validation_rules.yaml", watch=True)
        app.state.validator = ValidationEngine(app.state.rule_loader)
        app.state.engine, app.state.session_maker = create_engine_and_sessionmaker(
            settings.database_url
        )
        app.state.anthropic = AnthropicClient()
        app.state.blob = BlobStore.from_connection_string(settings.azure_storage_conn)
        # In-process Prometheus-format registry (P3.D.4). The lifespan
        # owns construction so every collaborator (ExtractionService,
        # the rate-limit middleware in a later commit) sees the same
        # instance via the ``get_metrics_registry`` provider.
        app.state.metrics = MetricsRegistry()
        # V1 → StubNotificationService; V2 → OutlookGraphNotificationService.
        # The factory inspects settings.notifications_enabled (docs/08 §9).
        app.state.notifications = build_notification_service(settings)
        # Queue backend is selected by WORKER_BACKEND (P2.B.4):
        #   "memory" (default) → InMemoryJobQueue, single-process dev/test
        #   "redis"            → RedisJobQueue, multi-worker scaling
        # Production target on Azure is Service Bus (ADR-018, P5.D.6) —
        # wired through the same JobQueue interface.
        app.state.queue = build_job_queue(settings)
        log.info("app_ready")
    except Exception as exc:
        log.error("app_startup_failed", error=str(exc))
        raise

    yield

    log.info("app_stopping")
    rule_loader = getattr(app.state, "rule_loader", None)
    if rule_loader is not None:
        rule_loader.stop()
    blob = getattr(app.state, "blob", None)
    if blob is not None:
        await blob.close()
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()
    queue = getattr(app.state, "queue", None)
    if queue is not None:
        await queue.close()


app = FastAPI(
    title="Streck QC Verifier",
    description="Internal Streck app for verifying Certification of Compliance against Production Order.",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
    allow_credentials=True,
)

# Per-request rate limit (P3.D.1). Starlette dispatches middleware in
# REVERSE order of registration on the way in — register this BEFORE
# JobContextMiddleware so JobContextMiddleware ends up outermost and
# request_id is set before the rate-limit check runs. (Today the
# limiter doesn't read request_id, but downstream observability for
# 429s will want it.)
app.add_middleware(
    RateLimitMiddleware,
    store=InMemoryRateLimitStore(),
    settings=settings,
)

# Per-request context for structured logging
app.add_middleware(JobContextMiddleware)

# Routes
app.include_router(uploads.router)
app.include_router(verifications.router)
app.include_router(field_results.router)
app.include_router(files.router)
app.include_router(jobs.router)
app.include_router(metrics.router)

# Debug router only in non-production
if settings.environment != "production":
    app.include_router(debug.router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
