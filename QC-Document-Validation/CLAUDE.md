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
| `migrations/` | psql DDL (Alembic comes in P2.A.2) | — (single file) |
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

V1 POC + Phase 2 Sprints 1 and 2 complete on `phase-2-sprint-1` branch.

**What now works end-to-end against fakes:**
- FastAPI lifespan wires async SQLAlchemy engine + sessionmaker
  (P2.A.1) and InMemoryJobQueue (P2.B.1)
- Repos: FieldResultRepo.list (P2.A.3) + full DiscrepancyRepo
  (P2.A.4) with `get_by_field_result` join
- Orchestrator backfills lot_number/po_number after extraction (P2.D.1)
  and persists a Discrepancy row per FAILed field (P2.D.2)
- `GET /api/verifications/{id}` returns real field_results (P2.E.1);
  `PATCH /api/field_results/{id}` resolves the real Discrepancy via
  `get_by_field_result` and includes lot/field in the override alert (P2.E.3)
- Integration test scaffolding: live Anthropic (P2.C.1, opt-in via
  `-m live`) + Azurite (P2.C.2, testcontainers) + Postgres repo
  round-trips (P2.A.8, testcontainers).

**What still needs work in Phase 2:**
- Alembic wiring around `migrations/0001_initial.sql` (P2.A.2)
- Worker per-job AsyncSession lifecycle — `_main()` still raises (P2.B.2)
- `WORKER_BACKEND={memory,redis}` flag (P2.B.4)
- Remaining repos: AuditRepo.list, ExtractionRunRepo.get_for_job,
  JobRepo.list (P2.A.5–7)
- More endpoints: review queue list, reissue, debug trace/replay
  (P2.E.2, P2.E.4–6)
- CLI completion against real DB (P2.F)
- React frontend (P2.G) — independent workstream
- CI infrastructure (P2.H)

See `.planning/ROADMAP.md` for the full list.
