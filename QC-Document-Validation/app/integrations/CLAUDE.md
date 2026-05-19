# CLAUDE.md — Integration wrappers

**One file per external system. Single chokepoint per system.**

## Current

| File | Wraps | Used by |
|---|---|---|
| `anthropic_client.py` | Anthropic SDK (Files API + structured outputs + citations); raises domain `SchemaViolationError` on Pydantic validation failure (P3.B.1); exposes `list_files()` for cleanup (P2.D.4) | `ExtractionService`, CLI `extract`, `file_cleanup_worker`, `self_heal_worker` |
| `blob_storage.py` | `azure-storage-blob.aio` | Upload router, orchestrator |
| `graph_client.py` | `msgraph-sdk` + `azure.identity.aio` (`ClientSecretCredential` / `ManagedIdentityCredential`); tenacity retry on `APIError` 429 + 5xx | `OutlookGraphNotificationService` (V2 only) |

## Future (per ROADMAP)

| Planned file | Wraps | Phase |
|---|---|---|
| `service_bus_client.py` | `azure-servicebus` | P5.D.6 (prod queue) |
| `qms_client.py` | ~~Streck QMS~~ | **DROPPED** — QMS out of scope |

## Why single chokepoints

Every API has cross-cutting concerns. Concentrating them in one place:

- **Retries** — tenacity decorator on the wrapper method only
- **Caching** — Anthropic prompt cache flags applied once
- **Telemetry** — token / latency / cost logging in one spot
- **Beta headers** — declared as class constants, applied to every call
- **Async wrapping** — sync SDK methods wrapped in `asyncio.to_thread`;
  call sites never see the sync details
- **Schema swap** — when a Pydantic model changes, only the wrapper
  changes the call signature
- **SDK version swap** — only one file touches the SDK; easy upgrade

## Rules

- **Never call the SDK from services/, routers/, workers/, or cli/.**
  Always go through the wrapper via dependency injection.
- **Async surface.** Even if the underlying SDK is sync, the wrapper
  method is `async`. Use `asyncio.to_thread` for sync internals.
- **Pass settings as constructor args** — don't reach into `app.config`
  from deep methods.
- **Log usage metadata** for any call that has token/latency/cost
  semantics. Used for billing / dashboards.

## Adding a new external system

1. Create `integrations/<system>_client.py`
2. Async surface only; wrap sync SDK methods in `asyncio.to_thread`
3. Add a fake in `tests/fakes/<system>.py` with capture-calls pattern
4. Add a provider in `dependencies.py`: `get_<system>_client(request)`
5. Wire into `app/main.py` lifespan
6. Add smoke test in `tests/unit/test_integrations.py` (no live calls)
7. Add live integration test in `tests/integration/` (gated `-m live`)

## Anthropic-specific notes

- **Betas:** `structured-outputs-2025-11-13` + `files-api-2025-04-14`.
  Both required, declared in `AnthropicClient.BETAS`.
- **Caching:** system prompt is sent with `cache_control: {type:
  "ephemeral"}` — ~90% input cost savings on second+ call.
- **Files API:** files auto-expire at ~24h; cleanup is best-effort
  post-job, periodic worker is P2.D.4.
- **Response shape:** SDK has both `.parsed` and `.parsed_output` on the
  parse response; wrapper handles either defensively until first live
  call confirms which one current SDK uses.

## Blob-specific notes

- **Two containers:** `streck-qc-sources` (immutable) and
  `streck-qc-annotated` (mutable). Configured at container-level (out
  of band); Python doesn't enforce immutability.
- **Source PDFs are never modified by code.** Annotations are written
  to a *new* file in the annotated container. ADR-007, verified by
  `test_highlighter_does_not_modify_input_bytes`.
- **URL parser handles both Azurite and Azure prod URL shapes.** See
  `_container_from_url` / `_blob_path_from_url`.
