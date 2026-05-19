# CLAUDE.md — Data models

The source of truth for **every shape of data** in the system.

## Source-of-truth chain

```
docs/04_DATA_MODELS_AND_SCHEMAS.md   (canonical spec — read for "why")
   │
   v
app/models/extraction.py             (Pydantic — runtime + Claude schema)
   │
   v
app/models/db.py                     (SQLAlchemy ORM — Postgres mirror)
   │
   v
migrations/0001_initial.sql          (psql DDL — applied to live DB)
   │
   v
config/validation_rules.yaml         (rule field references)
```

## ORM tables + repos (currently in `db.py`)

| Table | ORM row | Repo (real / fake) | Notable methods |
|---|---|---|---|
| `verification_jobs` | `VerificationJobRow` | `JobRepo` / `FakeJobRepo` | `create`, `get`, `set_status`, `set_completed`, `update_denormalized` (P2.D.1), `increment_retry` (P2.D.3), `list(status=, limit=, offset=)` (P2.A.7) |
| `extraction_runs` | `ExtractionRunRow` | `ExtractionRunRepo` / `FakeExtractionRunRepo` | `insert`, `get_for_job` (P2.A.6) |
| `field_results` | `FieldResultRow` | `FieldResultRepo` / `FakeFieldResultRepo` | `insert_many`, `list(job_id)` (P2.A.3) |
| `discrepancies` | `DiscrepancyRow` | `DiscrepancyRepo` / `FakeDiscrepancyRepo` | `create`, `get`, `get_by_field_result`, `set_resolution`, `list_open` (P2.A.4) |
| `audit_log` | `AuditLogRow` | `AuditRepo` / `FakeAuditRepo` | `record`, `list(job_id)` (P2.A.5) |
| `extraction_failures` | `ExtractionFailureRow` | `ExtractionFailureRepo` / `FakeExtractionFailureRepo` | `insert`, `list_pending`, `mark_resolved` (P3.B.1) |

## Job status values (bare strings, no enum yet)

Job rows store `status` as a bare string. The values in the wild are:

- `PENDING`, `EXTRACTING`, `VALIDATING` (in-flight)
- `PASSED`, `FAILED` (terminal — happy path)
- `QUARANTINED` (terminal — schema-violation; `self_heal_worker` reprompts)
- `FAILED_PERMANENTLY` (terminal — DLQ after `max_job_retries`
  transient Anthropic errors)

A `JobStatus` enum is in the backlog (#13) — would replace the bare
strings everywhere they appear. Don't add new statuses without
updating callsites in `extraction.py`, `extraction_worker.py`, and the
review-queue router.

## When you change `extraction.py`

You MUST also update (in order):

1. **`db.py`** — corresponding ORM column (or table)
2. **`migrations/000X_*.sql`** — new migration file; do NOT edit `0001`
   (it's the baseline)
3. **`config/validation_rules.yaml`** — if the field needs a comparison rule
4. **`config/prompts/system.md`** — if Claude needs awareness of the new field
5. **Test fixtures** — regenerate via `python scripts/generate_synthetic_fixtures.py`
6. **`docs/04`** — only if the change is architectural (new field type, new
   pattern); avoid touching docs/ for routine field additions
7. **C# records in `docs/06`** — only when C# port becomes active work

## Invariants (verified by tests; do not violate)

- **No `severity` / `priority` / `weight` fields anywhere.** ADR-005,
  binary PASS/FAIL only. `tests/unit/test_models.py::test_no_severity_field_anywhere`
  guards this across all models.
- **`value` is normalized; `raw_value_seen` is verbatim** — never swap.
  Comparison reads `value`; UI displays both.
- **`citation` is `Optional` in shape but always present in practice.**
  Don't write code that assumes `citation is None` means "not provided"
  — it might mean "extraction had no value at all."
- **Confidence ∈ [0.0, 1.0]** — Pydantic enforces (`Field(ge=0, le=1)`).
- **Page number ≥ 1** — 1-indexed throughout; Pydantic enforces.

## Pydantic v2 patterns used

- `model.model_dump_json(indent=2)` — JSON serialization (with datetimes/UUIDs)
- `Model.model_validate_json(s)` — JSON deserialization
- `model.model_dump(mode="json")` — when you need a dict that's JSON-safe
  (used by the orchestrator before passing to `raw_response` JSONB)
- `Field(ge=, le=, description=...)` — value constraints + schema docs
- String-valued `Enum` subclasses — so JSON is `"PASS"` not `0`

## C# parity reminder

`docs/06` has C# record equivalents. If/when the C# port becomes active,
keep these in sync — Pydantic → C# `record` is mostly mechanical, but
JSON property names must match (the snake_case `[JsonPropertyName]`
attributes in docs/06).

## DON'T

- Don't add fields without propagating through the chain above
- Don't change semantics of `value` vs `raw_value_seen`
- Don't add severity-related fields (will fail the test)
- Don't put business logic in repos — they're thin CRUD; logic goes in services
