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
make test                       # unit + replay (~6s, no API cost)
make test-unit                  # unit only
make test-replay                # replay only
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

V1 POC complete. 119 tests passing in ~6s.

**Phase 2 (Make V1 Deployable) is the active phase.** See
`.planning/ROADMAP.md` for the ~35 items. Highest-urgency Sprint 1
covers: `P2.A.1` (DB sessionmaker), `P2.B.1` (queue wiring), `P2.C.1`
(first live Anthropic call), `P2.C.2` (first live Azurite cycle).

After Sprint 1, the app actually serves real traffic end-to-end.
