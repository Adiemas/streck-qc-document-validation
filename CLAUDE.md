# CLAUDE.md — Streck QC Document Validation

Fast on-ramp for every Claude Code session in this repo. Read this first; reach
for `docs/` only when you need depth. Architecture is settled — match the
patterns; don't re-derive them.

---

## 1. What this app is

An internal Streck app that compares two related manufacturing PDFs — a
**Production Order (PO)** and a **Certification of Compliance (COC)** — using
Claude vision + structured outputs + citations. QC uploads the pair, Claude
extracts a defined field set from both in a single Messages API call, a
deterministic validation engine produces a per-field **PASS/FAIL** report with
clickable yellow-highlight provenance, and a reviewer resolves failures
(`COC_INCORRECT`, `REQUEST_REISSUE`, `FALSE_POSITIVE`, `ESCALATED`). The
audit log captures everything for FDA / ISO 13485 / customer audits.

---

## 2. Hard rules (non-negotiable invariants)

If a session veers toward violating one, push back.

1. **Production Order is always the source of truth.** COC is what's being
   validated against the PO. Never reverse this.
2. **Source PDFs are immutable.** Read-only blob (immutable-blob policy).
   Annotations write a *copy* to a sibling container. Never modify the original.
3. **Binary PASS/FAIL per field.** No severity tiers anywhere — schema, DB,
   UI, notifications, or prompts.
4. **Citations always on.** Every extracted field carries a citation
   (`page_number` + verbatim `cited_text`). Load-bearing for audit AND
   developer experience.
5. **Persist both verbatim and normalized.** `raw_value_seen` is what the PDF
   said; `value` is the normalized comparison form (ISO 8601 dates,
   comma-stripped numerics). Reviewers see both.
6. **No PHI / patient data.** Business records only. HIPAA does not apply.
7. **No trend analytics in this app.** Different developer's project.
8. **Outlook email only.** No Slack, no Teams. V1 = stub behind
   `INotificationService`; V2 = Microsoft Graph (already implemented;
   swapped in via `NOTIFICATIONS_ENABLED=true`; live send currently
   gated on M365 admin provisioning `Mail.Send`).
9. **No Azure DevOps work-item integration.**
10. **Don't auto-correct COCs.** Surface mismatches; human always resolves.

## 3. Things to NOT do (from files 05 & 06 §"Things to NOT do")

- Don't put validation rules in code → they live in `config/validation_rules.yaml`.
- Don't mix HTTP and business logic in routers → routers call services; services don't know about HTTP.
- Don't call the Claude API from anywhere except `AnthropicClient` (Python) / `IAnthropicClient` (C#). One chokepoint.
- Don't retry indefinitely → cap at 3, then DLQ.
- Don't swallow worker exceptions → log, DLQ, move on.
- Don't use sync DB calls → SQLAlchemy 2.0 async / `AsyncSession` everywhere.
- Don't skip citations to save tokens → required everywhere.
- Don't normalize values before storing in `raw_value_seen` → that field is verbatim only.
- Don't add severity. Binary only.
- Don't ship without the `streck-qc` CLI — the dev loop relies on it.

---

## 4. Directory layout

```
streck-QC-Document-Validation/
├── CLAUDE.md                       ← this file (root, not in docs/ or code/)
├── docs/                           ← READ-ONLY reference (~9k lines, 11 files)
│   ├── 00_START_HERE.md            project memory entry point
│   ├── 01_BUSINESS_CONTEXT.md      Streck, QC workflow, the actual problem
│   ├── 02_REQUIREMENTS_AND_DECISIONS.md   ~30 ADRs with reasoning
│   ├── 03_SYSTEM_ARCHITECTURE.md   diagrams, components, tech stack
│   ├── 04_DATA_MODELS_AND_SCHEMAS.md   Pydantic / C# / JSON Schema / SQL / YAML
│   ├── 05_PYTHON_IMPLEMENTATION_GUIDE.md   Python build reference
│   ├── 06_CSHARP_IMPLEMENTATION_GUIDE.md   C# port reference (Python-framed)
│   ├── 07_DEV_EXPERIENCE_AND_TESTING.md   CLI, fixtures, replay, CI
│   ├── 08_NOTIFICATIONS.md         Outlook email (stub + Graph)
│   ├── 09_CLAUDE_PLATFORM_ROADMAP.md   V2/V3 custom tools, MCP, sub-agents
│   └── 10_OPEN_QUESTIONS_AND_NEEDS.md   current blockers + status
│
└── QC-Document-Validation/         ← ALL code lives here
    ├── app/                        FastAPI app, services, integrations, workers, CLI
    ├── config/                     validation_rules.yaml + prompts/
    ├── tests/                      unit / replay / contract / integration + fixtures
    ├── pyproject.toml
    ├── docker-compose.dev.yml
    ├── Makefile
    └── .env.example
```

**Critical:** `docs/` is reference. Code goes in `QC-Document-Validation/`. Don't mix them.

---

## 5. When working on X, read doc Y

| If you're doing this in a session… | Read these, in order |
|---|---|
| Getting up to speed from scratch | 00 → 01 → 02 → 03 |
| Implementing Python code | 00 → 02 → 03 → 04 → 05 |
| Implementing C# code | 00 → 02 → 03 → 04 → 06 |
| Setting up the dev loop / tests / CLI | 00 → 03 → 07 |
| Writing or refining prompts | 00 → 02 → 04 → 05 (§7 System Prompts) |
| Planning V2 / V3 features | 00 → 02 → 09 |
| Wiring up notifications | 00 → 02 → 08 |
| Reviewing where the project stands | 00 → 10 |
| Code review of a PR | 00 → 02 → 04 → (05 or 06) |

Reference docs as "file 05", "file 10", or full filename. Sessions read those references back to find context fast.

---

## 6. Working style

- **Python first**, C# second. Frame C# in terms of Python parallels when explaining.
- **Code over prose** when explaining how something works.
- **Mermaid diagrams** for flows / sequences / state.
- **Direct recommendations, no hedging.** Don't list five options when one is right.
- **Acknowledge tradeoffs explicitly** when picking one approach over another.
- **Ask clarifying questions only when actually blocked** — otherwise make sensible assumptions and state them.
- **Match patterns in `docs/`.** Data model (file 04), project layout (file 05), test structure (file 07) — single source of truth. Disagreement with the docs means *you're* wrong, not the docs.
- **Concise summaries in chat, comprehensive artifacts in files.** Ethan prefers tight responses; depth lives in committed files.

---

## 7. Common commands (once scaffolded)

```bash
# Dev environment
make dev               # docker-compose up (postgres, redis, azurite) + uvicorn --reload
make worker            # python -m app.workers.extraction_worker

# Tests
make test              # unit + replay (~14s, no Docker, no API key)
make test-replay       # replay tests only
make test-contract     # vcrpy-recorded Anthropic + Graph calls
make test-integration  # Azurite + Postgres testcontainers (needs Docker)
make test-live         # pytest -m live  (real API, costs money)

# Dev CLI
streck-qc extract <po.pdf> <coc.pdf>             # extract + annotate locally
streck-qc highlight <job_id>                     # re-render annotated PDFs from stored citations
streck-qc replay <job_id>                        # re-run validation against stored raw_response
streck-qc replay-all                             # regression check across every fixture
streck-qc record <po.pdf> <coc.pdf> --name <fx>  # capture a new fixture
streck-qc compare-prompts <a> <b>                # A/B prompts on fixtures
streck-qc rules check                            # validate validation_rules.yaml
streck-qc db status                              # job-counts dashboard

# Direct invocation if `streck-qc` isn't on PATH
python -m app.cli extract ...
```

---

## 8. Current blockers (file 10 §3 — top 3 critical)

1. **Sample real PO/COC pairs.** *Needed from:* Ethan + QC team. The field list in file 04 is informed guesswork; real templates will refine it. Replay fixtures need real documents to be load-bearing. Mitigation: build with synthetic PDFs that approximate Streck's templates.
2. **Python vs C# for production.** *Needed from:* Ethan + team. POC builds in Python regardless (Ethan's primary skill, fastest SDK surface). Decision determines whether to port for production. File 06 keeps the C# port viable.
3. **M365 admin for `Mail.Send` permission.** *Needed from:* IT / M365
   admin. Gates the live Outlook Graph notification path (P3.A.4/.5).
   `OutlookGraphNotificationService` is implemented + flag-gated; needs
   real permission to send mail. Typical IT lag: 1–2 weeks.

> **QMS dropped from scope** per stakeholder decision 2026-05-19. Any
> ADR or roadmap item that depended on QMS access has either been removed
> (P3 `lookup_lot_in_qms`) or reframed (P4 MCP server now exposes the
> verifier itself, not QMS). Don't propose QMS-dependent features.

Operational blockers (V2 only): Azure environment specifics, Regulatory
Affairs retention sign-off. See file 10 §4–§6 for the full list.

---

## 9. What "done" looks like for V1

The system can ingest a (PO, COC) PDF pair, extract a defined field set from
each via Claude, normalize representations (especially dates), produce a
per-field PASS/FAIL report with citations, persist everything for audit,
surface failures in a review UI with PDF-highlight tracing, and log a stubbed
notification on FAIL or override. Dev CLI runs locally and produces annotated
PDFs for prompt iteration. Replay harness lets validation logic change without
spending tokens. Hot-reload lets QC adjust comparison rules without redeploy.

V2 (mostly already shipped behind config flags as of 2026-05-19) wires
Outlook email via Microsoft Graph, adds a self-healing extraction
pipeline that quarantines and re-prompts schema-violating responses,
generates downloadable PDF verification reports, and exposes
operational endpoints (`/metrics`, rate limit, idempotency,
debug-trace/replay, review-queue + reissue). V3 extends to multi-document
workflows, an MCP server exposing the verifier itself (not QMS — that
integration has been dropped), and a Custom Skill for Claude.ai.
