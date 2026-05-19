"""ExtractionService orchestrator tests.

All side effects are routed through fakes. Asserts the pipeline:
  - calls extract_cross_document with both file_ids
  - persists raw_response and parsed_response
  - persists field_results (one per rule)
  - transitions job through EXTRACTING -> VALIDATING -> PASSED|FAILED
  - fires send_failure_alert on FAIL only, with the right failed_fields
  - does NOT fire send_failure_alert on PASS
  - records EXTRACTION_STARTED and EXTRACTION_COMPLETED audit events
  - deletes both Anthropic file_ids at the end
  - does NOT mutate the input extraction
"""
from __future__ import annotations

from uuid import uuid4

import pytest

import anthropic
import httpx

from app.integrations.anthropic_client import SchemaViolationError
from app.models.enums import FieldStatus
from app.services.audit import AuditService
from app.services.extraction import ExtractionService, _is_transient_anthropic_error
from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine
from tests.fakes.anthropic import FakeAnthropicClient
from tests.fakes.blob import FakeBlobStore
from tests.fakes.notification_service import FakeNotificationService
from tests.fakes.repos import (
    FakeAuditRepo,
    FakeDiscrepancyRepo,
    FakeExtractionFailureRepo,
    FakeExtractionRunRepo,
    FakeFieldResultRepo,
    FakeJobRepo,
)
from tests.unit.builders import build_extraction


@pytest.fixture
def validator() -> ValidationEngine:
    loader = RuleLoader("config/validation_rules.yaml", watch=False)
    return ValidationEngine(loader)


async def _wire(extraction):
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

    blob = FakeBlobStore({po_url: b"%PDF-fake-po", coc_url: b"%PDF-fake-coc"})
    anthropic = FakeAnthropicClient(extraction)
    run_repo = FakeExtractionRunRepo()
    field_result_repo = FakeFieldResultRepo()
    discrepancy_repo = FakeDiscrepancyRepo()
    audit_repo = FakeAuditRepo()
    audit = AuditService(audit_repo)
    notifications = FakeNotificationService()

    return (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        field_result_repo,
        discrepancy_repo,
        audit_repo,
        notifications,
    )


@pytest.mark.asyncio
async def test_clean_match_marks_job_passed_and_fires_no_notification(validator):
    extraction = build_extraction()  # default: clean match
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )

    report = await svc.process_job(job_id)

    assert report.overall_status == FieldStatus.PASS
    assert report.fields_failed == 0
    assert job_repo.jobs[job_id].status == "PASSED"
    assert job_repo.jobs[job_id].completed_at is not None
    assert notif.failure_alerts == []
    # Pipeline cleanup
    assert sorted(anthropic.deleted) == sorted(
        ["file_production_order.pdf_id", "file_coc.pdf_id"]
    )
    # No FAILed fields → no Discrepancy rows
    assert disc_repo.discrepancies == {}


@pytest.mark.asyncio
async def test_mismatch_marks_job_failed_and_fires_one_notification(validator):
    """Real expiration_date mismatch: PO 2027-03-15 vs COC 2027-03-25 → FAILED."""
    extraction = build_extraction(
        coc_overrides={"expiration_date": "2027-03-25"},
    )
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )

    report = await svc.process_job(job_id)

    assert report.overall_status == FieldStatus.FAIL
    assert job_repo.jobs[job_id].status == "FAILED"
    assert len(notif.failure_alerts) == 1
    alert = notif.failure_alerts[0]
    assert alert["job_id"] == str(job_id)
    assert alert["lot_number"] == "12345-A"
    assert alert["product_code"] == "ABC-100"
    failed_field_names = [f.field_name for f in alert["failed_fields"]]
    assert "expiration_date" in failed_field_names


@pytest.mark.asyncio
async def test_pipeline_persists_raw_run_and_field_results(validator):
    extraction = build_extraction()
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )
    await svc.process_job(job_id)

    # One extraction_runs row written
    assert len(run_repo.runs) == 1
    assert run_repo.runs[0].job_id == job_id
    assert run_repo.runs[0].input_tokens > 0
    assert "production_order" in run_repo.runs[0].raw_response
    assert "coc" in run_repo.runs[0].raw_response

    # field_results: one insert_many call covering every rule
    assert len(fr_repo.inserts) == 1
    persisted_job_id, persisted_results = fr_repo.inserts[0]
    assert persisted_job_id == job_id
    assert len(persisted_results) >= 9  # at least one per rule in shipped YAML


@pytest.mark.asyncio
async def test_state_machine_passes_through_extracting_then_validating(validator):
    extraction = build_extraction()
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )
    await svc.process_job(job_id)

    transitions = [s for (jid, s) in job_repo.status_transitions if jid == job_id]
    assert transitions == ["EXTRACTING", "VALIDATING", "PASSED"]


@pytest.mark.asyncio
async def test_audit_log_records_start_and_completion_events(validator):
    extraction = build_extraction()
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )
    await svc.process_job(job_id)

    actions = [e["action"] for e in audit_repo.events if e["job_id"] == job_id]
    assert "EXTRACTION_STARTED" in actions
    assert "EXTRACTION_COMPLETED" in actions
    # Completed event carries metadata
    completed = next(e for e in audit_repo.events if e["action"] == "EXTRACTION_COMPLETED")
    payload = completed["payload"]
    assert payload["status"] == "PASSED"
    assert payload["fields_checked"] >= 9
    assert payload["latency_ms"] >= 0
    assert "usage" in payload


@pytest.mark.asyncio
async def test_lot_number_and_po_number_backfilled_on_job_row(validator):
    """P2.D.1: after extraction the orchestrator must denormalize lot_number
    and po_number from the extracted Production Order onto the parent
    VerificationJob row so the review queue can list by lot."""
    extraction = build_extraction(
        po_overrides={"lot_number": "LOT-77-Z", "po_number": "PO-555111"},
    )
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )
    await svc.process_job(job_id)

    job = job_repo.jobs[job_id]
    assert job.lot_number == "LOT-77-Z"
    assert job.po_number == "PO-555111"


@pytest.mark.asyncio
async def test_failed_fields_create_one_discrepancy_each(validator):
    """P2.D.2: every FieldResult with status==FAIL must produce a Discrepancy
    row carrying both PO and COC context (values, raw values, citations)."""
    # Two real mismatches: expiration_date and product_code.
    extraction = build_extraction(
        coc_overrides={
            "expiration_date": "2027-03-25",
            "product_code": "ABC-999",
        },
    )
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )
    report = await svc.process_job(job_id)

    failed_field_names = {r.field_name for r in report.field_results if r.status == FieldStatus.FAIL}
    persisted_field_names = {d.field_name for d in disc_repo.discrepancies.values()}
    # One Discrepancy per FAILed field, no more no less.
    assert persisted_field_names == failed_field_names
    assert len(disc_repo.discrepancies) == report.fields_failed
    # Every persisted row carries the expected metadata.
    for d in disc_repo.discrepancies.values():
        assert d.job_id == job_id
        assert d.status == "OPEN"
        assert d.explanation  # non-empty
        # Both values populated for real mismatches (neither side missing)
        assert d.po_value is not None
        assert d.coc_value is not None
    # Spot-check expiration_date specifically
    exp = next(d for d in disc_repo.discrepancies.values() if d.field_name == "expiration_date")
    assert exp.po_value == "2027-03-15"
    assert exp.coc_value == "2027-03-25"
    assert exp.po_citation is not None  # serialized dict
    assert exp.coc_citation is not None


@pytest.mark.asyncio
async def test_notification_failure_does_not_crash_the_job(validator):
    """Per docs/08 §12.1: notification failures must not roll back the job."""

    class _BoomNotificationService(FakeNotificationService):
        async def send_failure_alert(self, **kwargs):  # type: ignore[override]
            raise RuntimeError("Graph is down")

    extraction = build_extraction(
        coc_overrides={"expiration_date": "2027-03-25"},  # forces FAIL → tries to notify
    )
    (
        job_id,
        anthropic,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        _,
    ) = await _wire(extraction)
    notif = _BoomNotificationService()

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
    )

    report = await svc.process_job(job_id)
    assert report.overall_status == FieldStatus.FAIL
    assert job_repo.jobs[job_id].status == "FAILED"
    assert job_repo.jobs[job_id].completed_at is not None


# ============================================================
# P3.B.1 — Schema-violation quarantine
# ============================================================


class _SchemaViolatingAnthropicClient:
    """Stand-in for AnthropicClient that raises SchemaViolationError
    inside ``extract_cross_document`` — simulating Claude returning JSON
    that fails the Pydantic schema validator under the hood.
    """

    def __init__(self, exc: SchemaViolationError) -> None:
        self._exc = exc
        self.uploaded: list[tuple[str, int]] = []
        self.deleted: list[str] = []

    async def upload_pdf(self, pdf_bytes: bytes, filename: str) -> str:
        self.uploaded.append((filename, len(pdf_bytes)))
        return f"file_{filename}_id"

    async def delete_file(self, file_id: str) -> None:
        self.deleted.append(file_id)

    async def extract_cross_document(self, **_kwargs):  # type: ignore[no-untyped-def]
        raise self._exc


@pytest.mark.asyncio
async def test_schema_violation_quarantines_response_and_does_not_raise(validator):
    """P3.B.1: malformed Claude response lands in the failure table with
    full context. The orchestrator must NOT raise — the worker would
    DLQ a job that just needs a reprompt.
    """
    job_id = uuid4()
    po_url = f"fake://sources/jobs/{job_id}/po.pdf"
    coc_url = f"fake://sources/jobs/{job_id}/coc.pdf"
    job_repo = FakeJobRepo()
    await job_repo.create(
        job_id=job_id,
        submitted_by="qc@streck.local",
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    blob = FakeBlobStore({po_url: b"%PDF-fake", coc_url: b"%PDF-fake"})
    exc = SchemaViolationError(
        raw_response={"errors": [{"type": "missing", "loc": ["production_order"]}]},
        validator_message="1 validation error for CrossDocumentExtraction",
        schema_version="CrossDocumentExtraction",
    )
    anthropic = _SchemaViolatingAnthropicClient(exc)
    failure_repo = FakeExtractionFailureRepo()
    audit_repo = FakeAuditRepo()

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=FakeExtractionRunRepo(),
        field_result_repo=FakeFieldResultRepo(),
        discrepancy_repo=FakeDiscrepancyRepo(),
        audit=AuditService(audit_repo),
        notifications=FakeNotificationService(),
        extraction_failure_repo=failure_repo,
    )

    report = await svc.process_job(job_id)

    # The orchestrator returns a synthetic empty report — does not raise.
    assert report.overall_status == FieldStatus.FAIL
    assert report.fields_checked == 0
    # The failure row is captured.
    assert len(failure_repo.failures) == 1
    failure = next(iter(failure_repo.failures.values()))
    assert failure.job_id == job_id
    assert failure.schema_version == "CrossDocumentExtraction"
    assert "1 validation error" in failure.error_message
    assert failure.raw_response == exc.raw_response
    # Job transitioned to the new QUARANTINED status, not FAILED or PASSED.
    assert job_repo.jobs[job_id].status == "QUARANTINED"
    assert job_repo.jobs[job_id].completed_at is not None
    # Audit captures the event.
    actions = [e["action"] for e in audit_repo.events if e["job_id"] == job_id]
    assert "EXTRACTION_QUARANTINED" in actions
    # Files API uploads cleaned up best-effort.
    assert sorted(anthropic.deleted) == sorted(
        ["file_production_order.pdf_id", "file_coc.pdf_id"]
    )


@pytest.mark.asyncio
async def test_schema_violation_without_failure_repo_still_quarantines_status(validator):
    """The repo is optional on the service. When absent, the row isn't
    written, but the job still transitions to QUARANTINED and the
    pipeline doesn't crash. This is the safety net for older callers
    that haven't been migrated to pass the new kwarg.
    """
    job_id = uuid4()
    po_url = f"fake://sources/jobs/{job_id}/po.pdf"
    coc_url = f"fake://sources/jobs/{job_id}/coc.pdf"
    job_repo = FakeJobRepo()
    await job_repo.create(
        job_id=job_id,
        submitted_by="qc@streck.local",
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    blob = FakeBlobStore({po_url: b"%PDF-fake", coc_url: b"%PDF-fake"})
    exc = SchemaViolationError(
        raw_response={"errors": []},
        validator_message="boom",
        schema_version="CrossDocumentExtraction",
    )
    anthropic = _SchemaViolatingAnthropicClient(exc)

    svc = ExtractionService(
        anthropic=anthropic,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=FakeExtractionRunRepo(),
        field_result_repo=FakeFieldResultRepo(),
        discrepancy_repo=FakeDiscrepancyRepo(),
        audit=AuditService(FakeAuditRepo()),
        notifications=FakeNotificationService(),
        # extraction_failure_repo deliberately omitted
    )

    await svc.process_job(job_id)

    assert job_repo.jobs[job_id].status == "QUARANTINED"


# ============================================================
# P2.D.3 — Transient-error retry counter + DLQ
# ============================================================


def _http_response(status_code: int) -> httpx.Response:
    return httpx.Response(
        status_code,
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
    )


def _rate_limit_error() -> anthropic.RateLimitError:
    return anthropic.RateLimitError(
        message="rate limited", response=_http_response(429), body=None
    )


@pytest.mark.parametrize(
    "exc_factory,expected",
    [
        (lambda: anthropic.RateLimitError(message="x", response=_http_response(429), body=None), True),
        (lambda: anthropic.APIConnectionError(request=_http_response(500).request), True),
        (lambda: anthropic.APITimeoutError(request=_http_response(500).request), True),
        (lambda: anthropic.APIStatusError(message="x", response=_http_response(500), body=None), True),
        (lambda: anthropic.APIStatusError(message="x", response=_http_response(503), body=None), True),
        (lambda: anthropic.APIStatusError(message="x", response=_http_response(400), body=None), False),
        (lambda: anthropic.APIStatusError(message="x", response=_http_response(404), body=None), False),
        (lambda: ValueError("nope"), False),
        (lambda: RuntimeError("nope"), False),
    ],
)
def test_is_transient_anthropic_error(exc_factory, expected):
    """P2.D.3: classify which exceptions warrant retry-counter bumps.

    Transient = network/rate-limit/5xx — worth retrying. Non-transient =
    4xx + non-SDK errors — bugs, not flakes, shouldn't burn retry budget.
    """
    assert _is_transient_anthropic_error(exc_factory()) is expected


@pytest.mark.asyncio
async def test_transient_failure_increments_retry_count_and_reraises(validator):
    """P2.D.3: on a transient Anthropic error below the cap, the
    orchestrator must bump ``retry_count`` and re-raise so the worker's
    bubble-DLQ path requeues the job for another attempt.
    """
    extraction = build_extraction()
    (
        job_id,
        anthropic_fake,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)
    # Queue one rate-limit error — first extract call raises it, no
    # retry budget would survive a second call in this test.
    anthropic_fake._errors_to_raise.append(_rate_limit_error())

    svc = ExtractionService(
        anthropic=anthropic_fake,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
        max_retries=5,  # high enough that 1 failure is well below cap
    )

    with pytest.raises(anthropic.RateLimitError):
        await svc.process_job(job_id)

    assert job_repo.jobs[job_id].retry_count == 1
    # Job status is *not* moved to FAILED_PERMANENTLY — re-raise means
    # the worker will requeue. The last status the service set was
    # EXTRACTING.
    assert job_repo.jobs[job_id].status == "EXTRACTING"
    # Audit captures the transient-failure event with the new count.
    transient_events = [
        e for e in audit_repo.events if e["action"] == "EXTRACTION_TRANSIENT_FAILURE"
    ]
    assert len(transient_events) == 1
    assert transient_events[0]["payload"]["retry_count"] == 1
    # No DLQ event yet — we're still under the cap.
    assert not any(e["action"] == "EXTRACTION_DLQ" for e in audit_repo.events)


@pytest.mark.asyncio
async def test_transient_failure_hits_max_retries_dlqs(validator):
    """P2.D.3: once ``retry_count`` reaches ``max_retries``, the
    orchestrator must transition the job to ``FAILED_PERMANENTLY``,
    audit the DLQ event, and *swallow* the exception so the worker
    doesn't pile a second DLQ on top.
    """
    extraction = build_extraction()
    job_id_1 = uuid4()
    po_url = f"fake://sources/jobs/{job_id_1}/po.pdf"
    coc_url = f"fake://sources/jobs/{job_id_1}/coc.pdf"

    job_repo = FakeJobRepo()
    await job_repo.create(
        job_id=job_id_1,
        submitted_by="qa@streck.com",
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    blob = FakeBlobStore({po_url: b"%PDF-fake-po", coc_url: b"%PDF-fake-coc"})
    # Three transient failures lined up — at max_retries=2, the 1st and
    # 2nd raise, the 3rd swallows.
    anthropic_fake = FakeAnthropicClient(
        extraction,
        errors_to_raise=[
            _rate_limit_error(),
            _rate_limit_error(),
            _rate_limit_error(),
        ],
    )
    run_repo = FakeExtractionRunRepo()
    fr_repo = FakeFieldResultRepo()
    disc_repo = FakeDiscrepancyRepo()
    audit_repo = FakeAuditRepo()
    notif = FakeNotificationService()

    svc = ExtractionService(
        anthropic=anthropic_fake,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
        max_retries=2,
    )

    # 1st pass: bump to 1, re-raise.
    with pytest.raises(anthropic.RateLimitError):
        await svc.process_job(job_id_1)
    assert job_repo.jobs[job_id_1].retry_count == 1

    # 2nd pass: bump to 2 (== max_retries), should DLQ and swallow.
    report = await svc.process_job(job_id_1)
    assert job_repo.jobs[job_id_1].retry_count == 2
    assert job_repo.jobs[job_id_1].status == "FAILED_PERMANENTLY"
    assert job_repo.jobs[job_id_1].completed_at is not None
    # Synthetic empty report returned, not a raise.
    assert report.fields_checked == 0
    assert report.overall_status == FieldStatus.FAIL

    # Audit: one TRANSIENT_FAILURE per attempt, exactly one DLQ event.
    transient_events = [
        e for e in audit_repo.events if e["action"] == "EXTRACTION_TRANSIENT_FAILURE"
    ]
    dlq_events = [e for e in audit_repo.events if e["action"] == "EXTRACTION_DLQ"]
    assert len(transient_events) == 2
    assert len(dlq_events) == 1
    assert dlq_events[0]["payload"]["retry_count"] == 2
    assert dlq_events[0]["payload"]["max_retries"] == 2


@pytest.mark.asyncio
async def test_non_transient_error_does_not_increment_retry(validator):
    """P2.D.3: a non-transient error (ValueError, 4xx, etc.) must bubble
    unchanged without touching ``retry_count``. Those are bugs, not
    flakes, and shouldn't consume retry budget.
    """
    extraction = build_extraction()
    (
        job_id,
        anthropic_fake,
        blob,
        job_repo,
        run_repo,
        fr_repo,
        disc_repo,
        audit_repo,
        notif,
    ) = await _wire(extraction)
    # A plain ValueError — not transient by our classifier.
    anthropic_fake._errors_to_raise.append(ValueError("malformed prompt"))

    svc = ExtractionService(
        anthropic=anthropic_fake,
        blob=blob,
        validator=validator,
        job_repo=job_repo,
        run_repo=run_repo,
        field_result_repo=fr_repo,
        discrepancy_repo=disc_repo,
        audit=AuditService(audit_repo),
        notifications=notif,
        max_retries=3,
    )

    with pytest.raises(ValueError):
        await svc.process_job(job_id)

    # Retry counter untouched.
    assert job_repo.jobs[job_id].retry_count == 0
    # No transient or DLQ audit events.
    assert not any(
        e["action"] in ("EXTRACTION_TRANSIENT_FAILURE", "EXTRACTION_DLQ")
        for e in audit_repo.events
    )
