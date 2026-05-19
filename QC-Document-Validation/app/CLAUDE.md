# CLAUDE.md — Application layer

Layered architecture. Modules depend **downward only**:

```
routers/  ──┐
            │
cli/    ────┼──> services/  ──>  integrations/  ──>  external systems
            │
workers/  ──┘
                          │                          │
                          v                          v
                       models/ (Pydantic + ORM — shared by all)
```

## Subdirectory responsibilities

| Dir | What | Imports |
|---|---|---|
| `models/` | Pydantic schemas + SQLAlchemy ORM (source of truth) | enums only |
| `services/` | Pure logic (normalization, validation) + orchestrators | models, integrations |
| `integrations/` | One file per external system; the only place they're touched | models, config |
| `routers/` | HTTP endpoints; thin HTTP↔service translation | services, dependencies, middleware |
| `workers/` | Async queue consumer + cron-style loops (extraction, self-heal, file cleanup) | services, integrations |
| `cli/` | `streck-qc` Click commands | services, integrations |
| `middleware/` | Cross-cutting (auth, request context, rate limit) | config |
| `config.py` | Pydantic Settings from `.env` | — |
| `db.py` | Async SQLAlchemy engine + sessionmaker factory (lifespan wires) | config |
| `main.py` | FastAPI app + lifespan wiring | everything |
| `dependencies.py` | DI providers — the single seam for tests | services, integrations |

## Dependency injection pattern

- `dependencies.py` exposes `get_*` functions for every collaborator
- Routes/services declare `Depends(get_thing)`
- **Production**: providers pull from `app.state` (set in `main.lifespan`)
- **Tests**: `app.dependency_overrides[get_thing] = lambda: Fake()`

This pattern is enforced — never instantiate dependencies inline in a
router or service. See `tests/unit/test_routers.py` for the override
pattern in practice.

## Hard rules

- **Single chokepoint per external system.** AnthropicClient is the only
  caller of the Anthropic SDK. BlobStore is the only caller of Azure
  Blob. No exceptions.
- **No I/O in pure-logic modules.** `normalization.py`, `validation.py`,
  `rule_loader.py` (mostly) — pure functions, testable without mocks.
- **Async all the way down.** SQLAlchemy 2.0 async, asyncpg, redis.asyncio,
  azure-storage-blob.aio. Sync SDKs (Anthropic Files API) wrapped in
  `asyncio.to_thread`.
- **No business logic in routers.** Routers translate HTTP↔services and
  nothing else.
- **No HTTP in services.** Services don't know about FastAPI.

## Adding a new feature

1. Update data shape in `models/extraction.py` (and propagate per
   `models/CLAUDE.md`)
2. Pure logic → new function in `services/<name>.py` with unit tests
3. External system call → new wrapper in `integrations/<name>_client.py`
4. HTTP surface → new route in `routers/<name>.py` + register in `main.py`
5. CLI surface → new command in `cli/commands/<name>.py` + register in
   `cli/__main__.py`
6. Update relevant subdirectory CLAUDE.md if patterns change

## See also

- Routers pattern: `routers/CLAUDE.md`
- Services pattern: `services/CLAUDE.md`
- Chokepoint pattern: `integrations/CLAUDE.md`
- Schema sync chain: `models/CLAUDE.md`
