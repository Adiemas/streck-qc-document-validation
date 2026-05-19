"""PATCH /api/field_results/{result_id} — record a reviewer override.

Looks up the Discrepancy linked to the FieldResult row, records the
resolution action in the discrepancies table, appends an audit event,
and fires the override notification (docs/08 §5).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.dependencies import (
    get_audit_service,
    get_discrepancy_repo,
    get_job_repo,
    get_notification_service,
)
from app.middleware.auth import get_current_user
from app.models.enums import ResolutionAction

router = APIRouter(prefix="/api/field_results", tags=["field_results"])


class OverrideRequest(BaseModel):
    action: ResolutionAction
    notes: str


@router.patch("/{result_id}")
async def override_field_result(
    result_id: UUID,
    body: OverrideRequest,
    current_user: str = Depends(get_current_user),
    audit=Depends(get_audit_service),
    notifications=Depends(get_notification_service),
    disc_repo=Depends(get_discrepancy_repo),
    job_repo=Depends(get_job_repo),
):
    """Record a reviewer's action on a failed field.

    Resolves the underlying Discrepancy via (job_id, field_name) join,
    persists the resolution, audits the override, and notifies the QC
    distribution list per docs/08 §5.
    """
    if not body.notes.strip():
        raise HTTPException(422, "notes are required")

    disc = await disc_repo.get_by_field_result(result_id)
    if disc is None:
        raise HTTPException(404, "No failed field found for that result_id")

    job = await job_repo.get(disc.job_id)

    await disc_repo.set_resolution(
        disc.discrepancy_id,
        action=body.action.value,
        notes=body.notes,
        resolved_by=current_user,
    )

    await audit.record(
        job_id=disc.job_id,
        actor=current_user,
        action=f"OVERRIDE_{body.action.value}",
        payload={
            "result_id": str(result_id),
            "discrepancy_id": str(disc.discrepancy_id),
            "field_name": disc.field_name,
            "notes": body.notes,
        },
    )

    await notifications.send_override_alert(
        job_id=str(disc.job_id),
        lot_number=(getattr(job, "lot_number", None) if job is not None else None) or "(unknown)",
        field_name=disc.field_name,
        reviewer=current_user,
        original_status="FAIL",
        action=body.action.value,
        po_value=disc.po_value,
        coc_value=disc.coc_value,
        notes=body.notes,
    )

    return {
        "result_id": str(result_id),
        "discrepancy_id": str(disc.discrepancy_id),
        "job_id": str(disc.job_id),
        "status": "RESOLVED",
        "resolution_action": body.action.value,
        "resolved_by": current_user,
    }
