# 02 — Requirements & Decisions
## Streck QC Document Verification System

> Purpose of this file: Capture every requirement and every architectural decision made during planning, with the *reasoning* behind each. Future sessions should treat this file as the authoritative answer to "why was this designed this way?" and refer to it before proposing changes.

---

## 1. Functional Requirements

### 1.1 Must have (V1)

| # | Requirement |
|---|---|
| FR-1 | User can upload two PDFs (Production Order + Certification of Compliance) in a single session |
| FR-2 | System extracts a defined set of fields from each PDF using Claude vision + structured outputs |
| FR-3 | System normalizes date formats and other representational differences before comparison |
| FR-4 | System produces a per-field **PASS** or **FAIL** result — no severity tiers |
| FR-5 | System provides **citations** for every extracted field, traceable to page and verbatim quote |
| FR-6 | If any field fails, the job is marked FAILED and routed to a review queue |
| FR-7 | Reviewers can see source PDF rendered at the cited page with the cited region highlighted |
| FR-8 | Reviewers can record one of: COC_INCORRECT, REQUEST_REISSUE, FALSE_POSITIVE, ESCALATE |
| FR-9 | All actions are captured in an append-only audit log |
| FR-10 | Notifications fire (stubbed in V1) when a job FAILs and when a failure is overridden |
| FR-11 | Source PDFs are stored read-only and never modified |
| FR-12 | Both verbatim and normalized values are persisted for every field |
| FR-13 | Validation rules live in YAML config and can be edited without redeploy (hot-reload) |
| FR-14 | Raw Claude responses are persisted for replay and audit |
| FR-15 | Developer CLI can run extraction on local PDFs and produce annotated PDF copies |

### 1.2 Should have (V2)

| # | Requirement |
|---|---|
| FR-16 | Outlook email notifications wired via Microsoft Graph (replaces V1 stub) |
| FR-17 | Custom tool: `lookup_lot_in_qms` for three-way match (PO ↔ COC ↔ QMS) |
| FR-18 | Self-healing extraction pipeline (nightly review of schema-validation failures) |
| FR-19 | Downloadable static PDF verification reports |

### 1.3 Could have (V3+)

| # | Requirement |
|---|---|
| FR-20 | Multi-document workflows (vendor receiving, stability studies, etc.) |
| FR-21 | MCP server exposing Streck QMS |
| FR-22 | Custom Skill for QC team to invoke verification from Claude.ai directly |
| FR-23 | Sub-agent orchestration for complex workflows |

### 1.4 Out of scope (explicitly excluded)

| # | Excluded item | Reason |
|---|---|---|
| OOS-1 | Severity tiering of failures (CRITICAL/HIGH/MEDIUM/LOW) | Binary pass/fail by design |
| OOS-2 | Modification of source PDFs in any way | Read-only invariant |
| OOS-3 | PHI / patient data handling, HIPAA-specific controls | Business records only |
| OOS-4 | Trend analytics / dashboarding | Owned by a different developer |
| OOS-5 | Batch API processing | Real-time use case, not async |
| OOS-6 | Azure DevOps work item creation | Email-only notification path |
| OOS-7 | Slack notifications | Outlook email only |
| OOS-8 | Microsoft Teams notifications | Outlook email only |
| OOS-9 | Auto-correction of COC documents | Always human-reviewed |
| OOS-10 | Replacing the existing QMS | This app supplements, not replaces |

---

## 2. Non-Functional Requirements

### 2.1 Performance
- **NFR-1:** Single-pair verification (upload → result displayed) completes within 30 seconds for typical 1-3 page documents.
- **NFR-2:** Anthropic API latency target: < 15 seconds for the extraction call.
- **NFR-3:** UI poll/SSE interval: 1-2 seconds.

### 2.2 Reliability
- **NFR-4:** Transient API failures (rate limit, 5xx) retry with exponential backoff, max 3 attempts.
- **NFR-5:** Schema validation failures (Claude returned non-conforming JSON) retry up to 3 times with error feedback, then route to dead-letter queue.
- **NFR-6:** Jobs are idempotent — re-running validation against a stored raw response always produces the same result.

### 2.3 Auditability
- **NFR-7:** Every API call to Claude is logged with token usage, latency, model, and cache hit info.
- **NFR-8:** Every reviewer action is captured in append-only audit log with timestamp, user, and rationale.
- **NFR-9:** Raw Claude responses are preserved for at least the retention period of source PDFs.

### 2.4 Security & Confidentiality
- **NFR-10:** All access requires Azure AD authentication.
- **NFR-11:** Source PDFs stored in blob with immutable-blob policy enabled.
- **NFR-12:** Anthropic API key stored in a secrets manager (Azure Key Vault or equivalent), never in source.
- **NFR-13:** Confidentiality is "business records" level — no PHI handling required, but data should not leak across customers/lots.

### 2.5 Cost
- **NFR-14:** Prompt caching enabled to reduce input token cost ~90% on repeated calls.
- **NFR-15:** Cost target: < $0.10 per verification at normal volume.

### 2.6 Maintainability
- **NFR-16:** Validation rules expressed in YAML, editable without code change or redeploy.
- **NFR-17:** Project structure follows Clean Architecture conventions (separation of API / Application / Domain / Infrastructure).
- **NFR-18:** Comprehensive test coverage with deterministic replay tests as the primary suite.

---

## 3. Architectural Decisions (with reasoning)

Each decision below is captured as an **ADR-style entry**: what was decided, what alternatives were considered, why this choice was made.

### ADR-001: Single-call cross-document extraction (over two parallel calls)

**Decision:** Claude is given both PDFs in a single Messages API call. The structured output schema contains both `production_order` and `coc` field groups; Claude extracts and reasons about both documents simultaneously.

**Alternatives considered:**
- Two parallel calls, one per document, with a separate comparison step in our code
- Sequential calls (one PDF first, then the other with the first's extracted values as context)

**Why this choice:**
- Cross-document reasoning is more accurate when Claude sees both PDFs at once (it can spot patterns like "the COC's lot number has a suffix stripped" that a single-doc call would miss).
- Fewer API round trips → lower latency.
- Single point of structured output validation.
- Prompt caching applies cleanly to the system prompt + schema across calls.

**Tradeoffs accepted:**
- Larger context window usage per call. For typical 1-3 page documents this is well within limits; for unusually long documents we'd revisit.
- Single point of failure on the API call (mitigated by retry logic).

**Reconsider if:** Context window pressure becomes a real constraint, or if extraction accuracy on one document type can be improved by isolating it.

---

### ADR-002: Files API (over base64 inline)

**Decision:** PDFs are uploaded to Anthropic's Files API to obtain a `file_id`, then referenced by ID in messages.create calls.

**Alternatives considered:**
- Base64 encoding the PDFs inline in every message
- URL-based document references

**Why this choice:**
- Reusable `file_id` for follow-up calls (e.g. ad-hoc Q&A about a document) without re-uploading.
- Smaller request payloads.
- Plays well with prompt caching.
- Streck's PDFs are not publicly hosted, ruling out URL-based references.

**Tradeoffs accepted:**
- Files API is in beta (requires beta header).
- 24-hour file lifecycle requires a cleanup job.

**Reconsider if:** The Files API beta is sunsetted or replaced with a different mechanism.

---

### ADR-003: Structured outputs (over plain tool use)

**Decision:** Use Anthropic's Structured Outputs feature (beta) with a Pydantic model (or C# record) defining the extraction schema. The API returns guaranteed-conformant JSON.

**Alternatives considered:**
- Plain `tool_use` with a single extraction tool
- Prompt engineering for "return only JSON" with retry-on-parse-failure logic
- Instructor library (third-party wrapper)

**Why this choice:**
- Eliminates the "Claude returned malformed JSON" failure mode entirely.
- Pydantic/record-based schema definition keeps Python and C# implementations in sync.
- Reduces retry complexity in the orchestrator.
- Equivalent to OpenAI's strict mode — known good pattern.

**Tradeoffs accepted:**
- Feature is in beta (requires beta header `structured-outputs-2025-11-13`).
- Limited to Sonnet 4.5+ models.

**Reconsider if:** Structured outputs are deprecated or significantly changed.

---

### ADR-004: Citations always enabled

**Decision:** Citations are turned on for every extraction call, every document. The schema includes a `citation` field on every `ExtractedField`.

**Alternatives considered:**
- Citations only for fields that fail (lazy/on-demand)
- Citations only in production, off in dev for speed
- No citations; rely on Claude's reasoning notes

**Why this choice:**
- Citations are **load-bearing** for both auditability and developer experience. Turning them off in dev would create surprise behavior in prod.
- Token overhead is small relative to the value.
- The dev CLI tooling depends on citations existing for every field.
- Reviewers expect to click any field and see provenance.

**Tradeoffs accepted:**
- Slightly higher output token count.
- Schema is slightly more complex (every field is wrapped in an `ExtractedField` envelope rather than being a bare value).

**Reconsider if:** Anthropic changes citation format incompatibly.

---

### ADR-005: Binary PASS/FAIL per field (no severity)

**Decision:** Validation produces a binary outcome per field: PASS or FAIL. No CRITICAL/HIGH/MEDIUM/LOW tiers anywhere in the system (schema, database, UI, notifications).

**Alternatives considered:**
- Four-tier severity (matching common bug-tracking conventions)
- Two-tier (HIGH / LOW)
- Numeric severity 1-5

**Why this choice (Ethan's explicit reasoning):**
- Severity is subjective and product-dependent.
- A mismatch is a mismatch; severity tiers tempt auto-resolution of "low severity" cases, which defeats the purpose.
- Simpler model is easier to audit.
- The team doesn't want to encode subjective judgment in the app.

**Tradeoffs accepted:**
- All failures are surfaced equally — review queue may be more heterogeneous.
- No automatic prioritization in the UI; reviewers see them in submission order or by lot.

**Reconsider if:** Operational data shows that failures cluster into categories with materially different urgency.

---

### ADR-006: Production Order is always the source of truth

**Decision:** When validating the COC against the Production Order, the Production Order is treated as authoritative. The COC is what's being verified; mismatches imply the COC is wrong.

**Alternatives considered:**
- Bidirectional verification (either document could be "right")
- Three-way verification with QMS as tiebreaker (V2+ feature)

**Why this choice:**
- Production Order is generated upstream, lives close to (or in) the QMS.
- COC is downstream, generated separately, more prone to transcription errors.
- Simple model: "is the COC right? compare to the PO."
- Resolution actions are framed around fixing the COC (COC_INCORRECT, REQUEST_REISSUE).

**Tradeoffs accepted:**
- If the PO is wrong, the system won't catch it (the COC might be "incorrectly correct").
- Edge case mitigated by V2 QMS lookup (ADR-014 below).

**Reconsider if:** Production data shows the PO is sometimes the document with the error.

---

### ADR-007: Source PDFs are immutable

**Decision:** Uploaded PDFs are stored in Azure Blob Storage with an **immutable-blob policy** for the retention period. The app reads them; it never modifies them. Annotated copies for highlighting are produced as *new* files in a sibling location.

**Alternatives considered:**
- Mutable storage with versioning
- Re-uploadable storage (allow corrections)

**Why this choice:**
- Regulatory compliance — source PDFs are the canonical record.
- Hardware-level guarantee via immutable-blob policy means accidental modification is technically impossible.
- Clear audit story: "we received exactly this PDF; here it is."

**Tradeoffs accepted:**
- If a user uploads the wrong PDF, they can't replace it — they have to start a new job. This is the right behavior for compliance.
- Storage cost is slightly higher (no compaction of old versions).

**Reconsider if:** Regulatory guidance changes.

---

### ADR-008: Normalization in the matching layer, not the source

**Decision:** Date and numeric values are normalized to canonical form (`value` field, ISO 8601 for dates) **only for comparison**. The verbatim string is preserved in `raw_value_seen`. Source PDFs are not modified.

**Alternatives considered:**
- Normalize on the source (modify the PDF to fix date format) — rejected, violates ADR-007
- Don't normalize; require exact string match — rejected, doesn't handle date format variation
- Normalize during display only — rejected, doesn't help comparison

**Why this choice:**
- Cleanest separation: source data is immutable, comparison uses canonical form, display shows both.
- Reviewers always see what the document actually said.
- Comparison logic is simple: `po_field.value == coc_field.value`.

**Tradeoffs accepted:**
- Schema is slightly more complex (every field has both `value` and `raw_value_seen`).
- Storage doubles for string fields.

---

### ADR-009: Validation rules in YAML config (not code)

**Decision:** Field-by-field comparison rules live in `config/validation_rules.yaml`. QC can edit this file to adjust rules without a code deploy. Application supports hot-reload via file watcher.

**Alternatives considered:**
- Rules in code (require deploy for changes)
- Rules in database (admin UI for QC to edit)
- Rules in environment variables

**Why this choice:**
- YAML is human-editable; QC team members can review/adjust rules.
- File watcher gives near-instant feedback during dev.
- Database-driven rules would require a separate admin UI — over-engineered for V1.

**Tradeoffs accepted:**
- YAML syntax errors are runtime concerns (mitigated by `streck-qc rules check` CLI).
- Rule changes are coupled to deploys in V1 if hot-reload isn't enabled in prod.

---

### ADR-010: Outlook email notifications, stubbed in V1

**Decision:** Two notification events (verification FAILED, override recorded) emit Outlook emails via Microsoft Graph API. V1 stubs this with logging only; V2 wires the real Graph integration.

**Alternatives considered:**
- SMTP relay through Streck's mail server
- Microsoft Teams notifications
- Slack notifications
- In-app notifications only (no email)

**Why this choice:**
- Streck uses M365 — Outlook is the team's primary email.
- Microsoft Graph is the modern, supported path for service-account email sending.
- Stubbing in V1 avoids blocking on M365 admin provisioning.
- Interface-based design lets unit tests assert "an email *would have* been sent" without mocking SMTP.

**Tradeoffs accepted:**
- V1 ships without actual notifications — reviewers must check the app or get notified by other means.
- V2 requires Azure AD app registration with `Mail.Send` application permission.

**Explicitly rejected:** Teams and Slack — Ethan explicitly stated Outlook only.

---

### ADR-011: Prompt caching on system prompt + schema

**Decision:** The system prompt and structured output schema are marked with `cache_control: {type: ephemeral}` to enable Anthropic's prompt caching feature.

**Alternatives considered:**
- No caching (simpler, but ~10x more expensive)
- 60-minute TTL cache (slightly higher write cost, longer hits)

**Why this choice:**
- 5-minute TTL is sufficient for bursty review patterns.
- ~90% input token savings on cache hits.
- Trivial to enable.

**Tradeoffs accepted:**
- 25% premium on first call (cache write).
- Cache eviction means infrequent volume gets no benefit; that's fine.

---

### ADR-012: PostgreSQL with jsonb for storage

**Decision:** PostgreSQL with `jsonb` columns for raw Claude responses, citations, and parsed extractions. Structured columns for fields commonly queried (job status, lot number, etc.).

**Alternatives considered:**
- SQL Server (Streck may use it elsewhere)
- MongoDB
- Pure-relational schema (no JSON)

**Why this choice:**
- `jsonb` indexing in Postgres is mature; can query inside JSON when needed.
- Hybrid relational + JSON gives flexibility for schema evolution without DB migrations.
- Azure Database for PostgreSQL is well-supported.

**Tradeoffs accepted:**
- Streck may need a SQL Server option if Azure environment standardizes on it. Both work; Postgres is the default recommendation. The data model can be ported to SQL Server with minor syntax changes.

**Reconsider if:** Streck's data platform team has a strong preference for SQL Server.

---

### ADR-013: Python OR C# for production, Python for POC

**Decision:** Build the POC in Python (FastAPI + Anthropic SDK). Decide between Python and C# (ASP.NET Core) for production after the POC validates the architecture.

**Alternatives considered:**
- C# only (matches team's primary stack)
- Python only (matches Ethan's primary skill)
- Node.js / TypeScript (matches team's secondary stack)

**Why this choice:**
- Ethan is most fluent in Python; POC velocity matters.
- Anthropic's Python SDK is the most mature.
- The architecture is language-agnostic — porting to C# later is straightforward (C# implementation guide is comprehensive in `06_CSHARP_IMPLEMENTATION_GUIDE.md`).
- Decision deferred to give the team time to weigh ops/maintenance fit.

**Tradeoffs accepted:**
- Possible rewrite from Python POC to C# production if that's the eventual choice.
- Documentation needs to cover both languages (it does — see files 05 and 06).

---

### ADR-014: Stay deterministic in V1; defer custom tools to V2

**Decision:** V1 uses only the Messages API with structured outputs. No custom tool use, no Agent SDK, no MCP servers, no Skills. V2 introduces selective custom tools (most notably `lookup_lot_in_qms`).

**Alternatives considered:**
- Agent SDK orchestration from day one
- MCP server for QMS in V1
- Custom tool use in V1

**Why this choice:**
- Deterministic pipeline is predictable, testable, debuggable.
- Adding agentic behavior in V1 multiplies failure modes for unclear benefit.
- The QMS API may not exist yet — building a tool for it would be speculative.
- Each Claude platform feature has a clear "when to add it" trigger; none of those triggers fire in V1.

**Tradeoffs accepted:**
- V1 is a single-call extraction without external system consultation. If the COC contains errors that match the PO (both wrong in the same way), V1 won't catch it. V2 QMS lookup addresses this.

See `09_CLAUDE_PLATFORM_ROADMAP.md` for the V2/V3 platform progression.

---

### ADR-015: Anthropic Sonnet 4.5 as default model

**Decision:** Use `claude-sonnet-4-5` as the default extraction model. Fall back to `claude-opus-4-7` for documents that Sonnet struggles with.

**Alternatives considered:**
- Opus 4.7 default (better reasoning, higher cost)
- Haiku for cost optimization

**Why this choice:**
- Sonnet 4.5 supports structured outputs, citations, vision — full feature set.
- Cost/quality balance is right for this workload.
- Opus is overkill for typical 1-3 page document pairs.

**Tradeoffs accepted:**
- Some edge-case documents may require Opus fallback (handled by orchestrator with model parameter).

---

### ADR-016: FastAPI for Python implementation

**Decision:** FastAPI as the Python web framework.

**Alternatives considered:**
- Flask
- Django
- Starlette directly

**Why this choice:**
- Native async support (matches the Anthropic SDK's async patterns).
- Pydantic-first — same models drive request validation and Claude structured output.
- Auto-generated OpenAPI docs.
- Familiar to Python developers.

---

### ADR-017: ASP.NET Core 9 for C# implementation

**Decision:** ASP.NET Core 9 with Clean Architecture project layout.

**Alternatives considered:**
- .NET 8 (more conservative version)
- Minimal API style instead of MVC controllers

**Why this choice:**
- .NET 9 is current LTS-adjacent and stable.
- Clean Architecture matches typical enterprise C# patterns Streck's team will recognize.
- Controllers (vs minimal APIs) give clearer DI patterns for the team's experience level.

---

### ADR-018: Azure Service Bus for queue (prod), Redis for local dev

**Decision:** Azure Service Bus for the production job queue. Redis (with RQ in Python or BullMQ in TypeScript / a simple Postgres-backed queue in C#) for local development.

**Alternatives considered:**
- Postgres-based queue (e.g., pgmq) for prod
- RabbitMQ
- Storage Queues

**Why this choice:**
- Azure Service Bus integrates cleanly with Azure AD service identities.
- Native dead-letter queue support.
- Streck's existing Azure footprint.
- Redis locally avoids needing an Azure dev environment.

---

## 4. The Field Set (Schema)

The fields the system extracts and validates. Confirm against actual Streck templates; this is a reasonable starting point.

| Field | On PO | On COC | Comparison rule (V1 default) |
|---|---|---|---|
| `lot_number` | ✅ | ✅ | exact |
| `product_code` | ✅ | ✅ | exact |
| `product_name` | ✅ | ✅ | semantic (whitespace/case-insensitive) |
| `manufacture_date` | ✅ | ✅ | date (normalize then exact) |
| `expiration_date` | ✅ | ✅ | date (normalize then exact) |
| `completion_date` | ✅ | ✅ | date (normalize then exact) |
| `quantity_produced` | ✅ | ✅ | numeric (canonical decimal) |
| `unit_of_measure` | ✅ | ✅ | exact |
| `po_number` | ✅ | ✅ (as reference) | prefix (COC may add prefix or suffix) |
| `customer_name` | optional | ✅ | semantic |
| `qc_approver` | n/a | ✅ COC-only | n/a (captured, not compared) |
| `coc_issue_date` | n/a | ✅ COC-only | n/a (captured, not compared) |

---

## 5. Validation Comparison Types

The validation engine supports these comparison types (in `validation_rules.yaml`):

| Type | Behavior |
|---|---|
| `exact` | After trim, both sides identical |
| `semantic` | After whitespace and case normalization, both sides identical |
| `date` | Parse both, normalize to ISO 8601, compare equal |
| `numeric` | Parse both as decimals (strip commas, whitespace), compare equal |
| `prefix` | One side starts with the other (handles lot number suffix conventions) |

Custom comparison logic for a specific field should be added as a new comparison type, not by special-casing.

---

## 6. Job States

The job state machine has these final and intermediate states:

| State | Meaning | Terminal? |
|---|---|---|
| `PENDING` | Uploaded, awaiting worker pickup | No |
| `EXTRACTING` | Worker is calling Claude | No |
| `EXTRACTION_RETRY` | Transient failure, retrying | No |
| `VALIDATING` | Claude returned; running validation engine | No |
| `PASSED` | All fields passed | **Yes** |
| `FAILED` | One or more fields failed; in review queue | No |
| `IN_REVIEW` | Reviewer has opened the record | No |
| `RESOLVED` | Reviewer recorded an action | **Yes** |
| `EXTRACTION_FAILED` | Non-recoverable error during extraction | No |
| `DEAD_LETTER` | Retries exhausted; ops to investigate | **Yes** |
| `CANCELLED` | User cancelled before processing | **Yes** |

---

## 7. Cost & Volume Assumptions

These are estimates pending real volume data from Streck.

| Dimension | Assumption |
|---|---|
| Daily verification volume | 20-200 jobs/day initially; scale TBD |
| Average document size | 1-3 pages, < 5 MB |
| Average extraction input tokens | ~5,000-15,000 (both PDFs + prompt + schema) |
| Average extraction output tokens | ~1,500-3,000 |
| Cache hit rate target | > 80% (system prompt + schema reused) |
| Cost per verification | < $0.05 with caching enabled |
| Monthly cost target | < $300 at 200/day, 20 days/month |

---

## 8. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Claude misreads a field, returns wrong value confidently | Medium | High | Citations let reviewer verify; confidence scoring on every field |
| Claude returns malformed JSON | Low | Medium | Structured outputs guarantees conformant JSON; retry on the rare failure |
| Anthropic API outage | Low | High | Retry with backoff; circuit breaker; jobs queue and resume |
| Cost spike from prompt growth | Low | Medium | Token usage logged per call; alerts on budget threshold |
| QMS data drift (V2) makes lookups stale | Medium | Medium | V2 tool design includes cache TTL; QMS is authoritative |
| Reviewer fatigue from false positives | Medium | Medium | Rule tuning via YAML hot-reload; track override rate per field |
| Source PDF accidentally modified | Very Low | Critical | Immutable blob policy at storage layer |
| Schema drift between Python/C#/SQL | Medium | Medium | Single source of truth in file 04; codegen possible |

---

## 9. Open Questions (Decisions Pending)

These are items that need Streck-internal input before final resolution.

| # | Question | Owner | Blocking? |
|---|---|---|---|
| Q-1 | Are PO/COC templates fully standardized, or are there template variants per product line? | QC team | Affects schema rigidity |
| Q-2 | What date formats does Streck actually encounter in production? | QC team | Affects normalization tests |
| Q-3 | Confirmed retention period for source PDFs, raw responses, audit log? | Regulatory Affairs | Affects storage policy |
| Q-4 | Is Zero Data Retention (ZDR) required for Anthropic? | Regulatory Affairs / IT Security | Affects API config |
| Q-5 | Does Streck's QMS expose a usable REST API? | IT / QMS team | Gates V2 tool |
| Q-6 | Who owns the Azure AD app registration with `Mail.Send` permission? | M365 admin | Gates V2 notifications |
| Q-7 | Production deployment target — App Service, AKS, Container Apps? | DevOps | Affects deploy patterns |
| Q-8 | Final decision: Python or C# for production? | Ethan + team | Affects scope of porting work |
| Q-9 | Sprint cadence and team capacity available for this project? | Ethan | Timeline planning |
| Q-10 | Sample real PO + COC pairs available for fixtures? | Ethan / QC team | Gates fixture creation |

See `10_OPEN_QUESTIONS_AND_NEEDS.md` for the full status and recommended unblocking order.

---

## 10. Things That Look Like Decisions But Aren't

These are commonly-asked-about things where the "decision" is actually deferral or "no opinion yet":

- **Specific Azure region** — TBD, presumably Streck's standard region.
- **Specific resource naming conventions** — TBD, follow Streck IT standards.
- **Auth flow specifics** — Azure AD assumed, exact token flow TBD.
- **Frontend framework version** — React + TypeScript assumed, specific framework (Next.js? plain React?) TBD.
- **Logging destination** — Structured logging assumed (structlog/Serilog); destination (Application Insights? a SIEM?) TBD.

These should be filled in as Streck provides specifics.

---

Continue to `03_SYSTEM_ARCHITECTURE.md` for the technical architecture.
