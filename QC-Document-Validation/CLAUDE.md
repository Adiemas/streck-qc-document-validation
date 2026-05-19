# CLAUDE.md — Code Directory

You're inside the Python code directory. For **project-level** orientation
(architecture invariants, doc map, working style), see `../CLAUDE.md` at
the repo root.

## Read first

| File | Why |
|---|---|
| `../CLAUDE.md` | Project invariants + working style (2 min read) |
| `.planning/CLAUDE.md` | Explains the 3 planning artifacts |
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

V1 POC + Phase 2 Sprints 1, 2 + Wave A merged to `main`.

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
- CI: GitHub Actions on Python 3.11 + 3.12 matrix; unit+replay is the
  hard gate, `coverage.xml` uploaded as artifact (P2.H.1); repo-root
  `.gitattributes` enforces LF + binary handling (P2.H.3)
- Integration test scaffolding: live Anthropic (P2.C.1, opt-in via
  `-m live`) + Azurite (P2.C.2, testcontainers) + Postgres repo
  round-trips (P2.A.8, testcontainers).

**What still needs work in Phase 2:**
- More endpoints: review queue list, reissue, debug trace/replay
  (P2.E.2, P2.E.4–6)
- CLI completion against real DB (P2.F)
- React frontend (P2.G) — independent workstream
- Remaining CI infra: snapshot-drift PR bot (P2.H.2), lint+mypy gates
  (P2.H.4), coverage gate (P2.H.5)

**Test count: 155 passing** in ~13s. See `.planning/ROADMAP.md` for the full list.
