"""FastAPI dependency providers.

Routes use `Depends(get_*)` to receive their collaborators. In production
each provider pulls from `app.state` (populated by the lifespan hook). In
tests, `app.dependency_overrides[get_job_repo] = lambda: FakeJobRepo()`
substitutes fakes without touching the route code.

This module is the single seam between the HTTP layer and the rest of the
app — everything else is composition.
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Request

# --------------------------------------------------------------------- #
# Session / repo providers
# --------------------------------------------------------------------- #


async def get_session(request: Request) -> AsyncIterator:
    """Yield an AsyncSession from the lifespan-managed session_maker.

    Tests typically override the repo getters and never reach this.
    """
    session_maker = getattr(request.app.state, "session_maker", None)
    if session_maker is None:
        raise RuntimeError("session_maker not configured on app.state")
    async with session_maker() as session:
        yield session


def get_job_repo(session=Depends(get_session)):
    from app.models.db import JobRepo
    return JobRepo(session)


def get_run_repo(session=Depends(get_session)):
    from app.models.db import ExtractionRunRepo
    return ExtractionRunRepo(session)


def get_field_result_repo(session=Depends(get_session)):
    from app.models.db import FieldResultRepo
    return FieldResultRepo(session)


def get_audit_repo(session=Depends(get_session)):
    from app.models.db import AuditRepo
    return AuditRepo(session)


def get_discrepancy_repo(session=Depends(get_session)):
    from app.models.db import DiscrepancyRepo
    return DiscrepancyRepo(session)


# --------------------------------------------------------------------- #
# Service providers
# --------------------------------------------------------------------- #


def get_audit_service(audit_repo=Depends(get_audit_repo)):
    from app.services.audit import AuditService
    return AuditService(audit_repo)


def get_notification_service(request: Request):
    """V1: returns app.state.notifications (StubNotificationService).
    V2: same hook — config swap routes to OutlookGraphNotificationService.
    """
    notif = getattr(request.app.state, "notifications", None)
    if notif is None:
        # Test default — return a stub so tests that don't override still work
        from app.services.notifications import StubNotificationService
        return StubNotificationService()
    return notif


def get_validation_engine(request: Request):
    eng = getattr(request.app.state, "validator", None)
    if eng is None:
        from app.services.rule_loader import RuleLoader
        from app.services.validation import ValidationEngine
        return ValidationEngine(RuleLoader("config/validation_rules.yaml", watch=False))
    return eng


def get_report_writer():
    """Provider for the PDF verification-report writer (P3.C.3).

    The writer is stateless, so a fresh instance per request is fine.
    Tests override this with a fake that captures calls and returns
    canned bytes.
    """
    from app.services.report_writer import ReportWriter
    return ReportWriter()


# --------------------------------------------------------------------- #
# Integration providers
# --------------------------------------------------------------------- #


def get_blob_store(request: Request):
    blob = getattr(request.app.state, "blob", None)
    if blob is None:
        raise RuntimeError("blob store not configured on app.state")
    return blob


def get_anthropic_client(request: Request):
    client = getattr(request.app.state, "anthropic", None)
    if client is None:
        raise RuntimeError("anthropic client not configured on app.state")
    return client


def get_job_queue(request: Request):
    queue = getattr(request.app.state, "queue", None)
    if queue is None:
        raise RuntimeError("job queue not configured on app.state")
    return queue


def get_metrics_registry(request: Request):
    """Provider for the in-process metrics registry (P3.D.4).

    Lifespan attaches a ``MetricsRegistry`` to ``app.state.metrics`` at
    startup. Tests that hit ``GET /metrics`` without firing lifespan get
    a fresh empty registry constructed on first call — same lazy-init
    pattern as ``get_idempotency_store`` below.
    """
    registry = getattr(request.app.state, "metrics", None)
    if registry is None:
        from app.services.metrics import MetricsRegistry
        registry = MetricsRegistry()
        request.app.state.metrics = registry
    return registry


def get_idempotency_store(request: Request):
    """Provider for the upload idempotency store (P3.D.2).

    Lazy-init on ``request.app.state`` so we don't have to edit
    ``app/main.py`` (which is being concurrently modified). The first
    request on a fresh process constructs the in-memory store; every
    subsequent request reuses it.

    Tests override this via ``app.dependency_overrides[get_idempotency_store]``.
    """
    store = getattr(request.app.state, "idempotency_store", None)
    if store is None:
        from app.services.idempotency import InMemoryIdempotencyStore
        store = InMemoryIdempotencyStore()
        request.app.state.idempotency_store = store
    return store
