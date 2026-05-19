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
| `extraction.py` | `ExtractionService.process_job(job_id)` — the per-job pipeline |
| `audit.py` | `AuditService.record(...)` — append-only audit log writer |
| `notifications.py` | `INotificationService` ABC + `StubNotificationService` (V1) |

**Pattern:** Constructor injection of every dependency. Test with fakes
from `tests/fakes/`, never with mocks of the underlying SDK.

```python
class ExtractionService:
    def __init__(self, *, anthropic, blob, validator, job_repo, ...):
        ...
```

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
