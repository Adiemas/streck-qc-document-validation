# CLAUDE.md — Code Directory

You're inside the Python code directory. For **project-level** orientation
(architecture invariants, doc map, working style), see `../CLAUDE.md` at
the repo root.

## Read first

| File | Why |
|---|---|
| `../CLAUDE.md` | Project invariants + working style (2 min read) |
| `.planning/CLAUDE.md` | Explains the 5 planning artifacts (incl. NEXT_SESSION_PROMPT + MANUAL_USAGE) |
| `.planning/POC_SUMMARY.md` | What V1 shipped + what's bugged |
| `.planning/ROADMAP.md` | All remaining phases P2–P5 with ~105 items |
| `../docs/00_START_HERE.md` | Full project memory entry point (only if you need depth) |

## Subdirectory map

| Dir | What | Has CLAUDE.md? |
|---|---|---|
| `app/` | FastAPI app, services, integrations, workers, CLI | ✅ |
| `app/models/` | Pydantic + ORM (source of truth for data shapes) | ✅ |
| `app/services/` | Pure logic + orchestrators | ✅ |
| `app/integrations/` | External system wrappers (single chokepoints) | ✅ |
| `app/routers/` | HTTP endpoints | ✅ |
| `app/workers/` | Background queue + worker loop | ✅ |
| `app/cli/` | `streck-qc` developer CLI | ✅ |
| `app/middleware/` | Cross-cutting (auth, request context) | — (small) |
| `tests/` | unit / replay / contract / integration | ✅ |
| `tests/fixtures/` | (PO, COC) pairs + expected outputs | ✅ |
| `config/` | `validation_rules.yaml` + cached prompts | ✅ |
| `migrations/` | psql DDL — single source for Alembic's `0001_initial` baseline | — (single file) |
| `alembic/` | Alembic env + versions; `make migrate` runs `upgrade head` | — |
| `scripts/` | Standalone tooling (fixture generator, etc.) | — |
| `.planning/` | Implementation plan, POC summary, roadmap | ✅ |

## Common commands

```bash
make test                       # unit + replay (no API, no Docker)
make test-unit                  # unit only
make test-replay                # replay only
make test-integration           # Azurite + Postgres via testcontainers (needs Docker)
make test-live                  # pytest -m live (real Anthropic API; costs money)
make lint                       # ruff
make typecheck                  # mypy

python -m app.cli rules check   # validate YAML
python -m app.cli replay-all    # regression check across all fixtures
python -m app.cli extract <po.pdf> <coc.pdf>            # live API
python -m app.cli extract <po> <coc> --from-json <j>    # no-API path

make dev                        # docker-compose up + uvicorn --reload
make worker                     # python -m app.workers.extraction_worker
```

## Status (as of 2026-05-19)

V1 POC + Phase 2 Sprints 1, 2 + Wave A + Wave B + Wave C + Wave D + Wave E + Wave F merged to `main`.

**What now works end-to-end against fakes:**
- FastAPI lifespan wires async SQLAlchemy engine + sessionmaker
  (P2.A.1) and `build_job_queue(settings)` picks `InMemoryJobQueue` or
  `RedisJobQueue` based on `WORKER_BACKEND` (P2.B.1, P2.B.4)
- Repos: `FieldResultRepo.list` (P2.A.3), full `DiscrepancyRepo` with
  `get_by_field_result` join (P2.A.4), `AuditRepo.list` (P2.A.5),
  `ExtractionRunRepo.get_for_job` (P2.A.6), `JobRepo.list(status=,
  limit=, offset=)` (P2.A.7), all with full Fake parity
- Alembic with `0001_initial` baseline that executes
  `migrations/0001_initial.sql`; `make migrate` runs `upgrade head`
  (P2.A.2)
- Extraction worker `_main()` opens a per-job AsyncSession from the
  lifespan sessionmaker, constructs repos + `AuditService` per-job,
  commits/rolls back on success/failure — no more `RuntimeError` stub
  (P2.B.2)
- Orchestrator backfills lot_number/po_number after extraction (P2.D.1)
  and persists a Discrepancy row per FAILed field (P2.D.2)
- `GET /api/verifications/{id}` returns real field_results (P2.E.1);
  `PATCH /api/field_results/{id}` resolves the real Discrepancy via
  `get_by_field_result` and includes lot/field in the override alert (P2.E.3)
- Review-queue surface: `GET /api/jobs?status=...&limit=...&offset=...`
  via `JobRepo.list` (P2.E.2); `POST /api/jobs/{id}/reissue` bulk-resolves
  open discrepancies with `REQUEST_REISSUE` + audit event (P2.E.4)
- Debug router fully hydrated: `GET /debug/jobs/{id}/trace` returns real
  `raw_response` + `parsed_response` + `field_results` + `audit_log` from
  the corresponding repos (P2.E.5); `POST /debug/jobs/{id}/replay`
  re-runs current YAML rules against stored `parsed_response` and
  returns a fresh `ValidationReport` (P2.E.6)
- Retry-on-transient enforcement: `_is_transient_anthropic_error`
  classifies `RateLimitError`/`APIConnectionError`/`APITimeoutError`/
  `APIStatusError(5xx)`; `JobRepo.increment_retry` bumps the counter;
  overflow transitions to bare-string `FAILED_PERMANENTLY` + audit
  `EXTRACTION_DLQ` (P2.D.3). `max_job_retries` default 3.
- Per-user rate-limit middleware (`RateLimitMiddleware`) with in-memory
  token-bucket; 429 + `Retry-After: 60` past `RATE_LIMIT_PER_MINUTE`
  (default 60) (P3.D.1). Registered between CORS and JobContext;
  because Starlette reverses registration order on the way in, the
  inbound execution order is `JobContext → RateLimit → CORS → app`.
- Prometheus `/metrics` endpoint backed by `MetricsRegistry` pure
  service; counters `jobs_total{status=...}`,
  `rate_limit_throttled_total` wired (P3.D.4). Further callsite wiring
  deferred to P5.B.* observability sprint.
- CI: GitHub Actions on Python 3.11 + 3.12 matrix; unit+replay is the
  hard gate, `coverage.xml` uploaded as artifact (P2.H.1); repo-root
  `.gitattributes` enforces LF + binary handling (P2.H.3)
- Outlook Graph notifications: `GraphMailClient` chokepoint +
  `OutlookGraphNotificationService` (P3.A.1); `build_notification_service`
  swaps stub ↔ Graph via `NOTIFICATIONS_ENABLED` (P3.A.2); plain-text
  bodies per docs/08 §4 + §5 (P3.A.3). Lazy SDK imports; live send
  blocked on M365 admin's Mail.Send permission.
- Self-healing extraction: `ExtractionFailureRepo` quarantines
  `pydantic.ValidationError`-class failures via domain
  `SchemaViolationError` (P3.B.1); `self_heal_worker` retries
  quarantined rows with the validator error appended to the prompt
  (P3.B.2). New bare-string `QUARANTINED` job status.
- Downloadable PDF reports: `ReportWriter` (PyMuPDF) generates
  summary + per-field + annotated PO/COC source views (P3.C.1, P3.C.2);
  `GET /api/verifications/{id}/report.pdf` streams the result (P3.C.3).
- Idempotency on uploads: `Idempotency-Key` header + SHA-256 content
  fingerprint via `InMemoryIdempotencyStore` — 200 on duplicate, 409 on
  key-reuse with different content (P3.D.2).
- Anthropic Files cleanup: `AnthropicClient.list_files()` +
  `file_cleanup_worker` periodic loop; `FILE_CLEANUP_MAX_AGE_DAYS`
  (default 7) (P2.D.4). Run via `python -m app.workers.file_cleanup_worker`.
- Integration test scaffolding: live Anthropic (P2.C.1, opt-in via
  `-m live`) + Azurite (P2.C.2, testcontainers) + Postgres repo
  round-trips (P2.A.8, testcontainers).

**What still needs work in Phase 2:**
- CLI completion against real DB (P2.F)
- React frontend (P2.G) — independent workstream
- Remaining CI infra: snapshot-drift PR bot (P2.H.2), coverage gate
  (P2.H.5). **P2.H.4 lint cleanup ✅ (Wave F)** — flipping CI from
  `continue-on-error: true` → `false` is the trivial 1-line follow-up.

**Open Phase 3 work:**
- P3.A.4–7: Graph cassette recording, live smoke test, throttle/retry
  observability — gated on M365 admin
- P3.B.3: Triage UI for quarantined extractions (frontend)
- P3.B.4: "Fixture-worthy" promotion flow
- P3.B.5: Schema-violation rate metrics — now buildable on top of the
  Wave E `MetricsRegistry`
- P3.C.4: Frontend "Download report" button
- P3.C.5: Auditor-friendly report variant (join `extracted_fields` +
  `discrepancies` for richer per-field values)
- P3.D.3: Per-job webhook (alt to email)

**Test count: 255 passing** in ~14s. See `.planning/ROADMAP.md` for the full list.
