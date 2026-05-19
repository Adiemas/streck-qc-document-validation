# 01 — Business Context
## Streck QC Document Verification System

> Purpose of this file: Give future Claude sessions the domain context needed to reason intelligently about the problem space. Without this, code suggestions tend to be generic; with it, they're grounded in what QC people actually do and care about.

---

## 1. About Streck

Streck is a privately-held biotech and clinical diagnostics company based in Omaha, Nebraska. The company manufactures specialty products for clinical laboratories and biotech research, including blood collection tubes, hematology controls, molecular diagnostic reagents, and stabilizing chemistries. Streck's products go into clinical workflows where accuracy and traceability are non-negotiable — these are FDA-regulated medical devices and reagents, not consumer goods.

Practical implications:

- **Every manufactured lot has a paper trail.** Production Orders, Certifications of Compliance, test results, and approval signatures are required artifacts.
- **Regulatory scrutiny is constant.** FDA, ISO 13485, and customer audits routinely verify that shipped product matches its documentation.
- **Expiration dates have life-safety implications.** If a hematology control says "good until March 2027" but the underlying chemistry expires February 2027, a clinical lab might run a calibration on expired material and get a bad result.
- **Documentation errors are not theoretical.** Date transcription mistakes between systems do happen, and catching them late (after the COC has shipped) is expensive — at minimum a reissue, at worst a customer complaint or recall conversation.

The user, Ethan, is on the internal software development team at Streck. He's been asked to build an internal app that gives the QC team a fast, AI-assisted way to catch documentation mismatches before they go out the door.

---

## 2. The Two Documents

### 2.1 Production Order

The **Production Order** is the canonical manufacturing record. It is generated at the start of (or during) a production run and travels with the lot through manufacturing. By the time a lot is being finished and tested, the Production Order contains the truth about:

- **Lot number** — unique identifier for this manufacturing run
- **Product code** — the SKU being made
- **Product name** — human-readable description
- **Manufacture date** — when the lot was produced
- **Expiration date** — when the lot expires (derived from manufacture date + product shelf life)
- **Completion date** — when production was finalized
- **Quantity produced** — count of units
- **Unit of measure** — units (vials, mL, tubes, etc.)
- **PO number** — the upstream purchase order this fulfills

The Production Order is generated from Streck's QMS (Quality Management System) or ERP and reflects the authoritative state of that lot. **For the purposes of this verification app, the Production Order is always treated as the source of truth.**

### 2.2 Certification of Compliance (COC)

The **Certification of Compliance** is a customer-facing document, issued by Streck's QC team, that certifies the lot has been tested and meets specifications. The COC accompanies the product shipment and is what the customer receives and files.

The COC contains many of the same fields as the Production Order (lot, product, dates, quantity), plus COC-specific fields:

- **Customer name**
- **PO number reference** — the customer's PO, may be formatted differently from the manufacturing PO
- **QC approver** — who signed off on the COC
- **COC issue date** — when the COC was generated (different from manufacture/completion)
- **Compliance statement** — boilerplate that the product meets specifications

Because the COC is produced *separately* from the Production Order (often through a different process or template), there is real-world drift between them. Specifically:

- **Date formats may differ.** The Production Order template might use `MM/DD/YYYY`; the COC template might use `DD-MMM-YYYY` or `Month DD, YYYY`. These need to be recognized as equivalent if they refer to the same actual date.
- **Lot number formats may have suffix conventions.** Streck's internal lot might be `12345-A`, but the COC template might strip the `-A` suffix. This needs to be a configurable validation rule (prefix-match rather than exact-match).
- **Transcription errors happen.** Someone keys in an expiration date wrong. The COC says March 25 instead of March 15. This is the exact class of error the app is designed to catch.

---

## 3. The Problem — Why This App Exists

### 3.1 The current workflow

Today, the QC team verifies COCs against Production Orders manually. The process looks roughly like:

1. Production completes a lot. Production Order is filed.
2. QC tests the lot, signs off.
3. A QC team member (or a downstream system) generates a COC for the customer.
4. Before the COC is released, someone visually compares the COC's key fields against the Production Order to make sure everything lines up.
5. If something looks off, the COC is corrected and re-reviewed.
6. Once verified, the COC is released to the customer.

This works, but it has real failure modes:

- **Human visual checking misses things.** Especially when date formats differ between the two documents, a human comparing "3/15/27" to "15-Mar-2027" has to do a mental format conversion. Errors slip through.
- **Volume is increasing.** As the business grows, the manual review becomes a bottleneck.
- **Inconsistency.** Different reviewers may check different fields with different rigor. There's no automated, deterministic "every field was checked against this rule" record.
- **No structured audit trail.** When a regulator asks "show me that you verified lot 12345's expiration date matched the production order," the answer is usually "we have a signed COC, the reviewer initialed it." There's no machine-readable record of exactly what was checked.

### 3.2 What we want instead

A web app where a QC team member can:

1. Upload both PDFs (Production Order + COC).
2. Wait a few seconds.
3. See a per-field PASS/FAIL report with clickable citations that highlight the cited region on each source PDF.
4. For any failing field, see the PO value and the COC value side-by-side, with both verbatim and normalized forms.
5. Take an action: record that the COC was wrong (and will be reissued), record that the extraction was wrong (false positive), or escalate.
6. Have all of this automatically captured in an audit log that satisfies "show me what was checked."

The pivot in the workflow is: humans go from *doing the comparison* to *reviewing exceptions*. The app does the field-by-field comparison; humans only look at the failures.

### 3.3 Why Claude specifically

Streck looked at several approaches:

- **Traditional OCR + regex/template extraction** — fragile to template variation, expensive to maintain, doesn't reason about meaning.
- **Commercial IDP (Intelligent Document Processing) platforms** — heavyweight, expensive, vendor lock-in, often require template training per document type.
- **General-purpose LLMs with structured outputs** — handles template variation natively, no training data required per template, reasoning across documents in a single call.

Claude in particular has three properties that fit:

1. **Native vision + reasoning over PDFs.** No separate OCR pipeline; Claude handles the text and the visual layout in one shot.
2. **Structured outputs (beta).** Guaranteed JSON conforming to a defined schema — no parser-error retry loops.
3. **Citations.** Every extracted field can be tied back to the exact passage on the page, which solves the audit trail problem and gives developers a debugging tool simultaneously.

That third one is the differentiator. Citations transform "AI said this value" into "AI said this value, and here's the exact passage on page 2 it came from" — that's the difference between a black-box assistant and an auditable system component.

---

## 4. Where This Sits in Streck's IT Ecosystem

This app does not live in isolation. Relevant adjacent systems:

### 4.1 QMS (Quality Management System)
The system of record for lots, products, and quality data at Streck. Today, the verification app does *not* directly integrate with the QMS — it operates only on the two uploaded PDFs.

**Future state (V2):** A custom tool (`lookup_lot_in_qms`) would let Claude consult the QMS during extraction, turning the verifier into a true three-way match (PO ↔ COC ↔ QMS as system of record). This is the highest-value V2 enhancement, gated on QMS API availability.

### 4.2 Azure DevOps
Streck uses Azure DevOps for source control, work item tracking, and CI/CD pipelines. The verification app's code will live in an Azure DevOps repo. CI pipelines will run there.

**Explicitly out of scope:** Auto-creating Azure DevOps work items when verifications fail. The team explicitly decided against this. The notification path is email-only.

### 4.3 Microsoft 365 / Outlook
Streck uses Microsoft 365 for email. Outlook is the corporate email client. The notification path for the verification app is Outlook email via Microsoft Graph API. **V1 stubs this** behind an `INotificationService` interface so the app can ship before M365 admin sign-off for `Mail.Send` permission is in place; **V2 wires** the real implementation.

**Explicitly out of scope:** Slack and Microsoft Teams notifications. Outlook email is the only channel.

### 4.4 Azure AD (Entra ID)
SSO and identity for internal apps at Streck. The verification app will use Azure AD for authentication. Specific tenant ID, group structure, and SSO requirements are TBD — see open questions.

### 4.5 Azure (cloud infrastructure)
Streck's cloud workloads run in Azure. The verification app will deploy to Azure — specific service (App Service vs AKS vs Container Apps) and region are TBD.

### 4.6 Other internal apps under development
- **Trend analytics dashboard** — owned by a different developer on Ethan's team. Aggregates discrepancy data over time, builds vendor scorecards, etc. **This is intentionally out of scope** for the verification app — the data model here is designed to feed that downstream analytics, not to do analytics itself.

---

## 5. Why the Specific Architectural Choices

### 5.1 Why "binary PASS/FAIL per field" and not severity tiers

Ethan considered severity tiers (CRITICAL / HIGH / MEDIUM / LOW) initially but explicitly removed them. The reasoning:

- **Severity is subjective.** What counts as "critical" depends on the product, customer, and context. The team doesn't want to encode that in the app.
- **A mismatch is a mismatch.** If the expiration date is wrong by one day, it's still wrong. Someone needs to look at it.
- **Severity tempts auto-resolution.** Once you have "LOW severity," there's pressure to auto-pass them. That defeats the point.
- **Simpler is auditable.** "Did the field match? Yes/No." That's a clean answer for an audit.

The current design: a field is PASS or FAIL. The reviewer looks at all FAILs.

### 5.2 Why "Production Order is always source of truth"

The Production Order is generated upstream of the COC, lives in (or derives from) the QMS, and represents the authoritative manufacturing record. The COC is a downstream artifact generated for a customer. If the two disagree, the working assumption is that the COC has the error, not the PO.

This drives:
- The comparison direction in the validation engine (COC compared *to* PO, not the other way)
- The discrepancy resolution UI ("COC_INCORRECT" is a primary action; there's no "PO_INCORRECT" path in V1)
- The notification text ("a verification job failed and requires review" — focus on the COC needing attention)

If reality ever shows the PO is sometimes wrong, that's a v2+ conversation. For now: PO is canonical.

### 5.3 Why "source PDFs are never modified"

Two reasons:

1. **Regulatory/compliance.** The source PDFs are the canonical record. Modifying them in any way — even adding annotations — creates ambiguity about what was originally received vs what the system did.
2. **Auditability.** Every transformation the app applies (normalization, annotation, etc.) should be a *new artifact* derived from the source, not a mutation of the source.

Concrete implementation: source PDFs land in Azure Blob Storage with an **immutable-blob policy**. The annotation viewer produces a *copy* with highlights, leaving the original alone. The database stores normalized values alongside verbatim ones, never overwriting.

### 5.4 Why "date normalization is in the matching layer"

Production Orders and COCs may render dates in different formats (`03/15/2027` vs `15-Mar-2027` vs `March 15, 2027`). For the comparison to be meaningful, both sides need to be on a canonical form (ISO 8601, `2027-03-15`).

But — and this is critical — the original formats are *displayed* to the reviewer. The app does not "fix" the date on the COC; it just notes "these two representations describe the same date." If the dates *don't* match after normalization, the failure report shows both verbatim strings ("PO showed: 03/15/2027; COC showed: 25-Mar-2027") so the reviewer immediately sees what's actually on the documents.

Implementation pattern:
- Claude returns each date with both `value` (ISO normalized) and `raw_value_seen` (verbatim from the PDF)
- The validation engine compares using `value`
- The review UI displays both

### 5.5 Why "stub notifications first"

V1 ships before M365 admin sign-off for `Mail.Send` permission is necessarily in place. Rather than block the entire project on that admin task, the app uses an `INotificationService` interface that has two implementations:

- **`StubNotificationService`** — logs intended notifications, sends nothing. Used in V1.
- **`OutlookGraphNotificationService`** — actual Microsoft Graph integration. Wired in V2 once permissions are provisioned.

The stub also has a testing benefit: unit tests can assert "an email *would have* been sent" without mocking SMTP.

### 5.6 Why "citations always on"

Two audiences, one mechanism:

1. **Production reviewers** click a citation in the UI and see the source PDF rendered at the cited page with the cited region highlighted in yellow. Immediate "where did this come from" answer.
2. **Developers** use the same citation data via a CLI (`streck-qc highlight <job_id>`) to produce an annotated copy of the source PDF. When iterating on prompts or schemas, this is the fastest way to spot "Claude is citing the wrong region" errors — eyeball it, fix it, repeat.

Citations are not optional. The schema, prompts, and storage layer all assume citations exist for every extracted field.

---

## 6. The Workflow As Designed

```mermaid
flowchart TB
    Start([QC Team Member]) --> Upload[Upload Production Order PDF<br/>+ COC PDF]
    Upload --> API[Web app receives both files]
    API --> Blob[Stored to immutable blob storage]
    API --> Queue[Job enqueued]
    Queue --> Worker[Background worker picks up]
    Worker --> ClaudeFiles[Upload to Claude Files API]
    Worker --> ClaudeExtract[Single Claude call:<br/>extract from both PDFs<br/>with citations + structured output]
    ClaudeExtract --> Norm[Normalize dates/numerics<br/>in comparison layer only]
    Norm --> Validate[Apply pass/fail rules from<br/>validation_rules.yaml]
    Validate --> AnyFail{Any field<br/>FAILED?}
    AnyFail -->|No| Pass[Job: PASSED]
    AnyFail -->|Yes| Fail[Job: FAILED]
    Fail --> Notify[Stub/Email notification]
    Pass --> Display[Display report to QC user]
    Fail --> Display
    Display --> Review[Reviewer inspects failed fields<br/>via citation-driven highlight viewer]
    Review --> Action{Action?}
    Action -->|"COC was wrong"| RecordCOC[Record COC_INCORRECT<br/>+ trigger reissue]
    Action -->|"Extraction wrong"| RecordFP[Record FALSE_POSITIVE<br/>+ override notification]
    RecordCOC --> Done([Job resolved])
    RecordFP --> Done
    Pass --> Done
```

---

## 7. Field-Level Examples

Concrete examples are worth more than abstract descriptions. These are illustrative — actual Streck templates may have additional or different fields.

### 7.1 Clean match — should PASS

**Production Order says:**
- Lot number: `12345-A`
- Product code: `ABC-100`
- Expiration date: `03/15/2027`
- Manufacture date: `03/15/2025`

**COC says:**
- Lot number: `12345-A`
- Product code: `ABC-100`
- Expiration date: `15-Mar-2027`
- Manufacture date: `15-Mar-2025`

**Result:** All fields PASS. Date format difference is resolved by normalization (`2027-03-15 == 2027-03-15`).

### 7.2 Real mismatch — should FAIL

**Production Order says:**
- Expiration date: `03/15/2027`

**COC says:**
- Expiration date: `03/25/2027` (10 days off — transcription error)

**Result:** `expiration_date` FAILs. Job status: FAILED. Notification fired. Reviewer sees both verbatim strings side-by-side with citations.

### 7.3 Lot number suffix convention — depends on rule

**Production Order says:**
- Lot number: `12345-A`

**COC says:**
- Lot number: `12345`

**Result:** Depends on the rule in `validation_rules.yaml`. If the rule is `comparison: prefix`, this PASSes. If `comparison: exact`, this FAILs. Initial recommendation is `prefix` for `po_number` and `exact` for `lot_number`; Streck QC should confirm.

### 7.4 Missing field on COC — should FAIL

**Production Order says:**
- Manufacture date: `03/15/2025`

**COC says:**
- (manufacture_date field absent or unreadable)

**Result:** `manufacture_date` FAILs with reason "missing on COC." Reviewer sees the PO citation and a note that the COC value is null.

### 7.5 Low confidence extraction — should FAIL even if values match

**Production Order extraction:**
- Lot number: `12345-A`, confidence: 0.95

**COC extraction:**
- Lot number: `12345-A`, confidence: 0.45 (Claude couldn't read it clearly)

**Result:** Even though the values match, the low confidence on the COC side triggers a FAIL with `low_confidence_flag: true`. Reviewer is asked to confirm by eye.

---

## 8. What "Good" Looks Like To The QC Team

When this app is working well, a QC reviewer's experience is:

1. **Most days, they don't open the app at all.** Jobs PASS, they're notified via email summary if at all.
2. **When something FAILs, the email tells them what's wrong** in plain text — lot, product, which fields failed, the values from each side.
3. **They click into the app and see the report immediately** — no waiting, no menu-diving.
4. **The failed fields are surfaced first.** Passing fields are visible but collapsed.
5. **They click a value and see the source PDF rendered at the cited page** with the cited region highlighted. "Oh, the COC says March 25, the PO says March 15, and I can see exactly where on each document that came from."
6. **They take one action** — typically "COC needs reissue" or "this was a false positive (extraction misread)" — and the audit trail captures their decision.
7. **The next time someone asks "show me you verified this lot,"** the audit log has the answer.

The user experience target: a normal review takes under 60 seconds; a complicated review takes under 5 minutes.

---

## 9. Domain Vocabulary Cheat Sheet

| Term | Meaning |
|---|---|
| **COC** | Certification of Compliance — customer-facing document Streck issues with a shipped lot |
| **Production Order** | Internal manufacturing record; the source of truth in this app |
| **Lot** | A batch of product manufactured in a single run, with a unique lot number |
| **Lot number** | Unique identifier for a lot; may have format conventions (suffixes, prefixes) |
| **QMS** | Quality Management System — Streck's system of record for quality data |
| **SKU / Product code** | The catalog identifier for what was made |
| **Shelf life** | The validity period for a product, used to compute expiration from manufacture date |
| **Recall** | Pulling product from the market after it's been shipped — what Streck wants to never do |
| **CAPA** | Corrective and Preventive Action — formal process for addressing a quality issue |
| **Audit trail** | Machine-readable record of what was checked, by whom, when, and what was decided |
| **System of record** | The authoritative source for a piece of data; for lots and products, that's the QMS |
| **Source of truth** | In this app specifically: the Production Order, when comparing PO vs COC |
| **Compliance** | Meeting regulatory and customer specifications |

---

## 10. Common Misconceptions To Avoid

When you're working on this project, the following are common-but-wrong mental models to push back against:

1. **"Severity matters."** No — we explicitly removed severity tiers. A mismatch is a mismatch.
2. **"We can auto-correct the COC."** No — the app surfaces issues for human review. It doesn't modify documents.
3. **"The COC might be right and the PO might be wrong."** Not in V1's world model. PO is canonical.
4. **"We should pull patient data."** No — no PHI exists in these documents. Don't reach for HIPAA patterns.
5. **"We should integrate with Azure DevOps to create tickets."** No — explicitly out of scope.
6. **"We should post to Teams when something fails."** No — Outlook email only.
7. **"We should build a Power BI dashboard for trends."** No — different developer's project.
8. **"We should treat the COC as authoritative for customer-facing data."** No — the COC is what's being *verified*, not trusted.

If a session veers toward any of these, push back.

---

Continue to `02_REQUIREMENTS_AND_DECISIONS.md` for the explicit list of all decisions made, with reasoning.
