"""GET /api/verifications/{job_id} — retrieve job status + field results.

Also GET /api/jobs?status=FAILED — list jobs needing review.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.dependencies import (
    get_blob_store,
    get_field_result_repo,
    get_job_repo,
    get_report_writer,
    get_run_repo,
)
from app.middleware.auth import get_current_user
from app.models.enums import ComparisonType, FieldStatus
from app.models.extraction import (
    CrossDocumentExtraction,
    FieldResult,
    ValidationReport,
)

router = APIRouter(prefix="/api/verifications", tags=["verifications"])


def _to_dict(r) -> dict:
    """Shape a FieldResult row into the API response dict.

    Defensive across the two underlying repo types: the real
    ``FieldResultRepo`` returns ``FieldResultRow`` ORM instances whose
    ``status``/``comparison_type`` are plain strings; the fake returns
    Pydantic ``FieldResult`` where they're enums. Normalize both to strings.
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


@router.get("/{job_id}")
async def get_verification(
    job_id: UUID,
    _: str = Depends(get_current_user),
    job_repo=Depends(get_job_repo),
    field_repo=Depends(get_field_result_repo),
):
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    field_rows = await field_repo.list(job_id)

    return {
        "job": {
            "id": str(getattr(job, "job_id", None) or getattr(job, "id", None) or job_id),
            "status": job.status,
            "submitted_by": job.submitted_by,
            "submitted_at": job.submitted_at.isoformat() if hasattr(job, "submitted_at") and job.submitted_at else None,
            "completed_at": job.completed_at.isoformat() if getattr(job, "completed_at", None) else None,
            "lot_number": getattr(job, "lot_number", None),
            "po_number": getattr(job, "po_number", None),
        },
        "field_results": [_to_dict(r) for r in field_rows],
    }


# ---------------------------------------------------------------------------
# GET /api/verifications/{job_id}/report.pdf  (P3.C.3)
# ---------------------------------------------------------------------------
#
# Streams a fully-rendered, self-contained PDF report for the job. The
# writer pulls the original PO and COC blobs, builds the summary +
# per-field detail pages, and appends annotated source views. Source
# bytes are never modified (ADR-007); the writer opens copies.


def _row_to_field_result(row) -> FieldResult:
    """Defensively cast a FieldResultRow OR Pydantic FieldResult into a
    FieldResult.

    The production repo returns ORM rows whose `status` / `comparison_type`
    are plain strings; the fake returns Pydantic objects where they're
    enums. ``_to_dict`` (above) handles the same fork — same trick here.
    """
    if isinstance(row, FieldResult):
        return row
    raw_status = row.status.value if hasattr(row.status, "value") else row.status
    raw_ctype = row.comparison_type
    raw_ctype = raw_ctype.value if hasattr(raw_ctype, "value") else raw_ctype
    return FieldResult(
        field_name=row.field_name,
        status=FieldStatus(raw_status),
        comparison_type=ComparisonType(raw_ctype),
        explanation=row.explanation or "",
        low_confidence_flag=bool(row.low_confidence_flag),
    )


@router.get("/{job_id}/report.pdf")
async def get_verification_report(
    job_id: UUID,
    _: str = Depends(get_current_user),
    job_repo=Depends(get_job_repo),
    field_repo=Depends(get_field_result_repo),
    run_repo=Depends(get_run_repo),
    blob=Depends(get_blob_store),
    report_writer=Depends(get_report_writer),
):
    """Streams a downloadable PDF verification report.

    FR-19: auditor-friendly artifact. Includes a summary cover, per-field
    PASS/FAIL detail, and annotated PO + COC source pages.
    """
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    run = await run_repo.get_for_job(job_id)
    if not run:
        raise HTTPException(
            404,
            "No extraction run for this job — cannot build report",
        )

    # Rebuild the in-memory shapes from persisted data.
    extraction = CrossDocumentExtraction.model_validate(run.parsed_response)
    field_rows = await field_repo.list(job_id)
    field_results = [_row_to_field_result(r) for r in field_rows]

    fields_passed = sum(1 for fr in field_results if fr.status == FieldStatus.PASS)
    fields_failed = sum(1 for fr in field_results if fr.status == FieldStatus.FAIL)
    low_conf = sum(1 for fr in field_results if fr.low_confidence_flag)
    overall = FieldStatus.FAIL if fields_failed > 0 else FieldStatus.PASS

    validation_report = ValidationReport(
        job_id=str(job_id),
        overall_status=overall,
        field_results=field_results,
        fields_checked=len(field_results),
        fields_passed=fields_passed,
        fields_failed=fields_failed,
        fields_with_low_confidence=low_conf,
        # Use the job's completed_at if present; otherwise "now" — the
        # report just needs a sane wall-clock for the cover page.
        validated_at=(
            getattr(job, "completed_at", None) or datetime.now(timezone.utc)
        ),
    )

    po_bytes = await blob.download(job.po_blob_url)
    coc_bytes = await blob.download(job.coc_blob_url)

    pdf_bytes = await report_writer.build_report(
        job=job,
        validation_report=validation_report,
        extraction=extraction,
        po_pdf_bytes=po_bytes,
        coc_pdf_bytes=coc_bytes,
        run=run,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="verification-{job_id}.pdf"'
            ),
        },
    )
