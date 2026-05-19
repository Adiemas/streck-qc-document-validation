# Streck QC Verifier — V1 POC Implementation Plan

> **For future sessions:** This plan is intentionally pointer-heavy. The full
> code specs live in `../../docs/04` and `../../docs/05`. Don't re-derive them
> — read the relevant section and translate it. The plan owns *order*,
> *commit boundaries*, *test discipline*, and *checkpoints*. The docs own
> *what the code should look like*.
>
> **Workflow:** TDD for pure-logic phases (P2). Each phase ends with a commit
> using the message format below. Run `make test` between phases.

**Goal:** Build the V1 Streck QC Document Verifier per the architecture in
`docs/00`–`docs/10`. Single-call Claude extraction of PO+COC PDFs, deterministic
field-by-field PASS/FAIL validation, citations + highlighting, audit log,
stubbed Outlook notifications, dev CLI, replay harness.

**Architecture:** FastAPI + async Anthropic SDK (structured outputs + Files API
betas, citations always on) → async normalizer + pure validation engine reading
hot-reloadable YAML → Postgres for jobs/runs/results/audit + Azure Blob for
immutable PDFs → Redis queue + worker (Service Bus in prod) → Stub
NotificationService (V2 = Graph) → Click CLI for the dev loop. Layered:
`routers → services → integrations`.

**Tech Stack:** Python 3.11+ · FastAPI · `anthropic` SDK · Pydantic v2 ·
SQLAlchemy 2.0 async · asyncpg · Redis + RQ · Azure Blob (Azurite local) ·
PyMuPDF · structlog · tenacity · watchdog · Click + Rich · pytest + vcrpy +
pytest-asyncio.

**Commit style:** `<scope>: <imperative summary>` where scope is one of
`models`, `services`, `integrations`, `api`, `worker`, `cli`, `tests`,
`config`, `docs`. Each commit must leave `make test` green where applicable.

---

## Phase order & dependency graph

```
P0 (done) ─┬─> P1 (data models) ─┬─> P2 (pure logic: norm, validate, rule loader)
           │                     │
           │                     └─> P3 (integrations: Anthropic, blob)
           │
           └─> P5a (config) ─> P5b (FastAPI main + middleware)
                                              │
P1 + P2 + P3 ─> P4 (services: extraction orchestrator, audit, notifications, highlighting, jobs, results)
                                              │
                                              v
                                    P5c (routers) ─> P6 (worker + queue)
                                              │
                                              v
                                            P7 (CLI)
                                              │
                                              v
                                  P8 (fixtures + replay harness + contract tests)
```

P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8. P5a + P5b can run anytime after P1.

---

## P1 — Data Layer (foundation)

**Spec:** file 04 §2 (Pydantic), §5 (DDL).

**Files:**
- Create: `app/models/enums.py` — `FieldStatus`, `ComparisonType`, `ResolutionAction`
- Create: `app/models/extraction.py` — `Citation`, `ExtractedField`, `ProductionOrderExtraction`, `COCExtraction`, `CrossDocumentExtraction`, `FieldResult`, `ValidationReport`, `VerificationJob`, `Discrepancy`, `AuditEvent`
- Create: `app/models/db.py` — SQLAlchemy 2.0 async ORM tables matching file 04 §5 DDL; minimal repo classes (`JobRepo`, `ExtractionRunRepo`, `FieldResultRepo`, `AuditRepo`, `DiscrepancyRepo`)
- Create: `migrations/0001_initial.sql` — straight copy of file 04 §5 DDL for psql import

**Tests:**
- Create: `tests/unit/test_models.py` — assert model_dump_json/round-trip works for `CrossDocumentExtraction`; assert enum values match strings expected by JSON Schema

**Steps:**
- [ ] Write `enums.py` exactly from file 04 §2 (string-valued enums)
- [ ] Write `extraction.py` exactly from file 04 §2; verify Pydantic v2 syntax (`model_dump`, `model_validate`)
- [ ] Write minimal `db.py` ORM (just tables + 1-method-each repos: `get`, `create`, `update_status`, `insert_many`); leave session factory wiring to P5
- [ ] Write `tests/unit/test_models.py` — round-trip a hand-built `CrossDocumentExtraction` through `model_dump_json` → `model_validate_json`
- [ ] Run: `pytest tests/unit/test_models.py -v` → PASS
- [ ] Commit: `models: add Pydantic schemas, SQLAlchemy ORM, and initial migration`

---

## P2 — Pure logic (TDD)

**Spec:** file 05 §9 (normalization), §10 (validation), §18 (rule loader); file 07 §6 (test patterns).

This phase is **strict TDD**: failing test first, then minimal implementation, then commit per module.

### P2a — Normalization

**Files:**
- Create: `app/services/normalization.py` — `normalize_date`, `normalize_numeric`, `normalize_string`, `normalize_lot_number`
- Create: `tests/unit/test_normalization.py`

**Steps:**
- [ ] Write `tests/unit/test_normalization.py` with parametrized cases from file 07 §6.1 (date formats + numerics + unparseable)
- [ ] Run pytest → FAIL (module not yet exists)
- [ ] Implement `app/services/normalization.py` from file 05 §9 verbatim
- [ ] Run pytest → PASS
- [ ] Commit: `services: add deterministic normalizers with parametrized tests`

### P2b — Rule loader

**Files:**
- Create: `app/services/rule_loader.py` — `RuleLoader` (watchdog-based hot reload + validation)
- Create: `tests/unit/test_rule_loader.py`

**Steps:**
- [ ] Write `tests/unit/test_rule_loader.py` — load `config/validation_rules.yaml`, assert `loader.rules` matches expected list; assert invalid YAML doesn't crash (preserves previous rules); skip watchdog test for now (filesystem events are flaky in CI)
- [ ] Run → FAIL
- [ ] Implement `RuleLoader` from file 05 §18 + file 07 §7 validation guard
- [ ] Run → PASS
- [ ] Commit: `services: add hot-reloadable YAML RuleLoader with validation guard`

### P2c — Validation engine

**Files:**
- Create: `app/services/validation.py` — `ValidationEngine`
- Create: `tests/unit/test_validation.py`
- Create: `tests/unit/builders.py` — `build_extraction(po_overrides, coc_overrides)` factory

**Steps:**
- [ ] Write `tests/unit/builders.py` for `CrossDocumentExtraction` synthesis
- [ ] Write `tests/unit/test_validation.py` covering the four key cases from file 07 §6.1: matching → PASS, date format difference → PASS after normalization, real mismatch → FAIL, missing field on COC → FAIL
- [ ] Run → FAIL
- [ ] Implement `ValidationEngine` from file 05 §10 verbatim (pure, no I/O)
- [ ] Run → PASS
- [ ] Commit: `services: add pure-function ValidationEngine with TDD coverage`

---

## P3 — Integrations

**Spec:** file 05 §6 (Anthropic client); file 03 §3.15 + file 04 §1 (blob).

### P3a — Anthropic client

**Files:**
- Create: `app/integrations/anthropic_client.py` — `AnthropicClient` (upload_pdf, delete_file, extract_cross_document) with tenacity retries, prompt caching, citations enabled
- Create: `tests/unit/test_anthropic_client.py` — instantiation + system prompt loading only (no API calls)

**Steps:**
- [ ] Write `AnthropicClient` from file 05 §6 verbatim
- [ ] Write smoke test: construct client, assert `system_prompt` non-empty, assert `BETAS` includes the two known beta headers
- [ ] Commit: `integrations: add AnthropicClient wrapper with prompt caching and retries`

### P3b — Blob storage

**Files:**
- Create: `app/integrations/blob_storage.py` — `BlobStore` (upload, download, close); supports Azurite via connection string; immutability via container policy (configured out-of-band per file 02 ADR-007)
- Create: `tests/unit/test_blob_storage.py` — instantiation + URL construction; live azurite tests gated behind `-m live`

**Steps:**
- [ ] Implement `BlobStore.from_connection_string(...)` + async `upload(path, stream, immutable: bool)` returning blob URL, `download(url) -> bytes`, `close()`
- [ ] Smoke test: instantiate from the Azurite dev connection string
- [ ] Commit: `integrations: add async BlobStore over azure-storage-blob`

---

## P4 — Application services

**Spec:** file 05 §11 (extraction), §16 (highlighting), §17 (audit); file 08 §6, §7 (notifications interface + stub).

### P4a — Audit + Notifications stub + Jobs/Results repos

**Files:**
- Create: `app/services/audit.py` — `AuditService.record(...)`
- Create: `app/services/notifications.py` — `INotificationService` ABC, `FailedFieldInfo` dataclass, `StubNotificationService`
- Expand: `app/models/db.py` — flesh out `JobRepo`, `ExtractionRunRepo`, `FieldResultRepo`, `DiscrepancyRepo`
- Create: `tests/unit/test_notifications_stub.py` — assert stub logs but does not raise
- Create: `tests/fakes/notification_service.py` — `FakeNotificationService` (per file 08 §11.1)

**Steps:**
- [ ] Implement services and tests
- [ ] Commit: `services: add audit log, stub notification service, and test fakes`

### P4b — Highlighting

**Files:**
- Create: `app/services/highlighting.py` — `highlight_pdf_from_extraction(...)`
- Create: `tests/unit/test_highlighting.py` — synthesize a tiny PDF (PyMuPDF), build extraction with known citations, run highlight, assert output PDF has annotations on the expected page

**Steps:**
- [ ] Implement per file 05 §16 / file 07 §4.3
- [ ] Write a synthetic-PDF-based unit test
- [ ] Commit: `services: add citation-driven PDF highlighter (PyMuPDF)`

### P4c — Extraction orchestrator

**Files:**
- Create: `app/services/extraction.py` — `ExtractionService.process_job(job_id)`
- Create: `tests/unit/test_extraction_service.py` — uses `FakeNotificationService`, in-memory repos, mocked AnthropicClient that returns a hand-built `CrossDocumentExtraction`; asserts notify-on-FAIL and not-on-PASS

**Steps:**
- [ ] Implement per file 05 §11 verbatim
- [ ] Write tests using fakes/mocks (don't call live API)
- [ ] Commit: `services: add ExtractionService orchestrator with fake-driven tests`

---

## P5 — HTTP API

**Spec:** file 05 §4 (main), §5 (config), §13–§15 (routers); file 07 §9.2 (debug router).

### P5a — Config

**Files:**
- Create: `app/config.py` — `Settings` (BaseSettings) per file 05 §5

**Steps:**
- [ ] Implement verbatim; commit alone if convenient
- [ ] Commit: `config: add Pydantic Settings loader`

### P5b — Middleware + main

**Files:**
- Create: `app/middleware/context.py` — `JobContextMiddleware`, `job_id_var` ContextVar, `add_context` structlog processor (file 07 §9.1)
- Create: `app/middleware/auth.py` — `get_current_user` dependency. **V1: dev-mode bypass** returning a static user when `AZURE_AD_AUTHORITY` is empty; real JWT validation deferred to V2 deploy
- Create: `app/main.py` — FastAPI app per file 05 §4

**Steps:**
- [ ] Implement; verify `uvicorn app.main:app` starts without error (no DB needed for `/health`)
- [ ] Commit: `api: add FastAPI app, lifecycle, structlog middleware, dev-mode auth bypass`

### P5c — Routers

**Files:**
- Create: `app/routers/uploads.py`, `verifications.py`, `field_results.py`, `files.py`, `debug.py`
- Create: `tests/unit/test_routers.py` — FastAPI TestClient happy paths with mocked services

**Steps:**
- [ ] Implement each router from file 05 §13–§15 + file 07 §9.2
- [ ] Write TestClient tests for `POST /api/verifications` (returns 202 + job_id), `GET /api/verifications/{id}`, `PATCH /api/field_results/{id}`
- [ ] Commit: `api: add upload/verification/field-results/files/debug routers with TestClient tests`

---

## P6 — Worker + queue

**Spec:** file 05 §12 (worker); file 03 §3.6 (queue contract).

**Files:**
- Create: `app/workers/queue.py` — `RedisJobQueue.from_url(...)` with `enqueue(job_id)`, `dequeue(timeout)`, `send_to_dlq(job_id, reason)`
- Create: `app/workers/extraction_worker.py` per file 05 §12
- Create: `tests/unit/test_queue.py` — fakeredis-backed enqueue/dequeue round-trip

**Steps:**
- [ ] Implement queue
- [ ] Implement worker entry point
- [ ] Worker test: spy on `ExtractionService.process_job` calls
- [ ] Commit: `worker: add RedisJobQueue and extraction worker entry point`

---

## P7 — Developer CLI

**Spec:** file 07 §3.

**Files:**
- Create: `app/cli/__main__.py` — Click group per file 07 §3.3
- Create: `app/cli/commands/extract.py`, `highlight.py`, `replay.py`, `replay_all.py`, `record.py`, `compare_prompts.py`, `rules.py`, `db.py`

**Steps:**
- [ ] Implement `cli/__main__.py` Click group + registration
- [ ] Implement `extract` per file 07 §3.3 (uses AnthropicClient — gated behind `--no-api` mode for tests)
- [ ] Implement `replay`, `replay-all` (no API; reads stored fixtures)
- [ ] Implement `rules check` (validates `validation_rules.yaml`)
- [ ] Implement `highlight`, `record`, `compare-prompts`, `db status` stubs (full impl can land later; entry point + arg parsing is enough for V1)
- [ ] Commit: `cli: add streck-qc Click entry point and all V1 commands`

---

## P8 — Test infrastructure + first fixture

**Spec:** file 07 §5 (fixtures), §6.2 (replay), §6.3 (contract).

**Constraint:** No real PO/COC PDFs available yet (file 10 §3.1). Build the harness with **synthetic** fixtures.

**Files:**
- Create: `tests/conftest.py` — pytest fixtures: `rule_loader`, `engine`, async event loop policy
- Create: `tests/fixtures/01_synthetic_clean_match/po.pdf` + `coc.pdf` (generate with PyMuPDF), `raw_response.json`, `expected_extraction.json`, `expected_report.json`, `README.md`
- Create: `tests/fixtures/02_synthetic_date_format_normalizes/...` (PO date `03/15/2027`, COC date `15-Mar-2027`)
- Create: `tests/fixtures/03_synthetic_real_mismatch/...` (off-by-10-days expiration FAIL)
- Create: `tests/replay/test_replay.py` per file 07 §6.2
- Create: `tests/contract/test_extraction_contract.py` per file 07 §6.3 — cassette stub only, real cassette captured later
- Create: `scripts/generate_synthetic_fixtures.py` — reproducible synthesis

**Steps:**
- [ ] Write the synthesizer script; generate the 3 fixtures
- [ ] Write the replay harness
- [ ] Run `pytest tests/replay -v` → 3 PASS
- [ ] Write contract test scaffolding (cassettes get captured when real fixtures arrive)
- [ ] Commit: `tests: add synthetic fixture suite, replay harness, and contract test scaffolding`

---

## Acceptance for V1 POC

Run after all phases:

- [ ] `make test` → all unit + replay tests green, sub-5s
- [ ] `streck-qc rules check` → OK
- [ ] `python -c "from app.main import app; print(app.routes)"` → enumerates expected routes
- [ ] `uvicorn app.main:app --port 8000 &` then `curl localhost:8000/health` → `{"status":"ok","version":"0.1.0"}`
- [ ] Final commit: `docs: add post-implementation summary to .planning/`

---

## Out of scope for this plan (deferred per docs/02 §1.4 + docs/09)

- Live Anthropic integration testing on real PDFs (gated on file 10 §3.1)
- Frontend React app (separate workstream)
- Microsoft Graph notification implementation (V2; file 08 §8)
- Custom tool use (`lookup_lot_in_qms`) — V2 per ADR-014
- Azure infrastructure-as-code
- Full RBAC (V1 uses dev-mode auth bypass)
- C# port (file 06 reference only)
- Trend analytics dashboard (different developer)
