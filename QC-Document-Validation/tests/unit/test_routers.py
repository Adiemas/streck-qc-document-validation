"""TestClient-based router tests.

Replaces the production dependencies with in-memory fakes via
`app.dependency_overrides`. Asserts the HTTP contract documented in
docs/04 §7.
"""
from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """Construct a TestClient with the FastAPI app + fakes wired in.

    NOTE: TestClient does NOT trigger the lifespan hook by default
    (older starlette behavior). We override dependencies directly.
    """
    from app.dependencies import (
        get_anthropic_client,
        get_audit_repo,
        get_audit_service,
        get_blob_store,
        get_field_result_repo,
        get_job_queue,
        get_job_repo,
        get_notification_service,
        get_run_repo,
    )
    from app.main import app
    from app.services.audit import AuditService
    from tests.fakes.blob import FakeBlobStore
    from tests.fakes.notification_service import FakeNotificationService
    from tests.fakes.repos import (
        FakeAuditRepo,
        FakeExtractionRunRepo,
        FakeFieldResultRepo,
        FakeJobRepo,
    )

    job_repo = FakeJobRepo()
    blob = FakeBlobStore()
    run_repo = FakeExtractionRunRepo()
    fr_repo = FakeFieldResultRepo()
    audit_repo = FakeAuditRepo()
    notifications = FakeNotificationService()

    class _StubQueue:
        def __init__(self):
            self.enqueued: list[UUID] = []

        async def enqueue(self, job_id: UUID) -> None:
            self.enqueued.append(job_id)

    queue = _StubQueue()

    app.dependency_overrides[get_job_repo] = lambda: job_repo
    app.dependency_overrides[get_run_repo] = lambda: run_repo
    app.dependency_overrides[get_field_result_repo] = lambda: fr_repo
    app.dependency_overrides[get_audit_repo] = lambda: audit_repo
    app.dependency_overrides[get_audit_service] = lambda: AuditService(audit_repo)
    app.dependency_overrides[get_blob_store] = lambda: blob
    app.dependency_overrides[get_anthropic_client] = lambda: object()
    app.dependency_overrides[get_notification_service] = lambda: notifications
    app.dependency_overrides[get_job_queue] = lambda: queue

    c = TestClient(app)
    # Stash the fakes so tests can introspect them
    c.fakes = {  # type: ignore[attr-defined]
        "job_repo": job_repo,
        "blob": blob,
        "run_repo": run_repo,
        "field_result_repo": fr_repo,
        "audit_repo": audit_repo,
        "notifications": notifications,
        "queue": queue,
    }
    yield c
    app.dependency_overrides.clear()


# ============================================================
# /health
# ============================================================


def test_health_endpoint(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": "0.1.0"}


# ============================================================
# POST /api/verifications
# ============================================================


def test_upload_returns_202_and_job_id(client: TestClient):
    pdf_bytes = b"%PDF-1.4 dummy"
    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", pdf_bytes, "application/pdf"),
            "coc_file": ("coc.pdf", pdf_bytes, "application/pdf"),
        },
    )
    assert r.status_code == 202
    body = r.json()
    assert "job_id" in body
    UUID(body["job_id"])  # parseable
    assert body["status"] == "PENDING"
    assert body["status_url"] == f"/api/verifications/{body['job_id']}"
    # Job persisted + enqueued
    assert len(client.fakes["job_repo"].jobs) == 1
    assert len(client.fakes["queue"].enqueued) == 1


def test_upload_rejects_non_pdf_content_type(client: TestClient):
    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.txt", b"hello", "text/plain"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    assert r.status_code == 415


# ============================================================
# GET /api/verifications/{id}
# ============================================================


def test_get_verification_404_for_unknown_job(client: TestClient):
    r = client.get(f"/api/verifications/{uuid4()}")
    assert r.status_code == 404


def test_get_verification_returns_job_when_present(client: TestClient):
    # Upload first
    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id = r.json()["job_id"]
    r2 = client.get(f"/api/verifications/{job_id}")
    assert r2.status_code == 200
    body = r2.json()
    assert body["job"]["id"] == job_id
    assert body["job"]["status"] == "PENDING"
    assert body["job"]["submitted_by"] == "dev@streck.local"
    # No field_results have been persisted yet for a freshly-uploaded job.
    assert body["field_results"] == []


def test_get_verification_returns_persisted_field_results(client: TestClient):
    """P2.E.1 — GET hydrates field_results from FieldResultRepo.list."""
    import asyncio

    from app.models.enums import ComparisonType, FieldStatus
    from app.models.extraction import FieldResult

    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id_str = r.json()["job_id"]
    job_id = UUID(job_id_str)

    # Seed two field results directly through the fake.
    seeded = [
        FieldResult(
            field_name="lot_number",
            status=FieldStatus.PASS,
            comparison_type=ComparisonType.EXACT,
            explanation="match",
        ),
        FieldResult(
            field_name="expiration_date",
            status=FieldStatus.FAIL,
            comparison_type=ComparisonType.DATE,
            explanation="PO says 2026-01-01, COC says 2026-02-01",
            low_confidence_flag=True,
        ),
    ]
    asyncio.run(client.fakes["field_result_repo"].insert_many(job_id, seeded))

    r2 = client.get(f"/api/verifications/{job_id_str}")
    assert r2.status_code == 200
    body = r2.json()
    # Ordered by field_name (expiration_date < lot_number alphabetically).
    assert [f["field_name"] for f in body["field_results"]] == [
        "expiration_date",
        "lot_number",
    ]
    fail_row = body["field_results"][0]
    assert fail_row["status"] == "FAIL"
    assert fail_row["comparison_type"] == "date"
    assert fail_row["low_confidence_flag"] is True
    assert "2026-02-01" in fail_row["explanation"]


# ============================================================
# PATCH /api/field_results/{id}
# ============================================================


def test_override_records_audit_and_fires_notification(client: TestClient):
    result_id = uuid4()
    r = client.patch(
        f"/api/field_results/{result_id}",
        json={"action": "FALSE_POSITIVE", "notes": "COC template strips suffix"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "RESOLVED"
    assert body["resolution_action"] == "FALSE_POSITIVE"
    # Audit + notification
    assert any(e["action"] == "OVERRIDE_FALSE_POSITIVE" for e in client.fakes["audit_repo"].events)
    assert len(client.fakes["notifications"].override_alerts) == 1


def test_override_rejects_empty_notes(client: TestClient):
    r = client.patch(
        f"/api/field_results/{uuid4()}",
        json={"action": "FALSE_POSITIVE", "notes": "   "},
    )
    assert r.status_code == 422


def test_override_rejects_invalid_action(client: TestClient):
    r = client.patch(
        f"/api/field_results/{uuid4()}",
        json={"action": "MADE_UP_ACTION", "notes": "ok"},
    )
    assert r.status_code == 422


# ============================================================
# GET /api/files/{job_id}/{type}
# ============================================================


def test_files_stream_returns_pdf_bytes(client: TestClient):
    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 source PO", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 source COC", "application/pdf"),
        },
    )
    job_id = upload.json()["job_id"]
    r = client.get(f"/api/files/{job_id}/po")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content == b"%PDF-1.4 source PO"


def test_files_404_for_unknown_doc_type(client: TestClient):
    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id = upload.json()["job_id"]
    r = client.get(f"/api/files/{job_id}/unknown")
    assert r.status_code == 404


# ============================================================
# /debug/jobs/{id}/trace + /replay
# ============================================================


def test_debug_trace_returns_404_for_unknown_job(client: TestClient):
    r = client.get(f"/debug/jobs/{uuid4()}/trace")
    assert r.status_code == 404


def test_debug_trace_returns_state_when_job_exists(client: TestClient):
    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id = upload.json()["job_id"]
    r = client.get(f"/debug/jobs/{job_id}/trace")
    assert r.status_code == 200
    body = r.json()
    assert body["job"]["id"] == job_id
    assert body["job"]["status"] == "PENDING"
