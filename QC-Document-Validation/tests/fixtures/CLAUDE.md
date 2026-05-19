# CLAUDE.md — Test fixtures

Each fixture is one (PO, COC) pair with expected outputs. Powers the
replay harness without API calls.

## Per-fixture format

```
NN_<scenario_name>/
├── po.pdf                       Source PDF (synthetic or anonymized real)
├── coc.pdf                      Source PDF
├── raw_response.json            CrossDocumentExtraction (what Claude returns)
├── expected_extraction.json     Alias of raw_response in V1
├── expected_report.json         ValidationReport from validate()
└── README.md                    Scenario notes (what + why)
```

The `raw_response.json` IS the source of truth for replay — the PDFs
are there for the highlight viewer + the `streck-qc record` workflow.

## Current fixtures (synthetic)

| Name | Scenario | Expected |
|---|---|---|
| `01_synthetic_clean_match` | All fields agree; dates differ in format | PASS |
| `02_synthetic_date_format_normalizes` | PO MM/DD/YYYY vs COC "Month DD YYYY"; PO ref with suffix | PASS (after prefix rule) |
| `03_synthetic_real_mismatch` | expiration_date off by 10 days | FAIL on expiration_date |

## Regenerating synthetic fixtures

```bash
python scripts/generate_synthetic_fixtures.py
```

Idempotent — overwrites `raw_response.json` + `expected_report.json` so
they stay in sync with the current validation engine. Run after:

- Changes to `app/services/validation.py` semantics
- Changes to `config/validation_rules.yaml`
- Changes to default values in `tests/unit/builders.py`

## Capturing a real fixture (V2 / when real PDFs land)

```bash
streck-qc record path/to/real_po.pdf path/to/real_coc.pdf \
    --name 04_real_<scenario>
```

**Costs API tokens.** Anonymize real customer data before committing
(customer names, addresses, internal contact emails). Lot numbers +
product codes are OK to keep.

## When to add a new fixture

| Trigger | Why |
|---|---|
| New comparison rule | Test both PASS and FAIL paths |
| New extraction edge case | Low-quality scan, missing field, OCR noise |
| Production bug repro | "Mark as fixture-worthy" via P3.B.4; prevents regression |
| New COC template variant | Caught by snapshot-drift bot in P2.H.2 |

## Versioning

If a breaking schema change lands, version fixtures: `tests/fixtures/v2/`.
The current V1 fixtures stay in `tests/fixtures/` (no version prefix).

## File size

- Synthetic PDFs are tiny (1-3 KB each)
- Real PDFs may be larger — use Git LFS or external blob store with
  SHA-256 checksums in the repo if any exceed 1MB

## What the replay harness checks

For every fixture, `tests/replay/test_replay.py` asserts:
1. Per-field status (PASS/FAIL) matches `expected_report.json`
2. Overall status matches
3. Aggregate counts (passed/failed/checked) match

Any drift = test failure. Update the expected_report deliberately if the
drift is intended.
