"""Unit tests for V2 ``OutlookGraphNotificationService``.

These tests do NOT require ``msgraph-sdk`` to be installed: the service is
exercised against a hand-rolled fake of :class:`GraphMailClient` that
captures the ``send_mail`` call shape. See ``tests/contract/`` for the
real-SDK cassette tests (deferred until M365 admin provisions Mail.Send —
docs/10 §4.1, ROADMAP P3.A.5).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from app.services.notifications import (
    FailedFieldInfo,
    OutlookGraphNotificationService,
)


# ============================================================
# Fake GraphMailClient — captures send_mail args
# ============================================================


@dataclass
class FakeGraphMailClient:
    """Minimal ducktype-compatible stand-in for GraphMailClient.

    Exposes the single method the service uses: ``send_mail(**kwargs)``. We
    don't inherit from a Protocol because GraphMailClient is a concrete class
    whose constructor would pull msgraph at import — kept independent here.
    """

    calls: list[dict[str, Any]] = field(default_factory=list)
    raise_on_send: BaseException | None = None

    async def send_mail(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
    ) -> None:
        self.calls.append({"recipients": recipients, "subject": subject, "body": body})
        if self.raise_on_send is not None:
            raise self.raise_on_send


def _make_service(
    *,
    graph: FakeGraphMailClient | None = None,
    recipients: list[str] | None = None,
    app_base_url: str = "https://streck-qc.example.com",
) -> tuple[OutlookGraphNotificationService, FakeGraphMailClient]:
    fake = graph or FakeGraphMailClient()
    svc = OutlookGraphNotificationService(
        graph_client=fake,  # type: ignore[arg-type]
        recipients=recipients or ["qc-team@streck.com"],
        app_base_url=app_base_url,
    )
    return svc, fake


# ============================================================
# Body templates — pure, deterministic
# ============================================================


def test_outlook_graph_failure_body_renders_expected_format():
    """Failure body contains the docs/08 §4.2 anchors so reviewers can scan it."""
    svc, _ = _make_service()
    body = svc._build_failure_body(
        job_id="abc-123",
        lot_number="12345-A",
        product_code="ABC-100",
        submitted_by="qa@streck.com",
        failed_fields=[
            FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25"),
            FailedFieldInfo("lot_number", "12345-A", "12345-B"),
        ],
    )
    assert "verification job has failed" in body
    assert "abc-123" in body  # job id
    assert "12345-A" in body  # lot
    assert "ABC-100" in body  # product
    assert "qa@streck.com" in body  # submitted_by
    assert "Failed fields (2):" in body
    assert "expiration_date" in body
    assert "lot_number" in body
    assert "2027-03-15" in body
    assert "2027-03-25" in body
    assert "https://streck-qc.example.com/jobs/abc-123" in body
    assert "— Streck QC Verifier (automated)" in body


def test_outlook_graph_failure_body_handles_missing_optional_fields():
    """Missing product_code / submitted_by should render '(unknown)', not None."""
    svc, _ = _make_service()
    body = svc._build_failure_body(
        job_id="abc",
        lot_number="LOT",
        product_code=None,
        submitted_by=None,
        failed_fields=[FailedFieldInfo("f", "a", "b")],
    )
    # Show the placeholder, not bare ``None``
    assert "(unknown)" in body
    assert "None" not in body.replace("'None'", "")  # repr(None) might still appear for values


def test_outlook_graph_failure_body_is_deterministic():
    """Same inputs -> same output. Required for caching, replay, and tests."""
    svc, _ = _make_service()
    args = dict(
        job_id="abc-123",
        lot_number="12345-A",
        product_code="ABC-100",
        submitted_by="qa@streck.com",
        failed_fields=[FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25")],
    )
    body_a = svc._build_failure_body(**args)
    body_b = svc._build_failure_body(**args)
    assert body_a == body_b


def test_outlook_graph_override_body_renders_expected_format():
    """Override body contains the docs/08 §5.2 anchors."""
    svc, _ = _make_service()
    body = svc._build_override_body(
        job_id="abc-123",
        lot_number="12345-A",
        field_name="expiration_date",
        reviewer="mreeves@streck.com",
        original_status="FAIL",
        action="FALSE_POSITIVE",
        po_value="2027-03-15",
        coc_value="2027-03-25",
        notes="COC template strips suffix; not a real mismatch",
    )
    assert "QC reviewer has overridden" in body
    assert "abc-123" in body
    assert "12345-A" in body
    assert "expiration_date" in body
    assert "mreeves@streck.com" in body
    assert "FALSE_POSITIVE" in body
    assert "FAIL" in body  # original_status
    assert "COC template strips suffix" in body  # reviewer notes
    assert "https://streck-qc.example.com/jobs/abc-123/audit" in body


def test_outlook_graph_app_base_url_trailing_slash_is_stripped():
    """Construction with a trailing slash should produce clean URLs, not //jobs."""
    svc, _ = _make_service(app_base_url="https://streck-qc.example.com/")
    body = svc._build_failure_body(
        job_id="abc",
        lot_number="LOT",
        product_code=None,
        submitted_by=None,
        failed_fields=[FailedFieldInfo("f", "a", "b")],
    )
    assert "https://streck-qc.example.com/jobs/abc" in body
    assert "https://streck-qc.example.com//jobs" not in body


# ============================================================
# Send delegation — service calls GraphMailClient.send_mail
# ============================================================


@pytest.mark.asyncio
async def test_outlook_graph_send_failure_alert_calls_graph_send_mail():
    """The service must delegate to GraphMailClient.send_mail exactly once."""
    svc, fake = _make_service(recipients=["qc-team@streck.com", "qa-lead@streck.com"])
    await svc.send_failure_alert(
        job_id="abc-123",
        lot_number="12345-A",
        product_code="ABC-100",
        submitted_by="qa@streck.com",
        failed_fields=[FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25")],
    )
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["recipients"] == ["qc-team@streck.com", "qa-lead@streck.com"]
    assert call["subject"] == "[Streck QC] Verification FAILED — Lot #12345-A"
    assert "verification job has failed" in call["body"]
    assert "12345-A" in call["body"]


@pytest.mark.asyncio
async def test_outlook_graph_send_override_alert_calls_graph_send_mail():
    """Override path delegates with the correct subject + body."""
    svc, fake = _make_service()
    await svc.send_override_alert(
        job_id="abc-123",
        lot_number="12345-A",
        field_name="expiration_date",
        reviewer="mreeves@streck.com",
        original_status="FAIL",
        action="FALSE_POSITIVE",
        po_value="2027-03-15",
        coc_value="2027-03-25",
        notes="extraction misread a smudge",
    )
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["subject"] == "[Streck QC] Override recorded — Lot #12345-A"
    assert "FALSE_POSITIVE" in call["body"]
    assert "mreeves@streck.com" in call["body"]


@pytest.mark.asyncio
async def test_outlook_graph_propagates_send_failures():
    """If Graph fails, the service re-raises so the caller can log + continue.

    Per docs/08 §12.1, notification failures must not roll back the job —
    that's the *caller's* responsibility (try/except around the send call
    in ``extraction.py``). The service itself does not swallow.
    """
    boom = RuntimeError("graph send failed")
    fake = FakeGraphMailClient(raise_on_send=boom)
    svc, _ = _make_service(graph=fake)
    with pytest.raises(RuntimeError, match="graph send failed"):
        await svc.send_failure_alert(
            job_id="abc",
            lot_number="LOT",
            product_code=None,
            submitted_by=None,
            failed_fields=[FailedFieldInfo("f", "a", "b")],
        )


# ============================================================
# build_notification_service factory — wires impl based on config
# ============================================================


@dataclass
class _SettingsStub:
    """Tiny stand-in for ``Settings``: only the attributes the factory reads."""

    notifications_enabled: bool = False
    notifications_sender: str = ""
    notifications_recipients: list[str] = field(default_factory=list)
    azure_ad_tenant_id: str = ""
    azure_ad_client_id: str = ""
    azure_ad_client_secret: str = ""
    app_base_url: str = "http://localhost:8000"


def test_build_notification_service_returns_stub_when_disabled():
    """V1 default: factory returns the stub. App boots without Azure AD."""
    from app.services.notifications import (
        StubNotificationService,
        build_notification_service,
    )

    svc = build_notification_service(_SettingsStub(notifications_enabled=False))
    assert isinstance(svc, StubNotificationService)


def test_build_notification_service_returns_graph_when_enabled(monkeypatch):
    """V2: flag flip + creds returns OutlookGraphNotificationService.

    Substitute a fake GraphMailClient via monkeypatch so the test doesn't
    require ``msgraph-sdk`` to be installed locally — same lazy-import
    technique the factory itself uses to keep production stub-mode cheap.
    """
    from app.services import notifications as notifications_module
    from app.services.notifications import (
        OutlookGraphNotificationService,
        build_notification_service,
    )

    captured: dict[str, Any] = {}

    class _StubGraphClient:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        async def send_mail(self, **kwargs: Any) -> None:  # pragma: no cover
            raise AssertionError("factory test must not actually send")

    # The factory imports GraphMailClient lazily from
    # ``app.integrations.graph_client``. Patch *that* symbol's source so the
    # lazy import inside the factory resolves to the stub.
    import sys
    import types

    fake_module = types.ModuleType("app.integrations.graph_client")
    fake_module.GraphMailClient = _StubGraphClient  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.integrations.graph_client", fake_module)

    settings_stub = _SettingsStub(
        notifications_enabled=True,
        notifications_sender="qc-notifications@streck.com",
        notifications_recipients=["qc-team@streck.com"],
        azure_ad_tenant_id="tid",
        azure_ad_client_id="cid",
        azure_ad_client_secret="secret",
        app_base_url="https://streck-qc.example.com",
    )
    svc = build_notification_service(settings_stub)

    assert isinstance(svc, OutlookGraphNotificationService)
    assert captured == {
        "tenant_id": "tid",
        "client_id": "cid",
        "client_secret": "secret",
        "sender_address": "qc-notifications@streck.com",
    }
    # Verify the service also received the right recipients + base URL.
    # Access via the private attribute is acceptable for a unit test on a
    # value-object-shaped service.
    assert svc._recipients == ["qc-team@streck.com"]
    assert svc._app_url == "https://streck-qc.example.com"

    # Re-assert that notifications_module is the same canonical module we
    # imported from — guards against accidental shadowing in the future.
    assert notifications_module.build_notification_service is build_notification_service


def test_build_notification_service_treats_empty_secret_as_managed_identity(monkeypatch):
    """Empty client_secret should be passed as None so the chokepoint falls
    back to ManagedIdentityCredential (docs/08 §8.2)."""
    from app.services.notifications import build_notification_service

    captured: dict[str, Any] = {}

    class _StubGraphClient:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    import sys
    import types

    fake_module = types.ModuleType("app.integrations.graph_client")
    fake_module.GraphMailClient = _StubGraphClient  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.integrations.graph_client", fake_module)

    settings_stub = _SettingsStub(
        notifications_enabled=True,
        notifications_sender="x@streck.com",
        notifications_recipients=["qc@streck.com"],
        azure_ad_tenant_id="tid",
        azure_ad_client_id="cid",
        azure_ad_client_secret="",  # empty → None → managed identity branch
        app_base_url="http://localhost:8000",
    )
    build_notification_service(settings_stub)
    assert captured["client_secret"] is None
