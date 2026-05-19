# 08 — Notifications (Outlook Email)
## Streck QC Document Verification System

> Purpose of this file: Define the notification surface for the system — when emails fire, what they contain, and how the implementation transitions from V1 (stubbed) to V2 (live Microsoft Graph). Future Claude sessions should treat the `INotificationService` interface as the canonical contract and propose changes here rather than elsewhere.

---

## 1. Scope

The system has **two notification triggers**. That's it. No others were approved.

| Trigger | Fires when | Sent to |
|---|---|---|
| **Verification failed** | A job moves to `FAILED` status (one or more fields failed validation) | QC team distribution list |
| **Failure overridden** | A reviewer marks a failed field as resolved (e.g. `FALSE_POSITIVE`, `COC_INCORRECT`, etc.) | QC team distribution list |

**Channel:** Outlook email via Microsoft Graph API.

**Explicitly out of scope:**
- Microsoft Teams messages
- Slack messages
- SMS / push notifications
- Azure DevOps work item creation
- PagerDuty / OpsGenie / on-call escalations

If a future session proposes a new notification channel or trigger, push back unless the user has explicitly approved it.

---

## 2. Why Microsoft Graph, Not SMTP

Streck runs on Microsoft 365. Three reasons to use Graph over a raw SMTP relay:

1. **Auth via Azure AD** — service principal with `Mail.Send` permission, no shared password.
2. **Auditable** — every send leaves a record in the sender's Sent Items folder.
3. **Encryption + policy** — respects org-wide mail policies (TLS, DLP, etc.) automatically.

SMTP would be marginally simpler to wire but would mean managing credentials outside Azure AD and bypassing M365's audit trail. Not worth the trade-off.

---

## 3. Two-Phase Rollout

```mermaid
flowchart LR
    V1[V1: Stub<br/>logs events only] --> Approval{M365 admin<br/>provisions Mail.Send?}
    Approval -->|Yes| V2[V2: OutlookGraphNotificationService<br/>actually sends email]
    Approval -->|Not yet| V1Persist[Keep V1 stub<br/>app still ships]
```

**V1 ships without M365 admin sign-off.** The stub logs every notification it would have sent. The app's main loop is unchanged; only the bound implementation of `INotificationService` differs.

**V2 wiring is a config flag flip.** Once Mail.Send is provisioned, the team sets `NOTIFICATIONS_ENABLED=true` in the deployment config and the DI container resolves `OutlookGraphNotificationService` instead of `StubNotificationService`.

---

## 4. Email Contents — Trigger A: Verification Failed

### 4.1 Subject

```
[Streck QC] Verification FAILED — Lot #{lot_number}
```

### 4.2 Body (plain text)

```
A verification job has failed and requires QC review.

  Job:        {job_id}
  Lot:        {lot_number}
  Product:    {product_code}
  Submitted:  {submitted_at} by {submitted_by}

Failed fields ({fail_count} of {total_count}):
  • expiration_date   PO=2027-03-15    COC=2027-03-25
  • lot_number        PO="12345-A"     COC="12345"
  • completion_date   PO=2026-05-15    COC=2026-05-14

Review in app: {app_url}/jobs/{job_id}

— Streck QC Verifier (automated)
```

### 4.3 Why this content

- **`Job` UUID** so reviewers can search the app
- **Lot + product** so reviewers know which physical product is affected
- **Submitted-by** so the original uploader knows their submission is being reviewed
- **Field list with raw values** so the reviewer can decide priority before opening the app
- **Direct link** to the job page in the app

Plain text intentionally — easier to forward, easier to quote, no rendering surprises across Outlook clients.

---

## 5. Email Contents — Trigger B: Failure Overridden

### 5.1 Subject

```
[Streck QC] Override recorded — Lot #{lot_number}
```

### 5.2 Body (plain text)

```
A QC reviewer has overridden a previously failed field.

  Job:        {job_id}
  Lot:        {lot_number}
  Field:      {field_name}
  Original:   FAIL  (PO={po_value}, COC={coc_value})
  Action:     {action}                    ← FALSE_POSITIVE, COC_INCORRECT, etc.
  Reviewer:   {reviewer_email}
  Notes:      "{reviewer_notes}"
  Recorded:   {timestamp}

Audit trail: {app_url}/jobs/{job_id}/audit

— Streck QC Verifier (automated)
```

### 5.3 Why this exists

Overrides need to be visible to the team, not buried in an audit log. A reviewer's decision to mark a failure as a false positive is consequential — other reviewers should see it, and patterns of overrides should be noticeable.

If `FALSE_POSITIVE` overrides cluster around one field, that's a signal the extraction prompt or comparison rule needs work. Email visibility creates the social pressure to investigate.

---

## 6. The `INotificationService` Interface

The interface is the same shape in Python and C#. Two methods.

### 6.1 Python (`app/services/notifications.py`)

```python
"""
Notification service: emits Outlook email on FAIL and on OVERRIDE events.

V1 implementation logs only (no real email). V2 sends via Microsoft Graph.
Both implementations satisfy the same INotificationService interface so the
calling code never knows which is bound.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class FailedFieldInfo:
    field_name: str
    po_value: str | None
    coc_value: str | None


class INotificationService(ABC):
    """Contract for all notification implementations."""

    @abstractmethod
    async def send_failure_alert(
        self,
        job_id: str,
        lot_number: str,
        product_code: str | None,
        submitted_by: str | None,
        failed_fields: list[FailedFieldInfo],
    ) -> None:
        """Sent when a verification job moves to FAILED status."""

    @abstractmethod
    async def send_override_alert(
        self,
        job_id: str,
        lot_number: str,
        field_name: str,
        reviewer: str,
        original_status: str,
        action: str,
        po_value: str | None,
        coc_value: str | None,
        notes: str,
    ) -> None:
        """Sent when a reviewer overrides a failed field."""
```

### 6.2 C# (`Streck.QC.Application/Notifications/INotificationService.cs`)

```csharp
namespace Streck.QC.Application.Notifications;

public interface INotificationService
{
    Task SendFailureAlertAsync(
        string jobId,
        string lotNumber,
        string? productCode,
        string? submittedBy,
        IReadOnlyList<FailedFieldInfo> failedFields,
        CancellationToken ct = default);

    Task SendOverrideAlertAsync(
        string jobId,
        string lotNumber,
        string fieldName,
        string reviewer,
        string originalStatus,
        string action,
        string? poValue,
        string? cocValue,
        string notes,
        CancellationToken ct = default);
}

public record FailedFieldInfo(string FieldName, string? PoValue, string? CocValue);
```

---

## 7. V1 Implementation — `StubNotificationService`

### 7.1 Python

```python
# app/services/notifications.py (continued)
import structlog

log = structlog.get_logger()


class StubNotificationService(INotificationService):
    """V1 implementation — logs only, no actual email sent."""

    async def send_failure_alert(
        self, job_id, lot_number, product_code, submitted_by, failed_fields
    ):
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
        self, job_id, lot_number, field_name, reviewer,
        original_status, action, po_value, coc_value, notes
    ):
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
```

### 7.2 C#

```csharp
// Streck.QC.Application/Notifications/StubNotificationService.cs
namespace Streck.QC.Application.Notifications;

public sealed class StubNotificationService(ILogger<StubNotificationService> logger)
    : INotificationService
{
    public Task SendFailureAlertAsync(
        string jobId, string lotNumber, string? productCode, string? submittedBy,
        IReadOnlyList<FailedFieldInfo> failedFields, CancellationToken ct = default)
    {
        logger.LogInformation(
            "Notification.WouldSendFailureAlert Job={JobId} Lot={Lot} Product={Product} " +
            "Submitter={Submitter} FailedCount={Count} FailedFields={Fields}",
            jobId, lotNumber, productCode, submittedBy,
            failedFields.Count, string.Join(",", failedFields.Select(f => f.FieldName)));
        return Task.CompletedTask;
    }

    public Task SendOverrideAlertAsync(
        string jobId, string lotNumber, string fieldName, string reviewer,
        string originalStatus, string action, string? poValue, string? cocValue,
        string notes, CancellationToken ct = default)
    {
        logger.LogInformation(
            "Notification.WouldSendOverrideAlert Job={JobId} Lot={Lot} Field={Field} " +
            "Reviewer={Reviewer} Action={Action}",
            jobId, lotNumber, fieldName, reviewer, action);
        return Task.CompletedTask;
    }
}
```

### 7.3 Why log everything?

In V1, we want production confidence that **if email were enabled, the right messages would fire**. Searching production logs for `notification.would_send_failure_alert` gives you the exact set of emails the V2 implementation will start sending the day it's turned on.

It's a smoke test built into ordinary operation.

---

## 8. V2 Implementation — `OutlookGraphNotificationService`

### 8.1 Azure AD app registration prerequisites

Before this code can run, an M365 admin at Streck must:

1. **Create an Azure AD app registration** for "Streck QC Verifier — Notifications"
2. **Grant API permission:** `Mail.Send` (application permission, *not* delegated)
3. **Admin-consent** to the permission
4. **Create a client secret** (or use a managed identity if the app runs in Azure)
5. **Identify a sender mailbox** — typically a non-personal mailbox like `qc-notifications@streck.com`
6. **Grant the app `Mail.Send` for that mailbox specifically** (via PowerShell / Exchange admin)

The app then needs three config values:

```
AZURE_AD_TENANT_ID=...
AZURE_AD_CLIENT_ID=...
AZURE_AD_CLIENT_SECRET=...      # Or use ManagedIdentityCredential in prod
NOTIFICATIONS_SENDER=qc-notifications@streck.com
NOTIFICATIONS_RECIPIENTS=qc-team@streck.com
```

> **Out of scope for V1:** This provisioning. Tracked in `10_OPEN_QUESTIONS_AND_NEEDS.md` as a blocker for V2.

### 8.2 Python — `OutlookGraphNotificationService`

```python
"""
V2 implementation: sends Outlook email via Microsoft Graph.

Activated by setting NOTIFICATIONS_ENABLED=true and providing Azure AD app
credentials. Otherwise DI binds StubNotificationService.
"""
from __future__ import annotations
from datetime import datetime
import structlog

from azure.identity.aio import ClientSecretCredential, ManagedIdentityCredential
from msgraph import GraphServiceClient
from msgraph.generated.models.message import Message
from msgraph.generated.models.recipient import Recipient
from msgraph.generated.models.email_address import EmailAddress
from msgraph.generated.models.item_body import ItemBody
from msgraph.generated.models.body_type import BodyType
from msgraph.generated.users.item.send_mail.send_mail_post_request_body import (
    SendMailPostRequestBody,
)

from app.services.notifications import INotificationService, FailedFieldInfo

log = structlog.get_logger()


class OutlookGraphNotificationService(INotificationService):
    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str | None,
        sender_address: str,
        recipients: list[str],
        app_base_url: str,
    ):
        # Prefer managed identity in Azure-hosted environments; fall back to
        # client secret for local dev or non-Azure hosts
        if client_secret:
            credential = ClientSecretCredential(
                tenant_id=tenant_id,
                client_id=client_id,
                client_secret=client_secret,
            )
        else:
            credential = ManagedIdentityCredential()

        self._graph = GraphServiceClient(
            credentials=credential,
            scopes=["https://graph.microsoft.com/.default"],
        )
        self._sender = sender_address
        self._recipients = recipients
        self._app_url = app_base_url.rstrip("/")

    # ---------------------------------------------------------------- #

    async def send_failure_alert(
        self, job_id, lot_number, product_code, submitted_by, failed_fields
    ):
        subject = f"[Streck QC] Verification FAILED — Lot #{lot_number}"
        body = self._build_failure_body(
            job_id, lot_number, product_code, submitted_by, failed_fields
        )
        await self._send(subject, body)
        log.info("notification.failure_alert_sent", job_id=job_id, lot=lot_number)

    async def send_override_alert(
        self, job_id, lot_number, field_name, reviewer,
        original_status, action, po_value, coc_value, notes
    ):
        subject = f"[Streck QC] Override recorded — Lot #{lot_number}"
        body = self._build_override_body(
            job_id, lot_number, field_name, reviewer,
            original_status, action, po_value, coc_value, notes
        )
        await self._send(subject, body)
        log.info("notification.override_alert_sent", job_id=job_id, lot=lot_number)

    # ---------------------------------------------------------------- #

    async def _send(self, subject: str, body: str):
        message = Message(
            subject=subject,
            body=ItemBody(content_type=BodyType.Text, content=body),
            to_recipients=[
                Recipient(email_address=EmailAddress(address=r))
                for r in self._recipients
            ],
        )
        request_body = SendMailPostRequestBody(
            message=message,
            save_to_sent_items=True,
        )
        await self._graph.users.by_user_id(self._sender).send_mail.post(request_body)

    def _build_failure_body(
        self, job_id, lot_number, product_code, submitted_by, failed_fields: list[FailedFieldInfo]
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
            f"  Submitted:  {datetime.utcnow().isoformat()}Z by {submitted_by or '(unknown)'}\n"
            "\n"
            f"Failed fields ({len(failed_fields)}):\n"
            f"{field_lines}\n"
            "\n"
            f"Review in app: {self._app_url}/jobs/{job_id}\n"
            "\n"
            "— Streck QC Verifier (automated)\n"
        )

    def _build_override_body(
        self, job_id, lot_number, field_name, reviewer,
        original_status, action, po_value, coc_value, notes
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
            f"  Recorded:   {datetime.utcnow().isoformat()}Z\n"
            "\n"
            f"Audit trail: {self._app_url}/jobs/{job_id}/audit\n"
            "\n"
            "— Streck QC Verifier (automated)\n"
        )
```

### 8.3 C# — `OutlookGraphNotificationService`

```csharp
// Streck.QC.Application/Notifications/OutlookGraphNotificationService.cs
using Microsoft.Graph;
using Microsoft.Graph.Models;
using Microsoft.Graph.Users.Item.SendMail;

namespace Streck.QC.Application.Notifications;

public sealed class OutlookGraphNotificationService : INotificationService
{
    private readonly GraphServiceClient _graph;
    private readonly NotificationOptions _opts;
    private readonly ILogger<OutlookGraphNotificationService> _logger;

    public OutlookGraphNotificationService(
        GraphServiceClient graph,
        IOptions<NotificationOptions> opts,
        ILogger<OutlookGraphNotificationService> logger)
    {
        _graph = graph;
        _opts = opts.Value;
        _logger = logger;
    }

    public async Task SendFailureAlertAsync(
        string jobId, string lotNumber, string? productCode, string? submittedBy,
        IReadOnlyList<FailedFieldInfo> failedFields, CancellationToken ct = default)
    {
        var subject = $"[Streck QC] Verification FAILED — Lot #{lotNumber}";
        var body = BuildFailureBody(jobId, lotNumber, productCode, submittedBy, failedFields);
        await SendAsync(subject, body, ct);
        _logger.LogInformation("Failure alert sent for Job={JobId} Lot={Lot}", jobId, lotNumber);
    }

    public async Task SendOverrideAlertAsync(
        string jobId, string lotNumber, string fieldName, string reviewer,
        string originalStatus, string action, string? poValue, string? cocValue,
        string notes, CancellationToken ct = default)
    {
        var subject = $"[Streck QC] Override recorded — Lot #{lotNumber}";
        var body = BuildOverrideBody(jobId, lotNumber, fieldName, reviewer,
                                      originalStatus, action, poValue, cocValue, notes);
        await SendAsync(subject, body, ct);
        _logger.LogInformation("Override alert sent for Job={JobId} Lot={Lot}", jobId, lotNumber);
    }

    private async Task SendAsync(string subject, string body, CancellationToken ct)
    {
        var request = new SendMailPostRequestBody
        {
            Message = new Message
            {
                Subject = subject,
                Body = new ItemBody
                {
                    ContentType = BodyType.Text,
                    Content = body,
                },
                ToRecipients = _opts.Recipients
                    .Select(r => new Recipient { EmailAddress = new EmailAddress { Address = r } })
                    .ToList(),
            },
            SaveToSentItems = true,
        };

        await _graph.Users[_opts.SenderAddress]
            .SendMail
            .PostAsync(request, cancellationToken: ct);
    }

    private string BuildFailureBody(
        string jobId, string lotNumber, string? productCode, string? submittedBy,
        IReadOnlyList<FailedFieldInfo> failedFields)
    {
        var fieldLines = string.Join("\n",
            failedFields.Select(f => $"  • {f.FieldName,-20}  PO='{f.PoValue}'  COC='{f.CocValue}'"));

        return $"""
            A verification job has failed and requires QC review.

              Job:        {jobId}
              Lot:        {lotNumber}
              Product:    {productCode ?? "(unknown)"}
              Submitted:  {DateTime.UtcNow:O} by {submittedBy ?? "(unknown)"}

            Failed fields ({failedFields.Count}):
            {fieldLines}

            Review in app: {_opts.AppBaseUrl}/jobs/{jobId}

            — Streck QC Verifier (automated)
            """;
    }

    private string BuildOverrideBody(
        string jobId, string lotNumber, string fieldName, string reviewer,
        string originalStatus, string action, string? poValue, string? cocValue, string notes)
    {
        return $"""
            A QC reviewer has overridden a previously failed field.

              Job:        {jobId}
              Lot:        {lotNumber}
              Field:      {fieldName}
              Original:   {originalStatus} (PO='{poValue}', COC='{cocValue}')
              Action:     {action}
              Reviewer:   {reviewer}
              Notes:      "{notes}"
              Recorded:   {DateTime.UtcNow:O}

            Audit trail: {_opts.AppBaseUrl}/jobs/{jobId}/audit

            — Streck QC Verifier (automated)
            """;
    }
}

public class NotificationOptions
{
    public string SenderAddress { get; set; } = "";
    public List<string> Recipients { get; set; } = [];
    public string AppBaseUrl { get; set; } = "";
}
```

---

## 9. DI Wiring

### 9.1 Python (`app/main.py`)

```python
from app.config import settings
from app.services.notifications import (
    INotificationService,
    StubNotificationService,
    OutlookGraphNotificationService,
)

def build_notification_service() -> INotificationService:
    if not settings.notifications_enabled:
        return StubNotificationService()

    return OutlookGraphNotificationService(
        tenant_id=settings.azure_ad_tenant_id,
        client_id=settings.azure_ad_client_id,
        client_secret=settings.azure_ad_client_secret,
        sender_address=settings.notifications_sender,
        recipients=settings.notifications_recipients,
        app_base_url=settings.app_base_url,
    )
```

### 9.2 C# (`Program.cs`)

```csharp
// Streck.QC.Api/Program.cs (excerpt)

builder.Services.Configure<NotificationOptions>(
    builder.Configuration.GetSection("Notifications"));

if (builder.Configuration.GetValue<bool>("Notifications:Enabled"))
{
    // Wire up Graph client
    builder.Services.AddSingleton(sp =>
    {
        var cfg = builder.Configuration;
        TokenCredential credential = string.IsNullOrEmpty(cfg["AzureAd:ClientSecret"])
            ? new ManagedIdentityCredential()
            : new ClientSecretCredential(
                cfg["AzureAd:TenantId"],
                cfg["AzureAd:ClientId"],
                cfg["AzureAd:ClientSecret"]);
        return new GraphServiceClient(credential, new[] { "https://graph.microsoft.com/.default" });
    });
    builder.Services.AddScoped<INotificationService, OutlookGraphNotificationService>();
}
else
{
    builder.Services.AddScoped<INotificationService, StubNotificationService>();
}
```

---

## 10. Where Notifications Get Called

Two places in the system. Both are explicit; neither is hidden in middleware.

### 10.1 At end of extraction (FAILURE trigger)

```python
# app/services/extraction.py (excerpt)
async def process_job(self, job_id):
    # ... extraction + validation ...

    final_status = "FAILED" if report.fields_failed > 0 else "PASSED"
    await self.job_repo.update_status(job_id, final_status)

    if final_status == "FAILED":
        failed_fields = [
            FailedFieldInfo(
                field_name=r.field_name,
                po_value=r.po_value,
                coc_value=r.coc_value,
            )
            for r in report.field_results if r.status.value == "FAIL"
        ]
        await self.notifications.send_failure_alert(
            job_id=str(job_id),
            lot_number=extraction.production_order.lot_number.value or "(unknown)",
            product_code=extraction.production_order.product_code.value,
            submitted_by=job.submitted_by,
            failed_fields=failed_fields,
        )
```

### 10.2 In the override endpoint (OVERRIDE trigger)

```python
# app/routers/field_results.py (excerpt)
@router.patch("/{result_id}")
async def override_field_result(result_id, body, current_user):
    result = await field_repo.get(result_id)
    original_status = result.status

    await field_repo.set_resolution(
        result_id=result_id,
        action=body.action,
        notes=body.notes,
        reviewer=current_user,
    )

    await audit.record(result.job_id, current_user, f"OVERRIDE_{body.action}", ...)

    job = await job_repo.get(result.job_id)
    await notifications.send_override_alert(
        job_id=str(result.job_id),
        lot_number=job.lot_number or "(unknown)",
        field_name=result.field_name,
        reviewer=current_user,
        original_status=original_status,
        action=body.action,
        po_value=result.po_value,
        coc_value=result.coc_value,
        notes=body.notes,
    )
```

That's it — two callsites. Everything else flows through the interface.

---

## 11. Testing the Notification Layer

### 11.1 In unit tests — use a fake

```python
# tests/fakes/notification_service.py
from app.services.notifications import INotificationService


class FakeNotificationService(INotificationService):
    """In-memory fake. Asserts on what *would have been* sent."""

    def __init__(self):
        self.failure_alerts: list[dict] = []
        self.override_alerts: list[dict] = []

    async def send_failure_alert(self, **kwargs):
        self.failure_alerts.append(kwargs)

    async def send_override_alert(self, **kwargs):
        self.override_alerts.append(kwargs)
```

```python
# tests/unit/test_extraction_service.py
async def test_failure_triggers_failure_alert():
    fake = FakeNotificationService()
    service = ExtractionService(notifications=fake, ...)
    await service.process_job(job_id_with_mismatch)
    assert len(fake.failure_alerts) == 1
    assert fake.failure_alerts[0]["lot_number"] == "12345-A"


async def test_passing_job_does_not_trigger_failure_alert():
    fake = FakeNotificationService()
    service = ExtractionService(notifications=fake, ...)
    await service.process_job(job_id_clean)
    assert len(fake.failure_alerts) == 0
```

### 11.2 In contract tests — mock Graph at the HTTP layer

Use `vcrpy` to record a single Graph `sendMail` response. Replay forever after.

```python
# tests/contract/test_outlook_graph.py
import vcr
from app.services.notifications import OutlookGraphNotificationService, FailedFieldInfo

graph_vcr = vcr.VCR(
    cassette_library_dir="tests/contract/cassettes",
    filter_headers=["authorization"],
    record_mode="once",
)


@graph_vcr.use_cassette("graph_send_mail.yaml")
@pytest.mark.asyncio
async def test_outlook_graph_send_does_not_raise():
    svc = OutlookGraphNotificationService(...)
    await svc.send_failure_alert(
        job_id="test-job",
        lot_number="TEST-001",
        product_code="ABC-100",
        submitted_by="test@streck.com",
        failed_fields=[FailedFieldInfo("expiration_date", "2027-03-15", "2027-03-25")],
    )
    # If we got here without raising, the Graph call shape is correct
```

### 11.3 In integration tests (live, gated)

```python
@pytest.mark.live
@pytest.mark.asyncio
async def test_actually_send_email_to_test_recipient():
    """ACTUALLY sends an email. Only run manually with a test recipient."""
    svc = OutlookGraphNotificationService(
        ...,
        recipients=["test-recipient@streck.com"],  # NOT the QC team list
    )
    await svc.send_failure_alert(
        job_id="manual-test-" + datetime.utcnow().isoformat(),
        lot_number="MANUAL-TEST",
        product_code="N/A",
        submitted_by="dev",
        failed_fields=[FailedFieldInfo("test_field", "A", "B")],
    )
    # Manually check the inbox
```

Use a **dedicated test recipient** for live tests, never the production QC distribution list.

---

## 12. Operational Considerations

### 12.1 Failure handling

If `send_failure_alert` itself fails (Graph 500, network error, expired token), **the extraction job still completes successfully**. Notification failures must not roll back the job. Implementation:

```python
# app/services/extraction.py
try:
    await self.notifications.send_failure_alert(...)
except Exception as exc:
    log.error("notification_send_failed", job_id=job_id, error=str(exc))
    # Continue — the job result is already persisted
```

### 12.2 Throttling

If a batch upload triggers 20 FAILs in 5 minutes, that's 20 emails. Decide whether to:

- **Send all 20** (simple; matches current scope)
- **Batch hourly into a single digest** (more polite; harder)
- **Set a per-recipient rate limit** in the service

**Recommendation for V1/V2: send all of them.** Streck QC operations are not high-volume enough to need digesting. Revisit if email fatigue becomes a complaint.

### 12.3 Retries

Graph 429 rate limiting and transient 5xx should be retried with exponential backoff. Use the same Polly / tenacity layer as the Anthropic client:

```python
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=30),
    retry=retry_if_exception_type(GraphRetryableError),
)
async def _send(self, ...):
    ...
```

### 12.4 Observability

Every notification — sent or stubbed — emits a log line. Production monitoring should:

- Alert if `notification.failure_alert_sent` count drops to zero for a sustained period when FAILs are occurring (suggests Graph is broken)
- Alert if `notification_send_failed` rate exceeds threshold

---

## 13. Things to NOT Do

- **Don't** create a Slack notification implementation alongside Outlook. Out of scope.
- **Don't** add a Teams notification implementation. Out of scope.
- **Don't** notify on PASS jobs. Only FAIL and OVERRIDE.
- **Don't** include extracted PII / customer-identifying details in the email body. Lot numbers and product codes are fine; full customer names should be checked with QC before inclusion.
- **Don't** put HTML-formatted bodies in V1. Plain text only. HTML can be added later if QC asks.
- **Don't** hard-code recipients in code. They're config.
- **Don't** call the Graph client from anywhere except `OutlookGraphNotificationService`. Single chokepoint.
- **Don't** swallow notification errors silently. Log them; the absence of FAIL emails should be detectable.
- **Don't** delete the stub when V2 ships. Both implementations stay; deployment config picks which is bound.

---

## 14. V1 → V2 Promotion Checklist

When M365 admin provisions `Mail.Send`, here's the exact sequence to flip from stub to live:

1. ☐ Azure AD app registration created
2. ☐ `Mail.Send` application permission granted + admin-consented
3. ☐ Sender mailbox identified (e.g. `qc-notifications@streck.com`)
4. ☐ Mailbox-scoped `Mail.Send` granted via Exchange admin
5. ☐ Client secret generated and stored in Azure Key Vault (or managed identity assigned if app runs in Azure)
6. ☐ Recipient distribution list confirmed with QC lead
7. ☐ App base URL stable (`https://streck-qc.internal.streck.com` or similar)
8. ☐ Config flag `NOTIFICATIONS_ENABLED=true` set in deployment
9. ☐ Smoke test: trigger a FAIL on a non-production job, verify email arrives
10. ☐ Production deploy
11. ☐ Monitor `notification.failure_alert_sent` log volume for 24 hours
12. ☐ Confirm with QC that emails are arriving in the right place at the right cadence

---

## 15. What Each Block Does — Summary

| Block | Purpose |
|---|---|
| `INotificationService` (interface) | Contract; everything else depends on this abstraction |
| `StubNotificationService` (V1) | Logs notifications without sending; lets the app ship before M365 admin |
| `OutlookGraphNotificationService` (V2) | Sends real Outlook email via Microsoft Graph |
| `FailedFieldInfo` (DTO) | Carries field-level failure data into notification calls |
| DI wiring in `Program.cs` / `main.py` | Picks which implementation is bound based on config |
| Callsite in `extraction.py` | Fires FAILURE alert at end of failed job |
| Callsite in `field_results.py` | Fires OVERRIDE alert when reviewer resolves |
| `FakeNotificationService` (test fake) | Used in unit tests to assert "would have sent X" |
| vcrpy cassettes | Used in contract tests to assert Graph call shape |

---

Continue to `09_CLAUDE_PLATFORM_ROADMAP.md` for analysis of how Claude's platform features could augment the system in V2 and beyond.
