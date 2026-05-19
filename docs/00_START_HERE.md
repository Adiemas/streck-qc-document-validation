# 00 — START HERE
## Streck QC Document Verification System — Claude Project Memory

> **For future Claude sessions reading this project:** Read this file first. It tells you what this project is, who you're working with, what's been decided, what's still open, and how the rest of the project memory is organized.

---

## What you're looking at

You are part of an ongoing software project at **Streck**, a biotech / clinical diagnostics company based in Omaha, Nebraska. The project is an internal application that uses Claude's vision and structured output capabilities to verify alignment between two related manufacturing documents (a Production Order and a Certification of Compliance) for the Quality Control team.

This project is in the **planning and architecture phase**. No production code has been written yet. The user (Ethan) has been working through requirements and architecture with prior Claude sessions, and the documents in this Claude Project memory capture the cumulative state of those discussions.

Your job in any session is to help with one of:
- **Architecture refinement** — sanity check, extend, or revise the design
- **Implementation** — write Python or C# code that matches the architecture
- **Prompt engineering** — refine the Claude system/extraction prompts
- **Schema work** — extend Pydantic / C# / SQL / YAML schemas keeping the four in sync
- **Testing strategy** — build out fixtures, replay harness, validation rules
- **Code review** — review changes against the architecture as encoded here

---

## Who you're working with

**The user is Ethan.** Key context:

- **Role:** Software developer at Streck
- **Primary language:** Python — this is what he reaches for naturally
- **Less comfortable with:** C# and TypeScript, which his broader team uses
- **Team composition:** Mostly C# and TypeScript developers
- **Working style:**
  - Often uses voice transcription input — expect casual, conversational phrasing, occasional misspellings ("Strick" / "Strike" → Streck, "compromise" might mean "comprise", etc.)
  - Iterates by talking through ideas, then asking Claude to refine and document
  - Doesn't want excessive disclaimers or hedging — direct, substantive responses
  - Doesn't care about token efficiency; cares about quality and completeness of output
  - Appreciates concise summaries in chat, comprehensive artifacts in files
  - Likes Mermaid diagrams, pseudocode, and side-by-side language comparisons
- **Communication preferences:**
  - When proposing code, give Python first, then C# (and frame C# concepts in terms of Python parallels — he reads C# faster that way)
  - When uncertain, propose options rather than pick one silently
  - Keep responses focused — don't pad with caveats

**Other people who matter (mentioned but not directly involved in sessions):**
- His broader team — C# / TypeScript developers who will co-build or maintain
- "Another developer on the team" — owns trend analytics / dashboarding (separate project, **out of scope here**)
- QC team — the end users of this app
- Regulatory Affairs — owns retention policy and compliance posture (not yet consulted)
- Whoever owns Azure AD / M365 admin — will need to provision `Mail.Send` permission for V2 notifications

---

## What this app does, in one paragraph

A QC team member uploads two PDF documents — a **Production Order** (the authoritative manufacturing record from Streck's production line) and a **Certification of Compliance / COC** (the customer-facing document issued downstream). The app sends both PDFs to Claude in a single Messages API call, asks Claude to extract a defined set of fields from each (lot number, expiration date, manufacture date, etc.) using structured outputs, and runs a deterministic validation engine that compares the COC's values against the Production Order's values field-by-field. Every field is **PASS** or **FAIL** — no severity tiers. Date formats are normalized to ISO 8601 *only for comparison purposes* (so `03/15/2027` matches `15-Mar-2027`), but the original verbatim strings are preserved alongside, and the source PDFs are never modified. If any field FAILs, the job goes to a review queue, a stubbed notification fires (Outlook email in V2), and a reviewer can click any field to see the cited region on the source PDF highlighted in yellow. Citations from Claude power both the production review UI and a developer CLI that produces annotated PDF copies for prompt iteration.

---

## What this project supports (the bigger picture)

This app is **one piece** of a broader Streck QC tooling initiative. Specifically:

- **This app:** Document-level verification — catches mismatches between PO and COC before COC release. **Scope of this project memory.**
- **Adjacent project (different developer):** Trend analytics dashboard — aggregates discrepancy data over time. Out of scope here, but its existence is the reason we deprioritized dashboarding in this app.
- **Upstream system:** Streck's QMS (Quality Management System) — system of record for lots, products, expirations. Currently *not integrated* with this app; V2 may add a `lookup_lot_in_qms` custom tool to make Claude a three-way verifier (PO ↔ COC ↔ QMS).
- **Downstream consumers:** Auditors, Regulatory Affairs, the QC review team. The audit trail this app produces (raw Claude responses + citations + audit log) is intentionally designed to satisfy "show me where this value came from" questions.

---

## Project state as of the current session

**Decided:**
- The architecture in this memory
- Binary pass/fail per field (no severity)
- Production Order is always the source of truth
- Source PDFs are never modified (read-only blob storage)
- Date normalization happens in the matching layer, never on source
- Citations always enabled; PDF highlight viewer is V1
- Outlook email notifications stubbed in V1 (Microsoft Graph in V2)
- Trend analytics is owned by someone else and is out of scope
- Batch API and Azure DevOps integration are out of scope
- Slack and Teams are out of scope
- Microsoft Graph is the right path for emails (vs SMTP)
- Stay deterministic in V1; defer custom tools / sub-agents to V2/V3

**Open / Not yet decided:**
- Python vs C# for production (POC will likely be Python; production target TBD)
- Sample real PDF pairs (Ethan hasn't shared any yet)
- Exact list of date formats Streck actually encounters
- Whether the QMS has a usable API today (drives V2 timeline)
- Specific Azure subscription / region / networking
- Retention periods (need Regulatory Affairs sign-off)
- M365 admin contact for `Mail.Send` permission
- Sprint timeline / team capacity

See `10_OPEN_QUESTIONS_AND_NEEDS.md` for the full status.

---

## How this memory is organized

```
claude_project_memory/
├── 00_START_HERE.md                    ← You are here
├── 01_BUSINESS_CONTEXT.md              Streck, QC workflow, the actual problem
├── 02_REQUIREMENTS_AND_DECISIONS.md    What's been decided, with reasoning
├── 03_SYSTEM_ARCHITECTURE.md           Diagrams + components + tech stack
├── 04_DATA_MODELS_AND_SCHEMAS.md       Pydantic / C# / JSON Schema / SQL / YAML
├── 05_PYTHON_IMPLEMENTATION_GUIDE.md   Python build reference
├── 06_CSHARP_IMPLEMENTATION_GUIDE.md   C# build reference (Python-dev framed)
├── 07_DEV_EXPERIENCE_AND_TESTING.md    CLI, fixtures, replay, highlighting, CI
├── 08_NOTIFICATIONS.md                 Outlook email (stub + Graph)
├── 09_CLAUDE_PLATFORM_ROADMAP.md       V2/V3 tool use, MCP, sub-agents
└── 10_OPEN_QUESTIONS_AND_NEEDS.md      Current status, blockers, what's needed
```

### Recommended reading order by task

| If you're doing this in a session... | Read these, in order |
|---|---|
| Getting up to speed from scratch | 00 → 01 → 02 → 03 |
| Implementing Python code | 00 → 02 → 03 → 04 → 05 |
| Implementing C# code | 00 → 02 → 03 → 04 → 06 |
| Setting up the dev loop | 00 → 03 → 07 |
| Writing or refining prompts | 00 → 02 → 04 → 05 (§System Prompts) |
| Planning V2 / V3 features | 00 → 02 → 09 |
| Wiring up notifications | 00 → 02 → 08 |
| Reviewing where the project stands | 00 → 10 |
| Code review of a PR | 00 → 02 → 04 → (05 or 06) |

---

## Hard rules to keep in mind every session

These are non-negotiable design invariants. If a session veers toward violating one, push back.

1. **Production Order is the source of truth — always.** The COC is being validated against the Production Order. Never reverse this assumption.

2. **Source PDFs are immutable.** They are uploaded to blob storage with an immutable-blob policy. The system reads them, extracts from them, copies them for annotation. It **never** modifies them. All normalization happens in the comparison layer.

3. **Results are binary per field: PASS or FAIL.** No severity, no priority, no weighting. A mismatch is a mismatch.

4. **Citations are always on.** Every extracted field carries a citation back to its source page and verbatim quote. This is both an audit requirement and a developer tool.

5. **Both verbatim and normalized values are persisted.** `raw_value_seen` = what the document said. `value` = normalized form for comparison (ISO 8601 dates, comma-stripped numerics). Reviewers see both.

6. **No PHI / patient data.** These are business records (production records, COCs). HIPAA does not apply. Standard internal-application confidentiality applies.

7. **No severity tiering anywhere.** Not in the schema, not in the database, not in the UI. Removed by explicit decision.

8. **No trend analytics in this app.** That's a different developer's project. Don't propose dashboards beyond a simple "list failed jobs" review queue.

9. **No Slack, no Teams.** Outlook email only. Stubbed in V1 behind an `INotificationService` interface; wired to Microsoft Graph in V2.

10. **Azure DevOps integration is out of scope** for V1 and V2. Don't propose creating work items from failed verifications.

---

## Working style cheat sheet

When Ethan asks for something, default to:

- **Python first, C# second** (with Python parallels in the C# version)
- **Code over prose** when explaining how something works
- **Mermaid diagrams** for flows, sequences, state — he likes them visually
- **Pseudocode** for high-level logic, real code for components you're confident about
- **Concise chat replies, comprehensive artifacts** when files are appropriate
- **Direct recommendations** when asked — don't hedge or list five options when one is right
- **Acknowledge tradeoffs** explicitly when picking one over another
- **Ask clarifying questions** only when actually blocked; otherwise make sensible assumptions and state them

When proposing changes to the architecture:
- Update the relevant memory file(s)
- Note which existing invariants might be affected
- Highlight any out-of-scope creep

When writing code:
- Match the project layout in `05_PYTHON_IMPLEMENTATION_GUIDE.md` or `06_CSHARP_IMPLEMENTATION_GUIDE.md`
- Use the data models from `04_DATA_MODELS_AND_SCHEMAS.md` — they're the single source of truth
- Reference the validation rules from `config/validation_rules.yaml` (defined in file 04)
- Include type hints (Python) / nullable annotations (C#)

---

## What "done" looks like for V1

The system can ingest a (Production Order, COC) PDF pair, extract a defined field set from each via Claude, normalize representations (especially dates), produce a per-field PASS/FAIL report with citations, persist everything for audit, surface failures in a review UI with PDF-highlight tracing, and log a stubbed notification when a job fails or an override is recorded. Dev CLI lets developers run extractions locally and produce annotated PDFs for prompt iteration. Replay test harness lets validation logic change without spending tokens. Hot-reload lets QC adjust comparison rules without redeploy.

That's V1. V2 wires Outlook email and may add custom tool use for QMS lookup. V3 extends to multi-document workflows.

---

## When you're ready, jump to `01_BUSINESS_CONTEXT.md` for the full backstory.
