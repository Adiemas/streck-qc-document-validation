# CLAUDE.md — Services layer

Two flavors:

## Pure logic
No I/O. No async (unless trivially `await`-able). Fully unit-testable
with hand-built data.

| File | What |
|---|---|
| `normalization.py` | Date/numeric/string/lot normalizers |
| `validation.py` | `ValidationEngine` — pure function over rules + extraction |
| `rule_loader.py` | Mostly pure; the file watcher is the only side effect |
| `highlighting.py` | PyMuPDF-based PDF annotation (writes to a path argument; no global state) |

**Pattern:** `def func(x: A) -> B`. No mocks needed in tests; pass in plain Pydantic objects.

## Orchestrators
Compose integrations + repos + other services into a workflow.

| File | What |
|---|---|
| `extraction.py` | `ExtractionService.process_job(job_id)` — the per-job pipeline; quarantines `pydantic.ValidationError` from Claude (P3.B.1); enforces `verification_jobs.retry_count` with DLQ on overflow on transient Anthropic errors (P2.D.3) |
| `audit.py` | `AuditService.record(...)` — append-only audit log writer |
| `notifications.py` | `INotificationService` ABC + `StubNotificationService` (V1) + `OutlookGraphNotificationService` (V2) + `build_notification_service(settings)` factory |
| `report_writer.py` | `ReportWriter.build_report(...)` — PyMuPDF-based PDF generator: summary + per-field detail + annotated PO/COC source pages |
| `idempotency.py` | `IdempotencyStore` ABC + `InMemoryIdempotencyStore` — keyed by `Idempotency-Key` header + content fingerprint |
| `metrics.py` | `MetricsRegistry` — pure in-memory counter store: `incr(name, labels=)`, `observe(name, value)`, `to_prometheus_text() -> str`. Hand-rolled Prometheus 0.0.4 — no `prometheus_client` dep. Lifespan stashes one instance on `app.state.metrics`; routed via `get_metrics_registry`. (P3.D.4) |

**Pattern:** Constructor injection of every dependency. Test with fakes
from `tests/fakes/`, never with mocks of the underlying SDK.

```python
class ExtractionService:
    def __init__(self, *, anthropic, blob, validator, job_repo,
                 run_repo, field_result_repo, discrepancy_repo,
                 audit, notifications,
                 extraction_failure_repo=None,  # P3.B.1
                 metrics=None,                  # P3.D.4 — None → no-op
                 max_retries=None):             # P2.D.3 — None → settings
        ...
```

## ExtractionService pipeline (one job, end-to-end)

11 ordered steps inside `process_job`:

1. status → EXTRACTING + audit `EXTRACTION_STARTED`
2. Download both PDFs from blob storage (parallel)
3. Upload both to Anthropic Files API (parallel)
4. Single-call `extract_cross_document` with structured output + citations.
   **Quarantine branch (P3.B.1):** on `SchemaViolationError` from the
   chokepoint (Pydantic validation failure of Claude's output),
   `_quarantine_schema_violation` writes the raw response to
   `extraction_failures` via `ExtractionFailureRepo`, transitions
   the job to `QUARANTINED`, audit-logs the event, and returns
   normally so the worker doesn't DLQ. `self_heal_worker` picks
   these up on its next tick and reprompts Claude with the validator
   error appended.
5. Persist `ExtractionRunRow` (raw + parsed responses, usage, latency)
6. status → VALIDATING + run `ValidationEngine` → `ValidationReport`
7. `FieldResultRepo.insert_many` — per-field PASS/FAIL outcomes
8. **`DiscrepancyRepo.create` for every FAILed field** (P2.D.2) —
   captures po/coc/raw/citations for the reviewer UI
9. **`JobRepo.update_denormalized(lot, po)`** (P2.D.1) — backfill
   denorm columns so the review queue can list by lot
10. status → PASSED | FAILED + `set_completed` + audit `EXTRACTION_COMPLETED`
11. On FAIL: `notifications.send_failure_alert` (V1 stub, V2 Graph). Failures
    in the alert path must NOT roll back the job — log and continue.
12. Cleanup Files API uploads (best-effort, `return_exceptions=True`)

The orchestrator owns the transaction boundary — repo writes happen
inside a single session, committed by the caller (worker or CLI).

## Adding a new service

1. Decide: pure logic or orchestrator?
2. Put it in `services/<name>.py`
3. If orchestrator: take dependencies via constructor; add a provider
   in `dependencies.py`
4. Test in `tests/unit/test_<name>.py`:
   - Pure → parametrized cases over plain inputs
   - Orchestrator → in-memory fakes from `tests/fakes/`
5. If new fake needed, add to `tests/fakes/<name>.py`

## DON'T

- Don't import from `routers/` or `workers/` (services know nothing of
  HTTP or queues)
- Don't call `AnthropicClient` directly — go through dependency injection
- Don't put validation rules in code — they live in
  `config/validation_rules.yaml`
- Don't mutate input objects (validation engine is pure — verified by
  `test_validator_has_no_side_effects`)
- Don't add severity / priority logic — binary PASS/FAIL only

## See also

- Chokepoint rule: `../integrations/CLAUDE.md`
- DI pattern: `../routers/CLAUDE.md` and `../dependencies.py`
- Test fakes: `../../tests/CLAUDE.md`
