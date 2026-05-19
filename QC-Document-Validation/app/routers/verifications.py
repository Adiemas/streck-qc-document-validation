"""GET /api/verifications/{job_id} — retrieve job status + field results.

Also GET /api/jobs?status=FAILED — list jobs needing review.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_field_result_repo, get_job_repo
from app.middleware.auth import get_current_user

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
