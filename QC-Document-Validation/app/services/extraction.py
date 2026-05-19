"""Extraction orchestrator — one full verification job, end to end.

This is the unit of work the worker (P6) processes. It composes the
integrations and services into a single pipeline:

  PENDING -> EXTRACTING -> VALIDATING -> PASSED | FAILED

Inputs: a job_id. Side effects: DB writes, blob downloads, notification
fire on FAIL, Anthropic Files API uploads + deletes. The orchestrator
owns the transaction boundary around the persistence writes.

Per docs/05 §11, the orchestrator is deliberately separate from the
queue worker (P6) so the dev CLI (P7) can invoke it directly without
going through the queue.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import structlog

from app.config import settings
from app.integrations.anthropic_client import AnthropicClient, SchemaViolationError
from app.integrations.blob_storage import BlobStore
from app.models.db import (
    DiscrepancyRepo,
    ExtractionFailureRepo,
    ExtractionRunRepo,
    FieldResultRepo,
    JobRepo,
)
from app.models.enums import FieldStatus
from app.models.extraction import CrossDocumentExtraction, ValidationReport
from app.services.audit import AuditService
from app.services.metrics import MetricsRegistry
from app.services.notifications import FailedFieldInfo, INotificationService
from app.services.validation import ValidationEngine

log = structlog.get_logger()


def _is_transient_anthropic_error(exc: BaseException) -> bool:
    """Classify an exception as a transient Anthropic SDK failure (P2.D.3).

    "Transient" means worth retrying:

    - ``RateLimitError`` (HTTP 429)
    - ``APIConnectionError`` / ``APITimeoutError`` (network)
    - ``APIStatusError`` with a 5xx ``status_code``

    Anything else — including 4xx ``APIStatusError`` (BadRequest,
    Unauthorized, etc.) and non-SDK exceptions like ``ValueError`` — is
    *not* transient and should not increment the retry counter.

    The anthropic SDK is imported lazily so the helper stays cheap to
    call and tests that don't exercise the SDK pay no import cost.
    ``status_code`` is read defensively via ``getattr`` because
    different SDK versions surface it differently.
    """
    try:
        import anthropic  # local import — only paid on actual error path
    except Exception:  # pragma: no cover — anthropic is a hard dep, but be safe
        return False

    if isinstance(exc, (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.APITimeoutError)):
        return True
    if isinstance(exc, anthropic.APIStatusError):
        status = getattr(exc, "status_code", None)
        if isinstance(status, int) and status >= 500:
            return True
        return False
    return False


class ExtractionService:
    """Composes the per-job pipeline.

    All dependencies are injected so unit tests can substitute fakes for
    AnthropicClient / BlobStore / repos without touching the orchestrator.
    """

    def __init__(
        self,
        *,
        anthropic: AnthropicClient,
        blob: BlobStore,
        validator: ValidationEngine,
        job_repo: JobRepo,
        run_repo: ExtractionRunRepo,
        field_result_repo: FieldResultRepo,
        discrepancy_repo: DiscrepancyRepo,
        audit: AuditService,
        notifications: INotificationService,
        extraction_failure_repo: ExtractionFailureRepo | None = None,
        metrics: MetricsRegistry | None = None,
        extraction_prompt_path: str = "config/prompts/extraction.md",
        max_retries: int | None = None,
    ) -> None:
        self.anthropic = anthropic
        self.blob = blob
        self.validator = validator
        self.job_repo = job_repo
        self.run_repo = run_repo
        self.field_result_repo = field_result_repo
        self.discrepancy_repo = discrepancy_repo
        self.audit = audit
        self.notifications = notifications
        # ``extraction_failure_repo`` is Optional to keep older test-site
        # constructors working without modification (P3.B.1). When None,
        # a schema-violation will still be logged + the job marked
        # QUARANTINED, but no row is written. Production wiring (the
        # extraction worker) always passes a real repo.
        self.extraction_failure_repo = extraction_failure_repo
        # ``metrics`` mirrors the ``extraction_failure_repo`` pattern: a
        # None default keeps every existing test-site constructor working
        # without modification (P3.D.4). Production wires the lifespan
        # registry; tests opt in case-by-case.
        self.metrics = metrics
        self._extraction_prompt_path = extraction_prompt_path
        # P2.D.3: cap on transient retries before DLQ. ``None`` falls
        # back to the module-level Settings singleton so tests can
        # inject a small value without monkeypatching env.
        self._max_retries = (
            max_retries if max_retries is not None else settings.max_job_retries
        )

    # ------------------------------------------------------------------ #
    # Pipeline
    # ------------------------------------------------------------------ #

    async def process_job(self, job_id: UUID) -> ValidationReport:
        """End-to-end pipeline. Returns the ValidationReport for callers
        that want to display it (e.g. the dev CLI).
        """
        await self.job_repo.update_status(job_id, "EXTRACTING")
        await self.audit.record(job_id, "system", "EXTRACTION_STARTED")

        job = await self.job_repo.get(job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")

        # 1. Pull PDFs from blob storage (parallel)
        po_bytes, coc_bytes = await asyncio.gather(
            self.blob.download(job.po_blob_url),
            self.blob.download(job.coc_blob_url),
        )

        # 2. Upload to Anthropic Files API (parallel)
        po_file_id, coc_file_id = await asyncio.gather(
            self.anthropic.upload_pdf(po_bytes, "production_order.pdf"),
            self.anthropic.upload_pdf(coc_bytes, "coc.pdf"),
        )

        # 3. Run extraction with structured output. A schema-violation
        # here (P3.B.1) means Claude returned JSON that didn't match the
        # CrossDocumentExtraction Pydantic schema — quarantine it
        # instead of crashing the worker (and DLQ'ing a job that just
        # needs a reprompt). The self-heal worker (P3.B.2) retries
        # quarantined failures with the validator's error message in
        # the prompt.
        t0 = time.monotonic()
        try:
            extraction, usage = await self.anthropic.extract_cross_document(
                po_file_id=po_file_id,
                coc_file_id=coc_file_id,
                extraction_prompt=self._extraction_prompt(),
            )
        except SchemaViolationError as exc:
            latency_ms = int((time.monotonic() - t0) * 1000)
            await self._quarantine_schema_violation(
                job_id=job_id,
                exc=exc,
                latency_ms=latency_ms,
            )
            # Cleanup uploaded files best-effort. The job has no
            # ValidationReport — return a synthetic empty one so callers
            # (CLI, integration tests) have a stable return shape.
            await asyncio.gather(
                self.anthropic.delete_file(po_file_id),
                self.anthropic.delete_file(coc_file_id),
                return_exceptions=True,
            )
            return ValidationReport(
                job_id=str(job_id),
                overall_status=FieldStatus.FAIL,
                field_results=[],
                fields_checked=0,
                fields_passed=0,
                fields_failed=0,
                fields_with_low_confidence=0,
                validated_at=datetime.now(timezone.utc),
            )
        except Exception as exc:
            # P2.D.3: Transient-error retry counter + DLQ.
            #
            # The AnthropicClient chokepoint already exhausts its
            # internal tenacity retries before the exception reaches
            # here — by this point retrying is a *job-level* decision.
            # We bump ``verification_jobs.retry_count``; if we're still
            # under the cap, re-raise so the worker's bubble-DLQ path
            # requeues. If we've hit the cap, transition to
            # ``FAILED_PERMANENTLY`` and *swallow* the exception so the
            # worker doesn't pile a separate DLQ event on top.
            #
            # Non-transient errors (4xx, ValueError, etc.) skip the
            # counter entirely and bubble unchanged — those are bugs,
            # not infrastructure flakes, and shouldn't burn retry
            # budget.
            if not _is_transient_anthropic_error(exc):
                raise
            new_count = await self.job_repo.increment_retry(job_id)
            await self.audit.record(
                job_id,
                "system",
                "EXTRACTION_TRANSIENT_FAILURE",
                payload={
                    "retry_count": new_count,
                    "error": str(exc)[:200],
                },
            )
            if new_count >= self._max_retries:
                await self.job_repo.update_status(job_id, "FAILED_PERMANENTLY")
                await self.job_repo.set_completed(job_id)
                await self.audit.record(
                    job_id,
                    "system",
                    "EXTRACTION_DLQ",
                    payload={
                        "retry_count": new_count,
                        "max_retries": self._max_retries,
                        "error": str(exc)[:200],
                    },
                )
                log.error(
                    "extraction_dlq",
                    job_id=str(job_id),
                    retry_count=new_count,
                    error=str(exc),
                )
                # Cleanup uploaded files best-effort, mirroring the
                # quarantine branch — same reasoning, no caller wants
                # leaked file_ids.
                await asyncio.gather(
                    self.anthropic.delete_file(po_file_id),
                    self.anthropic.delete_file(coc_file_id),
                    return_exceptions=True,
                )
                return ValidationReport(
                    job_id=str(job_id),
                    overall_status=FieldStatus.FAIL,
                    field_results=[],
                    fields_checked=0,
                    fields_passed=0,
                    fields_failed=0,
                    fields_with_low_confidence=0,
                    validated_at=datetime.now(timezone.utc),
                )
            # Under the cap — re-raise so the worker requeues via DLQ
            # (which today is the requeue path).
            raise
        latency_ms = int((time.monotonic() - t0) * 1000)

        # 4. Persist the raw run
        await self.run_repo.insert(
            job_id=job_id,
            model=usage["model"],
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            cache_read_tokens=usage["cache_read_tokens"],
            cache_write_tokens=usage["cache_write_tokens"],
            latency_ms=latency_ms,
            raw_response=extraction.model_dump(mode="json"),
            parsed_response=extraction.model_dump(mode="json"),
        )

        # 5. Validate
        await self.job_repo.update_status(job_id, "VALIDATING")
        report = self.validator.validate(extraction, job_id=str(job_id))

        # 6. Persist field results
        await self.field_result_repo.insert_many(job_id, report.field_results)

        # 6b. Persist a Discrepancy row for every FAILed field. These are
        # the rows the reviewer UI iterates to resolve a job. Errors here
        # bubble so the orchestrator's transaction rolls back cleanly.
        for r in report.field_results:
            if r.status != FieldStatus.FAIL:
                continue
            await self.discrepancy_repo.create(
                job_id=job_id,
                field_name=r.field_name,
                po_value=r.po_value,
                coc_value=r.coc_value,
                po_raw_value=r.po_raw_value,
                coc_raw_value=r.coc_raw_value,
                comparison_type=r.comparison_type.value,
                explanation=r.explanation,
                po_citation=(
                    r.po_citation.model_dump(mode="json")
                    if r.po_citation is not None
                    else None
                ),
                coc_citation=(
                    r.coc_citation.model_dump(mode="json")
                    if r.coc_citation is not None
                    else None
                ),
                low_confidence_flag=r.low_confidence_flag,
            )

        # 6a. Backfill denormalized lot_number + po_number on the parent
        # VerificationJob row so the review queue can list jobs by lot
        # without a deep JSONB query. Either may be None — pass through.
        await self.job_repo.update_denormalized(
            job_id,
            lot_number=extraction.production_order.lot_number.value,
            po_number=extraction.production_order.po_number.value,
        )

        # 7. Finalize status
        final_status = "FAILED" if report.fields_failed > 0 else "PASSED"
        await self.job_repo.update_status(job_id, final_status)
        await self.job_repo.set_completed(job_id)
        if self.metrics is not None:
            self.metrics.incr("jobs_total", labels={"status": final_status})

        # 8. Audit
        await self.audit.record(
            job_id,
            "system",
            "EXTRACTION_COMPLETED",
            payload={
                "status": final_status,
                "fields_checked": report.fields_checked,
                "fields_failed": report.fields_failed,
                "latency_ms": latency_ms,
                "usage": usage,
            },
        )

        # 9. Notify on failure
        if final_status == "FAILED":
            await self._fire_failure_alert(
                job_id=job_id,
                extraction=extraction,
                report=report,
                submitted_by=job.submitted_by,
            )

        # 10. Cleanup Anthropic file_ids (best effort)
        await asyncio.gather(
            self.anthropic.delete_file(po_file_id),
            self.anthropic.delete_file(coc_file_id),
            return_exceptions=True,
        )

        log.info(
            "job_complete",
            job_id=str(job_id),
            status=final_status,
            fields_failed=report.fields_failed,
            latency_ms=latency_ms,
        )
        return report

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def _extraction_prompt(self) -> str:
        return Path(self._extraction_prompt_path).read_text(encoding="utf-8")

    async def _fire_failure_alert(
        self,
        *,
        job_id: UUID,
        extraction: CrossDocumentExtraction,
        report: ValidationReport,
        submitted_by: str | None,
    ) -> None:
        failed_fields = [
            FailedFieldInfo(
                field_name=r.field_name,
                po_value=r.po_value,
                coc_value=r.coc_value,
            )
            for r in report.field_results
            if r.status == FieldStatus.FAIL
        ]
        try:
            await self.notifications.send_failure_alert(
                job_id=str(job_id),
                lot_number=extraction.production_order.lot_number.value or "(unknown)",
                product_code=extraction.production_order.product_code.value,
                submitted_by=submitted_by,
                failed_fields=failed_fields,
            )
        except Exception as exc:
            # Per docs/08 §12.1: notification failures must NOT roll back the job.
            log.error("notification_send_failed", job_id=str(job_id), error=str(exc))

    async def _quarantine_schema_violation(
        self,
        *,
        job_id: UUID,
        exc: SchemaViolationError,
        latency_ms: int,
    ) -> None:
        """Persist a quarantine row + transition the job to QUARANTINED.

        Called from ``process_job`` when Claude's response fails Pydantic
        schema validation. The orchestrator returns normally after this
        (does not raise) so the worker doesn't DLQ a job that just needs
        a reprompt — the self-heal worker will pick it up from the
        ``extraction_failures`` table.

        ``QUARANTINED`` is a NEW terminal-ish job status string outside
        the original PENDING/EXTRACTING/VALIDATING/PASSED/FAILED set.
        Status enum is implicit (bare strings); consumer code that
        switches on status needs to handle this case.
        """
        if self.extraction_failure_repo is not None:
            await self.extraction_failure_repo.create(
                job_id=job_id,
                raw_response=exc.raw_response,
                schema_version=exc.schema_version,
                error_message=exc.validator_message,
            )
        await self.job_repo.update_status(job_id, "QUARANTINED")
        await self.job_repo.set_completed(job_id)
        if self.metrics is not None:
            self.metrics.incr("jobs_total", labels={"status": "QUARANTINED"})
        await self.audit.record(
            job_id,
            "system",
            "EXTRACTION_QUARANTINED",
            payload={
                "schema_version": exc.schema_version,
                "error_message": exc.validator_message,
                "latency_ms": latency_ms,
            },
        )
        log.warning(
            "extraction_quarantined",
            job_id=str(job_id),
            schema_version=exc.schema_version,
            error_message=exc.validator_message,
        )
