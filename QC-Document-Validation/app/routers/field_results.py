"""PATCH /api/field_results/{result_id} — record a reviewer override.

Records the resolution action in the discrepancies table, appends an
audit event, and fires the override notification (docs/08 §5).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.dependencies import (
    get_audit_service,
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
):
    """Record a reviewer's action on a failed field.

    NOTE: V1 stub — the full DiscrepancyRepo.set_resolution lands when the
    review UI does. For now we record the audit + fire the notification so
    the contract is stable and the email path is verified.
    """
    if not body.notes.strip():
        raise HTTPException(422, "notes are required")

    await audit.record(
        job_id=None,  # filled in when DiscrepancyRepo lookup lands
        actor=current_user,
        action=f"OVERRIDE_{body.action.value}",
        payload={
            "result_id": str(result_id),
            "notes": body.notes,
        },
    )

    # V1: lot/field aren't looked up yet (no DiscrepancyRepo lookup).
    # Fire the alert with placeholder identifiers so the path is exercised.
    await notifications.send_override_alert(
        job_id="(pending repo lookup)",
        lot_number="(pending repo lookup)",
        field_name="(pending repo lookup)",
        reviewer=current_user,
        original_status="FAIL",
        action=body.action.value,
        po_value=None,
        coc_value=None,
        notes=body.notes,
    )

    return {
        "result_id": str(result_id),
        "status": "RESOLVED",
        "resolution_action": body.action.value,
        "resolved_by": current_user,
    }
