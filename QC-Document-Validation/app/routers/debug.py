"""Debug endpoints — non-production only.

Gated by `app.config.settings.environment != "production"` in main.py. These
endpoints dump full job state and re-run validation against stored raw
responses — gold for production debugging when something misbehaves
(docs/07 §9.2).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_job_repo, get_validation_engine

router = APIRouter(prefix="/debug", tags=["debug"])


@router.get("/jobs/{job_id}/trace")
async def trace_job(
    job_id: UUID,
    job_repo=Depends(get_job_repo),
):
    """Dump every intermediate state for one job. V1 returns what's available."""
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "job": {
            "id": str(job_id),
            "status": job.status,
            "submitted_by": job.submitted_by,
            "submitted_at": job.submitted_at.isoformat() if hasattr(job, "submitted_at") and job.submitted_at else None,
            "completed_at": job.completed_at.isoformat() if getattr(job, "completed_at", None) else None,
        },
        # raw_response, field_results, audit_log will populate as the
        # corresponding list-repo methods land. The endpoint shape is stable.
        "raw_response": None,
        "field_results": [],
        "audit_log": [],
    }


@router.post("/jobs/{job_id}/replay")
async def replay_job(
    job_id: UUID,
    job_repo=Depends(get_job_repo),
    validator=Depends(get_validation_engine),
):
    """Re-run validation with current rules against the stored raw_response.

    V1 stub — full implementation lands when ExtractionRunRepo.get_for_job
    lands. The endpoint shape and rule-loader integration are in place so
    callers can build against it now.
    """
    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "job_id": str(job_id),
        "replayed_with_engine_id": id(validator),
        "report": None,  # populates when ExtractionRunRepo lookup lands
        "note": "stub — full replay lands when ExtractionRunRepo.get_for_job is implemented",
    }
