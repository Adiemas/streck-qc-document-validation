"""Job-scoped endpoints for the reviewer queue.

- ``GET /api/jobs`` (P2.E.2): paginated review-queue listing, optionally
  filtered by status.

Thin HTTP <-> service translator. Heavy lifting lives in
``JobRepo.list``.
"""
from __future__ import annotations

from uuid import UUID  # noqa: F401  (kept for future endpoints in this router)

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_job_repo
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
