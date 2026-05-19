# Streck QC Verifier — V1 POC Implementation Summary

**Date:** 2026-05-19
**Status:** All 8 phases of the plan complete. POC is dev-runnable.

## What shipped

A complete end-to-end Python implementation of the V1 scope from
`../../docs/00_START_HERE.md` §"What 'done' looks like for V1":

- Pydantic schemas + SQLAlchemy 2.0 async ORM + psql migration
- Deterministic normalization layer (dates, numerics, strings, lot numbers)
- Hot-reloadable YAML rule loader with strict validation guard
- Pure-function `ValidationEngine` driving per-field PASS/FAIL outcomes
- `AnthropicClient` wrapper (Files API + structured outputs + citations + cache + retries)
- `BlobStore` over Azure Blob (Azurite for local dev)
- `AuditService`, `StubNotificationService`, citation-driven PyMuPDF highlighter
- End-to-end `ExtractionService` orchestrator (composes everything)
- FastAPI app: `/health`, `/api/verifications` (POST + GET),
  `/api/field_results/{id}` (PATCH), `/api/files/{job_id}/{po|coc}` (GET),
  `/debug/jobs/{id}/trace` + `/replay`
- Async `JobQueue` (in-memory + Redis impls) + stateless worker loop
- `streck-qc` Click CLI: 8 commands (extract, highlight, replay, replay-all,
  record, compare-prompts, rules, db); fully implemented for the no-API
  paths; live API paths intact; DB-dependent paths stubbed pending session
  factory wiring
- 3 synthetic fixtures + replay harness + contract-test scaffolding

## Test coverage

- **119 tests passing in ~6 seconds**
- Unit (109): models, normalization, rule loader, validation engine,
  integrations, notifications stub + fake, highlighting, extraction
  orchestrator, FastAPI routers, queue + worker, CLI
- Replay (10): per-field status, overall status, aggregate counts across 3 fixtures
- Contract: scaffolding committed; cassettes captured once real PDFs arrive

## Acceptance criteria

| Check | Result |
|---|---|
| `pytest tests/unit tests/replay` all green | 119 passed |
| `streck-qc rules check` exits 0 | OK — 9 rules valid |
| `streck-qc replay-all` exits 0 | 3 fixtures match expected |
| `python -c "from app.main import app"` enumerates routes | 11 routes |
| `GET /health` → 200 `{"status":"ok","version":"0.1.0"}` | OK |
| Sub-5s feedback loop on unit + replay | ~6s (essentially met) |

## Architectural invariants verified

- ✅ PO is source of truth — validation always compares COC → PO
- ✅ Source PDFs immutable — `highlight_pdf_from_extraction` writes to a copy
- ✅ Binary PASS/FAIL — no severity field anywhere (asserted in test)
- ✅ Citations always on — `AnthropicClient` enables for every document
- ✅ Both verbatim + normalized persisted — `value` vs `raw_value_seen`
- ✅ No PHI handling code anywhere
- ✅ No Slack/Teams — only `INotificationService` + Stub (V1) / Graph (V2)
- ✅ No Azure DevOps integration
- ✅ Rules in YAML with hot reload (not in code)

## Phase 2 progress

**Sprint 1 (2026-05-19):** Foundational wiring landed on
`phase-2-sprint-1`. Commits `bb2e39a` (P2.A.1), `2b94c70` (P2.B.1),
`cedeab3` (P2.C.1 scaffolding), `25a3617` (P2.C.2 scaffolding).

- ✅ `app.state.session_maker` populated by lifespan via new `app/db.py`
  factory; `get_session` no longer raises RuntimeError
- ✅ `app.state.queue = InMemoryJobQueue()` as the dev default;
  `get_job_queue` works end-to-end (test_routers can drop the
  `_StubQueue` override in a future cleanup)
- ⚠️ Live integration tests written but not yet executed (P2.C.1 needs
  ANTHROPIC_API_KEY; P2.C.2 needs Docker)

**Sprint 2 (2026-05-19):** Repos + orchestrator + router surfaces.
Commits `d4ddc64` (P2.A.3 + P2.A.4), `7d25f0b` (P2.D.1), `3a4486d`
(P2.D.2), `8f28653` (P2.E.1), `5c09a6b` (P2.E.3). Plus
`tests/integration/test_db.py` written (P2.A.8 partial — inert until
testcontainers[postgres] lands in pyproject).

- ✅ FieldResultRepo gained `.list(job_id)`; FakeFieldResultRepo mirrors
- ✅ DiscrepancyRepo introduced with full surface
  (create/get/get_by_field_result/set_resolution/list_open). Provider
  in `app/dependencies.py`
- ✅ ExtractionService backfills `lot_number` + `po_number` on the
  parent job row after extraction (P2.D.1)
- ✅ ExtractionService writes one Discrepancy row per FAILed field
  (P2.D.2). Reviewer UI iterates via DiscrepancyRepo.list_open
- ✅ `GET /api/verifications/{id}` now returns real field_results from
  FieldResultRepo.list (no more empty placeholder)
- ✅ `PATCH /api/field_results/{id}` resolves the real Discrepancy via
  `get_by_field_result`, transitions OPEN → RESOLVED, and fires the
  override alert with real lot/field/po/coc values. All "(pending
  repo lookup)" placeholders are gone.
- ⚠️ `tests/integration/test_db.py` covers every repo round-trip against
  ephemeral Postgres. Inert until `testcontainers[postgres]>=4.0`
  added to pyproject + installed.

**Wave A (2026-05-19, parallel-agent track):** 4 background agents
dispatched in a single message closed 8 ROADMAP items.

- ✅ **P2.A.2** (`f30b4cd`) — Alembic wired with `0001_initial` baseline.
  Migration `upgrade()` reads + executes `migrations/0001_initial.sql`
  via `op.execute(Path(...).read_text())` so the DDL stays single-source.
  `make migrate` runs `alembic upgrade head`. Live verification against
  Postgres still gated on Docker (P2.A.8).
- ✅ **P2.A.5–7** (`e31b666`, `56c51ae`, `08799b0`) — `AuditRepo.list`,
  `ExtractionRunRepo.get_for_job`, `JobRepo.list(status=, limit=,
  offset=)` all landed with full FakeRepo parity (added `_insert_seq`
  monotonic counter so `FakeJobRepo` orders newest-first without
  faked timestamps) plus `tests/unit/test_repos_fakes.py`.
- ✅ **P2.B.2** (`1348221`) — Worker `_main()` no longer raises
  `RuntimeError`. Per-job AsyncSession opens from the lifespan
  sessionmaker, repos + `AuditService` are constructed per-job,
  `ExtractionService.process_job` runs, then `session.commit()` /
  `session.rollback()` on success / failure. Engine `dispose()` in the
  outer `finally:`.
- ✅ **P2.B.4** (`92df10c`) — `Settings.worker_backend` with
  `@field_validator` rejecting invalid values; `build_job_queue(settings)`
  factory lives in `app/workers/queue.py` and is called from both
  `app/main.py` lifespan and `extraction_worker._main()`.
- ✅ **P2.H.1** (`b55c2be`) — GitHub Actions workflow on Python 3.11 +
  3.12 matrix; unit+replay is the hard gate, contract + ruff
  `continue-on-error: true` (lint gating is P2.H.4). `coverage.xml`
  uploaded as artifact. Live verification deferred to first push.
- ✅ **P2.H.3** (`a1b4044`) — `.gitattributes` at repo root: `*
  text=auto eol=lf` plus binary markers for PDFs, images, fonts, locks.

**Test count after Wave A: 155 passing** in ~13s (141 → 155, +14).

**Wave B (2026-05-19, parallel-agent track in main working tree):** 3
background agents landed 9 atomic commits across Phase 3's primary V2
features.

- ✅ **P3.A.1–3** (`9ec2dc8`, `c5fbfed`, `cf6aa7d`) — Outlook Graph
  notifications. `GraphMailClient` is the single chokepoint over the
  `msgraph-sdk` SDK; supports both `ClientSecretCredential` and
  `ManagedIdentityCredential`; tenacity retry on `APIError`
  `response_status_code` 429 + 5xx. `OutlookGraphNotificationService`
  builds plain-text bodies per docs/08 §4 + §5. `build_notification_service(settings)`
  factory in `notifications.py` chooses stub vs Graph via
  `NOTIFICATIONS_ENABLED`. Lazy imports of `msgraph` + `azure.identity.aio`
  keep unit tests runnable without the SDK installed. Live send blocked on
  M365 admin provisioning `Mail.Send`; contract cassette deferred to
  P3.A.5.
- ✅ **P3.B.1 + P3.B.2** (`06647d2`, `09b4671`, `5980266`) —
  Self-healing extraction pipeline. `ExtractionFailureRepo` persists
  quarantined rows. `AnthropicClient` catches `pydantic.ValidationError`
  from the SDK's `messages.parse` and re-raises as domain
  `SchemaViolationError(raw_response, validator_message, schema_version)`.
  `ExtractionService._quarantine_schema_violation` inserts the failure
  row and transitions the job to a new bare-string `QUARANTINED`
  status (no `JobStatus` enum exists yet — flagged). `run_self_heal_loop`
  is unit-tested; `_main()` reprompt path is wired but unverified —
  needs live test before cron-on.
- ✅ **P3.C.1–3** (`74c91fc`, `0c203ab`, `ac0051d`) — Downloadable PDF
  reports. `ReportWriter` (PyMuPDF) generates a summary page +
  per-field detail + inlined annotated PO/COC source pages with
  citation rectangles. `GET /api/verifications/{id}/report.pdf`
  streams the result as `attachment`. Per-field values currently
  show `—` since `FieldResultRow` doesn't persist verbatim/normalized
  values — auditor evidence comes from the citation rectangles
  themselves. P3.C.5 (richer auditor variant) will join
  `extracted_fields` + `discrepancies` to fill them in.

**Wave C (2026-05-19, parallel-agent track in ISOLATED WORKTREES):**
2 agents at `.worktrees/c1-idempotency` and `.worktrees/c2-file-cleanup`
landed 3 commits cherry-picked onto `main`. **Zero git races** — worktree
isolation proved its value vs Wave A/B which both hit cross-staging issues.

- ✅ **P3.D.2** (`3b38d37`) — Idempotency on uploads.
  `Idempotency-Key` header + SHA-256(po_bytes ‖ coc_bytes) fingerprint
  via `app/services/idempotency.py::InMemoryIdempotencyStore`. Hit
  returns 200 + prior job_id; mismatch returns 409. Lazy-init DI
  provider in `dependencies.py` avoided touching `main.py` while B1
  was editing it. Durable Redis-backed store deferred (P3.D.2.b).
- ✅ **P2.D.4** (`a93ae22`, `75279bd`) — Anthropic Files API cleanup.
  `AnthropicClient.list_files()` wraps the SDK's `beta.files.list`.
  `app/workers/file_cleanup_worker.py::run_file_cleanup_loop` is a
  pure async loop (timer-driven, not queue-driven) that lists +
  filters by `created_at` age + deletes via the existing
  `delete_file`. Defensive `_coerce_created_at` handles
  Unix-timestamp / ISO-string / `datetime` SDK shapes. Run via
  `python -m app.workers.file_cleanup_worker` (ops cron-scheduled).
  Default 7 days, override via `FILE_CLEANUP_MAX_AGE_DAYS`.

**Test count after Wave B + C: 207 passing** in ~15s (155 → 207, +52).
**Verification verdict: GREEN.** All 10 Phase 3 ROADMAP IDs evidenced
end-to-end (import + sanity + tests + scope-leak diff check).

**Wave D (2026-05-19, parallel-agent worktree track):** 2 agents at
`.worktrees/d1-endpoints` (extending the API surface) and
`.worktrees/d2-debug-router` (hydrating debug-endpoint stubs) landed
4 atomic commits cherry-picked onto `main`. Closes the last open
items in the P2.E router workstream.

- ✅ **P2.E.2** (`bfa2f30`) — `GET /api/jobs?status=...&limit=...&offset=...`
  review-queue listing. New `app/routers/jobs.py`. Defensive
  `_to_summary` mirrors the ORM-vs-Pydantic pattern from
  `verifications.py::_to_dict` so the same handler works against both
  the real `JobRepo.list` and `FakeJobRepo.list`.
- ✅ **P2.E.4** (`ebfb94f`) — `POST /api/jobs/{id}/reissue`. Bulk-resolves
  every open Discrepancy with action=REQUEST_REISSUE + writes a
  `REISSUE_REQUESTED` audit event. `ReissueRequest` Pydantic model
  with `min_length=1` reason; defensive `.strip()` 422 in the handler
  catches whitespace-only.
- ✅ **P2.E.5** (`8bc3735`) — `GET /debug/jobs/{id}/trace`. Hydrated from
  `ExtractionRunRepo.get_for_job` (raw_response + parsed_response),
  `FieldResultRepo.list`, and `AuditRepo.list`. Defensive `_row_attr`
  helper handles both ORM rows (real) and dicts (`FakeAuditRepo.list`
  returns `list[dict[str, Any]]`).
- ✅ **P2.E.6** (`6dd4732`) — `POST /debug/jobs/{id}/replay`. Rebuilds
  `CrossDocumentExtraction.model_validate(run.parsed_response)`, re-runs
  the live `ValidationEngine` against the currently-loaded YAML rules,
  returns the freshly-computed `ValidationReport`. The whole point per
  docs/07 §9.2: prove rule changes against historical extractions
  without spending API tokens.

**Test count after Wave D: 220 passing** in ~19s (207 → 220, +13).
Route count 12 → 14 (+2: new `/api/jobs`, `/api/jobs/{id}/reissue`).
Lint delta 252 → 261 (informational; P2.H.4 still gated on a dedicated
cleanup pass — proposed as Wave E or later). Verification verdict: GREEN.
Worktree isolation pattern continues to deliver zero git races.

**Wave E (2026-05-19, parallel-agent worktree track):** 2 agents at
`.worktrees/e1-rate-limit-metrics` and `.worktrees/e2-retry-counter`
landed 3 atomic commits. Both touched `config.py` + `extraction.py`;
the additive nature of the changes let git auto-merge handle the
cherry-picks. Operational-polish trio shipped.

- ✅ **P2.D.3** (`54cc134`) — Retry-on-transient enforcement.
  `_is_transient_anthropic_error` classifies SDK exceptions
  (`RateLimitError`, `APIConnectionError`, `APITimeoutError`,
  `APIStatusError(status_code>=500)`); `JobRepo.increment_retry` bumps
  the column atomically; on overflow (`>= max_job_retries`) the job
  transitions to bare-string `FAILED_PERMANENTLY` with audit
  `EXTRACTION_DLQ` (the orchestrator returns a synthetic empty
  `ValidationReport` mirroring the quarantine branch — does not
  re-raise so the worker doesn't bubble-to-DLQ on top of the DLQ).
  Non-transient errors bubble unchanged. `FakeAnthropicClient.errors_to_raise`
  FIFO queue added for test injection.
- ✅ **P3.D.1** (`89708bf`) — `RateLimitMiddleware` per-user/per-minute
  token bucket. `InMemoryRateLimitStore` with auto-cleanup of stale
  buckets. 4-tier actor resolution because middleware runs *before*
  routes (so `user_var` ContextVar is usually empty): `user_var` →
  `Authorization` header → `X-Forwarded-For` → `request.client.host`.
  Only `POST`/`PATCH`/`PUT`/`DELETE` enforced; `GET` always allowed.
  `Settings.rate_limit_enabled` (default True) +
  `Settings.rate_limit_per_minute` (default 60). 429 with
  `Retry-After: 60` header on throttle. Increments
  `rate_limit_throttled_total` counter.
- ✅ **P3.D.4** (`f5e1103`) — `MetricsRegistry` pure service +
  `GET /metrics` Prometheus 0.0.4 text endpoint
  (`include_in_schema=False`). Hand-rolled — no `prometheus_client`
  library dep. Counters: `jobs_total{status=...}` wired at
  ExtractionService terminal-state transitions (PASSED/FAILED/QUARANTINED);
  `rate_limit_throttled_total` wired in middleware; further callsites
  (`claude_files_uploaded_total`, etc.) deferred to P5.B.* observability
  sprint. `ExtractionService.__init__` gained optional `metrics` kwarg
  (None → no-op pattern, same as `extraction_failure_repo`).

**Test count after Wave E: 255 passing** in ~14s (220 → 255, +35).
Route count 14 → 15 (+1: `/metrics`). Middleware count 2 → 3
(CORS → RateLimit → JobContext → app, request-execution order).
Lint delta 261 → 269 (informational). Verification verdict: GREEN.

**Wave F (2026-05-19, single-agent worktree track):** Lint cleanup
landed in 4 atomic commits from `.worktrees/f1-lint`. Pure formatting
+ 1 real-bug fix; zero semantic changes elsewhere. P2.H.4 partial:

- ✅ `f0b1f6b` — Autofix sweep across `app/` + `tests/`. Resolved 263
  errors covering UP045 (PEP 604 Optional → `X | None`), UP017
  (`datetime.UTC` over `timezone.utc`), I001 (import order), UP035
  (deprecated imports), UP037 (quoted annotations), F401 (unused
  imports), UP041 (`TimeoutError` alias).
- ✅ `6452e3a` — `pyproject.toml` `[tool.ruff.lint.per-file-ignores]`
  exempts `app/routers/**/*.py` and `app/dependencies.py` from B008
  (function-call-in-default-argument). That rule conflicts with the
  FastAPI `Depends(...)` / `Body(...)` / `Query(...)` idiom.
- ✅ `0db9e5c` — Fixed real F821 bug in `tests/unit/test_repos_fakes.py`:
  `_seed_jobs` annotated with `list[UUID]` but only `uuid4` was
  imported. Hidden at runtime by `from __future__ import annotations`
  (stringified annotations), but caught by `mypy` and any consumer
  using `typing.get_type_hints`. Added `UUID` to the import.
- ✅ `fe05f79` — Mop-up: B904 (`raise X from err`), F841 (unused var
  removed), UP007 (`Union[A, B]` → `A | B`), E702 (split semicolon
  statements). 3 UP042 `str-Enum → StrEnum` migrations in
  `app/models/enums.py` deferred to a future wave with `# noqa: UP042`
  — `StrEnum.__str__` returns the value (`"PASS"`) vs `(str, Enum)`'s
  `"FieldStatus.PASS"`, would ripple through Pydantic serializers.

**Ruff: 269 → 0.** **Tests: 255 → 255** (no regressions). Verification
verdict: GREEN. P2.H.4 (flip CI lint gate from `continue-on-error: true`
→ `false`) is now a 1-line follow-up — a 2-minute commit, not a wave.

**Wave G status (2026-05-19, 4-agent parallel verification):** Read-only
audit, not a code wave. 4 background agents reproduced + verified every
shipped claim. Findings:

- ✅ **Test suite** — `make test` runs 255 passed in ~14s (245 unit +
  10 replay). Confirms POC_SUMMARY count. Ruff: 0 errors. Routes: 15
  registered (matches claim). **Mypy strict: 88 errors in 21 files**
  (mostly missing-annotation on FastAPI router signatures + 3
  `msgraph.generated.*` stub gaps). POC_SUMMARY never claimed mypy
  clean, but `make typecheck` exists as a target — explicitly known
  not-green, future wave can drive this to 0.
- ✅ **HTTP API surface** — Every route (11 application + 4 FastAPI
  auto) exercised via `TestClient` against the same DI overrides used
  by `tests/unit/test_routers.py`. Idempotency PASS: first POST → 202,
  replay with same key+body → 200 + identical `job_id`, replay with
  same key + different body → 409. Rate limit PASS: hammering POSTs
  produces 429 with `Retry-After: 60` past the 60-req/min budget;
  `rate_limit_throttled_total{method,path}` increments on `/metrics`.
- ✅ **`streck-qc` CLI** — 9 of 11 leaf commands exit-0 standalone:
  `rules {check,show,diff}`, `replay`, `replay-all`, `extract --from-json`,
  `highlight` (with `--po-pdf`/`--coc-pdf` flags), `compare-prompts`
  (V1 stub), `db {status,dump}` (V1 stubs). The two gated commands
  (`extract` without `--from-json`, `record`) require
  `ANTHROPIC_API_KEY`. Minor cosmetic: `app/cli/__init__.py` is empty;
  the Click group lives in `app/cli/__main__.py` (no functional impact).
- ✅ **`.planning/MANUAL_USAGE.md` created** (622 lines) — Quickstart
  recipe, per-route curl examples, CLI command surface, operations
  runbook (reading `/metrics`, draining the queue, retrying a
  quarantined job).
- ⚠️ **Doc audit produced 4 HIGH / 9 MED / 7 LOW findings.** All
  resolved in the Wave G docs-sync commit:
  - HIGH: 3 files (`app/CLAUDE.md` middleware row, `app/routers/CLAUDE.md`
    middleware section, `QC-Document-Validation/CLAUDE.md` status block,
    `MANUAL_USAGE.md` middleware notes) claimed inbound order
    `CORS → RateLimit → JobContext → app`. Wrong: Starlette dispatches
    in reverse registration order, so the actual inbound order is
    `JobContext → RateLimit → CORS → app`. Fixed.
  - HIGH: Root `CLAUDE.md` §8 + §9 still referenced `lookup_lot_in_qms`
    as a V2 deliverable; QMS was permanently dropped 2026-05-19.
    Replaced with the M365 admin Mail.Send blocker and a QMS-dropped
    note.
  - HIGH: `tests/CLAUDE.md` Coverage target said 207 tests / ~15s and
    Run section said ~6s. Updated to 255 / ~14s.
  - MED: `app/models/CLAUDE.md` didn't enumerate any repos or mention
    `ExtractionFailureRepo` / bare-string `QUARANTINED` +
    `FAILED_PERMANENTLY` statuses. Added a full ORM table + repo
    inventory and a Job-status-values section linking to backlog
    item #13 (JobStatus enum).
  - MED: `app/services/CLAUDE.md` said "11 ordered steps" but the
    numbered list has 12. Fixed.
  - MED: `app/CLAUDE.md` middleware row only said "(auth, request
    context)". Added rate limit. Also added `db.py` to the
    top-level file table (was missing despite P2.A.1 wiring).
  - MED: `.planning/CLAUDE.md` said "three documents"; there are now
    five (added NEXT_SESSION_PROMPT.md and MANUAL_USAGE.md).
  - MED: Root `CLAUDE.md` §7 said `make test` runs in `~9s`; updated
    to `~14s` to match the 255-test reality.
  - MED: `tests/integration/CLAUDE.md` didn't list the three files in
    the directory. Added an inventory table.

**Test count after Wave G: still 255 passing** (audit-only wave;
no code changes). New file: `.planning/MANUAL_USAGE.md`. Doc files
touched: `CLAUDE.md` (root), `QC-Document-Validation/CLAUDE.md`,
`app/CLAUDE.md`, `app/models/CLAUDE.md`, `app/services/CLAUDE.md`,
`app/routers/CLAUDE.md`, `tests/CLAUDE.md`, `tests/integration/CLAUDE.md`,
`.planning/CLAUDE.md`, `.planning/POC_SUMMARY.md` (this entry),
`.planning/NEXT_SESSION_PROMPT.md`. Verification verdict: GREEN.

## What's deliberately V1-stubbed

Items where the contract is in place but the deep implementation is gated
on stakeholder input from `../../docs/10_OPEN_QUESTIONS_AND_NEEDS.md`:

- **DiscrepancyRepo + ListFieldResultsRepo** — schema is in
  `migrations/0001_initial.sql`; service-layer hookup pending the
  reviewer-UI workstream.
- **Live worker session factory** — `extraction_worker.py` raises a clear
  RuntimeError until the per-job AsyncSession lifecycle is wired (P5 todo).
- **OutlookGraphNotificationService** — DI swap-in path is wired; the
  concrete impl ships in V2 when M365 admin provisions `Mail.Send`
  (file 10 §4.1).
- **Real JWT auth** — `get_current_user` dev-bypass returns
  `dev@streck.local` when `AZURE_AD_AUTHORITY` is empty; JWT validation
  lands when production deployment target is finalized (file 10 §4.3).
- **CLI `db status` / `db dump` / `compare-prompts`** — entry points + arg
  parsing live; full impl needs DB session factory + real PDF fixtures.
- **Contract cassettes** — `pytest tests/contract` skipped; will record
  on first run against a real API key + real PO/COC pair.

## How to run locally

```bash
# 1. Configure
cp .env.example .env
# Edit .env: set ANTHROPIC_API_KEY at minimum

# 2. Tests (no API cost; sub-7s)
make test                          # unit + replay
make test-unit                     # unit only
make test-replay                   # replay only

# 3. Web app + worker (requires docker for postgres/redis/azurite)
make dev                           # docker-compose up + uvicorn --reload
make worker                        # python -m app.workers.extraction_worker

# 4. Dev CLI
streck-qc rules check              # validate YAML
streck-qc rules show               # print rule table
streck-qc replay-all               # regression check (no API)
streck-qc extract <po.pdf> <coc.pdf>            # live extract + annotate
streck-qc extract <po> <coc> --from-json <j>    # no-API replay path
streck-qc record <po> <coc> --name <fx>         # capture new fixture (live)
```

## Commit log

```
b31417c Initial project scaffold with architecture docs
77e4835 models: add Pydantic schemas, SQLAlchemy ORM, and initial migration
e85aa55 services: add deterministic normalizers with parametrized tests
4f5bff3 services: add hot-reloadable YAML RuleLoader with validation guard
3f5055c services: add pure-function ValidationEngine with TDD coverage
(P3)    integrations: add AnthropicClient and BlobStore + config (bring P5a forward)
(P4)    services: add audit, notifications stub, highlighting, and orchestrator
(P5)    api: add FastAPI app, middleware, dependencies, and 5 routers
(P6)    worker: add JobQueue (in-memory + Redis) and extraction worker loop
(P7)    cli: add streck-qc Click entry point and all V1 commands
(P8)    tests: add synthetic fixtures, replay harness, and contract scaffolding
```

## What comes next (post-V1)

In order of expected value:

1. **Real PO/COC fixtures from Ethan + QC** (file 10 §3.1) — unblocks live
   extraction validation, contract cassette capture, `compare-prompts`,
   real prompt iteration. Cannot be done from this codebase alone.
2. **Session factory wiring** — flesh out the SQLAlchemy engine + session
   lifecycle in `main.py` and `extraction_worker.py`. Then `db status` /
   `db dump` / replay UI naturally fill in.
3. **Reviewer UI** (React + TypeScript) — frontend workstream consuming
   the V1 API. Out of scope here.
4. **V2 OutlookGraphNotificationService** — wire once M365 admin
   provisions `Mail.Send` (file 10 §4.1). Stub already in place; DI
   switch via config flag.
5. **V2 `lookup_lot_in_qms` custom tool** — once QMS API access confirmed
   (file 10 §3.3). Architecture pre-built in file 09.
