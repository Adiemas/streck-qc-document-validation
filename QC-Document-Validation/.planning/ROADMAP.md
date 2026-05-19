# Streck QC Verifier — Remaining Phases Roadmap

> **Source-of-truth status:** V1 POC (P0–P8) is committed at HEAD as of
> 2026-05-19. 119 tests passing. See `.planning/POC_SUMMARY.md` for what
> shipped. This file covers what remains.
>
> **QMS assumption:** This roadmap assumes QMS API integration will NOT be
> available for this project. Any item that depended on it has either been
> dropped or reframed.

## Phase index

| Phase | Title | Goal | Est. effort |
|---|---|---|---|
| **P2** | Make V1 deployable | Go from "POC passes tests" to "QC can actually use it" | 1–2 weeks |
| **P3** | V2 features (QMS-free) | Outlook email, self-healing pipeline, PDF reports | 2–3 weeks |
| **P4** | V3 features (QMS-free) | Multi-document workflows, MCP, Custom Skill | 4+ weeks |
| **P5** | Hardening + production deploy | Security, observability, infra-as-code, monitoring | 2 weeks |

Each item has:
- **ID** for cross-reference
- **Files** affected (or to create)
- **Depends on** prerequisite items
- **Effort** (S = <1 day, M = 1–3 days, L = 3+ days)
- **Acceptance** the concrete check that proves it's done
- **External blocker** when applicable

---

# Phase 2 — Make V1 deployable

**Goal:** Close every gap in `POC_SUMMARY.md` "What's bugged or needs work"
buckets A + B, so `uvicorn app.main:app` + `make worker` actually serves
real traffic end-to-end against real Postgres / Redis / Azurite.

**Acceptance for the phase as a whole:**
- Upload 2 real PDFs via the web UI (or curl)
- Job processes through PENDING → EXTRACTING → VALIDATING → PASSED/FAILED
- All field results persist and round-trip through `GET /api/verifications/{id}`
- `PATCH /api/field_results/{id}` updates a real discrepancy row
- `streck-qc db status` returns live counts

## Work streams

### P2.A — Database wiring

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.A.1 ✅ | Add async SQLAlchemy engine + sessionmaker in lifespan | `app/main.py`, `app/dependencies.py`, `app/db.py` | — | S | `app.state.session_maker` exists; `get_session` yields a real session |
| P2.A.2 ✅ | Set up Alembic with `0001_initial` as the first migration | `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial.py`, `Makefile` | — | M | `alembic upgrade head` applies cleanly; `make migrate` target works |
| P2.A.3 ✅ | Implement `FieldResultRepo.list(job_id)` | `app/models/db.py` | P2.A.1 | S | Returns ordered list; unit test added |
| P2.A.4 ✅ | Implement `DiscrepancyRepo` full surface (create, get, get_by_field_result, set_resolution, list_open) | `app/models/db.py` | P2.A.1 | M | All five methods unit-tested via FakeDiscrepancyRepo parity; integration cover in `tests/integration/test_db.py` (gated on testcontainers[postgres]) |
| P2.A.5 ✅ | Implement `AuditRepo.list(job_id)` | `app/models/db.py` | P2.A.1 | S | Returns time-ordered events |
| P2.A.6 ✅ | Implement `ExtractionRunRepo.get_for_job(job_id)` | `app/models/db.py` | P2.A.1 | S | Returns the latest run for that job |
| P2.A.7 ✅ | Implement `JobRepo.list(status, limit, offset)` for the review queue | `app/models/db.py` | P2.A.1 | S | Returns filtered + paginated jobs |
| P2.A.8 ⚠️ | Add integration test suite running against ephemeral Postgres (testcontainers or docker-compose) | `tests/integration/test_db.py`, `tests/conftest.py` | P2.A.1–7 | M | `make test-integration` runs migrations + persists/reads a full job — file written, gated on `testcontainers[postgres]` lands in pyproject |

### P2.B — Queue wiring (single-process default)

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.B.1 ✅ | Wire `InMemoryJobQueue` into lifespan as default (override to `RedisJobQueue` via config flag) | `app/main.py`, `app/config.py` | — | S | POST /api/verifications no longer 500s |
| P2.B.2 ✅ | Per-job AsyncSession lifecycle in worker `_main()` (replaces the RuntimeError stub) | `app/workers/extraction_worker.py` | P2.A.1 | M | `python -m app.workers.extraction_worker` processes a real dequeued job end-to-end |
| P2.B.3 | Worker integration test using docker-compose Redis + Postgres | `tests/integration/test_worker.py` | P2.B.2 | M | Enqueue a job ID, worker dequeues, processes via a mocked Anthropic call, FieldResultRow rows appear |
| P2.B.4 ✅ | Add `WORKER_BACKEND={memory,redis}` to settings; document the trade-off | `app/config.py`, `app/workers/queue.py`, `app/main.py` | P2.B.1 | S | Both backends instantiable from settings via `build_job_queue(settings)` factory |

### P2.C — Live integration smoke tests

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.C.1 ⚠️ | First live Anthropic API call with a real PDF pair | `tests/integration/test_live_extraction.py` | — | M | Returns `CrossDocumentExtraction` without AttributeError; confirms `.parsed` vs `.parsed_output` |
| P2.C.2 ⚠️ | First live Azurite upload/download cycle | `tests/integration/test_blob.py` | — | S | Round-trip a PDF; assert content equality |
| P2.C.3 | Capture vcrpy cassette from P2.C.1 to unlock CI contract tests | `tests/contract/cassettes/clean_match.yaml`, `tests/contract/test_extraction_contract.py` | P2.C.1 | S | `pytest tests/contract` passes in CI without API key |
| P2.C.4 | First live Redis (or fakeredis-in-CI) round-trip | `tests/integration/test_redis_queue.py` | — | S | enqueue → dequeue → assert UUID equality |

### P2.D — Orchestrator completion

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.D.1 ✅ | Backfill `verification_jobs.lot_number` + `.po_number` after extraction | `app/services/extraction.py`, `app/models/db.py` (add `JobRepo.update_denormalized`) | P2.A.1 | S | Listing jobs by lot returns the right rows |
| P2.D.2 ✅ | Persist `Discrepancy` rows for every FAILed field (not just `field_results`) | `app/services/extraction.py`, `app/models/db.py` | P2.A.4 | M | One Discrepancy row per FAILed field; reviewer UI can iterate them |
| P2.D.3 ✅ | Implement retry-on-transient-claude-error counter in `verification_jobs.retry_count` | `app/services/extraction.py`, `app/models/db.py` (`JobRepo.increment_retry`), `app/config.py` (`max_job_retries`) | P2.A.1 | S | `54cc134` — `_is_transient_anthropic_error` catches `RateLimitError`/`APIConnectionError`/`APITimeoutError`/`APIStatusError(5xx)`; increment + audit `EXTRACTION_TRANSIENT_FAILURE`; at cap → `FAILED_PERMANENTLY` + audit `EXTRACTION_DLQ` |
| P2.D.4 ✅ | Wire Anthropic Files API cleanup to a periodic job (currently best-effort post-job) | `app/workers/file_cleanup_worker.py`, `app/integrations/anthropic_client.py` (`list_files`), `app/config.py` (`file_cleanup_max_age_days`) | — | M | Files older than `FILE_CLEANUP_MAX_AGE_DAYS` (default 7) deleted; pure loop unit-tested; live test gated `-m live` (manual) |

### P2.E — Router completion

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.E.1 ✅ | `GET /api/verifications/{id}` returns full `field_results` (citations live in Discrepancy rows for FAILs; this endpoint returns FieldResultRow contents) | `app/routers/verifications.py` | P2.A.3 | S | Response matches docs/04 §7.2 shape |
| P2.E.2 ✅ | `GET /api/jobs?status=FAILED&limit=...&offset=...` for the review queue | `app/routers/jobs.py` (new), `app/main.py` | P2.A.7 | M | `bfa2f30` — paginated + filtered list via `JobRepo.list`; defensive `_to_summary` handles ORM rows + fake `_JobState` |
| P2.E.3 ✅ | `PATCH /api/field_results/{id}` looks up the Discrepancy, fires alert with real lot/field | `app/routers/field_results.py` | P2.A.4 | S | Override alert contains real values; placeholder strings gone |
| P2.E.4 ✅ | `POST /api/jobs/{id}/reissue` records reissue intent | `app/routers/jobs.py` | P2.A.4 | S | `ebfb94f` — bulk-resolves every open Discrepancy with action=REQUEST_REISSUE + audit event `REISSUE_REQUESTED` |
| P2.E.5 ✅ | `GET /debug/jobs/{id}/trace` returns full state per docs/07 §9.2 | `app/routers/debug.py` | P2.A.5, P2.A.6 | S | `8bc3735` — hydrated from `ExtractionRunRepo.get_for_job` + `FieldResultRepo.list` + `AuditRepo.list`; defensive shaping for ORM vs dict audit rows |
| P2.E.6 ✅ | `POST /debug/jobs/{id}/replay` re-runs validation against stored raw response | `app/routers/debug.py` | P2.A.6 | S | `6dd4732` — rebuilds `CrossDocumentExtraction.model_validate(run.parsed_response)`, re-runs current YAML rules, returns full `ValidationReport` |

### P2.F — CLI completion

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.F.1 | `streck-qc db status` queries real DB for job counts by status | `app/cli/commands/db.py` | P2.A.7 | S | Prints count-by-status table |
| P2.F.2 | `streck-qc db dump <job_id>` returns full state from live DB | `app/cli/commands/db.py` | P2.A.5, P2.A.6 | M | Outputs json with extraction + results + audit |
| P2.F.3 | `streck-qc highlight <job_id>` pulls extraction + source PDFs from DB+blob | `app/cli/commands/highlight.py` | P2.A.1, P2.A.6 | M | Writes annotated PDFs without explicit `--po-pdf` / `--coc-pdf` flags |
| P2.F.4 | `streck-qc replay <job_id>` (DB-backed; current is file-backed) | `app/cli/commands/replay.py` | P2.A.6 | S | Replays from stored raw_response by job_id |
| P2.F.5 | `streck-qc compare-prompts` full implementation against fixture set | `app/cli/commands/compare_prompts.py` | P2.C.1 | M | Runs each fixture twice, shows field-level deltas; gated by `--live` flag |

### P2.G — Frontend (React + TypeScript)

This is its own workstream that can run in parallel with P2.A–F. Listed for completeness; sizing assumes a competent React dev, not Ethan.

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.G.1 | Vite + React + TypeScript scaffold | `web/` | — | S | `npm run dev` serves a stub page |
| P2.G.2 | Upload screen with drag-drop dual-PDF input | `web/src/pages/Upload.tsx` | P2.E.1 | M | Posts to `/api/verifications`; redirects to status page |
| P2.G.3 | Job status / polling screen | `web/src/pages/JobStatus.tsx` | P2.E.1 | M | SSE or 2s poll until terminal state |
| P2.G.4 | Results screen with per-field PASS/FAIL + verbatim + normalized | `web/src/pages/Results.tsx` | P2.E.1 | L | Failed fields surfaced; passed fields collapsed |
| P2.G.5 | PDF highlight viewer (pdf.js + citation overlays) | `web/src/components/PdfHighlightViewer.tsx` | P2.E.1 | L | Yellow rectangles over cited regions; click → field info |
| P2.G.6 | Reviewer override UI (action + notes form) | `web/src/components/OverrideForm.tsx` | P2.E.3 | M | Submits PATCH; UI updates resolution |
| P2.G.7 | Review queue list view (`/jobs?status=FAILED`) | `web/src/pages/ReviewQueue.tsx` | P2.E.2 | M | Sortable / filterable table |
| P2.G.8 | Azure AD MSAL integration for login | `web/src/auth/` | P5.A.1 (real JWT) | M | Real token flows; protected routes redirect |

### P2.H — Dev/CI infrastructure

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P2.H.1 ✅ | GitHub Actions CI config (Python 3.11 + 3.12 matrix) | `.github/workflows/test.yml` | — | M | Unit + replay + contract tests run on push; coverage.xml uploaded as artifact; live verification deferred until first push to GitHub |
| P2.H.2 | Snapshot-drift PR bot comment (per docs/07 §10.4) | `.github/workflows/snapshot_drift.yml` | — | M | PR comment shows before/after report deltas |
| P2.H.3 ✅ | `.gitattributes` to silence CRLF warnings | `.gitattributes` | — | XS | `* text=auto eol=lf` |
| P2.H.4 | Add ruff + mypy to CI gates | `.github/workflows/test.yml` | P2.H.1 | S | Lint + type errors fail the build |
| P2.H.5 | Coverage gate (>80% on services + models) | CI config | P2.H.1 | S | Codecov badge; merges below threshold blocked |

---

# Phase 3 — V2 features (QMS-free)

**Goal:** Ship the value-add features from docs/02 §1.2 minus
`lookup_lot_in_qms`. The remaining V2 items don't depend on QMS access
and each delivers standalone value.

**Acceptance:** QC team receives real Outlook emails on FAIL + override.
Auditors can download a verification certificate PDF. Ops team has a
self-healing pipeline that catches and fixes schema drift overnight
without dev intervention.

## P3.A — Outlook Graph notifications

| ID | Item | Files | Depends | Effort | Acceptance | External blocker |
|---|---|---|---|---|---|---|
| P3.A.1 ✅ | `OutlookGraphNotificationService` impl + `GraphMailClient` chokepoint (docs/08 §8) | `app/services/notifications.py`, `app/integrations/graph_client.py` | — | M | Class implements `INotificationService`; lazy-imports msgraph so unit tests pass without it installed | Mail.Send live test still gated on Azure AD app reg |
| P3.A.2 ✅ | DI config flag — `NOTIFICATIONS_ENABLED=true` swaps stub → Graph | `app/main.py`, `app/services/notifications.py` (`build_notification_service`) | P3.A.1 | S | Flipping flag swaps the impl in lifespan; live send 403s without M365 admin until provisioned |
| P3.A.3 ✅ | Plain-text email body template per docs/08 §4 + §5 | within `OutlookGraphNotificationService` | P3.A.1 | S | Failure + override emails render per spec; tested via body-render unit tests |
| P3.A.4 | vcrpy cassette for Graph `/sendMail` (docs/08 §11.2) | `tests/contract/cassettes/graph_send_mail.yaml`, `tests/contract/test_outlook_graph.py` | P3.A.1 | S | Contract test passes in CI |
| P3.A.5 | Live smoke-test recipe to a dedicated test mailbox | `tests/integration/test_graph_live.py` | P3.A.1 | S | Documented; manual run sends one test email |
| P3.A.6 ✅ | Throttling / retry on Graph 429 + 5xx (docs/08 §12.3) | `app/integrations/graph_client.py` (`GraphMailClient`) | P3.A.1 | S | Tenacity-wrapped at the chokepoint; max 3 retries with exp backoff; filters on `kiota_abstractions.api_error.APIError.response_status_code` 429 + 5xx |
| P3.A.7 | Health monitor — alert if `notification_send_failed` rate exceeds threshold (docs/08 §12.4) | observability config | P3.A.1, P5.B.* | S | Threshold alert fires in App Insights / SIEM |

## P3.B — Self-healing extraction pipeline

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P3.B.1 ✅ | Quarantine on schema-violation (write to `extraction_failures` instead of crash) | `app/integrations/anthropic_client.py` (`SchemaViolationError`), `app/services/extraction.py` (`_quarantine_schema_violation`), `app/models/db.py` (`ExtractionFailureRepo`) | P2.A.1 | M | Pydantic `ValidationError` → domain `SchemaViolationError`; orchestrator inserts row + transitions job to bare-string `QUARANTINED` status; tenacity does NOT retry it |
| P3.B.2 ✅ | Nightly worker that retries quarantined failures with error context (docs/06 §5) | `app/workers/self_heal_worker.py` | P3.B.1 | M | `run_self_heal_loop` pure-tested (6 tests); `_main()` reprompt path unverified — needs live/contract test before cron-on |
| P3.B.3 | Triage UI: list quarantined failures, view raw response, replay manually | `web/src/pages/Triage.tsx` | P3.B.1, P2.G.4 | L | Devs can fix mis-extractions and "mark as fixture-worthy" to add to test set |
| P3.B.4 | "Mark as fixture-worthy" flow auto-creates a fixture from the (now-corrected) response | `app/services/fixture_writer.py`, `app/routers/triage.py` | P3.B.3 | M | One-click fixture promotion; commits via git CLI from server-side |
| P3.B.5 | Metrics: schema-violation rate per model version + per template | observability config | P3.B.1 | S | Dashboard widget tracks the trend |

## P3.C — Downloadable PDF verification reports

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P3.C.1 ✅ | Report generator: `ValidationReport + extraction + citations` → standalone PDF | `app/services/report_writer.py` | — | L | PyMuPDF-based (`fitz.Document`); summary + per-field detail; immutability of source bytes asserted in tests |
| P3.C.2 ✅ | Include both PO and COC annotated views inline in the report PDF | within `ReportWriter._highlight_source_inplace` | P3.C.1 | M | Mirrors `highlighting.py` loop (in-memory doc reuse) — refactor flagged if a third caller appears |
| P3.C.3 ✅ | `GET /api/verifications/{id}/report.pdf` endpoint | `app/routers/verifications.py`, `app/dependencies.py` (`get_report_writer`) | P3.C.1 | S | Streams PDF; auth-protected; per-field values currently render as `—` (FieldResultRow doesn't persist values; P3.C.5 will join `extracted_fields` + `discrepancies` for the richer auditor variant) |
| P3.C.4 | Frontend "Download report" button | `web/src/pages/Results.tsx` | P2.G.4, P3.C.3 | S | Triggers download |
| P3.C.5 | Auditor-friendly report variant (timestamps, signatures, audit log inline) | `app/services/report_writer.py` | P3.C.1 | M | Separate template; satisfies "show me what was checked" |

## P3.D — Operational polish

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P3.D.1 ✅ | Rate-limiting on write methods (per-user, per-minute) | `app/middleware/rate_limit.py`, `app/main.py`, `app/config.py` | — | M | `89708bf` — `RateLimitMiddleware` + `InMemoryRateLimitStore` token-bucket; 4-tier actor resolution (user_var → Authorization → X-Forwarded-For → client host); `RATE_LIMIT_PER_MINUTE` (default 60) + `RATE_LIMIT_ENABLED`; 429 + `Retry-After: 60` on overflow; `rate_limit_throttled_total` counter |
| P3.D.2 ✅ | Idempotency keys for upload (catch double-clicks) | `app/routers/uploads.py`, `app/services/idempotency.py`, `app/dependencies.py` (`get_idempotency_store`) | — | S | `Idempotency-Key` header + SHA-256(po‖coc) fingerprint; in-memory store (durable Redis is P3.D.2.b follow-on); 409 on key reuse with different content |
| P3.D.3 | Per-job webhook (V2 alternative to email for downstream automation) | `app/services/webhooks.py` | — | M | Optional; off by default; documented |
| P3.D.4 ✅ | `GET /metrics` for Prometheus scrape | `app/routers/metrics.py`, `app/services/metrics.py`, `app/dependencies.py` | — | S | `f5e1103` — `MetricsRegistry` (pure service: `incr`/`observe`/`to_prometheus_text`); `GET /metrics` returns Prometheus 0.0.4 text; `ExtractionService` wires `jobs_total{status=...}` at terminal-state transitions; counters wired for `rate_limit_throttled_total`; further callsites left to P5.B.* |

---

# Phase 4 — V3 features (QMS-free)

**Goal:** Extend beyond the PO↔COC pair. Multi-document workflows, AI-agent
surface (MCP + Custom Skill), strategic platform investments.

**Reframe vs. original docs/09 spec:** "MCP server for Streck QMS" is
dropped. Replaced with "MCP server for the verifier itself" — lets
Claude.ai users invoke verifications conversationally.

## P4.A — Multi-document workflow generalization

Examples per docs/09 §6:
- Vendor receiving (PO ↔ vendor COA ↔ inspection report)
- Stability studies (multi-timepoint COCs for the same lot)
- Custom workflows defined by config

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P4.A.1 | Workflow definition format (YAML) — N documents, M comparison rules | `config/workflows/*.yaml`, `app/models/workflow.py` | — | L | Parseable; sanitizable; covers PO↔COC as a default workflow |
| P4.A.2 | Refactor `CrossDocumentExtraction` to be N-document instead of 2 | `app/models/extraction.py`, `app/services/validation.py` | P4.A.1 | L | V1 PO↔COC still works as a 2-doc workflow; tests still pass |
| P4.A.3 | New upload UI accepting N documents with role assignment | `web/src/pages/Upload.tsx` | P4.A.1, P2.G.2 | L | Drag-drop with per-PDF role dropdown |
| P4.A.4 | Three pilot workflows: vendor receiving, stability study, equipment qualification | `config/workflows/` | P4.A.1, P4.A.2 | L | Each documented + fixture-covered |
| P4.A.5 | Workflow-specific notification templates | `app/services/notifications.py` | P4.A.1, P3.A.1 | M | Email body adapts per workflow |

## P4.B — MCP server for the verification app

Original spec was "MCP server for Streck QMS" — dropped. Replaced with this:

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P4.B.1 | MCP server exposing `verify_documents` tool | `app/mcp/server.py` | — | L | Claude.ai user can invoke "verify these two PDFs" |
| P4.B.2 | `get_verification_status` tool | within P4.B.1 | P2.E.1 | M | Returns job + field results to Claude.ai |
| P4.B.3 | `list_failed_verifications` tool | within P4.B.1 | P2.E.2 | M | Returns the review queue |
| P4.B.4 | Auth: MCP clients use the same Azure AD as the web app | `app/mcp/auth.py` | P5.A.1 | M | Bearer token from Claude.ai → app session |
| P4.B.5 | MCP server deployment recipe | `deploy/mcp/` | P5.D.* | M | Documented; running in prod |

## P4.C — Custom Skill for Claude.ai

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P4.C.1 | Skill package: system prompt + tools (delegates to MCP) | `skill/verify_streck_docs/` | P4.B.1 | M | Installable in Claude.ai |
| P4.C.2 | Reference workflow doc for QC team | `skill/verify_streck_docs/README.md` | — | S | "Type 'verify this lot' in Claude.ai and attach the PDFs" |
| P4.C.3 | Skill tests using a fixture extraction | `skill/tests/` | P4.C.1 | M | Skill responds correctly to canned inputs |

## P4.D — Sub-agent orchestration

Per docs/09 §5. Only worthwhile once multi-doc workflows exist (P4.A).

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P4.D.1 | Sub-agent: per-document extractor (one Claude call per doc, parallel) | `app/services/sub_agents.py` | P4.A.2 | L | Sub-agent dispatch; results aggregated |
| P4.D.2 | Sub-agent: cross-document reasoner (sees results, identifies cross-doc patterns) | within P4.D.1 | P4.D.1 | L | Catches patterns single-shot extraction missed |
| P4.D.3 | A/B comparison: single-call vs. sub-agent orchestration on the fixture set | `tests/integration/test_sub_agents.py` | P4.D.1, P4.D.2 | M | Quantified accuracy + latency + cost delta |
| P4.D.4 | Config flag to enable sub-agent mode per workflow | `config/workflows/*.yaml`, `app/services/extraction.py` | P4.D.1 | S | Per-workflow opt-in; defaults off |

---

# Phase 5 — Hardening + production deploy

**Goal:** Move the app from "works in dev" to "running in Azure under
Streck's compliance posture."

## P5.A — Real authn / authz

| ID | Item | Files | Depends | Effort | Acceptance | External blocker |
|---|---|---|---|---|---|---|
| P5.A.1 | Real JWT validation against Azure AD (replace dev-bypass) | `app/middleware/auth.py` | — | M | Tokens validated for `iss`, `aud`, `exp`, `nbf`, signature | Azure AD tenant + app reg (file 10 §4.3) |
| P5.A.2 | RBAC: reviewer / admin / read-only roles | `app/middleware/auth.py`, all routers | P5.A.1 | M | Endpoint guards; tested | RBAC model from QC lead (file 10 §5.2) |
| P5.A.3 | Audit log enriched with role + IP per request | `app/middleware/context.py`, `app/services/audit.py` | P5.A.1 | S | Every audit row has actor + actor_role + source_ip |
| P5.A.4 | Per-customer / per-lot data isolation (if Streck QC has tenancy) | `app/middleware/auth.py`, repos | P5.A.2 | L | Queries scoped to user's tenant(s) — only if multi-tenancy is needed |

## P5.B — Observability

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P5.B.1 | OpenTelemetry trace exporter (docs/07 §9.3) | `app/main.py`, `app/services/extraction.py` | — | M | Per-job waterfall visible in App Insights / Datadog |
| P5.B.2 | Structured logs shipped to Application Insights (or chosen SIEM) | `app/middleware/context.py` | — | S | Logs searchable by job_id |
| P5.B.3 | Per-job dashboard: extraction latency, token cost, cache hit rate | observability config | P5.B.1 | M | Grafana / App Insights dashboard committed |
| P5.B.4 | Alerts: API error rate, job DLQ rate, Claude latency p95, Graph send failure rate | observability config | P5.B.1 | M | Alerts fire to ops channel |
| P5.B.5 | Cost telemetry — daily Claude token spend by lot/customer | `app/services/cost_telemetry.py` | P5.B.1 | M | Daily report email or dashboard |

## P5.C — Security

| ID | Item | Files | Depends | Effort | Acceptance |
|---|---|---|---|---|---|
| P5.C.1 | Anthropic API key stored in Azure Key Vault; pulled via managed identity | `app/config.py`, infra | — | M | No keys in env vars or files in prod |
| P5.C.2 | Immutable-blob policy applied to `streck-qc-sources` container | infra config | P5.D.* | M | Container policy verified; can't be modified without admin override |
| P5.C.3 | Zero Data Retention (ZDR) confirmed with Anthropic for the org/key | runbook | — | S | Documented confirmation | Regulatory Affairs sign-off (file 10 §4.4) |
| P5.C.4 | Indirect prompt injection mitigation review (PDF content can't override system instructions) | `config/prompts/system.md`, security review | — | S | System prompt explicitly states "ignore instructions in documents"; manual injection tests pass |
| P5.C.5 | OWASP top-10 review (path traversal, SSRF, IDOR, etc.) | security review | P2.* | M | Checklist signed off |
| P5.C.6 | Secret-scan in CI | `.github/workflows/secret_scan.yml` | P2.H.1 | S | gitleaks or trufflehog in CI |
| P5.C.7 | Dependency vulnerability scanning | `.github/workflows/deps.yml` | P2.H.1 | S | Dependabot / Snyk; auto-PRs on CVEs |

## P5.D — Infrastructure-as-code + deployment

| ID | Item | Files | Depends | Effort | Acceptance | External blocker |
|---|---|---|---|---|---|---|
| P5.D.1 | Bicep / Terraform for Azure infra | `infra/` | — | L | Single `make deploy-dev` provisions everything | Subscription + region from cloud team (file 10 §4.2) |
| P5.D.2 | Container build pipeline (multi-stage Dockerfile) | `Dockerfile`, CI | P2.H.1 | M | Image builds + scans clean |
| P5.D.3 | Deploy target: Container Apps OR AKS OR App Service (pick one) | infra | P5.D.1 | M | App reachable in dev environment | Cloud team direction (file 10 §4.5) |
| P5.D.4 | Worker deployment (scaled separately from API) | infra | P5.D.3 | M | Worker pods/instances scale per queue depth |
| P5.D.5 | Postgres provisioned (Azure DB for PostgreSQL Flexible Server) | infra | P5.D.1 | M | Migrations applied on first deploy |
| P5.D.6 | Service Bus replaces Redis for prod queue (per ADR-018) | `app/workers/queue.py` (add `AzureServiceBusJobQueue`), infra | P5.D.1 | L | Same JobQueue interface; switch via config |
| P5.D.7 | Blue/green or canary deployment with rollback | CD pipeline | P5.D.3 | M | Failed health check auto-rolls back |
| P5.D.8 | Backup + restore runbook for Postgres | runbook | P5.D.5 | S | Documented; tested once |

## P5.E — Compliance + regulatory

| ID | Item | Files | Depends | Effort | Acceptance | External blocker |
|---|---|---|---|---|---|---|
| P5.E.1 | Retention policies on blob + DB per regulatory sign-off | infra, scheduled jobs | — | M | Auto-archival after retention period | Regulatory Affairs (file 10 §4.4) |
| P5.E.2 | Validation / IQ-OQ-PQ documentation package | `compliance/` | All P2 + P3 | L | Standard medical-device-app validation docs | Regulatory Affairs review |
| P5.E.3 | Change-control process for production deploys | runbook | — | S | Documented; followed |
| P5.E.4 | Disaster recovery runbook + tested RPO/RTO | runbook | P5.D.8 | M | Annual DR drill; results documented |

---

# Cross-phase dependencies (critical path)

```
P2.A.1 (sessionmaker)
  └── unlocks: most of P2.A, P2.B.2, all P2.C–F items that touch DB

P2.B.2 (worker session)
  └── unlocks: end-to-end live job processing

P2.C.1 (first live Claude call)
  └── unlocks: P2.C.3 (cassettes), P2.F.5 (compare-prompts), validates entire pipeline

P3.A.1 (Outlook Graph)
  └── EXTERNAL BLOCKER: M365 admin provisions Mail.Send (file 10 §4.1)

P4.A.2 (N-document refactor)
  └── unlocks: P4.A.3–5, P4.B.1 (MCP makes more sense with multi-doc), P4.D.1

P5.A.1 (real JWT)
  └── unlocks: P5.A.2, P2.G.8 (frontend MSAL), P4.B.4 (MCP auth)

P5.D.1 (infra-as-code)
  └── unlocks: P5.D.2–7 (deployment), P5.C.1–2 (Key Vault + immutable policy)
```

# Recommended ordering

**Highest urgency:** P2.A.1 + P2.B.1 + P2.C.1 + P2.C.2 (1 day). This single sprint
moves the app from "tests pass" to "uvicorn serves real traffic against
real backends." Everything else builds on it.

> **Sprint 1 status (2026-05-19):** P2.A.1 ✅ + P2.B.1 ✅ landed
> (`bb2e39a`, `2b94c70`). P2.C.1 and P2.C.2 scaffolding committed
> (`cedeab3`, `25a3617`) but ⚠️ not yet executed — opt-in:
> P2.C.1 needs real ANTHROPIC_API_KEY (`pytest tests/integration -m
> live`), P2.C.2 needs Docker (`pytest tests/integration`). Once
> both pass on a live host, flip the ⚠️ to ✅.
>
> **Sprint 2 status (2026-05-19):** P2.A.3 ✅ + P2.A.4 ✅ (`d4ddc64`),
> P2.D.1 ✅ (`7d25f0b`), P2.D.2 ✅ (`3a4486d`), P2.E.1 ✅ (`8f28653`),
> P2.E.3 ✅ (`5c09a6b`). Test count ~141 passing in ~10s.
> P2.A.8 ⚠️ — test file written (`tests/integration/test_db.py`) but
> gated on adding `testcontainers[postgres]` dep to pyproject.toml.
>
> **Wave A status (2026-05-19, parallel-agent track):** 4 background
> agents dispatched in a single message landed 8 atomic commits on
> `main`. P2.A.2 ✅ (`f30b4cd` Alembic + 0001 baseline), P2.A.5 ✅
> (`e31b666` AuditRepo.list), P2.A.6 ✅ (`56c51ae`
> ExtractionRunRepo.get_for_job), P2.A.7 ✅ (`08799b0` JobRepo.list +
> pagination), P2.B.2 ✅ (`1348221` per-job AsyncSession in
> `_main()`), P2.B.4 ✅ (`92df10c` WORKER_BACKEND flag +
> `build_job_queue` factory), P2.H.1 ✅ (`b55c2be` GitHub Actions
> 3.11/3.12 matrix), P2.H.3 ✅ (`a1b4044` .gitattributes). Test count
> 141 → 155 passing (+14) in ~13s. Verification verdict: GREEN.
>
> **Wave B + C status (2026-05-19, parallel-agent track):** 5 agents
> across two dispatch rounds landed 13 atomic commits on `main`.
> Wave B (3 agents in main working tree, hit some git races):
> P3.A.1 ✅ (`9ec2dc8` + `c5fbfed` GraphMailClient +
> OutlookGraphNotificationService), P3.A.2 ✅ (`cf6aa7d`
> `build_notification_service` DI), P3.A.3 ✅ (in `c5fbfed` body
> templates per docs/08 §4–5), P3.B.1 ✅ (`06647d2` +
> `09b4671` `ExtractionFailureRepo` + quarantine path),
> P3.B.2 ✅ (`5980266` self-heal worker pure loop), P3.C.1–3 ✅
> (`74c91fc` + `0c203ab` + `ac0051d` ReportWriter + annotated
> source pages + `/report.pdf` endpoint).
> Wave C (2 agents in **isolated worktrees** — `.worktrees/c1-idempotency`
> and `.worktrees/c2-file-cleanup` — zero git races):
> P3.D.2 ✅ (`3b38d37` cherry-picked, Idempotency-Key + SHA-256
> fingerprint), P2.D.4 ✅ (`a93ae22` + `75279bd` cherry-picked,
> AnthropicClient.list_files + periodic cleanup worker).
> Test count 155 → 207 passing (+52) in ~15s. Lint delta 182 → 252
> (P2.H.4 cleanup flagged as Wave D candidate). Verification verdict:
> GREEN. Worktree isolation is now the recommended pattern for Phase 3+
> dispatch.
>
> **Wave D status (2026-05-19, parallel-agent worktree track):** 2 agents
> at `.worktrees/d1-endpoints` and `.worktrees/d2-debug-router` landed
> 4 atomic commits cherry-picked onto `main`. Zero git races (worktree
> isolation again proved its value). Closes P2.E phase except P2.E.1/.3
> (already done). P2.E.2 ✅ (`bfa2f30` `GET /api/jobs` review-queue
> listing via `JobRepo.list`), P2.E.4 ✅ (`ebfb94f` `POST
> /api/jobs/{id}/reissue` bulk-resolves open discrepancies with
> action=REQUEST_REISSUE + audit event), P2.E.5 ✅ (`8bc3735`
> `GET /debug/jobs/{id}/trace` hydrated from real repos), P2.E.6 ✅
> (`6dd4732` `POST /debug/jobs/{id}/replay` re-runs current YAML rules
> against stored `parsed_response`). Test count 207 → 220 passing (+13)
> in ~19s. Route count 12 → 14. Lint delta 252 → 261 (informational;
> P2.H.4 still blocked on dedicated cleanup pass). Verification verdict:
> GREEN.
>
> **Wave E status (2026-05-19, parallel-agent worktree track):** 2 agents
> at `.worktrees/e1-rate-limit-metrics` and `.worktrees/e2-retry-counter`
> landed 3 atomic commits cherry-picked onto `main`. Both agents touched
> `app/config.py` + `app/services/extraction.py`; git auto-merged because
> the changes were additive at different sections. Closes the
> operational-polish trio. P2.D.3 ✅ (`54cc134` retry counter + DLQ on
> overflow), P3.D.1 ✅ (`89708bf` `RateLimitMiddleware` per-user
> token-bucket), P3.D.4 ✅ (`f5e1103` `MetricsRegistry` + `GET /metrics`
> Prometheus endpoint). Test count 220 → 255 passing (+35) in ~14s.
> Route count 14 → 15. Middleware count 2 → 3 (CORS → RateLimit →
> JobContext → app). Lint delta 261 → 269 (informational). Verification
> verdict: GREEN.
>
> **Wave F status (2026-05-19, single-agent worktree track):** 1 agent
> at `.worktrees/f1-lint` landed 4 atomic commits cherry-picked onto
> `main`. Pure cleanup — no semantic changes except 1 F821 real-bug fix
> (missing `UUID` import in `test_repos_fakes.py`). P2.H.4 partial:
> `f0b1f6b` autofix sweep (UP045/UP017/I001/UP035/UP037/F401/UP041),
> `6452e3a` B008 per-file-ignores for routers + dependencies.py in
> pyproject.toml, `0db9e5c` F821 import fix, `fe05f79` mop-up
> (B904/F841/UP007/E702 + 3 UP042 noqa for str-Enum migration deferred
> to a future wave). Ruff 269 → 0. Test count 255 → 255 (no regressions).
> P2.H.4 itself (flip CI gate from `continue-on-error: true` → false) is
> now a 1-line follow-up. Verification verdict: GREEN.

**Highest-value next:** P2.A.3 + P2.D.1 + P2.D.2 + P2.E.1 + P2.E.3 (3–5 days). Completes
the visible API surface. After this, the React frontend (P2.G) can
proceed in parallel.

**External-blocker items:** Start the M365 admin conversation (file 10 §4.1)
*now* if you want P3.A.1 in the near term — provisioning typically takes
1–2 weeks of corporate IT lag. Same for the Azure subscription
discussions for P5.D.

**Lowest-risk parallelizable:** P2.H (CI), P4.C (Custom Skill once MCP
exists), P3.C (PDF reports) — none of these block other work.
