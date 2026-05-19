# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

---

```
You are joining the Streck QC Document Verification project at the start
of Phase 2 (Make V1 Deployable). The V1 POC is complete and committed at
HEAD (2026-05-19 — 13 commits, 119 tests passing in ~6s).

## CRITICAL: use the skill systems autonomously

This project uses three skill systems. Use them aggressively, in this
priority order:

1. **superpowers** — particularly:
   - superpowers:using-superpowers (auto-loaded at session start)
   - superpowers:executing-plans (for ROADMAP.md item execution)
   - superpowers:test-driven-development (for any pure logic)
   - superpowers:subagent-driven-development (dispatch fresh subagent per task)
   - superpowers:dispatching-parallel-agents (for 2+ independent work streams)
   - superpowers:systematic-debugging (when something's broken)
   - superpowers:requesting-code-review (at phase boundaries)

2. **get-shit-done (gsd)** — particularly:
   - gsd:execute-phase
   - gsd:plan-phase (only if ROADMAP needs revision)
   - gsd:verify-work (at item boundaries)

3. **gstack** — particularly:
   - investigate (debug)
   - code-review
   - qa
   - design-review (when frontend work begins in P2.G)

You have access to subagents via the Agent tool. Dispatch them
aggressively for:
- Independent parallel work streams (e.g. P2.A DB wiring and P2.C live
  smoke tests have no shared state — run in parallel)
- Research that would bloat the main context (SQLAlchemy async patterns
  via context7, Anthropic SDK changes, Azure Service Bus integration)
- Code review at phase boundaries (independent second opinion)
- The React frontend track (P2.G) — entire workstream can run as a
  dedicated agent

## Read first (in order)

1. `CLAUDE.md` (repo root) — project invariants, doc map, working style
2. `QC-Document-Validation/CLAUDE.md` — code-level entry
3. `QC-Document-Validation/.planning/CLAUDE.md` — planning doc set
4. `QC-Document-Validation/.planning/POC_SUMMARY.md` — what V1 shipped
   + what's bugged + how to run locally
5. `QC-Document-Validation/.planning/ROADMAP.md` — all remaining
   phases P2 through P5 with ~105 scoped items
6. Subdirectory CLAUDE.md files as you navigate:
   `app/`, `app/models/`, `app/services/`, `app/integrations/`,
   `app/routers/`, `app/workers/`, `app/cli/`, `tests/`,
   `tests/fixtures/`, `config/`
7. `docs/` only when you need depth on a specific architectural decision
   — the CLAUDE.md files point at the right doc section for each topic

## Your mission this session

**Execute Phase 2 of the ROADMAP autonomously.** Per ROADMAP.md
"Recommended ordering":

### Sprint 1 (1 day) — highest urgency

After this sprint, the app actually serves real traffic end-to-end:

- **P2.A.1** — Wire async SQLAlchemy engine + sessionmaker in lifespan
- **P2.B.1** — Wire InMemoryJobQueue into lifespan (default for dev)
- **P2.C.1** — First live Anthropic API call against a real PDF pair
- **P2.C.2** — First live Azurite upload/download cycle

### Sprint 2 (3–5 days) — visible API surface

After this sprint, the React frontend (P2.G) can proceed in parallel:

- **P2.A.3** — Implement FieldResultRepo.list(job_id)
- **P2.D.1** — Backfill verification_jobs.lot_number + .po_number
- **P2.D.2** — Persist Discrepancy rows for every FAILed field
- **P2.E.1** — GET /api/verifications/{id} returns full field_results
- **P2.E.3** — PATCH /api/field_results/{id} looks up real Discrepancy

### Subsequent (parallelizable)

- P2.A.* + P2.B.2 — Worker session lifecycle
- P2.F — CLI completion (DB-backed commands)
- P2.G — React frontend (DISPATCH AS SUBAGENT — independent workstream)
- P2.H — CI infra (DISPATCH AS SUBAGENT — independent)

### External-blocker items — kick off conversations now

- P3.A — Outlook Graph notifications (blocked on M365 admin —
  start the request thread; provisioning takes 1–2 weeks)
- P5.D — Azure infra (blocked on cloud-team direction)

## Working style

- **Python first.** C# port is reference only.
- **TDD for any pure logic** — failing test → minimal implementation →
  pass → commit, per superpowers:test-driven-development.
- **Direct recommendations, no hedging.** Don't list 5 options when 1
  is right.
- **Concise chat summaries, comprehensive artifacts in files.** Ethan
  prefers tight chat replies + depth in committed files.
- **Commit per-item using ROADMAP IDs.** Format:
    `<scope>: <imperative summary> [P2.A.1]`
  Example: `feat(api): wire async sessionmaker in lifespan [P2.A.1]`
- **Match patterns established in V1.** Subdirectory CLAUDE.md files
  document the patterns; follow them.
- **Don't make user decisions.** For framework choices, env config,
  deployment target — ask once, then proceed.
- **Update ROADMAP.md** as items complete (mark ✅ next to the item ID).
- **Update POC_SUMMARY.md** when you fix something in its "What's
  bugged" section (move to a "Fixed in P2.X" subsection).

## Hard rules — do not violate (from CLAUDE.md root)

1. Production Order is always source of truth
2. Source PDFs are immutable (annotate copies, never originals)
3. Binary PASS/FAIL — no severity tiers ever
4. Citations always on
5. Both verbatim + normalized values persisted
6. No PHI / trend analytics / Slack / Teams / Azure DevOps integration
7. Outlook email only (V1 stub → V2 Graph)
8. YAML rules with hot reload (not in code)
9. Single chokepoint per external system (one file per SDK)

## QMS is permanently dropped from scope

Per stakeholder decision (2026-05-19), QMS API integration is OFF the
table for this project. ROADMAP reflects this:
- P3 — Original V2 `lookup_lot_in_qms` tool removed
- P4 — MCP server reframed to expose the verifier itself, not QMS

Do not propose features that depend on QMS access. Don't try to
"helpfully" suggest it as a "future option" — it's settled.

## How to begin

1. Confirm `superpowers:using-superpowers` loaded (auto on session start)
2. Read the listed docs (use the Explore subagent if context is tight)
3. Spawn a `claude-md-management:claude-md-improver` subagent in the
   background to validate the CLAUDE.md files are accurate against the
   current code
4. Invoke `superpowers:executing-plans` against ROADMAP.md
5. Create TodoWrite snapshot of Sprint 1 items + their dependencies
6. Begin with P2.A.1. Use TDD for the session factory + a real
   round-trip test against a test Postgres (use testcontainers or
   docker-compose)
7. Report progress at each ROADMAP item boundary; don't wait for
   confirmation between items unless you hit an external blocker

Begin now. Don't ask for permission to start — just execute.
```

---

## Why this prompt is structured this way

- **Skills explicitly named up front** so the new session uses them
  proactively rather than waiting to be told.
- **Read order is curated** so the agent doesn't waste context reading
  all 11 doc files when 4 short ones cover most of what they need.
- **Sprint 1 is concrete** so there's no ambiguity about where to start
  — 4 specific item IDs, all from ROADMAP §"Recommended ordering."
- **Parallelization is encouraged** with two specific subagent
  candidates (P2.G, P2.H) so the agent knows when to fan out.
- **Hard rules + QMS reminder** baked in so the new session doesn't
  drift into out-of-scope territory.
- **Commit format with IDs** so future sessions can `git log --grep` to
  trace any ROADMAP item to its implementation.
- **Permission to start without asking** — "Begin now. Don't ask for
  permission" — matches the autonomous-execution working style
  established in this session.
