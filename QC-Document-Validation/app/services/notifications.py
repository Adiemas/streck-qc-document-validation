"""Notification service interface + V1 stub.

Two triggers (docs/08 §1):
  - Verification FAILED (one or more fields FAILed validation)
  - Failure OVERRIDDEN (reviewer recorded a resolution on a failed field)

V1 binds StubNotificationService — logs intent, sends nothing — so the app
ships before M365 admin provisions `Mail.Send`. V2 swaps in
OutlookGraphNotificationService via DI (config flag flip).

Channel: Outlook email via Microsoft Graph. No Slack, no Teams (ADR-010).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import structlog

log = structlog.get_logger()


# ============================================================
# DTOs
# ============================================================


@dataclass(frozen=True)
class FailedFieldInfo:
    """One failed field, ready to render into an email body."""

    field_name: str
    po_value: Optional[str]
    coc_value: Optional[str]


# ============================================================
# Contract
# ============================================================


class INotificationService(ABC):
    """Notification contract. Both V1 stub and V2 Graph impl satisfy this."""

    @abstractmethod
    async def send_failure_alert(
        self,
        *,
        job_id: str,
        lot_number: str,
        product_code: Optional[str] = None,
        submitted_by: Optional[str] = None,
        failed_fields: list[FailedFieldInfo],
    ) -> None:
        """Fired when a verification job moves to FAILED."""

    @abstractmethod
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
        """Fired when a reviewer resolves a previously failed field."""


# ============================================================
# V1 stub
# ============================================================


class StubNotificationService(INotificationService):
    """V1: logs the intent, sends nothing.

    Searching production logs for `notification.would_send_*` events yields
    the exact set of emails the V2 impl will start sending the day it's
    wired (docs/08 §7.3 — built-in smoke test of routing logic).
    """

    async def send_failure_alert(
        self,
        *,
        job_id: str,
        lot_number: str,
        product_code: Optional[str] = None,
        submitted_by: Optional[str] = None,
        failed_fields: list[FailedFieldInfo],
    ) -> None:
        log.info(
            "notification.would_send_failure_alert",
            job_id=job_id,
            lot_number=lot_number,
            product_code=product_code,
            submitted_by=submitted_by,
            failed_field_count=len(failed_fields),
            failed_field_names=[f.field_name for f in failed_fields],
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
        log.info(
            "notification.would_send_override_alert",
            job_id=job_id,
            lot_number=lot_number,
            field=field_name,
            reviewer=reviewer,
            original_status=original_status,
            action=action,
            notes_length=len(notes),
        )
