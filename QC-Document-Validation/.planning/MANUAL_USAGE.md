# MANUAL_USAGE.md

Hands-on usage guide for the Streck QC verifier. Two surfaces:

1. **HTTP API** — the FastAPI service (`uvicorn app.main:app`).
2. **Developer CLI** — the `streck-qc` Click CLI (`python -m app.cli`).

This file is the practical companion to `docs/07_DEV_EXPERIENCE_AND_TESTING.md`.
It captures **what actually works today** against the V1 + Wave A–F build
on `main` (see `.planning/POC_SUMMARY.md` and `.planning/ROADMAP.md`).

---

## HTTP API

Hand-verified against `app/main.py` on 2026-05-19 via TestClient + repo
fakes (`tests/unit/test_routers.py` is the executable form of every
example). 25 / 25 contract checks green. The server listens on
`http://localhost:8000` by default.

### Quickstart — 5-step local recipe

```bash
# 1. Bootstrap env (uses dev defaults from app/config.py if .env is absent)
cd QC-Document-Validation
cp .env.example .env       # edit ANTHROPIC_API_KEY for live extraction

# 2. Bring up Postgres + Redis + Azurite + uvicorn
make dev                   # docker-compose.dev.yml + uvicorn --reload on :8000

# 3. Apply schema (first run only)
make migrate               # alembic upgrade head -> 0001_initial baseline

# 4. Run the worker in a second terminal so uploads actually extract
make worker                # python -m app.workers.extraction_worker

# 5. Send your first verification
curl -X POST http://localhost:8000/api/verifications \
     -F "po_file=@samples/po.pdf;type=application/pdf" \
     -F "coc_file=@samples/coc.pdf;type=application/pdf" \
     -H "Idempotency-Key: $(uuidgen)"
# -> 202 + {"job_id":"...","status":"PENDING","status_url":"/api/verifications/..."}
```

Then GET `status_url` until `job.status` is `PASSED` / `FAILED` /
`FAILED_PERMANENTLY` / `QUARANTINED`.

### Route inventory (15 total — 11 application + 4 FastAPI auto)

| Method | Path |
| --- | --- |
| GET | `/health` |
| GET | `/metrics` |
| POST | `/api/verifications` |
| GET | `/api/verifications/{job_id}` |
| GET | `/api/verifications/{job_id}/report.pdf` |
| GET | `/api/files/{job_id}/{po\|coc}` |
| PATCH | `/api/field_results/{result_id}` |
| GET | `/api/jobs` |
| POST | `/api/jobs/{job_id}/reissue` |
| GET | `/debug/jobs/{job_id}/trace` (non-prod only) |
| POST | `/debug/jobs/{job_id}/replay` (non-prod only) |
| GET | `/docs`, `/redoc`, `/openapi.json` (FastAPI auto) |

### GET /health

Liveness probe — used by Docker/K8s health checks. Never throttled.

```bash
curl http://localhost:8000/health
```

Response — `200 OK`:

```json
{"status": "ok", "version": "0.1.0"}
```

### GET /metrics

Prometheus 0.0.4 text-format scrape. Hidden from OpenAPI
(`include_in_schema=False`).

```bash
curl http://localhost:8000/metrics
```

Response — `200 OK`, `Content-Type: text/plain; version=0.0.4`:

```text
# TYPE rate_limit_throttled_total counter
rate_limit_throttled_total{method="POST",path="/api/verifications"} 32
```

Counters wired today: `rate_limit_throttled_total{method, path}`
(emitted by `RateLimitMiddleware` on every 429). `jobs_total{status}` is
scaffolded in `MetricsRegistry` but callsite wiring is deferred to
P5.B.*, so it won't appear in `/metrics` output until then.

### POST /api/verifications

Upload the PO + COC pair. Triggers async extraction.

```bash
curl -X POST http://localhost:8000/api/verifications \
     -F "po_file=@po.pdf;type=application/pdf" \
     -F "coc_file=@coc.pdf;type=application/pdf" \
     -H "Idempotency-Key: 8f3a..."   # optional but recommended for QC retry
```

Response — `202 Accepted` (new job):

```json
{
  "job_id": "9a1d-...",
  "status": "PENDING",
  "status_url": "/api/verifications/9a1d-..."
}
```

Status-code semantics:

| Code | Meaning |
| --- | --- |
| `202` | New job created + enqueued |
| `200` | Idempotency-Key replay — same body, same key, returns prior job_id |
| `409` | Idempotency-Key reused with different file content |
| `413` | Either PDF > 32 MB (Anthropic Files API limit) |
| `415` | A file's content-type is not `application/pdf` |
| `429` | Rate-limit exceeded — see `Retry-After: 60` header |

### GET /api/verifications/{job_id}

Job status + persisted field results.

```bash
curl http://localhost:8000/api/verifications/9a1d-...
```

Response — `200 OK` (PENDING job, no results yet):

```json
{
  "job": {
    "id": "9a1d-...",
    "status": "PENDING",
    "submitted_by": "qc@streck.local",
    "submitted_at": "2026-05-19T11:00:00Z",
    "completed_at": null,
    "lot_number": null,
    "po_number": null
  },
  "field_results": []
}
```

After extraction, `field_results` is populated with one row per
validated field (`field_name`, `status: PASS|FAIL`, `comparison_type`,
`explanation`, `low_confidence_flag`). `404` if `job_id` is unknown.

### GET /api/verifications/{job_id}/report.pdf

Downloadable auditor PDF: summary + per-field PASS/FAIL + annotated PO +
annotated COC (yellow-highlight citations).

```bash
curl -OJ http://localhost:8000/api/verifications/9a1d-.../report.pdf
```

Response — `200 OK`, `Content-Type: application/pdf`,
`Content-Disposition: attachment; filename="verification-9a1d-....pdf"`.
Returns `404` if the job has no `ExtractionRun` row yet.

### GET /api/files/{job_id}/{po|coc}

Stream the original PO or COC blob.

```bash
curl -OJ http://localhost:8000/api/files/9a1d-.../po
curl -OJ http://localhost:8000/api/files/9a1d-.../coc
```

Response — `200 OK`, `Content-Type: application/pdf`, raw PDF bytes.
`404` for unknown job, unknown `doc_type`, or missing blob.

### PATCH /api/field_results/{result_id}

Reviewer override on a FAILed field. Resolves the underlying
`Discrepancy` row via `DiscrepancyRepo.get_by_field_result` and fires a
notification through `INotificationService`.

```bash
curl -X PATCH http://localhost:8000/api/field_results/<result_id> \
     -H "Content-Type: application/json" \
     -d '{"action": "FALSE_POSITIVE", "notes": "COC template strips suffix"}'
```

Body fields:

| Field | Type | Notes |
| --- | --- | --- |
| `action` | enum | `COC_INCORRECT`, `REQUEST_REISSUE`, `FALSE_POSITIVE`, `ESCALATED` |
| `notes` | string | Required; whitespace-only rejected (422) |

Response — `200 OK`:

```json
{
  "result_id": "...",
  "discrepancy_id": "...",
  "job_id": "...",
  "status": "RESOLVED",
  "resolution_action": "FALSE_POSITIVE"
}
```

`404` if no discrepancy is bound to that `result_id`; `422` on bad
action / empty notes.

### GET /api/jobs

Paginated review queue.

```bash
curl "http://localhost:8000/api/jobs?status=FAILED&limit=20&offset=0"
```

Query params: `status` (optional, single value), `limit` (default 50,
1..500), `offset` (default 0).

Response — `200 OK`:

```json
{
  "jobs": [
    {
      "job_id": "...",
      "status": "FAILED",
      "submitted_by": "qc@streck.local",
      "submitted_at": "2026-05-19T11:00:00Z",
      "completed_at": "2026-05-19T11:00:05Z",
      "lot_number": "LOT-12345",
      "po_number": "PO-998877"
    }
  ],
  "limit": 20,
  "offset": 0,
  "count": 1
}
```

Newest-first order is enforced by the repo so the UI doesn't re-sort.

### POST /api/jobs/{job_id}/reissue

Bulk-resolve every open `Discrepancy` on the job with `REQUEST_REISSUE`.
Emits one `REISSUE_REQUESTED` audit event with the reason + count.
Zero-open is still a valid call (audit-only path).

```bash
curl -X POST http://localhost:8000/api/jobs/<job_id>/reissue \
     -H "Content-Type: application/json" \
     -d '{"reason": "lot mismatch + bad expiration"}'
```

Response — `200 OK`:

```json
{
  "job_id": "...",
  "discrepancies_marked": 3,
  "reissue_recorded_at": "2026-05-19T11:13:44Z"
}
```

`404` for unknown job; `422` for empty reason.

### GET /debug/jobs/{job_id}/trace

Non-production diagnostic dump: ExtractionRun + field_results +
audit_log + raw_response + parsed_response.

```bash
curl http://localhost:8000/debug/jobs/<job_id>/trace
```

Response — `200 OK`, shape:

```json
{
  "job": { "...": "..." },
  "raw_response": { "...": "verbatim Claude JSON" },
  "parsed_response": { "...": "post-Pydantic dict" },
  "field_results": [ { "...": "..." } ],
  "audit_log": [
    {"action": "JOB_CREATED", "actor": "qc@streck.local", "timestamp": "..."}
  ]
}
```

`404` for unknown job. Trace is always 200 once the job exists, even
without any run/results/audit yet — missing children are diagnostic
signal, not failure conditions.

### POST /debug/jobs/{job_id}/replay

Re-run the current `config/validation_rules.yaml` against the stored
`parsed_response`. Zero token cost — pure-logic replay path.

```bash
curl -X POST http://localhost:8000/debug/jobs/<job_id>/replay
```

Response — `200 OK`:

```json
{
  "job_id": "...",
  "run_id": "...",
  "report": {
    "job_id": "...",
    "overall_status": "PASS",
    "fields_checked": 12,
    "fields_failed": 0,
    "field_results": [ { "field_name": "lot_number", "status": "PASS" } ]
  }
}
```

`404` for unknown job OR job-with-no-`ExtractionRun`.

### Middleware notes

Request order on the way in (outermost first):

```
client -> JobContext  ->  RateLimit (POST/PATCH/PUT/DELETE only)  ->  CORS  ->  route
```

Starlette dispatches `add_middleware` calls in reverse registration
order. `main.py` registers `CORS` first, then `RateLimit`, then
`JobContext`, so `JobContext` ends up outermost and `request_id` is
populated before the rate-limit check runs.

- `RATE_LIMIT_PER_MINUTE` defaults to 60; bucket is per-actor +
  per-wall-clock-minute. GET / HEAD / OPTIONS are never throttled.
- A 429 response sets `Retry-After: 60` and increments
  `rate_limit_throttled_total{path, method}` on `/metrics`.
- The 60-request budget is shared across **every** write endpoint
  (POST, PATCH, etc.) per actor.
- Disable for load tests via `RATE_LIMIT_ENABLED=false`.

### Operations

#### Reading /metrics

```bash
curl -s http://localhost:8000/metrics | grep -E '^(jobs_total|rate_limit_throttled_total)'
```

Hook into Prometheus with a simple scrape config:

```yaml
- job_name: streck-qc
  scrape_interval: 30s
  static_configs:
    - targets: ["localhost:8000"]
```

When `rate_limit_throttled_total` climbs on a single `{method,path}`
tuple, either someone is hammering the API or a client is missing
exponential backoff after a `429`.

#### Draining the queue

The worker is a separate process — `make worker` (foreground) or run
several copies behind systemd for horizontal scale.

```bash
# Default (in-process) — single worker, fine for dev
WORKER_BACKEND=memory python -m app.workers.extraction_worker

# Redis-backed (multi-process)
WORKER_BACKEND=redis REDIS_URL=redis://localhost:6379/0 \
  python -m app.workers.extraction_worker
```

The Anthropic Files cleanup loop is a separate worker:

```bash
FILE_CLEANUP_MAX_AGE_DAYS=7 python -m app.workers.file_cleanup_worker
```

#### Retrying a quarantined job

The self-heal worker auto-retries `pydantic.ValidationError`-class
failures (P3.B). Manual recovery flow:

```bash
# 1. Inspect status
python -m app.cli db status                    # stub today; real impl gated on P2.F

# 2. Replay validation alone against stored parsed_response (no API spend)
curl -X POST http://localhost:8000/debug/jobs/<job_id>/replay

# 3. Re-run extraction with the latest prompt (live API call)
python -m app.cli extract po.pdf coc.pdf
# or against stored raw_response:
python -m app.cli replay <job_id>
```

Extraction-side failures (5xx, rate limit, timeout): the orchestrator
retries up to `MAX_JOB_RETRIES=3` before DLQing the job to
`FAILED_PERMANENTLY`. Validator-side failures (schema-violation): the
row lands in the `extraction_failures` quarantine table; the self-heal
worker retries it with the validator error appended to the prompt
(P3.B.2).

### Verified — 2026-05-19

25 / 25 checks green via TestClient with repo fakes:

- All happy-path 2xx contracts (health, metrics, upload, get, files,
  report, trace, replay, jobs list, reissue, override)
- 404 / 415 / 422 / 409 negative paths
- Idempotency: first → 202, replay → 200 same job_id, mismatch → 409
- Rate limit: hammer triggers 429 with `Retry-After: 60`; counter
  visible at `/metrics` as `rate_limit_throttled_total{method,path}`
- /metrics serialization shape (`text/plain; version=0.0.4`)
- PDF report bytes start with `%PDF` magic; correct
  `Content-Disposition: attachment`

Reproduce: `pytest tests/unit/test_routers.py -v`.

### End-to-end manual verification (Docker, no API spend)

This is the "prove the system works against real infrastructure" recipe.
Uses the no-API `--from-json` path so it costs $0; the only requirement
is Docker for Postgres + Redis + Azurite. Once Steps 1–6 pass, you have
proven uvicorn + worker process a job end-to-end against real backends.

```bash
# Prerequisites: Docker Desktop running; you are in
#   streck-qc-document-validation/QC-Document-Validation/

# Step 1 — bring up backends
make dev                            # docker-compose: postgres, redis, azurite
                                    # + uvicorn --reload on :8000
# (in a second terminal)
make worker                         # extraction worker dequeues from in-memory
                                    # OR Redis based on WORKER_BACKEND

# Step 2 — apply migrations
make migrate                        # alembic upgrade head; applies 0001_initial

# Step 3 — confirm health
curl -s http://localhost:8000/health
# → {"status":"ok","version":"0.1.0"}

# Step 4 — submit the synthetic clean-match fixture
PO=tests/fixtures/01_synthetic_clean_match/po.pdf
COC=tests/fixtures/01_synthetic_clean_match/coc.pdf
KEY=$(python -c 'import uuid; print(uuid.uuid4())')

JOB=$(curl -s -X POST http://localhost:8000/api/verifications \
  -H "Idempotency-Key: $KEY" \
  -F "po_pdf=@$PO" \
  -F "coc_pdf=@$COC" | python -c "import sys, json; print(json.load(sys.stdin)['job_id'])")
echo "Submitted job $JOB"

# Step 5 — poll until terminal (worker should pick up within ~1s)
for i in 1 2 3 4 5 6 7 8 9 10; do
  STATUS=$(curl -s http://localhost:8000/api/verifications/$JOB | python -c "import sys, json; print(json.load(sys.stdin)['status'])")
  echo "tick $i: $STATUS"
  case $STATUS in PASSED|FAILED|QUARANTINED|FAILED_PERMANENTLY) break;; esac
  sleep 2
done

# Step 6 — pull the field-level result + the auditor PDF
curl -s http://localhost:8000/api/verifications/$JOB | python -m json.tool
curl -s http://localhost:8000/api/verifications/$JOB/report.pdf -o report.pdf
file report.pdf                     # → PDF document, version 1.x

# Optional: debug-trace shows raw_response + parsed_response + audit log
curl -s http://localhost:8000/debug/jobs/$JOB/trace | python -m json.tool

# Optional: replay just the validation engine against the stored response
curl -s -X POST http://localhost:8000/debug/jobs/$JOB/replay | python -m json.tool

# Optional: tear down
make stop                           # docker-compose down
```

**Without Docker:** use the CLI no-API path. This skips the API + worker
+ DB layers but still exercises extraction service composition, the
validation engine, the highlighter, and the report writer end-to-end:

```bash
python -m app.cli extract \
  tests/fixtures/01_synthetic_clean_match/po.pdf \
  tests/fixtures/01_synthetic_clean_match/coc.pdf \
  --from-json tests/fixtures/01_synthetic_clean_match/extraction.json
# → prints 9 PASS rows + writes annotated PDFs to ./out/

python -m app.cli replay-all
# → regression-checks all 3 fixtures against the current YAML rules
```

**With paid live API** (~$0.05/run, single Anthropic call):

```bash
export ANTHROPIC_API_KEY=sk-ant-...    # real key, not the DUMMY default
pytest tests/integration/test_live_extraction.py -m live -v
# → proves beta.messages.parse returns a validated
#   CrossDocumentExtraction with citations against the current SDK
```

A successful live run is the gate to lock in the
`.parsed_output`/`.parsed` defensive fallback in `AnthropicClient` and
record the first VCR cassette so `make test-contract` can run in CI
without a key (P2.C.3).

---

## Developer CLI

Click-based CLI. Two invocations are equivalent:

```bash
streck-qc <command> [args...]       # if installed via `pip install -e .`
python -m app.cli <command> [args...] # always works (no install needed)
```

Entry point: `app.cli.__main__:cli` (registered as `streck-qc` in `pyproject.toml`).
Top-level group is defined in `app/cli/__main__.py`; each command lives in
`app/cli/commands/<name>.py`.

Output convention: `[OK]` and `[FAIL]` ASCII markers (never `✓`/`✗` — Windows
cp1252 console chokes on Unicode glyphs; see `app/cli/CLAUDE.md`).

### Command surface

| Command | Args / required flags | Purpose | Works offline? |
|---|---|---|---|
| `extract <po.pdf> <coc.pdf>` | `--out`, `--no-highlight`, `--no-validate`, `--from-json <json>` | Extract + validate + annotate a PO/COC pair | Yes with `--from-json` |
| `highlight <extraction.json>` | `--po-pdf`, `--coc-pdf` (required), `--out` | Re-render annotated PDFs from a stored extraction | Yes (file-based) |
| `replay <raw_response.json>` | `--rules`, `--out` | Re-validate a single saved Claude response | Yes |
| `replay-all` | `--fixtures-dir`, `--rules` | Regression-check every fixture's `raw_response.json` vs `expected_report.json` | Yes |
| `record <po.pdf> <coc.pdf> --name <fx>` | `--name` (required), `--fixtures-dir` | Capture a new fixture from a live extraction | No (live Anthropic API) |
| `compare-prompts <a> <b>` | `--fixtures` | A/B compare two system prompts (V1 stub — prints intent only) | Yes (stub) |
| `rules check` | `--path` | Validate `config/validation_rules.yaml` syntax + structure | Yes |
| `rules show` | `--path` | Pretty-print active rules | Yes |
| `rules diff <a> <b>` | — | Diff two rule YAMLs field-by-field | Yes |
| `db status` | — | Job counts by status (V1 stub — prints intent only) | Yes (stub); real impl gated on session factory (P2.F) |
| `db dump <job_id>` | — | Full state dump for one job (V1 stub — prints intent only) | Yes (stub); real impl gated on session factory (P2.F) |

### Verified invocations (no API, no DB)

#### `python -m app.cli rules check`

```text
[OK] config/validation_rules.yaml: 9 rules valid
```

Exit 0. Validates that every rule in `config/validation_rules.yaml` has
the required `field` + `comparison` keys and that comparison is a known
strategy (`exact` / `semantic` / `date` / `numeric` / `prefix`).

#### `python -m app.cli rules show`

```text
                  Rules — config/validation_rules.yaml
+---------------------------------------------------------------------+
| Field             | Comparison | Description                        |
|-------------------+------------+------------------------------------|
| lot_number        | exact      | Lot numbers must match exactly...  |
| product_code      | exact      | SKU codes must match exactly.      |
| ... (9 rules total)                                                 |
+---------------------------------------------------------------------+
```

Exit 0. Pretty-prints the active rule set via Rich.

#### `python -m app.cli rules diff <a> <b>`

```text
              Diff: config/validation_rules.yaml vs other.yaml
+---------------------------------------------------------------------+
| Field        | <a>          | <b>          | Status                 |
|--------------+--------------+--------------+------------------------|
| lot_number   | exact        | exact        | same                   |
| ...                                                                 |
+---------------------------------------------------------------------+
```

Exit 0. Side-by-side field/comparison diff. Marks `added`, `removed`, `changed`.

#### `python -m app.cli replay-all`

```text
                                Replay results
+---------------------------------------------------------------------+
| Fixture                            | Overall | Expected | Diff      |
|------------------------------------+---------+----------+-----------|
| 01_synthetic_clean_match           | PASS    | PASS     | match     |
| 02_synthetic_date_format_normalizes| PASS    | PASS     | match     |
| 03_synthetic_real_mismatch         | FAIL    | FAIL     | match     |
+---------------------------------------------------------------------+

3 fixtures match / 0 fixtures drifted
```

Exit 0 (3/3 fixtures match). Exits 1 if any fixture drifts from its
`expected_report.json`. This is the rule-change regression harness.

#### `python -m app.cli replay <raw_response.json>`

```text
[OK] PASS — wrote ./out/replay_report.json
```

Exit 0 for PASS, 1 for FAIL (with `Failed fields: ...` listed). Reads a saved
Claude response, runs the current validation engine, writes
`./out/replay_report.json`. Use this when iterating on validation logic
without spending API tokens.

#### `python -m app.cli extract <po.pdf> <coc.pdf> --from-json <ext.json> --no-highlight`

```text
Loading extraction from tests/fixtures/01_synthetic_clean_match/expected_extraction.json
[OK] Wrote out/extraction.json
                            Field Results — PASS
+---------------------------------------------------------------------+
| Field             | Status | PO value | COC value                   |
|-------------------+--------+----------+-----------------------------|
| lot_number        | PASS   | 12345-A  | 12345-A                     |
| ... (9 rows)                                                        |
+---------------------------------------------------------------------+

9 passed, 0 failed of 9
```

Exit 0. The `--from-json` flag skips the live Anthropic call entirely and
loads the extraction from a saved JSON instead — the demo/dev/test path that
needs neither an API key nor network.

#### `python -m app.cli highlight <extraction.json> --po-pdf <po.pdf> --coc-pdf <coc.pdf>`

```text
[OK] Wrote annotated PDFs to out/
```

Exit 0. PyMuPDF-backed yellow-highlight overlay of every cited region from
the stored extraction. Outputs `out/po_annotated.pdf` and `out/coc_annotated.pdf`.

#### `python -m app.cli compare-prompts <a> <b>` (stub)

```text
compare-prompts is a V1 stub. Full implementation runs extraction twice per
fixture (swapping the system prompt) and reports field-level deltas. Land
once real PO/COC fixtures are available (see docs/10 §3.1).
Would compare:
  A = config/prompts/extraction.md
  B = config/prompts/extraction.md
  over fixtures in tests/fixtures
```

Exit 0. Stub today — accepts args, prints what it *would* do. Full impl is
gated on real Streck fixtures (file 10 §3.1).

#### `python -m app.cli db status` (stub)

```text
db status is a V1 stub. Full implementation queries verification_jobs grouped
by status. Lands when the CLI session factory is wired.
```

Exit 0. Stub today. Real implementation is part of P2.F (CLI session
factory wiring against the production DB).

#### `python -m app.cli db dump <job_id>` (stub)

```text
db dump is a V1 stub. Would dump job <job_id> state (raw_response,
field_results, audit_log). Lands when the CLI session factory is wired.
```

Exit 0. Same gating as `db status`.

### Commands that require live infrastructure

| Command | What's required | How to provision |
|---|---|---|
| `extract <po> <coc>` (no `--from-json`) | `ANTHROPIC_API_KEY` env var; outbound HTTPS to `api.anthropic.com` | Drop key in `.env` (see `.env.example`) |
| `record <po> <coc> --name <fx>` | Same as `extract` (live API only) | Same; costs tokens per fixture captured |
| `db status` / `db dump` (real impl) | Async SQLAlchemy session factory wired into CLI | Land **P2.F.1–F.4** from `.planning/ROADMAP.md` |
| `compare-prompts` (real impl) | Real Streck PO/COC fixtures + live API | Wait on file 10 §3.1 (real customer documents) |

### Inconsistencies / notes

- **Entry point file:** the docstring in `app/cli/__init__.py` mentions it as
  the entry point, but `__init__.py` is empty — the real Click group lives in
  `app/cli/__main__.py`, which is what `pyproject.toml` references as
  `app.cli.__main__:cli` and what `python -m app.cli` resolves to. No bug, just
  a docstring stranded in the wrong file (and `__init__.py` is empty).
- **`highlight` requires `--po-pdf` + `--coc-pdf` explicitly today.** The
  ROADMAP-promised "DB-backed `highlight <job_id>`" form lands with the CLI
  session factory (same P2.F slot as `db` commands).
- **`db` and `compare-prompts` stubs exit 0** even though they're not
  doing the real work — they're intentional placeholders so the CLI surface
  matches docs/07 §3.1. Don't script around them assuming meaningful exit codes.
- **Rich tables in cp1252 console** render em-dashes and other Unicode chars
  as `?` glyphs (see the captured outputs above with `�`). That's purely a
  Windows console encoding artifact; the actual table content is correct
  and tests use `CliRunner` which captures the original text.
