"""Job-scoped endpoints for the reviewer queue.

- ``GET /api/jobs`` (P2.E.2): paginated review-queue listing, optionally
  filtered by status.
- ``POST /api/jobs/{job_id}/reissue`` (P2.E.4): mark every open
  discrepancy on a job ``REQUEST_REISSUE`` + audit the action.

Both routes are thin HTTP <-> service translators. Heavy lifting lives in
``JobRepo.list``, ``DiscrepancyRepo.list_open`` / ``set_resolution``, and
``AuditService.record``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.dependencies import (
    get_audit_service,
    get_discrepancy_repo,
    get_job_repo,
)
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


# ---------------------------------------------------------------------------
# GET /api/jobs  (P2.E.2)
# ---------------------------------------------------------------------------


def _to_summary(job) -> dict:
    """Shape a job row into the review-queue summary dict.

    Defensive across the two underlying repo types: the real
    ``JobRepo.list`` returns ``VerificationJobRow`` ORM instances whose
    ``status`` is a plain string; the fake returns ``_JobState``
    dataclasses where it's also a string. Use ``getattr`` + ``hasattr``
    to handle either an enum (``.value``) or a bare string, mirroring
    the ``_to_dict`` pattern in ``verifications.py``.
    """
    status = getattr(job, "status", None)
    if hasattr(status, "value"):
        status = status.value

    submitted_at = getattr(job, "submitted_at", None)
    completed_at = getattr(job, "completed_at", None)

    return {
        "job_id": str(
            getattr(job, "job_id", None) or getattr(job, "id", None)
        ),
        "status": status,
        "submitted_by": getattr(job, "submitted_by", None),
        "submitted_at": submitted_at.isoformat() if submitted_at else None,
        "completed_at": completed_at.isoformat() if completed_at else None,
        "lot_number": getattr(job, "lot_number", None),
        "po_number": getattr(job, "po_number", None),
    }


@router.get("")
async def list_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: str = Depends(get_current_user),
    job_repo=Depends(get_job_repo),
):
    """Paginated review-queue listing.

    Filters: ``status`` (optional, single value). Pagination: ``limit``
    (default 50, clamped 1..500 by Pydantic AND defensively by the
    repo), ``offset`` (default 0). Newest-first order is enforced by
    the repo so the UI doesn't have to re-sort.
    """
    rows = await job_repo.list(status=status, limit=limit, offset=offset)
    summaries = [_to_summary(r) for r in rows]
    return {
        "jobs": summaries,
        "limit": limit,
        "offset": offset,
        "count": len(summaries),
    }


# ---------------------------------------------------------------------------
# POST /api/jobs/{job_id}/reissue  (P2.E.4)
# ---------------------------------------------------------------------------


class ReissueRequest(BaseModel):
    """Body for the reissue endpoint.

    ``reason`` is mandatory free-text — it ends up in every discrepancy's
    ``resolution_notes`` AND in the audit event's payload so auditors can
    see why a reissue was requested without joining tables.
    """

    reason: str = Field(min_length=1)


@router.post("/{job_id}/reissue")
async def request_reissue(
    job_id: UUID,
    body: ReissueRequest,
    current_user: str = Depends(get_current_user),
    job_repo=Depends(get_job_repo),
    disc_repo=Depends(get_discrepancy_repo),
    audit=Depends(get_audit_service),
):
    """Mark every open discrepancy on the job ``REQUEST_REISSUE``.

    Bulk-resolves all open discrepancies in a single reviewer action.
    Zero-open is still a valid call: the audit event records the intent
    even when there's nothing to mark (e.g. a job that ended in PASS but
    the reviewer wants a fresh COC anyway).
    """
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(422, "reason is required")

    job = await job_repo.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")

    open_discrepancies = await disc_repo.list_open(job_id)
    for disc in open_discrepancies:
        await disc_repo.set_resolution(
            disc.discrepancy_id,
            action="REQUEST_REISSUE",
            notes=reason,
            resolved_by=current_user,
        )

    marked_count = len(open_discrepancies)
    recorded_at = datetime.now(timezone.utc)

    await audit.record(
        job_id=job_id,
        actor=current_user,
        action="REISSUE_REQUESTED",
        payload={
            "reason": reason,
            "discrepancy_count": marked_count,
        },
    )

    return {
        "job_id": str(job_id),
        "discrepancies_marked": marked_count,
        "reissue_recorded_at": recorded_at.isoformat(),
    }
