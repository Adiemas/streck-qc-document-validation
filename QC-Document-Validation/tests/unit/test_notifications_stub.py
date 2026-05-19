"""Stub + fake notification service tests."""
from __future__ import annotations

import pytest

from app.services.notifications import FailedFieldInfo, StubNotificationService
from tests.fakes.notification_service import FakeNotificationService


@pytest.mark.asyncio
async def test_stub_failure_alert_does_not_raise():
    """V1 stub logs only — no exception, no side effects beyond logging."""
    svc = StubNotificationService()
    await svc.send_failure_alert(
        job_id="abc-123",
        lot_number="12345-A",
        product_code="ABC-100",
        submitted_by="qa@streck.com",
        failed_fields=[
            FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25"),
        ],
    )


@pytest.mark.asyncio
async def test_stub_override_alert_does_not_raise():
    svc = StubNotificationService()
    await svc.send_override_alert(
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


@pytest.mark.asyncio
async def test_fake_captures_failure_alert_calls():
    """Test fakes record what *would have been sent* for assertion."""
    fake = FakeNotificationService()
    await fake.send_failure_alert(
        job_id="abc-123",
        lot_number="12345-A",
        product_code="ABC-100",
        submitted_by="qa@streck.com",
        failed_fields=[
            FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25"),
            FailedFieldInfo("lot_number", "12345-A", "12345-B"),
        ],
    )
    assert len(fake.failure_alerts) == 1
    assert fake.failure_alerts[0]["job_id"] == "abc-123"
    assert fake.failure_alerts[0]["lot_number"] == "12345-A"
    assert len(fake.failure_alerts[0]["failed_fields"]) == 2
    assert fake.failure_alerts[0]["failed_fields"][0].field_name == "expiration_date"
    assert fake.override_alerts == []


@pytest.mark.asyncio
async def test_fake_captures_override_alert_calls():
    fake = FakeNotificationService()
    await fake.send_override_alert(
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
    assert len(fake.override_alerts) == 1
    assert fake.override_alerts[0]["action"] == "FALSE_POSITIVE"
    assert fake.failure_alerts == []
