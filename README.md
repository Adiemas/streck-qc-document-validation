# Streck QC Document Validation

A Claude-powered verifier for medical-device QC documents. Compares a
**Production Order (PO)** against a **Certification of Compliance (COC)**
PDF pair, extracts a defined field set via Claude vision + structured
outputs + citations, runs a deterministic rule engine, and produces a
per-field PASS / FAIL report with yellow-highlight provenance over the
original PDFs.

Built as a personal reference implementation for AI-assisted regulated-
document workflows. The Streck domain (FDA / ISO 13485 manufacturing
QC) is the case study; the architecture generalizes to any two-document
verification task.

## Status

V1 POC complete + Phase 2 Sprints 1–2 + Waves A–G shipped on `main`.

- **255 tests passing** in ~14s (unit + replay; no Docker, no API key)
- **15 HTTP routes** registered; full FastAPI surface
- **Ruff: 0 errors**; mypy strict has 88 errors (annotation gaps —
  scheduled work)
- **9 of 11 `streck-qc` CLI subcommands** work standalone
- V2 feature set fully shipped behind config flags: Outlook Graph
  notifications, self-healing extraction pipeline, downloadable
  auditor PDF reports, idempotency on uploads, retry-with-DLQ,
  per-user rate limiting, Prometheus `/metrics`, review-queue +
  reissue + debug trace + debug replay endpoints

See [`QC-Document-Validation/.planning/POC_SUMMARY.md`](QC-Document-Validation/.planning/POC_SUMMARY.md)
for the wave-by-wave status block and
[`QC-Document-Validation/.planning/ROADMAP.md`](QC-Document-Validation/.planning/ROADMAP.md)
for what remains.

## Repository layout

```
streck-QC-Document-Validation/
├── README.md                       ← you are here
├── LICENSE                         ← MIT
├── CLAUDE.md                       ← project invariants + doc map (read first)
│
├── docs/                           ← Architecture reference (~9k lines, 11 files)
│   ├── 00_START_HERE.md            project memory entry point
│   ├── 01_BUSINESS_CONTEXT.md
│   ├── 02_REQUIREMENTS_AND_DECISIONS.md   ~30 ADRs
│   ├── 03_SYSTEM_ARCHITECTURE.md
│   ├── 04_DATA_MODELS_AND_SCHEMAS.md
│   ├── 05_PYTHON_IMPLEMENTATION_GUIDE.md
│   ├── 06_CSHARP_IMPLEMENTATION_GUIDE.md
│   ├── 07_DEV_EXPERIENCE_AND_TESTING.md
│   ├── 08_NOTIFICATIONS.md
│   ├── 09_CLAUDE_PLATFORM_ROADMAP.md
│   └── 10_OPEN_QUESTIONS_AND_NEEDS.md
│
└── QC-Document-Validation/         ← All code
    ├── app/                        FastAPI app, services, integrations, workers, CLI
    ├── config/                     validation_rules.yaml + prompts/
    ├── tests/                      unit / replay / contract / integration
    ├── migrations/                 psql DDL (Alembic baseline)
    ├── .planning/                  POC_SUMMARY / ROADMAP / MANUAL_USAGE / NEXT_SESSION_PROMPT
    └── pyproject.toml
```

## Quickstart

```bash
git clone https://github.com/Adiemas/streck-qc-document-validation
cd streck-qc-document-validation/QC-Document-Validation

# 1. Install
pip install -e .                              # or: uv pip install -e .

# 2. Tests (no Docker, no API key, ~14s)
make test                                     # 255 passing

# 3. CLI smoke check
python -m app.cli rules check                 # validates the YAML rule set
python -m app.cli replay-all                  # replays 3 synthetic fixtures

# 4. Full dev stack (needs Docker)
cp .env.example .env                          # set ANTHROPIC_API_KEY for live work
make dev                                      # docker-compose + uvicorn :8000
make worker                                   # extraction queue consumer
```

Full HTTP API + CLI usage with curl examples lives in
[`QC-Document-Validation/.planning/MANUAL_USAGE.md`](QC-Document-Validation/.planning/MANUAL_USAGE.md).

## Architecture highlights

- **Python 3.11+ / FastAPI / SQLAlchemy 2.0 async / asyncpg / Pydantic v2**
- **Single chokepoint per external system.** `AnthropicClient` is the
  only caller of the Anthropic SDK; `BlobStore` the only caller of
  Azure Blob; `GraphMailClient` the only caller of `msgraph-sdk`.
- **Hot-reloadable YAML rules.** Comparison logic lives in
  `config/validation_rules.yaml`; the rule loader watches the file.
- **Binary PASS / FAIL only.** No severity tiers anywhere — guarded by
  `tests/unit/test_models.py::test_no_severity_field_anywhere`.
- **Citations always on.** Every extracted field carries
  `page_number` + verbatim `cited_text` — load-bearing for audit
  evidence and developer experience.
- **Replay harness.** Re-run the validation engine against stored
  `raw_response.json` to test rule changes without spending tokens.
- **Self-healing pipeline.** Schema-violating Claude responses are
  quarantined to `extraction_failures`; a periodic worker reprompts
  with the validator error appended.

For the deeper why, see `docs/02_REQUIREMENTS_AND_DECISIONS.md`
(~30 ADRs) and `docs/03_SYSTEM_ARCHITECTURE.md`.

## Working pattern

The codebase has been built (and continues to evolve) using parallel
Claude Code agents dispatched in isolated git worktrees — see
[`QC-Document-Validation/.planning/NEXT_SESSION_PROMPT.md`](QC-Document-Validation/.planning/NEXT_SESSION_PROMPT.md)
for the wave-dispatch protocol and per-wave status.

## License

[MIT](LICENSE). The "Streck" name in the project refers to the QC
workflow that motivated the design; this is an independent reference
implementation, not an official Streck Inc. product.
