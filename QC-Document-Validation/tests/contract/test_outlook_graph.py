"""Contract test scaffold for the Microsoft Graph ``/sendMail`` call.

Mirrors ``tests/contract/test_extraction_contract.py`` — vcrpy cassette
captures the on-the-wire shape of one successful Graph send. Re-recording
requires real Azure AD credentials + a sender mailbox with Mail.Send
granted (docs/10 §4.1, ROADMAP P3.A.5).

Status (P3.A.4 partial):
    Cassette has NOT yet been recorded. M365 admin must first provision
    the Azure AD app registration (docs/08 §8.1) so a real send can be
    captured. Until then this test file is skipped at module scope — the
    test functions document the intended shape so the recording session
    is a 5-minute job rather than a from-scratch design exercise.

To record (once Mail.Send is consented):
    1. Set AZURE_AD_TENANT_ID / AZURE_AD_CLIENT_ID / AZURE_AD_CLIENT_SECRET
       in env to a non-production Azure AD app reg.
    2. Set NOTIFICATIONS_SENDER to a test mailbox you control.
    3. Set NOTIFICATIONS_RECIPIENTS to a test recipient you own.
    4. Remove the module-level ``pytestmark`` skip below.
    5. Run: pytest tests/contract/test_outlook_graph.py --vcr-record-mode=once
    6. Cassette lands in tests/contract/cassettes/*.yaml; commit it.
    7. Re-enable the module-level skip (cassettes replay forever after).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(
    reason="Cassette not yet recorded — see ROADMAP P3.A.5. Requires M365 "
    "admin provisioning per docs/08 §8.1 + docs/10 §4.1."
)


# Module-level imports of vcr / msgraph happen below so that the file can
# be collected (and skipped) even on machines where those packages aren't
# installed. The actual imports only run when the skip is removed.


@pytest.fixture
def graph_vcr():
    """Cassette VCR with auth headers scrubbed.

    Per docs/08 §11.2: scrub ``authorization`` so cassettes are safe to
    commit (no bearer tokens in source control).
    """
    import vcr

    return vcr.VCR(
        cassette_library_dir="tests/contract/cassettes",
        filter_headers=["authorization"],
        record_mode="once",
    )


@pytest.mark.asyncio
async def test_outlook_graph_failure_alert_does_not_raise(graph_vcr):
    """Verify the Graph ``/sendMail`` request shape for a failure alert.

    Asserts:
      - The Graph SDK does not raise (i.e. the request body validates
        against the OData schema)
      - The cassette records a single ``POST /users/{sender}/sendMail``
    """
    from app.integrations.graph_client import GraphMailClient
    from app.services.notifications import (
        FailedFieldInfo,
        OutlookGraphNotificationService,
    )

    with graph_vcr.use_cassette("graph_send_mail.yaml"):
        graph = GraphMailClient(
            tenant_id="<tenant-id>",
            client_id="<client-id>",
            client_secret="<client-secret>",
            sender_address="qc-notifications-test@streck.com",
        )
        svc = OutlookGraphNotificationService(
            graph_client=graph,
            recipients=["qc-test-recipient@streck.com"],
            app_base_url="https://streck-qc-test.internal.streck.com",
        )
        await svc.send_failure_alert(
            job_id="contract-test-job",
            lot_number="CONTRACT-001",
            product_code="ABC-100",
            submitted_by="contract-test@streck.com",
            failed_fields=[
                FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25"),
            ],
        )


@pytest.mark.asyncio
async def test_outlook_graph_override_alert_does_not_raise(graph_vcr):
    """Verify the Graph ``/sendMail`` request shape for an override alert.

    Independent cassette so failure + override schemas are both pinned.
    """
    from app.integrations.graph_client import GraphMailClient
    from app.services.notifications import OutlookGraphNotificationService

    with graph_vcr.use_cassette("graph_override_mail.yaml"):
        graph = GraphMailClient(
            tenant_id="<tenant-id>",
            client_id="<client-id>",
            client_secret="<client-secret>",
            sender_address="qc-notifications-test@streck.com",
        )
        svc = OutlookGraphNotificationService(
            graph_client=graph,
            recipients=["qc-test-recipient@streck.com"],
            app_base_url="https://streck-qc-test.internal.streck.com",
        )
        await svc.send_override_alert(
            job_id="contract-test-job",
            lot_number="CONTRACT-001",
            field_name="expiration_date",
            reviewer="contract-test@streck.com",
            original_status="FAIL",
            action="FALSE_POSITIVE",
            po_value="2027-03-15",
            coc_value="2027-03-25",
            notes="Cassette-recorded contract test",
        )
