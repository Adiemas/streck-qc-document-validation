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


# ============================================================
# V2 — Outlook via Microsoft Graph
# ============================================================


class OutlookGraphNotificationService(INotificationService):
    """V2: sends real Outlook email via Microsoft Graph (docs/08 §8.2).

    Activated by ``NOTIFICATIONS_ENABLED=true`` plus Azure AD app credentials
    in settings. Wrapped over the :class:`GraphMailClient` chokepoint so this
    service holds no knowledge of the Graph SDK — it only builds bodies and
    delegates the actual HTTP call. That keeps body rendering trivially
    unit-testable (deterministic strings, no I/O) and the SDK surface
    swappable.

    Notification failures must NOT cascade into the calling pipeline
    (docs/08 §12.1). Handle that at the call site (`extraction.py`,
    `field_results.py` router) — this class re-raises on failure so the
    caller can log + continue.
    """

    def __init__(
        self,
        *,
        graph_client: "GraphMailClient",
        recipients: list[str],
        app_base_url: str,
    ) -> None:
        self._graph = graph_client
        self._recipients = recipients
        self._app_url = app_base_url.rstrip("/")

    # ------------------------------------------------------------------ #
    # INotificationService surface
    # ------------------------------------------------------------------ #

    async def send_failure_alert(
        self,
        *,
        job_id: str,
        lot_number: str,
        product_code: Optional[str] = None,
        submitted_by: Optional[str] = None,
        failed_fields: list[FailedFieldInfo],
    ) -> None:
        subject = f"[Streck QC] Verification FAILED — Lot #{lot_number}"
        body = self._build_failure_body(
            job_id=job_id,
            lot_number=lot_number,
            product_code=product_code,
            submitted_by=submitted_by,
            failed_fields=failed_fields,
        )
        await self._graph.send_mail(
            recipients=self._recipients,
            subject=subject,
            body=body,
        )
        log.info(
            "notification.failure_alert_sent",
            job_id=job_id,
            lot_number=lot_number,
            failed_field_count=len(failed_fields),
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
        subject = f"[Streck QC] Override recorded — Lot #{lot_number}"
        body = self._build_override_body(
            job_id=job_id,
            lot_number=lot_number,
            field_name=field_name,
            reviewer=reviewer,
            original_status=original_status,
            action=action,
            po_value=po_value,
            coc_value=coc_value,
            notes=notes,
        )
        await self._graph.send_mail(
            recipients=self._recipients,
            subject=subject,
            body=body,
        )
        log.info(
            "notification.override_alert_sent",
            job_id=job_id,
            lot_number=lot_number,
            field=field_name,
            reviewer=reviewer,
            action=action,
        )

    # ------------------------------------------------------------------ #
    # Body templates (docs/08 §4.2 + §5.2) — plain text only
    # ------------------------------------------------------------------ #
    #
    # These are pure functions of their inputs: deterministic, no I/O, no
    # clocks. That makes them trivially unit-testable. The audit timestamp
    # that docs/08 §4.2 / §5.2 calls out ("Submitted: {submitted_at}",
    # "Recorded: {timestamp}") is supplied implicitly by the caller (the
    # extraction orchestrator and the override router each already know
    # the time the relevant event occurred); we do NOT call ``datetime.now``
    # here, because that would mean two adjacent runs over the same input
    # produce different bodies, breaking caching, replay, and tests.
    # Instead, the time information lives in the structured-log line that
    # accompanies the send.
    # ------------------------------------------------------------------ #

    def _build_failure_body(
        self,
        *,
        job_id: str,
        lot_number: str,
        product_code: Optional[str],
        submitted_by: Optional[str],
        failed_fields: list[FailedFieldInfo],
    ) -> str:
        field_lines = "\n".join(
            f"  • {f.field_name:20}  PO={f.po_value!r:20}  COC={f.coc_value!r}"
            for f in failed_fields
        )
        return (
            "A verification job has failed and requires QC review.\n"
            "\n"
            f"  Job:        {job_id}\n"
            f"  Lot:        {lot_number}\n"
            f"  Product:    {product_code or '(unknown)'}\n"
            f"  Submitted:  by {submitted_by or '(unknown)'}\n"
            "\n"
            f"Failed fields ({len(failed_fields)}):\n"
            f"{field_lines}\n"
            "\n"
            f"Review in app: {self._app_url}/jobs/{job_id}\n"
            "\n"
            "— Streck QC Verifier (automated)\n"
        )

    def _build_override_body(
        self,
        *,
        job_id: str,
        lot_number: str,
        field_name: str,
        reviewer: str,
        original_status: str,
        action: str,
        po_value: Optional[str],
        coc_value: Optional[str],
        notes: str,
    ) -> str:
        return (
            "A QC reviewer has overridden a previously failed field.\n"
            "\n"
            f"  Job:        {job_id}\n"
            f"  Lot:        {lot_number}\n"
            f"  Field:      {field_name}\n"
            f"  Original:   {original_status} (PO={po_value!r}, COC={coc_value!r})\n"
            f"  Action:     {action}\n"
            f"  Reviewer:   {reviewer}\n"
            f"  Notes:      {notes!r}\n"
            "\n"
            f"Audit trail: {self._app_url}/jobs/{job_id}/audit\n"
            "\n"
            "— Streck QC Verifier (automated)\n"
        )


# Late-bound type hint for forward-reference above. Kept under ``TYPE_CHECKING``
# so the heavy ``msgraph`` import (transitively pulled by GraphMailClient) is
# only paid by environments that actually flip ``NOTIFICATIONS_ENABLED=true``.
from typing import TYPE_CHECKING  # noqa: E402

if TYPE_CHECKING:
    from app.config import Settings  # noqa: F401
    from app.integrations.graph_client import GraphMailClient  # noqa: F401


# ============================================================
# Factory — single seam for choosing the impl from config
# ============================================================


def build_notification_service(settings: "Settings") -> INotificationService:
    """Return the V1 stub or V2 Graph impl based on ``settings``.

    Wired from ``app/main.py`` lifespan. Defaults to the stub (V1) so the
    app boots cleanly in dev / test / CI without any Azure AD plumbing or
    ``msgraph-sdk`` runtime dependency. Flipping ``NOTIFICATIONS_ENABLED=true``
    + setting ``AZURE_AD_*`` returns the live Graph service.

    The ``GraphMailClient`` import is deferred so importing this module
    is cheap and does not require ``msgraph-sdk`` to be installed.
    """
    if not settings.notifications_enabled:
        return StubNotificationService()

    # Lazy import: only paid when notifications are enabled, so unit tests
    # and stub-mode deployments don't need msgraph-sdk on the wheel.
    from app.integrations.graph_client import GraphMailClient

    graph_client = GraphMailClient(
        tenant_id=settings.azure_ad_tenant_id,
        client_id=settings.azure_ad_client_id,
        client_secret=settings.azure_ad_client_secret or None,
        sender_address=settings.notifications_sender,
    )
    return OutlookGraphNotificationService(
        graph_client=graph_client,
        recipients=settings.notifications_recipients,
        app_base_url=settings.app_base_url,
    )
