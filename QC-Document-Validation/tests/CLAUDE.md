# CLAUDE.md — Tests

Four-layer testing pyramid per `docs/07` §6:

| Layer | Path | Cost | When to run |
|---|---|---|---|
| **Unit** | `tests/unit/` | ms | Every save (TDD inner loop) |
| **Replay** | `tests/replay/` | ms (no API) | Every save |
| **Contract** | `tests/contract/` | 0 in CI (cassettes) | Every push |
| **Integration** | `tests/integration/` | $ + seconds | Nightly or manual |

## Run

```bash
make test              # unit + replay; ~14s on Wave F's 255 tests
make test-unit         # unit only
make test-replay       # replay only
make test-contract     # vcrpy-cassette tests
make test-live         # pytest -m live; costs $$
pytest tests/unit/test_validation.py -v       # one file
pytest tests/unit/test_validation.py::test_x  # one test
```

## TDD discipline (for pure logic)

For `normalization.py`, `validation.py`, `rule_loader.py`,
`highlighting.py`:

1. Write failing test → `pytest path::name`
2. Verify FAIL
3. Implement minimal code
4. Run → PASS
5. Commit per-feature

## Patterns

- **Fakes over mocks.** Use `tests/fakes/` for SDK boundaries — don't
  mock the SDK internals (brittle, couples to library version).
- **`tests/unit/builders.py`** has `build_extraction(po_overrides,
  coc_overrides)` for synthesizing `CrossDocumentExtraction` cleanly.
- **Parametrize aggressively.** `@pytest.mark.parametrize` is the right
  tool for date format coverage, validation rules, etc.
- **`conftest.py`** has session-scoped `rule_loader` + `engine` fixtures.
- **Async tests:** `@pytest.mark.asyncio`. `asyncio_mode = "auto"` in
  `pyproject.toml`, so the marker is optional but recommended for clarity.

## Fakes (`tests/fakes/`)

| Fake | Replaces | Captures |
|---|---|---|
| `FakeJobRepo` | `JobRepo` | All status transitions + jobs dict + `_insert_seq` for newest-first ordering parity with `list(status=, limit=, offset=)` |
| `FakeExtractionRunRepo` | `ExtractionRunRepo` | All inserts + `get_for_job` returns latest |
| `FakeFieldResultRepo` | `FieldResultRepo` | All `insert_many` calls + `list(job_id)` returns FieldResults |
| `FakeAuditRepo` | `AuditRepo` | All events + `list(job_id)` time-ordered |
| `FakeDiscrepancyRepo` | `DiscrepancyRepo` | `discrepancies` dict + `bind_field_result(result_id, job_id, field_name)` helper for the join lookup |
| `FakeExtractionFailureRepo` | `ExtractionFailureRepo` | Quarantined-failure rows for the self-heal worker (P3.B.1) |
| `FakeNotificationService` | `INotificationService` | `failure_alerts` + `override_alerts` lists |
| `FakeAnthropicClient` | `AnthropicClient` | uploaded/deleted/extract_calls + `list_files()` returns configurable `FakeFile` list + delete-failure injection (P2.D.4) |
| `FakeBlobStore` | `BlobStore` | In-memory URL → bytes map |

## Fixtures (`tests/fixtures/`)

See `tests/fixtures/CLAUDE.md` for the per-fixture format.

Currently 3 synthetic fixtures (clean match, date normalization, real
mismatch). Replay tests parametrize across them in `tests/replay/test_replay.py`.

## When to add a test

| Change | Test it where |
|---|---|
| New normalizer behavior | `tests/unit/test_normalization.py` (parametrized) |
| New validation rule type | `tests/unit/test_validation.py` |
| New router | `tests/unit/test_routers.py` (TestClient) |
| New service | `tests/unit/test_<service>.py` (fakes) |
| Bug found in production | New fixture in `tests/fixtures/` + replay test |
| New external API contract | `tests/contract/` with vcrpy cassette |

## When NOT to test

- Don't test Pydantic itself (already tested upstream)
- Don't test SDK internals (use fakes/cassettes at the boundary)
- Don't write tests that require live infra in `tests/unit/` —
  put those in `tests/integration/` with `@pytest.mark.live`

## Coverage target

Per `docs/05` §19: **unit + replay should run in < 5 seconds** on a dev
laptop. As of Wave F close-out we're at ~14s with **255 tests** — over
target but acceptable. Profile if it climbs significantly. Likely
culprits: PyMuPDF report-writer fixtures (PDF synthesis is the slowest
test class), self-heal worker async-loop ticks, rate-limit middleware
hammer test.

## Integration tier (Phase 2)

`tests/integration/` is the **opt-in, Docker-or-API tier**:

- `test_live_extraction.py` — `@pytest.mark.live`, real Anthropic API.
  Skipped unless `ANTHROPIC_API_KEY` is set to a non-dummy value.
- `test_blob.py` — `@pytest.mark.integration`, Azurite via testcontainers.
  Skipped if Docker isn't running.
- `test_db.py` — `@pytest.mark.integration`, Postgres via testcontainers.
  Exercises every repo (Job, FieldResult, Discrepancy, Audit, ExtractionRun)
  against a real asyncpg session. Skipped if Docker or
  `testcontainers[postgres]` isn't available.

`make test` excludes integration AND live. `make test-integration` runs
the Docker ones; `make test-live` runs the paid ones.
