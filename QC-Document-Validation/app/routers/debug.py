"""Debug endpoints — non-production only.

Gated by `app.config.settings.environment != "production"` in main.py. These
endpoints dump full job state and re-run validation against stored raw
responses — gold for production debugging when something misbehaves
(docs/07 §9.2).
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import (
    get_audit_repo,
    get_field_result_repo,
    get_job_repo,
    get_run_repo,
    get_validation_engine,
)
from app.models.extraction import CrossDocumentExtraction

router = APIRouter(prefix="/debug", tags=["debug"])


def _field_result_to_dict(r: Any) -> dict[str, Any]:
    """Shape a FieldResult row into a JSON dict.

    Defensive across the two underlying repo types — same fork as
    ``app/routers/verifications.py:30``. The real ``FieldResultRepo``
    returns ``FieldResultRow`` ORM instances whose ``status`` /
    ``comparison_type`` are plain strings; the fake returns Pydantic
    ``FieldResult`` where they're enums.
    """
    status = r.status.value if hasattr(r.status, "value") else r.status
    ctype = r.comparison_type
    ctype = ctype.value if hasattr(ctype, "value") else ctype
    return {
        "field_name": r.field_name,
        "status": status,
        "comparison_type": ctype,
        "explanation": r.explanation,
        "low_confidence_flag": r.low_confidence_flag,
    }


def _row_attr(row: Any, name: str, default: Any = None) -> Any:
    """Get ``name`` from ``row`` as either an attribute or a dict key.

    ``AuditRepo.list`` returns ORM ``AuditLogRow`` instances (attribute
    access); ``FakeAuditRepo.list`` returns plain ``dict`` objects (key
    access). Endpoints run against both in tests + prod, so be lenient.
    """
    if isinstance(row, dict):
        return row.get(name, default)
    return getattr(row, name, default)


def _audit_to_dict(row: Any) -> dict[str, Any]:
    """Shape an audit event (ORM row or dict) into the JSON response."""
    occurred = _row_attr(row, "occurred_at")
    occurred_iso = (
        occurred.isoformat() if hasattr(occurred, "isoformat") else occurred
    )
    return {
        "occurred_at": occurred_iso,
        "actor": _row_attr(row, "actor"),
        "action": _row_attr(row, "action"),
        "payload": _row_attr(row, "payload") or {},
    }


@router.get("/jobs/{job_id}/trace")
async def trace_job(
    job_id: UUID,
    job_repo=Depends(get_job_repo),
    run_repo=Depends(get_run_repo),
    field_repo=Depends(get_field_result_repo),
    audit_repo=Depends(get_audit_repo),
):
    """Dump every intermediate state for one job (docs/07 §9.2).

    Returns 404 only if the job itself is missing. ``run``,
    ``field_results``, and ``audit_log`` may legitimately be empty for a
    freshly-uploaded job that hasn't completed extraction yet — that's
    not an error, that's diagnostic signal.
    """
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    run = await run_repo.get_for_job(job_id)
    field_rows = await field_repo.list(job_id)
    audit_rows = await audit_repo.list(job_id)

    return {
        "job": {
            "id": str(job_id),
            "status": job.status,
            "submitted_by": job.submitted_by,
            "submitted_at": (
                job.submitted_at.isoformat()
                if hasattr(job, "submitted_at") and job.submitted_at
                else None
            ),
            "completed_at": (
                job.completed_at.isoformat()
                if getattr(job, "completed_at", None)
                else None
            ),
        },
        "raw_response": run.raw_response if run else None,
        "parsed_response": run.parsed_response if run else None,
        "field_results": [_field_result_to_dict(r) for r in field_rows],
        "audit_log": [_audit_to_dict(r) for r in audit_rows],
    }


@router.post("/jobs/{job_id}/replay")
async def replay_job(
    job_id: UUID,
    job_repo=Depends(get_job_repo),
    run_repo=Depends(get_run_repo),
    validator=Depends(get_validation_engine),
):
    """Re-run validation against the stored extraction with current rules.

    The engine reads from a hot-reloadable RuleLoader, so replaying the
    same stored extraction after a YAML edit may yield a different
    report than the original — that's the whole point (docs/07 §9.2).
    Returns the freshly computed ``ValidationReport`` alongside job_id +
    run_id for traceability.
    """
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    run = await run_repo.get_for_job(job_id)
    if run is None:
        raise HTTPException(
            404, "No extraction run for this job — nothing to replay"
        )

    extraction = CrossDocumentExtraction.model_validate(run.parsed_response)
    report = validator.validate(extraction, str(job_id))

    return {
        "job_id": str(job_id),
        "run_id": str(getattr(run, "run_id", None) or ""),
        "report": report.model_dump(mode="json"),
    }
