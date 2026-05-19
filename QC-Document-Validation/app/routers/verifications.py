"""GET /api/verifications/{job_id} — retrieve job status + field results.

Also GET /api/jobs?status=FAILED — list jobs needing review.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_field_result_repo, get_job_repo
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/verifications", tags=["verifications"])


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

    # NOTE: list method on FieldResultRepo isn't implemented yet (P1 was
    # minimal). The orchestrator persists results; the V1 API can hydrate
    # them lazily once the list method lands. For now, return job-level
    # data so the API contract is stable.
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
        # Field results placeholder — flesh out when ListFieldResultsRepo lands.
        "field_results": [],
    }
