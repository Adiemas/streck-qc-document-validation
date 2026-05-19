# Streck QC Document Validation

Internal Streck app that uses Claude vision + structured outputs + citations to
verify alignment between a **Production Order (PO)** and a **Certification of
Compliance (COC)** before the COC is released to the customer.

This is the code directory. Architecture, requirements, decisions, and
implementation reference live in `../docs/` and `../CLAUDE.md`.

## Quick links

- **Working with Claude Code in this repo:** `../CLAUDE.md` (root)
- **Project memory / architecture:** `../docs/00_START_HERE.md` then files 01–10
- **Python build reference:** `../docs/05_PYTHON_IMPLEMENTATION_GUIDE.md`
- **Dev experience / CLI / testing:** `../docs/07_DEV_EXPERIENCE_AND_TESTING.md`
- **Open questions / current blockers:** `../docs/10_OPEN_QUESTIONS_AND_NEEDS.md`

## Hard invariants

- Production Order is **always** source of truth
- Source PDFs are **immutable** (never modified, only copied for annotation)
- Per-field result is **binary** PASS/FAIL — **no severity tiers**
- Citations are **always on** (audit + dev experience are both load-bearing)
- Both `value` (normalized) and `raw_value_seen` (verbatim) are persisted
- **Outlook email only** for notifications (stubbed V1, Microsoft Graph V2)
- **No PHI, no trend analytics, no Slack/Teams, no Azure DevOps integration**

## Setup (after Python modules land)

```bash
# 1. Copy env template and fill in your ANTHROPIC_API_KEY
cp .env.example .env

# 2. Install
make install

# 3. Start postgres + redis + azurite, then run uvicorn --reload
make dev

# 4. In another terminal, run the worker
make worker

# 5. Run tests (sub-5s; no API calls)
make test
```

## CLI

```bash
streck-qc extract <po.pdf> <coc.pdf>             # extract + annotated PDFs
streck-qc highlight <job_id>                     # re-render from stored citations
streck-qc replay <job_id>                        # re-run validation against stored response
streck-qc replay-all                             # regression check over every fixture
streck-qc record <po.pdf> <coc.pdf> --name <fx>  # capture a new fixture (live API)
streck-qc compare-prompts <a> <b>                # A/B prompts on fixtures
streck-qc rules check                            # validate validation_rules.yaml
streck-qc db status                              # job-counts dashboard
```

## Status

**Scaffold only.** Directories, configs, dependencies, and prompts are in
place. Python module implementations have not been written yet. See
`../CLAUDE.md` §8 for current blockers.
