"""In-memory fake INotificationService for unit tests.

Per docs/08 §11.1 — assert on *what would have been sent* without mocking
SMTP or Graph. Use this whenever tests need to verify notification routing.
"""
from __future__ import annotations

from typing import Any, Optional

from app.services.notifications import FailedFieldInfo, INotificationService


class FakeNotificationService(INotificationService):
    """Captures every send_* call into a list for later assertion."""

    def __init__(self) -> None:
        self.failure_alerts: list[dict[str, Any]] = []
        self.override_alerts: list[dict[str, Any]] = []

    async def send_failure_alert(
        self,
        *,
        job_id: str,
        lot_number: str,
        product_code: Optional[str] = None,
        submitted_by: Optional[str] = None,
        failed_fields: list[FailedFieldInfo],
    ) -> None:
        self.failure_alerts.append(
            {
                "job_id": job_id,
                "lot_number": lot_number,
                "product_code": product_code,
                "submitted_by": submitted_by,
                "failed_fields": list(failed_fields),
            }
        )

    async def send_override_alert(
        self,
        *,
        job_id: str,
        lot_number: str,
        field_name: str,
        reviewer: str,
        original_status: str,
        action: str,
        po_value: Optional[str] = None,
        coc_value: Optional[str] = None,
        notes: str,
    ) -> None:
        self.override_alerts.append(
            {
                "job_id": job_id,
                "lot_number": lot_number,
                "field_name": field_name,
                "reviewer": reviewer,
                "original_status": original_status,
                "action": action,
                "po_value": po_value,
                "coc_value": coc_value,
                "notes": notes,
            }
        )
