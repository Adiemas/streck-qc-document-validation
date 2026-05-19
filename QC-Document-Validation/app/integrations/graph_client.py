"""Microsoft Graph SDK wrapper — single chokepoint for all Graph API calls.

Currently used only by ``OutlookGraphNotificationService`` (V2 Outlook email
sending). Concentrating it here keeps the rest of the codebase ignorant of
``msgraph`` and ``azure.identity`` — same pattern as ``AnthropicClient``.

The Graph SDK is async-native (it uses ``httpx`` under the hood via Kiota),
so unlike the Anthropic SDK there is no need to wrap calls in
``asyncio.to_thread``.

Why this is a single chokepoint
-------------------------------
- Retries (429 / 5xx → tenacity exponential backoff, capped at 3)
- Telemetry (structured logging of every send attempt + outcome)
- Auth strategy selection (ClientSecretCredential vs ManagedIdentityCredential)
- SDK version swap (only this file imports ``msgraph``)

Imports of ``msgraph`` / ``azure.identity.aio`` are deferred to
``__init__`` so that ``app.services.notifications`` can be imported (and
its unit tests can run) without ``msgraph-sdk`` being installed in the
local environment. Production environments where notifications are
enabled must of course have the package installed — the import error
surfaces immediately at app startup, not silently mid-flight.
"""
from __future__ import annotations

import logging
from typing import Any

import structlog
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

log = structlog.get_logger()
_stdlib_log = logging.getLogger(__name__)


def _is_transient_graph_error(exc: BaseException) -> bool:
    """Retry on Graph 429 (throttling) and 5xx (transient server) responses.

    Per docs/08 §12.3 we mirror the AnthropicClient retry contract.
    The Graph SDK surfaces all 4xx/5xx as ``kiota_abstractions.api_error.APIError``
    with a ``response_status_code`` int attribute.
    """
    status = getattr(exc, "response_status_code", None)
    if status is None:
        return False
    return status == 429 or 500 <= status < 600


class GraphMailClient:
    """Thin async wrapper around the Microsoft Graph ``/users/{id}/sendMail`` endpoint.

    Usage
    -----
    >>> client = GraphMailClient(
    ...     tenant_id="...", client_id="...", client_secret="...",
    ...     sender_address="qc-notifications@streck.com",
    ... )
    >>> await client.send_mail(
    ...     recipients=["qc-team@streck.com"],
    ...     subject="[Streck QC] Verification FAILED — Lot #12345",
    ...     body="...",
    ... )

    If ``client_secret`` is empty/None, the client falls back to
    ``ManagedIdentityCredential`` — appropriate when the app runs inside Azure
    with a system- or user-assigned managed identity (preferred over secrets
    in production per docs/08 §8.1).
    """

    GRAPH_SCOPES: list[str] = ["https://graph.microsoft.com/.default"]

    def __init__(
        self,
        *,
        tenant_id: str,
        client_id: str,
        client_secret: str | None,
        sender_address: str,
    ) -> None:
        # Lazy-import the Graph + identity packages: keeps the module
        # importable in test envs without ``msgraph-sdk`` installed.
        from azure.identity.aio import (
            ClientSecretCredential,
            ManagedIdentityCredential,
        )
        from msgraph import GraphServiceClient

        if client_secret:
            credential: Any = ClientSecretCredential(
                tenant_id=tenant_id,
                client_id=client_id,
                client_secret=client_secret,
            )
        else:
            credential = ManagedIdentityCredential()

        self._graph = GraphServiceClient(
            credentials=credential,
            scopes=self.GRAPH_SCOPES,
        )
        self._sender = sender_address

    # ------------------------------------------------------------------ #
    # Send
    # ------------------------------------------------------------------ #

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception(_is_transient_graph_error),
        before_sleep=before_sleep_log(_stdlib_log, logging.WARNING),
        reraise=True,
    )
    async def send_mail(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
    ) -> None:
        """POST /users/{sender}/sendMail with a plain-text body.

        Parameters
        ----------
        recipients
            One or more SMTP addresses (TO field).
        subject
            Email subject line.
        body
            Plain-text body. HTML bodies are explicitly out of scope per
            docs/08 §13 ("Things to NOT Do").

        Raises
        ------
        APIError
            Any non-transient 4xx response from Graph (e.g. 403 Forbidden if
            ``Mail.Send`` is not consented) — these surface to the caller.
            Transient 429 / 5xx are retried (up to 3 attempts) inside this
            method before re-raising.
        """
        # Lazy-import per-call: keeps the module importable when ``msgraph-sdk``
        # is missing. The cost (a dict lookup) is negligible relative to the
        # network round-trip.
        from msgraph.generated.models.body_type import BodyType
        from msgraph.generated.models.email_address import EmailAddress
        from msgraph.generated.models.item_body import ItemBody
        from msgraph.generated.models.message import Message
        from msgraph.generated.models.recipient import Recipient
        from msgraph.generated.users.item.send_mail.send_mail_post_request_body import (
            SendMailPostRequestBody,
        )

        message = Message(
            subject=subject,
            body=ItemBody(content_type=BodyType.Text, content=body),
            to_recipients=[
                Recipient(email_address=EmailAddress(address=r)) for r in recipients
            ],
        )
        request_body = SendMailPostRequestBody(
            message=message,
            save_to_sent_items=True,
        )

        log.info(
            "graph_send_mail_attempt",
            sender=self._sender,
            recipient_count=len(recipients),
            subject=subject,
        )
        try:
            await self._graph.users.by_user_id(self._sender).send_mail.post(request_body)
        except Exception as exc:
            log.warning(
                "graph_send_mail_failed",
                sender=self._sender,
                subject=subject,
                error=str(exc),
                status=getattr(exc, "response_status_code", None),
            )
            raise
        log.info(
            "graph_send_mail_succeeded",
            sender=self._sender,
            recipient_count=len(recipients),
            subject=subject,
        )
