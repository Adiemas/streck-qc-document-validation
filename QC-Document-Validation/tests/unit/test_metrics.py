"""Tests for ``MetricsRegistry`` + ``GET /metrics`` (P3.D.4).

Three layers:

1. Pure registry: counter math, label series, Prometheus text output.
2. Router: ``GET /metrics`` round-trips a populated registry.
3. ExtractionService integration: a happy-path job increments
   ``jobs_total{status="PASSED"}`` when a registry is wired in.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import get_metrics_registry
from app.routers import metrics as metrics_router
from app.services.metrics import MetricsRegistry


# =============================================================================
# Pure registry
# =============================================================================


def test_incr_increments_counter():
    r = MetricsRegistry()
    r.incr("jobs_total")
    r.incr("jobs_total")
    r.incr("jobs_total")
    assert r.get_counter("jobs_total") == 3


def test_incr_with_distinct_labels_produces_distinct_series():
    r = MetricsRegistry()
    r.incr("jobs_total", labels={"status": "PASSED"})
    r.incr("jobs_total", labels={"status": "PASSED"})
    r.incr("jobs_total", labels={"status": "FAILED"})
    r.incr("jobs_total", labels={"status": "QUARANTINED"})

    assert r.get_counter("jobs_total", labels={"status": "PASSED"}) == 2
    assert r.get_counter("jobs_total", labels={"status": "FAILED"}) == 1
    assert r.get_counter("jobs_total", labels={"status": "QUARANTINED"}) == 1


def test_incr_by_n():
    r = MetricsRegistry()
    r.incr("requests_total", by=5)
    assert r.get_counter("requests_total") == 5


def test_observe_records_gauge_last_value():
    r = MetricsRegistry()
    r.observe("claude_extraction_latency_ms", 100.0)
    r.observe("claude_extraction_latency_ms", 250.5)
    assert r.get_gauge("claude_extraction_latency_ms") == pytest.approx(250.5)


def test_to_prometheus_text_renders_counter_line():
    r = MetricsRegistry()
    r.incr("jobs_total", labels={"status": "PASSED"})
    text = r.to_prometheus_text()

    assert "# TYPE jobs_total counter" in text
    assert 'jobs_total{status="PASSED"} 1' in text


def test_to_prometheus_text_renders_gauge_line():
    r = MetricsRegistry()
    r.observe("claude_extraction_latency_ms", 123.0)
    text = r.to_prometheus_text()

    assert "# TYPE claude_extraction_latency_ms gauge" in text
    assert "claude_extraction_latency_ms 123" in text


def test_to_prometheus_text_is_empty_for_empty_registry():
    r = MetricsRegistry()
    assert r.to_prometheus_text() == ""


def test_to_prometheus_text_format_parseable():
    """Sanity: every non-comment, non-blank line matches ``name[{...}] value``.

    We don't pull in a Prometheus parser — this is a structural check.
    """
    r = MetricsRegistry()
    r.incr("jobs_total", labels={"status": "PASSED"})
    r.incr("jobs_total", labels={"status": "FAILED"})
    r.incr("rate_limit_throttled_total", labels={"path": "/api/x", "method": "POST"})
    r.observe("foo_gauge", 1.5)

    for line in r.to_prometheus_text().splitlines():
        if not line or line.startswith("#"):
            continue
        # Last whitespace-separated token must be a number.
        head, _, value = line.rpartition(" ")
        assert head and value
        # value must parse as float
        float(value)


def test_label_value_escaping():
    """Backslashes, double quotes, and newlines escape correctly."""
    r = MetricsRegistry()
    r.incr("weird_total", labels={"path": 'a"b\\c\nd'})
    text = r.to_prometheus_text()
    assert 'weird_total{path="a\\"b\\\\c\\nd"} 1' in text


# =============================================================================
# Router
# =============================================================================


def _build_router_app(registry: MetricsRegistry) -> FastAPI:
    app = FastAPI()
    app.include_router(metrics_router.router)
    app.dependency_overrides[get_metrics_registry] = lambda: registry
    return app


def test_metrics_endpoint_returns_200_text_plain():
    registry = MetricsRegistry()
    registry.incr("jobs_total", labels={"status": "PASSED"})
    app = _build_router_app(registry)
    client = TestClient(app)

    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert 'jobs_total{status="PASSED"} 1' in r.text


def test_metrics_endpoint_empty_registry():
    """Empty registry returns 200 with an empty body (or near-empty)."""
    app = _build_router_app(MetricsRegistry())
    client = TestClient(app)

    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.text == ""


# =============================================================================
# ExtractionService integration
# =============================================================================


@pytest.mark.asyncio
async def test_extraction_service_increments_jobs_total_on_pass():
    """End-to-end: a clean-match job increments ``jobs_total{status="PASSED"}``
    on the metrics registry it was constructed with."""
    from app.services.audit import AuditService
    from app.services.extraction import ExtractionService
    from app.services.rule_loader import RuleLoader
    from app.services.validation import ValidationEngine
    from tests.fakes.anthropic import FakeAnthropicClient
    from tests.fakes.blob import FakeBlobStore
    from tests.fakes.notification_service import FakeNotificationService
    from tests.fakes.repos import (
        FakeAuditRepo,
        FakeDiscrepancyRepo,
        FakeExtractionRunRepo,
        FakeFieldResultRepo,
        FakeJobRepo,
    )
    from tests.unit.builders import build_extraction

    extraction = build_extraction()  # clean match → PASSED
    job_id = uuid4()
    po_url = f"fake://sources/jobs/{job_id}/po.pdf"
    coc_url = f"fake://sources/jobs/{job_id}/coc.pdf"

    job_repo = FakeJobRepo()
    await job_repo.create(
        job_id=job_id,
        submitted_by="qa@streck.com",
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )

    blob = FakeBlobStore({po_url: b"%PDF", coc_url: b"%PDF"})
    anthropic = FakeAnthropicClient(extraction)
    audit_repo = FakeAuditRepo()
    registry = MetricsRegistry()

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=ValidationEngine(
            RuleLoader("config/validation_rules.yaml", watch=False)
        ),
        job_repo=job_repo,
        run_repo=FakeExtractionRunRepo(),
        field_result_repo=FakeFieldResultRepo(),
        discrepancy_repo=FakeDiscrepancyRepo(),
        audit=AuditService(audit_repo),
        notifications=FakeNotificationService(),
        metrics=registry,
    )
    await svc.process_job(job_id)

    assert registry.get_counter("jobs_total", labels={"status": "PASSED"}) == 1
    assert registry.get_counter("jobs_total", labels={"status": "FAILED"}) == 0
