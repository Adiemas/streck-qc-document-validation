# 03 — System Architecture
## Streck QC Document Verification System

> Purpose of this file: Give future Claude sessions the technical architecture in full detail — components, responsibilities, data flow, state machines, and the rationale for the technology choices. This is the architectural blueprint a developer or reviewer needs to reason about the system end-to-end.

---

## 1. Architectural Style

The system follows a **clean, layered, event-driven architecture** with explicit separation between:

- **Interface layer** — Web UI for users, CLI for developers
- **API layer** — HTTP gateway, auth, request validation
- **Application layer** — Job orchestration, business workflows
- **Domain layer** — Pure logic: validation rules, normalization, citation handling
- **Infrastructure layer** — Anthropic SDK, blob storage, database, queue, notifications
- **Persistence layer** — PostgreSQL, blob storage (immutable)

The processing pipeline is **asynchronous**: uploads return 202 immediately and a background worker consumes the queue, calls Claude, validates, and persists. This keeps the UI responsive and lets the system absorb burst traffic.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Client Layer"]
        UI["Web UI<br/>(React / TypeScript PWA)"]
        Viewer["PDF Highlight Viewer<br/>(pdf.js + citation overlays)"]
        CLI["Developer CLI<br/>(extract / highlight / replay)"]
    end

    subgraph API["Application Backend"]
        Gateway["API Gateway<br/>(FastAPI or ASP.NET Core)"]
        Auth["Auth Middleware<br/>(Azure AD / Entra ID)"]
    end

    subgraph Storage["Storage Layer"]
        Blob["Azure Blob Storage<br/>(immutable PDFs)"]
        Annotated["Annotated PDF copies<br/>(separate container)"]
    end

    subgraph Async["Async Processing"]
        Q["Job Queue<br/>(Azure Service Bus)"]
        Worker["Extraction Worker<br/>(long-running process)"]
    end

    subgraph Processing["Document Processing"]
        Orch["Extraction Orchestrator"]
        Files["Anthropic Files API"]
        Msg["Anthropic Messages API<br/>(structured outputs + citations)"]
        Norm["Normalizer<br/>(date / numeric canonicalization)"]
        Val["Validation Engine<br/>(YAML-driven rules)"]
        Notif["Notification Service<br/>(stub / Outlook Graph)"]
    end

    subgraph Persist["Data Layer"]
        DB[("PostgreSQL<br/>jobs / extractions /<br/>fields / discrepancies /<br/>audit_log")]
    end

    UI --> Gateway
    Viewer --> Gateway
    CLI --> Files
    Gateway --> Auth
    Gateway -->|Upload PDFs| Blob
    Gateway -->|Enqueue| Q
    Gateway -->|Read results| DB
    Q --> Worker
    Worker --> Orch
    Orch -->|Read PDFs| Blob
    Orch -->|Upload| Files
    Orch -->|Extract w/ citations| Msg
    Orch --> Norm
    Norm --> Val
    Val --> DB
    Val -->|On FAIL| Notif
    Viewer -->|Render annotated| Annotated
    Worker -->|Produce| Annotated
```

---

## 3. Component Responsibilities (Detailed)

### 3.1 Web UI (React + TypeScript)

**Responsibility:** User-facing interface for uploading documents, viewing results, reviewing failures.

**Key screens:**
- **Upload screen** — Drag-and-drop dual-file input with client-side PDF/size validation
- **Job status** — Poll/SSE-driven progress indicator while extraction runs
- **Results screen** — Per-field PASS/FAIL with both PO and COC values + raw + normalized
- **Review screen** — For FAILED jobs; click any field to launch the highlight viewer
- **Audit view** — Per-job history of actions and reviewer decisions

**Out of scope for V1 UI:** Admin screens (rule editing, user management), trend analytics dashboards, bulk operations.

### 3.2 PDF Highlight Viewer

**Responsibility:** Renders source PDFs with citation-driven highlight overlays.

**Implementation:** React component wrapping pdf.js. For each citation on the current page, draws a yellow rectangle over the cited text region. Hover/click on a highlight shows the field name and extracted value.

**Critical:** Reads the PDF from the immutable blob; does NOT modify it. Highlights are rendered client-side as an overlay.

### 3.3 Developer CLI

**Responsibility:** Local commands for developers iterating on prompts, schemas, and rules.

**Key commands (all detailed in file 07):**
- `streck-qc extract <po.pdf> <coc.pdf>` — Run extraction, output JSON + annotated PDFs
- `streck-qc highlight <job_id>` — Re-render annotated PDFs from stored citations
- `streck-qc replay <job_id>` — Re-run validation against stored raw response
- `streck-qc record <po.pdf> <coc.pdf> --name <fixture_name>` — Capture fixture
- `streck-qc compare-prompts <prompt_a> <prompt_b>` — A/B test prompts on fixtures
- `streck-qc rules check` — Validate `validation_rules.yaml` syntax

### 3.4 API Gateway (FastAPI / ASP.NET Core)

**Responsibility:** HTTP entry point; auth; request validation; file handoff to blob storage; job creation; result retrieval.

**Endpoints:**
- `POST /api/verifications` — Upload two PDFs, return job_id (202 Accepted)
- `GET /api/verifications/{job_id}` — Get job status + results
- `GET /api/verifications/{job_id}/source/{po|coc}` — Stream source PDF
- `GET /api/verifications/{job_id}/annotated/{po|coc}` — Stream annotated PDF
- `PATCH /api/field_results/{result_id}` — Record reviewer action on a failed field
- `POST /api/jobs/{job_id}/reissue` — Trigger COC reissue (records intent; downstream is manual)
- `GET /api/jobs?status=FAILED` — List jobs needing review

### 3.5 Auth Middleware

**Responsibility:** Validate JWTs from Azure AD; populate user context for downstream handlers.

**Implementation note:** Specifics depend on Streck's Azure AD setup. Assume standard JWT Bearer with `Authority` and `Audience` configured per environment.

### 3.6 Job Queue (Azure Service Bus / Redis-RQ for dev)

**Responsibility:** Decouple upload from processing. Allow retries. Provide dead-letter for unrecoverable failures.

**Queue contract:** A message contains `{job_id, retry_count}`. Worker pulls, processes, ACKs on success; on failure, increments retry_count and re-enqueues (up to 3) or sends to DLQ.

### 3.7 Extraction Worker

**Responsibility:** Long-running consumer of the job queue. One job at a time per worker; can scale horizontally.

**Loop:** Dequeue → fetch PDFs from blob → upload to Files API in parallel → call Messages API with structured output → run normalizer + validator → persist results → notify if FAILED → ACK message.

### 3.8 Extraction Orchestrator

**Responsibility:** The application-layer service that owns the per-job pipeline. Coordinates the Files API upload, the Messages API call, the validation engine invocation, and the persistence transaction.

**Why separate from the worker:** The worker is the queue consumer (infrastructure concern); the orchestrator is the business logic (application concern). The orchestrator could be invoked from contexts other than the queue (e.g., the dev CLI calls it directly without going through the queue).

### 3.9 Anthropic Files API integration

**Responsibility:** Upload PDFs to Anthropic; obtain `file_id` for referencing in messages.

**Lifecycle:** Files persist for ~24 hours unless deleted. A cleanup job deletes file_ids older than 7 days for jobs in terminal states.

### 3.10 Anthropic Messages API integration

**Responsibility:** Make the structured-output extraction call with both file_ids as input.

**Configuration:**
- Model: `claude-sonnet-4-5` (default), `claude-opus-4-7` (fallback)
- Beta headers: `files-api-2025-04-14`, `structured-outputs-2025-11-13`
- `output_format`: Pydantic / C# record schema → JSON Schema
- Citations: enabled on every document block
- System prompt + schema: `cache_control: {type: ephemeral}`

### 3.11 Normalizer

**Responsibility:** Apply backend-side normalization beyond what Claude returns. Most normalization is done by Claude (dates to ISO 8601) but some cleanup happens here (whitespace stripping on numerics, currency symbol removal, etc.).

**Critical:** Normalization only affects `value` (the comparison form). `raw_value_seen` is never altered.

### 3.12 Validation Engine

**Responsibility:** Read `validation_rules.yaml`; for each rule, compare PO and COC values; produce per-field PASS/FAIL result with reasoning.

**Pure function over data** — no I/O, no Claude calls. Testable with hand-built extractions.

**Hot-reloadable:** File watcher reloads rules on edit; useful for QC tuning without redeploy.

### 3.13 Notification Service

**Responsibility:** Send notifications on FAIL and on override.

**V1:** `StubNotificationService` logs intent, sends nothing.
**V2:** `OutlookGraphNotificationService` calls Microsoft Graph `POST /me/sendMail`.

Both implement `INotificationService`. Wired by configuration.

### 3.14 PostgreSQL Persistence

**Responsibility:** Store everything — jobs, runs, extracted fields, discrepancies, audit log.

**Schema highlights (full DDL in file 04):**
- `verification_jobs` — top-level job record
- `extraction_runs` — raw Claude response, token usage, latency
- `extracted_fields` — flattened field-level extractions with citations
- `field_results` — per-field PASS/FAIL outcomes
- `discrepancies` — failed-field records with reviewer actions
- `audit_log` — append-only event stream

### 3.15 Blob Storage

**Responsibility:** Durable storage of source PDFs (immutable) and annotated copies (separate container, mutable).

**Containers:**
- `streck-qc-sources` — Immutable blob policy; original PDFs land here
- `streck-qc-annotated` — Standard policy; annotated copies generated per job
- `streck-qc-reports` — Standard policy; V2 generated report PDFs

---

## 4. Data Flow — End-to-End Happy Path

```mermaid
sequenceDiagram
    actor QC as QC User
    participant UI as Web UI
    participant API as API Gateway
    participant Blob as Blob (immutable)
    participant Q as Job Queue
    participant W as Worker
    participant Files as Files API
    participant Msg as Messages API
    participant Norm as Normalizer
    participant Val as Validator
    participant DB as PostgreSQL

    QC->>UI: Drag-drop 2 PDFs
    UI->>UI: Client-side validation
    UI->>API: POST /api/verifications (po, coc)
    API->>API: Validate auth + MIME + size
    API->>Blob: PUT po.pdf (immutable)
    API->>Blob: PUT coc.pdf (immutable)
    API->>DB: INSERT job (status=PENDING)
    API->>Q: Enqueue {job_id}
    API-->>UI: 202 Accepted {job_id}
    UI->>UI: Poll for status

    Note over Q,W: Async boundary

    Q->>W: Dequeue
    W->>DB: UPDATE status=EXTRACTING
    W->>Blob: GET both PDFs (read-only)

    par Parallel upload
        W->>Files: POST /v1/files (po.pdf)
        Files-->>W: file_id_po
    and
        W->>Files: POST /v1/files (coc.pdf)
        Files-->>W: file_id_coc
    end

    W->>Msg: messages.create<br/>(both file_ids, schema, citations)
    Note over Msg: Claude:<br/>1. Reads PDFs<br/>2. Extracts fields per schema<br/>3. Normalizes dates to ISO<br/>4. Preserves raw verbatim<br/>5. Attaches citation per field
    Msg-->>W: Structured JSON + citations

    W->>Norm: Backend normalization (numerics)
    Norm-->>W: Canonical values
    W->>Val: validate(po_extraction, coc_extraction)
    Val-->>W: FieldResults[]

    W->>DB: BEGIN TRANSACTION
    W->>DB: INSERT extraction_run (raw, tokens)
    W->>DB: INSERT extracted_fields[]
    W->>DB: INSERT field_results[]
    W->>DB: INSERT audit_log
    W->>DB: UPDATE job status (PASSED or FAILED)
    W->>DB: COMMIT

    alt FAILED
        W->>Notif: send_failure_alert
    end

    UI->>API: GET /api/verifications/{job_id}
    API->>DB: SELECT job + results
    API-->>UI: Full report
    UI-->>QC: Display PASS/FAIL per field
```

---

## 5. Data Flow — Field Mismatch Detected

```mermaid
sequenceDiagram
    participant Val as Validation Engine
    participant DB as PostgreSQL
    participant Notif as Notification Service
    participant UI as Review UI
    participant Viewer as Highlight Viewer
    participant Blob as Blob Storage
    actor R as Reviewer

    Note over Val: Comparing po.expiration_date<br/>vs coc.expiration_date
    Val->>Val: Normalize PO: "03/15/2027" → "2027-03-15"
    Val->>Val: Normalize COC: "15-Mar-2027" → "2027-03-15"
    Note over Val: Match — even though<br/>original formats differ ✓

    Note over Val: Comparing po.lot_number<br/>vs coc.lot_number
    Val->>Val: Compare "12345-A" vs "12345"
    Note over Val: Rule says exact match.<br/>Different. FAIL.

    Val->>DB: INSERT field_result (status=FAIL)
    Val->>DB: INSERT discrepancy
    Val->>DB: INSERT audit_log (with citations)
    Val->>DB: UPDATE job status=FAILED
    Val->>Notif: send_failure_alert(job_id, failed_fields)

    Note over Notif: V1: logs only<br/>V2: Outlook email sent

    R->>UI: Open review queue
    UI->>R: Show jobs with status=FAILED
    R->>UI: Click "Lot 12345"
    UI->>R: Render failed fields prominently<br/>(passed fields collapsed)<br/>Show PO + COC values + raw_value_seen
    R->>UI: Click citation on lot_number field
    UI->>Viewer: Open PDF at cited page
    Viewer->>Blob: Stream PO PDF (read-only)
    Blob-->>Viewer: PDF bytes
    Viewer->>R: Render PDF + highlight cited region (yellow)

    R->>UI: Decide action: COC_INCORRECT, request reissue
    UI->>API: PATCH /api/field_results/{id} + reason
    API->>DB: UPDATE discrepancy + INSERT audit
    API->>Notif: send_override_alert(if FALSE_POSITIVE)
    Note over R: Reviewer continues to next failed field<br/>or marks job RESOLVED
```

---

## 6. Date Normalization Detail

This is worth its own diagram because it's a primary use case and the most common source of "real" verification work.

```mermaid
flowchart LR
    PO[PO PDF page 2:<br/>'EXPIRES: 03/15/2027'] --> ClaudeRead[Claude reads<br/>both documents]
    COC[COC PDF page 1:<br/>'Exp. Date: 15-Mar-2027'] --> ClaudeRead

    ClaudeRead --> POOut["PO extracted_field:<br/>field_name='expiration_date'<br/>value='2027-03-15' (ISO)<br/>raw_value_seen='03/15/2027'<br/>citation=page 2, cited_text='EXPIRES: 03/15/2027'<br/>confidence=0.98"]

    ClaudeRead --> COCOut["COC extracted_field:<br/>field_name='expiration_date'<br/>value='2027-03-15' (ISO)<br/>raw_value_seen='15-Mar-2027'<br/>citation=page 1, cited_text='Exp. Date: 15-Mar-2027'<br/>confidence=0.97"]

    POOut --> Compare{Compare<br/>value strings}
    COCOut --> Compare

    Compare -->|"'2027-03-15' == '2027-03-15'"| Pass[FieldResult: PASS]

    Pass --> Display["UI displays:<br/>✓ expiration_date<br/>PO: 03/15/2027<br/>COC: 15-Mar-2027<br/>(both normalize to 2027-03-15)"]
```

**Key invariants encoded here:**

1. **Source PDFs are never modified.** Both verbatim strings persist.
2. **Normalization happens at extraction time.** Claude returns both `value` (canonical) and `raw_value_seen` (verbatim).
3. **Comparison uses `value`.** Not `raw_value_seen`.
4. **Display shows both.** Reviewer sees what the documents actually said + the canonical interpretation.
5. **A normalization mismatch (one parses, one doesn't) means FAIL.** Reviewer investigates.

---

## 7. Job State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING: PDFs uploaded
    PENDING --> EXTRACTING: Worker dequeues
    PENDING --> CANCELLED: User cancels

    EXTRACTING --> VALIDATING: Claude returned valid JSON
    EXTRACTING --> EXTRACTION_RETRY: Transient error
    EXTRACTING --> EXTRACTION_FAILED: Non-recoverable error

    EXTRACTION_RETRY --> EXTRACTING: Backoff complete
    EXTRACTION_RETRY --> EXTRACTION_FAILED: Max retries (3)

    EXTRACTION_FAILED --> DEAD_LETTER: Sent to DLQ + ops alert

    VALIDATING --> PASSED: All fields matched
    VALIDATING --> FAILED: 1+ fields mismatched

    FAILED --> IN_REVIEW: Reviewer opens job
    IN_REVIEW --> RESOLVED: Reviewer records action

    PASSED --> [*]
    RESOLVED --> [*]
    CANCELLED --> [*]
    DEAD_LETTER --> [*]
```

**Terminal states:** `PASSED`, `RESOLVED`, `CANCELLED`, `DEAD_LETTER`.

**Important non-states (intentionally absent):**
- No severity-tiered states (`HIGH_SEVERITY_REVIEW` etc.) — binary by design
- No `COC_REISSUED` separate state — `RESOLVED` with `resolution_action=REQUEST_REISSUE` covers it
- No `WAITING_FOR_VENDOR` etc. — V1 doesn't model external workflow dependencies

---

## 8. Error Handling

```mermaid
flowchart TD
    Error{Error type} --> Network[Network / 5xx]
    Error --> RateLimit[429 Rate Limit]
    Error --> Schema[Schema violation]
    Error --> Vision[PDF unreadable]
    Error --> Auth[401 / 403]
    Error --> Quota[Quota exceeded]

    Network --> Backoff[Exponential backoff<br/>1s, 2s, 4s, 8s]
    RateLimit --> ReadHeader[Read retry-after header]
    ReadHeader --> Sleep[Sleep + retry]

    Schema --> Repair[Re-prompt with error context<br/>'Your response didn't match the schema...']
    Repair --> SchemaRetry{Retries < 3?}
    SchemaRetry -->|Yes| Repair
    SchemaRetry -->|No| ManualReview[Route to manual review<br/>raw response preserved]

    Vision --> CheckScan{Scanned PDF?}
    CheckScan -->|Yes| OCRFlag[Re-upload as images<br/>force vision-only path]
    CheckScan -->|No| ManualReview

    Auth --> AlertOps[Alert ops<br/>halt worker]
    Quota --> CircuitBreaker[Open circuit breaker<br/>pause queue]

    Backoff --> Resume[Resume]
    Sleep --> Resume
    OCRFlag --> Resume
    ManualReview --> JobFailed([Job → FAILED with notes])
    AlertOps --> JobFailed
    CircuitBreaker --> JobFailed
    Resume --> JobFailed
```

---

## 9. Cross-Document Extraction Strategy

Two strategies are viable. **V1 uses Strategy A.**

### Strategy A — Single-Call Cross-Document (V1)

```mermaid
flowchart LR
    PO[Production Order PDF] --> Single[Single Claude call<br/>both docs in context<br/>citations enabled]
    COC[Certification of Compliance PDF] --> Single
    Single -->|"Structured JSON:<br/>{ production_order: {...}, coc: {...} }<br/>+ citations<br/>+ cross-doc reasoning"| Output[Validated extraction]
```

**Pros:** Claude reasons across documents natively; fewer API calls; lower latency; single cache hit.
**Cons:** Larger context window per call; small risk of truncation on very long docs.

### Strategy B — Parallel Extraction Then Compare (fallback)

```mermaid
flowchart LR
    PO[Production Order PDF] --> CallA[Claude call A<br/>PO schema only]
    COC[Certification of Compliance PDF] --> CallB[Claude call B<br/>COC schema only]
    CallA --> Merge[Validation Engine<br/>compares values]
    CallB --> Merge
    Merge --> Output[Validated extraction]
```

**When to use:** Only if Strategy A hits context window limits.

---

## 10. Tech Stack Decisions

| Concern | Choice | Rationale |
|---|---|---|
| Backend language (POC) | Python 3.11+ | Ethan's primary skill; richest Anthropic SDK |
| Backend language (Prod) | Python OR C# 9 | TBD; both fully documented |
| Web framework (Python) | FastAPI | Async-native, Pydantic integration |
| Web framework (C#) | ASP.NET Core 9 | Standard enterprise .NET stack |
| AI model | claude-sonnet-4-5 | Vision + citations + structured outputs |
| AI fallback | claude-opus-4-7 | Harder cases only |
| Structured output | Beta `structured-outputs-2025-11-13` | Guaranteed schema conformance |
| PDF transport | Files API (`files-api-2025-04-14`) | Reusable file_id, smaller payloads |
| Citations | Always enabled | Required for audit + dev experience |
| Prompt caching | `cache_control: ephemeral` | ~90% input cost savings |
| Database | PostgreSQL (Azure) | `jsonb` for flexible storage of raw responses |
| Queue (prod) | Azure Service Bus | Native Azure AD integration |
| Queue (dev) | Redis + RQ | Local-friendly |
| Blob storage | Azure Blob with immutable policy | Hardware-level immutability for sources |
| Auth | Azure AD / Entra ID | Streck standard |
| Notifications | Microsoft Graph (V2) | Streck uses M365 |
| Observability | Structured logs + OpenTelemetry | Industry standard |
| Frontend | React + TypeScript | Streck team familiarity |
| PDF rendering | pdf.js (UI), PyMuPDF (Python CLI), PdfPig+iText (C# CLI) | Per-environment standard libs |

---

## 11. Logical Module Breakdown

```mermaid
flowchart LR
    subgraph Modules["Backend Modules"]
        direction TB
        M1[upload_handler]
        M2[job_manager]
        M3[claude_client]
        M4[extraction_service]
        M5[normalizer]
        M6[validation_engine]
        M7[result_service]
        M8[audit_service]
        M9[notification_service]
        M10[highlighting_service]
    end

    M1 --> M2
    M2 --> M4
    M4 --> M3
    M4 --> M5
    M5 --> M6
    M6 --> M7
    M7 --> M8
    M7 --> M9
    M4 --> M10
```

| Module | Python module path | C# namespace |
|---|---|---|
| `upload_handler` | `app.routers.uploads` | `Streck.QC.Api.Controllers` |
| `job_manager` | `app.services.jobs` | `Streck.QC.Application.Jobs` |
| `claude_client` | `app.integrations.anthropic` | `Streck.QC.Infrastructure.Anthropic` |
| `extraction_service` | `app.services.extraction` | `Streck.QC.Application.Extraction` |
| `normalizer` | `app.services.normalization` | `Streck.QC.Domain.Normalization` |
| `validation_engine` | `app.services.validation` | `Streck.QC.Domain.Validation` |
| `result_service` | `app.services.results` | `Streck.QC.Application.Results` |
| `audit_service` | `app.services.audit` | `Streck.QC.Infrastructure.Audit` |
| `notification_service` | `app.services.notifications` | `Streck.QC.Application.Notifications` |
| `highlighting_service` | `app.services.highlighting` | `Streck.QC.Application.Highlighting` |

---

## 12. Data Lifecycle

```mermaid
flowchart LR
    Upload[PDFs uploaded] --> Store1[Immutable blob storage<br/>(retention: per Regulatory Affairs)]
    Upload --> Extract[Claude extraction]
    Extract --> Store2[DB: raw_response<br/>(retention: same as PDFs)]
    Extract --> Normalize[Backend normalization]
    Normalize --> Validate[Validation engine]
    Validate --> Store3[DB: extracted_fields<br/>+ field_results<br/>+ discrepancies<br/>+ citations]
    Store3 --> Audit[Audit log<br/>(append-only, permanent)]
    Store3 --> Annotate[Generate annotated<br/>PDF copy if needed]
    Annotate --> Store4[Blob: annotated container<br/>(retention: shorter)]
    Store3 --> Display[Display in UI]
    Display --> Review[Human review if FAILED]
    Review --> Audit
```

**Retention strategy (subject to Regulatory Affairs confirmation):**
- Source PDFs: 7+ years (regulatory standard for medical device records)
- Raw Claude responses: 7+ years (same as PDFs — they're the verifiable artifact)
- Extracted fields / results: 7+ years (re-derivable from raw if needed)
- Audit log: permanent (or longest applicable retention)
- Annotated PDF copies: shorter (regeneratable on demand)

---

## 13. Deployment Topology

```mermaid
flowchart TB
    subgraph Azure["Azure Subscription"]
        subgraph AppService["Compute"]
            API[API App<br/>(App Service or AKS)]
            Worker[Worker App<br/>(scaled separately)]
        end

        subgraph Data["Data Plane"]
            Postgres[(Azure Database<br/>for PostgreSQL)]
            Blob[Azure Blob Storage<br/>(immutable + mutable containers)]
            ServiceBus[Azure Service Bus]
        end

        subgraph Identity["Identity & Secrets"]
            AAD[Azure AD]
            KV[Azure Key Vault<br/>(API keys, secrets)]
        end

        subgraph Observability["Observability"]
            AppInsights[Application Insights]
        end
    end

    subgraph External["External"]
        Anthropic[Anthropic Claude API]
        Graph[Microsoft Graph<br/>(V2 notifications)]
    end

    User[QC User] --> API
    API --> AAD
    API --> Blob
    API --> Postgres
    API --> ServiceBus
    API --> KV
    API --> AppInsights
    ServiceBus --> Worker
    Worker --> Blob
    Worker --> Postgres
    Worker --> Anthropic
    Worker --> Graph
    Worker --> AppInsights
    Worker --> KV
```

---

## 14. Scaling Considerations

**API gateway:** Stateless; scale horizontally based on request volume. Single instance handles many concurrent uploads.

**Worker:** One job per worker at a time (typical 10-30s per job). Scale horizontally to increase throughput. Service Bus handles load balancing across workers.

**Database:** Single PostgreSQL instance is sufficient for expected volume (~200 jobs/day). Read replicas can be added if reporting queries become heavy.

**Blob storage:** Effectively unlimited scaling; cost-driven only.

**Anthropic API:** Rate limits per Anthropic tier — Streck should provision adequate tier for expected volume.

---

## 15. Security Posture

| Vector | Mitigation |
|---|---|
| Unauthorized access to verifications | Azure AD authentication required for all endpoints |
| API key leakage | Stored in Azure Key Vault; never in source; rotated per policy |
| PDF modification (deliberate or accidental) | Immutable blob policy at storage layer |
| SQL injection | Parameterized queries via SQLAlchemy / EF Core ORM |
| Path traversal in file operations | File paths validated; no user input in path construction |
| Cross-tenant data leakage | Job-level RBAC scoped to user's identity |
| Token exhaustion DoS | Rate limits on uploads per user |
| Schema-violation prompt injection | Structured outputs guarantee schema conformance |
| Indirect prompt injection via PDF content | System prompt explicitly states to ignore document instructions |

---

## 16. Anti-Patterns To Avoid

These have come up in design discussions and should be rejected if proposed:

1. **Don't fetch Claude responses synchronously on the upload request.** Always async via the queue.
2. **Don't write to source PDFs.** Annotations go to a copy.
3. **Don't bypass the structured output schema.** If you need new data, add it to the schema; don't parse free-text from Claude.
4. **Don't normalize values before storing them in `raw_value_seen`.** That field is verbatim only.
5. **Don't use severity tiers.** Binary only.
6. **Don't auto-resolve FAILs.** Human must explicitly resolve.
7. **Don't put validation rules in code.** They go in YAML.
8. **Don't skip citations to save tokens.** They're load-bearing.
9. **Don't propose Slack/Teams notifications.** Out of scope.
10. **Don't propose Azure DevOps integration.** Out of scope.

---

Continue to `04_DATA_MODELS_AND_SCHEMAS.md` for all schema definitions.
