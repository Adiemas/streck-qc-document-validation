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
        get_discrepancy_repo,
        get_field_result_repo,
        get_idempotency_store,
        get_job_queue,
        get_job_repo,
        get_notification_service,
        get_report_writer,
        get_run_repo,
    )
    from app.main import app
    from app.services.audit import AuditService
    from tests.fakes.blob import FakeBlobStore
    from tests.fakes.notification_service import FakeNotificationService
    from tests.fakes.repos import (
        FakeAuditRepo,
        FakeDiscrepancyRepo,
        FakeExtractionRunRepo,
        FakeFieldResultRepo,
        FakeJobRepo,
    )

    job_repo = FakeJobRepo()
    blob = FakeBlobStore()
    run_repo = FakeExtractionRunRepo()
    fr_repo = FakeFieldResultRepo()
    audit_repo = FakeAuditRepo()
    disc_repo = FakeDiscrepancyRepo()
    notifications = FakeNotificationService()

    class _StubQueue:
        def __init__(self):
            self.enqueued: list[UUID] = []

        async def enqueue(self, job_id: UUID) -> None:
            self.enqueued.append(job_id)

    queue = _StubQueue()

    class _FakeReportWriter:
        """Captures the kwargs from `build_report` so tests can assert
        the router wires the right pieces; returns canned PDF bytes so
        the response body is plausibly a PDF."""

        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def build_report(self, **kwargs) -> bytes:  # type: ignore[no-untyped-def]
            self.calls.append(kwargs)
            return b"%PDF-1.4 fake report bytes"

    report_writer = _FakeReportWriter()

    from app.services.idempotency import InMemoryIdempotencyStore
    idempotency_store = InMemoryIdempotencyStore()

    app.dependency_overrides[get_job_repo] = lambda: job_repo
    app.dependency_overrides[get_run_repo] = lambda: run_repo
    app.dependency_overrides[get_field_result_repo] = lambda: fr_repo
    app.dependency_overrides[get_audit_repo] = lambda: audit_repo
    app.dependency_overrides[get_audit_service] = lambda: AuditService(audit_repo)
    app.dependency_overrides[get_discrepancy_repo] = lambda: disc_repo
    app.dependency_overrides[get_blob_store] = lambda: blob
    app.dependency_overrides[get_anthropic_client] = lambda: object()
    app.dependency_overrides[get_notification_service] = lambda: notifications
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_report_writer] = lambda: report_writer
    app.dependency_overrides[get_idempotency_store] = lambda: idempotency_store

    c = TestClient(app)
    # Stash the fakes so tests can introspect them
    c.fakes = {  # type: ignore[attr-defined]
        "job_repo": job_repo,
        "blob": blob,
        "run_repo": run_repo,
        "field_result_repo": fr_repo,
        "audit_repo": audit_repo,
        "discrepancy_repo": disc_repo,
        "notifications": notifications,
        "queue": queue,
        "report_writer": report_writer,
        "idempotency_store": idempotency_store,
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


def _seed_failed_discrepancy(client: TestClient, *, field_name: str = "lot_number"):
    """Helper: seed a fake Discrepancy + linkage so PATCH can resolve it.

    Returns ``(result_id, job_id, discrepancy_id)`` for assertions.
    """
    import asyncio

    job_id = uuid4()
    result_id = uuid4()
    # Seed the parent job so the job_repo.get(disc.job_id) lookup succeeds.
    asyncio.run(
        client.fakes["job_repo"].create(
            job_id=job_id,
            submitted_by="qc@streck.local",
            po_blob_url="blob://po",
            coc_blob_url="blob://coc",
        )
    )
    client.fakes["job_repo"].jobs[job_id].lot_number = "LOT-12345"

    disc_repo = client.fakes["discrepancy_repo"]
    disc_id = asyncio.run(
        disc_repo.create(
            job_id=job_id,
            field_name=field_name,
            po_value="LOT-12345",
            coc_value="LOT-12346",
            po_raw_value="LOT-12345",
            coc_raw_value="LOT-12346",
            comparison_type="exact",
            explanation="lot mismatch",
        )
    )
    disc_repo.bind_field_result(result_id, job_id, field_name)
    return result_id, job_id, disc_id


def test_override_records_audit_and_fires_notification(client: TestClient):
    result_id, job_id, disc_id = _seed_failed_discrepancy(client)

    r = client.patch(
        f"/api/field_results/{result_id}",
        json={"action": "FALSE_POSITIVE", "notes": "COC template strips suffix"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "RESOLVED"
    assert body["resolution_action"] == "FALSE_POSITIVE"
    assert body["discrepancy_id"] == str(disc_id)
    assert body["job_id"] == str(job_id)

    # Audit event has the real job_id (not None / not placeholder).
    audit_events = [
        e for e in client.fakes["audit_repo"].events
        if e["action"] == "OVERRIDE_FALSE_POSITIVE"
    ]
    assert len(audit_events) == 1
    assert audit_events[0]["job_id"] == job_id

    # Notification has real values — no placeholders.
    alerts = client.fakes["notifications"].override_alerts
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["job_id"] == str(job_id)
    assert alert["lot_number"] == "LOT-12345"
    assert alert["field_name"] == "lot_number"
    assert alert["po_value"] == "LOT-12345"
    assert alert["coc_value"] == "LOT-12346"
    assert "pending repo lookup" not in alert["lot_number"]


def test_override_404_when_no_discrepancy(client: TestClient):
    """PATCH against an unbound result_id has no Discrepancy → 404."""
    r = client.patch(
        f"/api/field_results/{uuid4()}",
        json={"action": "FALSE_POSITIVE", "notes": "should 404"},
    )
    assert r.status_code == 404


def test_override_marks_discrepancy_resolved(client: TestClient):
    """After PATCH, the Discrepancy row reflects status=RESOLVED + resolver."""
    result_id, _, disc_id = _seed_failed_discrepancy(client)

    r = client.patch(
        f"/api/field_results/{result_id}",
        json={"action": "COC_INCORRECT", "notes": "vendor reissuing"},
    )
    assert r.status_code == 200

    state = client.fakes["discrepancy_repo"].discrepancies[disc_id]
    assert state.status == "RESOLVED"
    assert state.resolution_action == "COC_INCORRECT"
    assert state.resolution_notes == "vendor reissuing"
    assert state.resolved_by == "dev@streck.local"
    assert state.resolved_at is not None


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


def test_debug_trace_returns_empty_arrays_for_fresh_job(client: TestClient):
    """Job exists, no run/results/audit yet — 200 with empty diagnostics.

    Trace is a debugging dump, not a "ready or not" check; missing
    children are diagnostic signal, not 404 conditions.
    """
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
    assert body["raw_response"] is None
    assert body["parsed_response"] is None
    assert body["field_results"] == []
    assert body["audit_log"] == []


def test_debug_trace_returns_full_shape_when_populated(client: TestClient):
    """Trace returns run + 2 field_results + 3 audit events in their entirety.

    Exercises the defensive _row_attr/_field_result_to_dict shaping —
    audit events come back from the fake as dicts (not ORM rows), and
    field results come back as Pydantic objects (not ORM rows).
    """
    import asyncio

    from app.models.enums import ComparisonType, FieldStatus
    from app.models.extraction import FieldResult

    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 PO", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 COC", "application/pdf"),
        },
    )
    job_id_str = upload.json()["job_id"]
    job_id = UUID(job_id_str)

    # Seed one extraction run with a distinguishable parsed_response.
    raw_resp = {"raw": "verbatim Claude JSON"}
    parsed_resp = {"parsed": "post-model_validate dict"}
    asyncio.run(
        client.fakes["run_repo"].insert(
            job_id=job_id,
            model="claude-opus-4-5",
            input_tokens=10_000,
            output_tokens=2_500,
            cache_read_tokens=8_000,
            cache_write_tokens=2_000,
            latency_ms=5_400,
            raw_response=raw_resp,
            parsed_response=parsed_resp,
        )
    )

    # Seed two field results.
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
            explanation="dates differ",
            low_confidence_flag=True,
        ),
    ]
    asyncio.run(client.fakes["field_result_repo"].insert_many(job_id, seeded))

    # Seed three audit events.
    audit_repo = client.fakes["audit_repo"]
    for action in ("JOB_CREATED", "EXTRACTION_STARTED", "EXTRACTION_COMPLETED"):
        asyncio.run(
            audit_repo.insert(
                job_id=job_id,
                actor="system",
                action=action,
                payload={"detail": action.lower()},
            )
        )

    r = client.get(f"/debug/jobs/{job_id_str}/trace")
    assert r.status_code == 200
    body = r.json()

    assert body["raw_response"] == raw_resp
    assert body["parsed_response"] == parsed_resp

    # Field results — ordered by field_name (alphabetical).
    assert [f["field_name"] for f in body["field_results"]] == [
        "expiration_date",
        "lot_number",
    ]
    fail = body["field_results"][0]
    assert fail["status"] == "FAIL"
    assert fail["comparison_type"] == "date"
    assert fail["low_confidence_flag"] is True

    # Audit log — three events in insertion order.
    assert [e["action"] for e in body["audit_log"]] == [
        "JOB_CREATED",
        "EXTRACTION_STARTED",
        "EXTRACTION_COMPLETED",
    ]
    assert all(e["actor"] == "system" for e in body["audit_log"])
    assert body["audit_log"][0]["payload"] == {"detail": "job_created"}


def test_debug_replay_404_for_unknown_job(client: TestClient):
    r = client.post(f"/debug/jobs/{uuid4()}/replay")
    assert r.status_code == 404


def test_debug_replay_404_when_job_has_no_run(client: TestClient):
    """Job exists but never produced an ExtractionRun — 404 with a clear body."""
    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id = upload.json()["job_id"]
    r = client.post(f"/debug/jobs/{job_id}/replay")
    assert r.status_code == 404
    assert "replay" in r.json()["detail"].lower()


def test_debug_replay_returns_freshly_validated_report(client: TestClient):
    """End-to-end: stored parsed_response is rebuilt + revalidated.

    Uses a clean-match extraction so the report should be all-PASS.
    Asserts the response includes the job_id, the run_id from the
    stored run, and a non-empty ``field_results`` list (the engine
    evaluates one rule per entry in validation_rules.yaml).
    """
    import asyncio

    from tests.unit.builders import build_extraction

    upload = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id_str = upload.json()["job_id"]
    job_id = UUID(job_id_str)

    extraction = build_extraction()
    parsed = extraction.model_dump(mode="json")
    run_id = asyncio.run(
        client.fakes["run_repo"].insert(
            job_id=job_id,
            model="claude-opus-4-5",
            input_tokens=10_000,
            output_tokens=2_500,
            cache_read_tokens=8_000,
            cache_write_tokens=2_000,
            latency_ms=5_400,
            raw_response=parsed,
            parsed_response=parsed,
        )
    )

    r = client.post(f"/debug/jobs/{job_id_str}/replay")
    assert r.status_code == 200
    body = r.json()
    assert body["job_id"] == job_id_str
    assert body["run_id"] == str(run_id)

    report = body["report"]
    assert report["job_id"] == job_id_str
    assert isinstance(report["field_results"], list)
    assert len(report["field_results"]) > 0
    # Clean-match extraction → no FAILs.
    assert report["overall_status"] == "PASS"
    assert report["fields_failed"] == 0
    assert report["fields_checked"] == len(report["field_results"])


# ============================================================
# GET /api/verifications/{id}/report.pdf  (P3.C.3)
# ============================================================


def _seed_job_with_extraction_run(client: TestClient) -> UUID:
    """Helper: upload a job, then seed an ExtractionRun for it so the
    report endpoint can rebuild the CrossDocumentExtraction.

    Returns the job_id.
    """
    import asyncio

    from tests.unit.builders import build_extraction

    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 PO body", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 COC body", "application/pdf"),
        },
    )
    assert r.status_code == 202
    job_id = UUID(r.json()["job_id"])

    extraction = build_extraction()
    parsed = extraction.model_dump(mode="json")
    asyncio.run(
        client.fakes["run_repo"].insert(
            job_id=job_id,
            model="claude-opus-4-5",
            input_tokens=10_000,
            output_tokens=2_500,
            cache_read_tokens=8_000,
            cache_write_tokens=2_000,
            latency_ms=5_400,
            raw_response=parsed,
            parsed_response=parsed,
        )
    )
    return job_id


def test_get_verification_report_streams_pdf(client: TestClient):
    """Returns 200 with PDF body + correct headers."""
    job_id = _seed_job_with_extraction_run(client)

    r = client.get(f"/api/verifications/{job_id}/report.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers.get("content-disposition", "")
    assert f"verification-{job_id}.pdf" in r.headers.get("content-disposition", "")
    assert r.content.startswith(b"%PDF-")

    # Verify the writer was invoked with the wired-up pieces.
    calls = client.fakes["report_writer"].calls
    assert len(calls) == 1
    kwargs = calls[0]
    assert "job" in kwargs
    assert "validation_report" in kwargs
    assert "extraction" in kwargs
    assert kwargs["po_pdf_bytes"] == b"%PDF-1.4 PO body"
    assert kwargs["coc_pdf_bytes"] == b"%PDF-1.4 COC body"


def test_get_verification_report_404_when_no_job(client: TestClient):
    """Unknown job_id → 404."""
    r = client.get(f"/api/verifications/{uuid4()}/report.pdf")
    assert r.status_code == 404


def test_get_verification_report_404_when_no_extraction_run(client: TestClient):
    """Job exists but never produced an ExtractionRun → 404 with explanatory body."""
    # Upload but skip the extraction-run seed.
    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4", "application/pdf"),
        },
    )
    job_id = r.json()["job_id"]
    r2 = client.get(f"/api/verifications/{job_id}/report.pdf")
    assert r2.status_code == 404
    assert "extraction" in r2.json()["detail"].lower()


# ============================================================
# POST /api/verifications — Idempotency-Key (P3.D.2)
# ============================================================


def test_upload_without_idempotency_key_behaves_as_before(client: TestClient):
    """Absent header → unchanged behavior: 202 + new job_id every time."""
    files = {
        "po_file": ("po.pdf", b"%PDF-1.4 PO", "application/pdf"),
        "coc_file": ("coc.pdf", b"%PDF-1.4 COC", "application/pdf"),
    }

    r1 = client.post("/api/verifications", files=files)
    r2 = client.post("/api/verifications", files=files)

    assert r1.status_code == 202
    assert r2.status_code == 202
    # Two distinct jobs created — no de-duping without a key.
    assert r1.json()["job_id"] != r2.json()["job_id"]
    assert len(client.fakes["job_repo"].jobs) == 2
    assert len(client.fakes["queue"].enqueued) == 2


def test_upload_with_idempotency_key_first_call_creates_job(client: TestClient):
    """First call with a key behaves like a normal upload (202) and
    records the (key, fingerprint, job_id) tuple in the store.
    """
    r = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 PO", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 COC", "application/pdf"),
        },
        headers={"Idempotency-Key": "client-key-abc"},
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    assert len(client.fakes["job_repo"].jobs) == 1
    assert len(client.fakes["queue"].enqueued) == 1

    import asyncio
    entry = asyncio.run(
        client.fakes["idempotency_store"].get("client-key-abc")
    )
    assert entry is not None
    assert str(entry.job_id) == job_id


def test_upload_with_idempotency_key_duplicate_returns_prior_job_id(
    client: TestClient,
):
    """Same key + same content → 200 with the prior job_id; no new job
    created and no second enqueue.
    """
    files = {
        "po_file": ("po.pdf", b"%PDF-1.4 PO body", "application/pdf"),
        "coc_file": ("coc.pdf", b"%PDF-1.4 COC body", "application/pdf"),
    }
    headers = {"Idempotency-Key": "double-click-1"}

    r1 = client.post("/api/verifications", files=files, headers=headers)
    assert r1.status_code == 202
    first_job_id = r1.json()["job_id"]

    r2 = client.post("/api/verifications", files=files, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["job_id"] == first_job_id
    assert r2.json()["status"] == "PENDING"
    assert r2.json()["status_url"] == f"/api/verifications/{first_job_id}"

    # Side effects fired exactly once.
    assert len(client.fakes["job_repo"].jobs) == 1
    assert len(client.fakes["queue"].enqueued) == 1


def test_upload_with_idempotency_key_mismatch_returns_409(client: TestClient):
    """Same key + DIFFERENT content → 409, no new job."""
    headers = {"Idempotency-Key": "same-key-different-body"}

    r1 = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 original PO", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 original COC", "application/pdf"),
        },
        headers=headers,
    )
    assert r1.status_code == 202

    r2 = client.post(
        "/api/verifications",
        files={
            "po_file": ("po.pdf", b"%PDF-1.4 DIFFERENT PO", "application/pdf"),
            "coc_file": ("coc.pdf", b"%PDF-1.4 original COC", "application/pdf"),
        },
        headers=headers,
    )
    assert r2.status_code == 409
    # No second job created or enqueued.
    assert len(client.fakes["job_repo"].jobs) == 1
    assert len(client.fakes["queue"].enqueued) == 1


# ============================================================
# GET /api/jobs  (P2.E.2 — review queue list)
# ============================================================


def _seed_job(
    client: TestClient,
    *,
    status: str = "PENDING",
    lot_number: str | None = None,
    po_number: str | None = None,
) -> UUID:
    """Helper: seed a job directly through the fake repo + apply status/denorm.

    Bypasses ``POST /api/verifications`` so tests can stack jobs into the
    queue without spinning the upload flow N times.
    """
    import asyncio

    job_id = uuid4()
    repo = client.fakes["job_repo"]
    asyncio.run(
        repo.create(
            job_id=job_id,
            submitted_by="qc@streck.local",
            po_blob_url="blob://po",
            coc_blob_url="blob://coc",
        )
    )
    asyncio.run(repo.update_status(job_id, status))
    if lot_number is not None or po_number is not None:
        asyncio.run(repo.update_denormalized(job_id, lot_number, po_number))
    return job_id


def test_list_jobs_empty_when_no_jobs(client: TestClient):
    """Fresh repo → empty list, pagination metadata still present."""
    r = client.get("/api/jobs")
    assert r.status_code == 200
    body = r.json()
    assert body["jobs"] == []
    assert body["count"] == 0
    assert body["limit"] == 50
    assert body["offset"] == 0


def test_list_jobs_returns_newest_first(client: TestClient):
    """Multiple jobs → newest-first ordering, full summary shape."""
    j1 = _seed_job(client, status="PENDING", lot_number="LOT-1", po_number="PO-1")
    j2 = _seed_job(client, status="FAILED", lot_number="LOT-2", po_number="PO-2")
    j3 = _seed_job(client, status="PASSED", lot_number="LOT-3", po_number="PO-3")

    r = client.get("/api/jobs")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 3
    # Newest first — j3 was inserted last.
    ids = [j["job_id"] for j in body["jobs"]]
    assert ids == [str(j3), str(j2), str(j1)]
    # Summary shape includes denormalized fields.
    assert body["jobs"][0]["lot_number"] == "LOT-3"
    assert body["jobs"][0]["po_number"] == "PO-3"
    assert body["jobs"][0]["status"] == "PASSED"
    assert body["jobs"][0]["submitted_by"] == "qc@streck.local"


def test_list_jobs_filters_by_status(client: TestClient):
    """`?status=FAILED` narrows to one status."""
    _seed_job(client, status="PENDING")
    j_failed = _seed_job(client, status="FAILED")
    _seed_job(client, status="PASSED")

    r = client.get("/api/jobs?status=FAILED")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    assert body["jobs"][0]["job_id"] == str(j_failed)
    assert body["jobs"][0]["status"] == "FAILED"


def test_list_jobs_respects_limit_and_offset(client: TestClient):
    """Pagination clamps and slices the result set."""
    seeded = [_seed_job(client, status="PENDING") for _ in range(5)]
    # Insertion order: seeded[0]..seeded[4]. Newest-first means seeded[4]
    # comes first; with limit=2 offset=1 we should get seeded[3], seeded[2].
    r = client.get("/api/jobs?limit=2&offset=1")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 2
    assert body["limit"] == 2
    assert body["offset"] == 1
    ids = [j["job_id"] for j in body["jobs"]]
    assert ids == [str(seeded[3]), str(seeded[2])]


# ============================================================
# POST /api/jobs/{job_id}/reissue  (P2.E.4)
# ============================================================


def _seed_open_discrepancies(
    client: TestClient,
    job_id: UUID,
    *,
    count: int = 2,
) -> list[UUID]:
    """Seed N open Discrepancy rows for ``job_id``; return their ids."""
    import asyncio

    disc_repo = client.fakes["discrepancy_repo"]
    ids: list[UUID] = []
    for i in range(count):
        did = asyncio.run(
            disc_repo.create(
                job_id=job_id,
                field_name=f"field_{i}",
                po_value=f"po-{i}",
                coc_value=f"coc-{i}",
                po_raw_value=f"po-{i}",
                coc_raw_value=f"coc-{i}",
                comparison_type="exact",
                explanation=f"mismatch on field_{i}",
            )
        )
        ids.append(did)
    return ids


def test_reissue_404_when_job_missing(client: TestClient):
    """Unknown job_id → 404."""
    r = client.post(
        f"/api/jobs/{uuid4()}/reissue",
        json={"reason": "vendor needs to resend"},
    )
    assert r.status_code == 404


def test_reissue_marks_open_discrepancies_and_audits(client: TestClient):
    """Happy path: every open discrepancy is RESOLVED + audit event fired."""
    job_id = _seed_job(client, status="FAILED")
    disc_ids = _seed_open_discrepancies(client, job_id, count=3)

    r = client.post(
        f"/api/jobs/{job_id}/reissue",
        json={"reason": "lot mismatch + bad expiration"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["job_id"] == str(job_id)
    assert body["discrepancies_marked"] == 3
    assert body["reissue_recorded_at"]  # iso-timestamp present

    # Every discrepancy is now RESOLVED with REQUEST_REISSUE.
    disc_repo = client.fakes["discrepancy_repo"]
    for did in disc_ids:
        state = disc_repo.discrepancies[did]
        assert state.status == "RESOLVED"
        assert state.resolution_action == "REQUEST_REISSUE"
        assert state.resolution_notes == "lot mismatch + bad expiration"
        assert state.resolved_by == "dev@streck.local"
        assert state.resolved_at is not None

    # Audit event recorded once with the count + reason in payload.
    audit_events = [
        e for e in client.fakes["audit_repo"].events
        if e["action"] == "REISSUE_REQUESTED"
    ]
    assert len(audit_events) == 1
    assert audit_events[0]["job_id"] == job_id
    assert audit_events[0]["actor"] == "dev@streck.local"
    assert audit_events[0]["payload"]["discrepancy_count"] == 3
    assert audit_events[0]["payload"]["reason"] == "lot mismatch + bad expiration"


def test_reissue_with_zero_open_discrepancies_still_audits(client: TestClient):
    """Reissue is still allowed when nothing is open — audit-only path."""
    job_id = _seed_job(client, status="PASSED")

    r = client.post(
        f"/api/jobs/{job_id}/reissue",
        json={"reason": "fresh COC requested for filing"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["job_id"] == str(job_id)
    assert body["discrepancies_marked"] == 0

    # Audit event fired even with zero marks.
    audit_events = [
        e for e in client.fakes["audit_repo"].events
        if e["action"] == "REISSUE_REQUESTED"
    ]
    assert len(audit_events) == 1
    assert audit_events[0]["payload"]["discrepancy_count"] == 0


def test_reissue_rejects_empty_reason(client: TestClient):
    """Missing or empty reason → 422 from Pydantic."""
    job_id = _seed_job(client, status="FAILED")
    r = client.post(
        f"/api/jobs/{job_id}/reissue",
        json={"reason": ""},
    )
    assert r.status_code == 422
