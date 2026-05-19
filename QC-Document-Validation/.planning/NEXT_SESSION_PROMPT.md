# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

---

```
You are joining the Streck QC Document Verification project mid-Phase 2.
Phase 2 Sprints 1 and 2 are committed on branch `phase-2-sprint-1`
(2026-05-19). Roughly 25 of the ~35 P2 items remain; everything in
Phase 3, 4, and 5 still ahead.

## CRITICAL: use the skill systems autonomously and aggressively

This project has three orthogonal skill systems. Use them BEFORE
reaching for raw tools — they exist to keep you disciplined and fast.

### superpowers (process & discipline)
- `superpowers:using-superpowers` (auto-loaded at session start)
- `superpowers:executing-plans` — when a ROADMAP item is the unit of work
- `superpowers:writing-plans` — only if ROADMAP needs revision before exec
- `superpowers:test-driven-development` — every pure-logic change
- `superpowers:subagent-driven-development` — DEFAULT FOR THIS PROJECT.
  Sprint 2 used 2 parallel agents (orchestrator + routers) successfully.
- `superpowers:dispatching-parallel-agents` — when 2+ items have
  non-overlapping file scopes
- `superpowers:systematic-debugging` — when something breaks
- `superpowers:requesting-code-review` — at phase boundaries
- `superpowers:verification-before-completion` — before marking tasks ✅
- `superpowers:finishing-a-development-branch` — when wrapping the branch

### gsd (get-shit-done — planning, executing, verifying ROADMAP items)
- `gsd:execute-phase` — for batch execution of a phase
- `gsd:plan-phase` — if you need to subdivide what's left
- `gsd:verify-work` — at every item boundary
- `gsd:plan-review-convergence` — when an item's scope drifts
- `gsd:code-review`, `gsd:code-review-fix` — at sprint boundaries
- `gsd:audit-milestone`, `gsd:audit-fix` — when closing a phase
- `gsd:add-tests`, `gsd:add-phase` — when you discover missing coverage

### gstack (live QA, debug, deploy)
- `gstack:investigate` — for any reported bug
- `gstack:code-review` — second pair of eyes on big changes
- `gstack:qa`, `gstack:qa-only` — when frontend work starts (P2.G)
- `gstack:design-review`, `gstack:plan-design-review` — same
- `gstack:codex` (challenge / review / consult) — when you want an
  independent model second opinion on tricky decisions
- `gstack:health` — quick codebase quality snapshot
- `gstack:land-and-deploy` — when ready to merge + deploy

**Skill priority when multiple apply:** process skills (brainstorming,
debugging) BEFORE implementation skills (frontend-design, etc). For a
ROADMAP item: gsd:execute-phase ≫ superpowers:executing-plans ≫
TDD/subagent skills as needed inside.

## CRITICAL: aggressive subagent + agent-team dispatch

You have the Agent tool. **Dispatch parallel subagents whenever 2+
items have non-overlapping file scopes.** Don't do everything in main
context — it bloats the window and serializes work that could parallel.

Concrete patterns proven this session:

1. **Verification agents** — after committing work, dispatch a
   foreground general-purpose agent to run the test suite, report
   PASS/FAIL in a tight table, and tell you if it's safe to proceed.
   Keeps test output out of your main context.

2. **Parallel implementation agents** — when two ROADMAP items touch
   different files, dispatch them as parallel background agents with
   `run_in_background: true`. Sprint 2 did this with D.1+D.2
   (orchestrator) and E.1+E.3 (routers) — saved ~30 minutes of
   sequential work.

3. **File-scope conflict analysis FIRST** — before dispatching parallel
   agents, list each agent's file scope. If two agents touch the same
   file, sequence them OR consolidate. Sprint 2's agents had ZERO file
   overlap, which is why the parallel dispatch worked.

4. **Rich prompts, not terse** — every parallel agent prompt should
   include:
   - What's already committed (so they don't redo work)
   - Their specific scope + acceptance criteria
   - What OTHER agents are doing (so they avoid overlap)
   - Files they MUST NOT touch (the other agent's scope)
   - Expected test count after their work + how to verify
   - Commit-message format (with ROADMAP IDs)
   - "DON'T" list — anti-goals

5. **Explore subagent for codebase questions** — when you need to know
   "where is X defined" across many files, use the Explore agent
   instead of running 5 Greps in your main context.

6. **claude-md-improver / code-reviewer at phase boundaries** — when
   closing a phase, run a background code-reviewer for an independent
   second opinion before merging.

## Read first (in order — total ~10 minutes)

1. `CLAUDE.md` (repo root) — project invariants, doc map, working style
2. `QC-Document-Validation/CLAUDE.md` — code-dir entry, current status
3. `QC-Document-Validation/.planning/CLAUDE.md` — planning artifact map
4. `QC-Document-Validation/.planning/POC_SUMMARY.md` — what V1 +
   Phase 2 Sprints 1+2 shipped, what's still bugged
5. `QC-Document-Validation/.planning/ROADMAP.md` — all remaining items
   (Sprint 1+2 marked ✅; rest are open)
6. Subdirectory CLAUDE.md files as you navigate

`docs/` (11 files, ~9k lines) is reference depth — only read on demand.

## What's done at HEAD (do NOT redo)

Branch: `phase-2-sprint-1`.

**Sprint 1 — lifespan wiring:**
- P2.A.1 ✅ — `app/db.py::create_engine_and_sessionmaker` + lifespan wires `app.state.engine` + `app.state.session_maker`
- P2.B.1 ✅ — Lifespan wires `app.state.queue = InMemoryJobQueue()`
- P2.C.1 ⚠️ scaffolding — `tests/integration/test_live_extraction.py` (@live, needs ANTHROPIC_API_KEY)
- P2.C.2 ⚠️ scaffolding — `tests/integration/test_blob.py` (testcontainers Azurite)

**Sprint 2 — repos + orchestrator + routers:**
- P2.A.3 ✅ — `FieldResultRepo.list(job_id)` + Fake
- P2.A.4 ✅ — Full `DiscrepancyRepo` (create/get/get_by_field_result/set_resolution/list_open) + Fake + provider
- P2.D.1 ✅ — `JobRepo.update_denormalized` + orchestrator backfills lot/po
- P2.D.2 ✅ — Orchestrator persists Discrepancy rows for every FAILed field
- P2.E.1 ✅ — `GET /api/verifications/{id}` returns real field_results
- P2.E.3 ✅ — `PATCH /api/field_results/{id}` resolves real Discrepancy via `get_by_field_result`
- P2.A.8 partial — `tests/integration/test_db.py` covers every repo against testcontainers Postgres (inert until `testcontainers[postgres]` lands in pyproject)

Test count at HEAD: ~145 unit+replay passing in ~9s (run `make test`
to confirm). Integration tier opt-in via `make test-integration` (needs
Docker) or `make test-live` (needs API key).

## Your mission this session

**Continue Phase 2.** Order of urgency from the ROADMAP "Recommended
ordering" section:

### Next-up batch (parallelizable across 3-4 subagents)

These have minimal cross-dependencies and ZERO overlapping file scopes
— prime candidates for parallel dispatch:

| Agent | Items | Files |
|---|---|---|
| A | P2.A.2 (Alembic) | `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial.py`, `Makefile` |
| B | P2.A.5–7 (more repos) + fakes | `app/models/db.py` (AuditRepo.list, ExtractionRunRepo.get_for_job, JobRepo.list), `tests/fakes/repos.py`, `tests/unit/test_repos_fakes.py` |
| C | P2.B.2 (worker session) + P2.B.4 (WORKER_BACKEND flag) | `app/workers/extraction_worker.py`, `app/config.py`, `tests/unit/test_queue_and_worker.py` |
| D | P2.H.1 (CI) + P2.H.3 (.gitattributes) | `.github/workflows/test.yml`, `.gitattributes` |

**Important constraint:** Agent B touches `db.py` and `tests/fakes/repos.py`.
If you ALSO want to dispatch P2.D.3 (retry counter) in the same wave,
Agent B and the D.3 agent will collide on `app/models/db.py` —
sequence them.

### Sprint 3 (after the above batch)

- P2.A.8 finalize — add `testcontainers[postgres]>=4.0` to `pyproject.toml`
  dev deps; run `make test-integration` once Docker is up
- P2.B.3 — Worker integration test with docker-compose Redis + Postgres
- P2.D.3 — `retry_count` increment + DLQ-on-overflow in ExtractionService
- P2.D.4 — Anthropic Files API cleanup worker (periodic)
- P2.E.2 — `GET /api/jobs?status=FAILED&page=...` review queue listing
  (needs P2.A.7 done first)
- P2.E.4 — `POST /api/jobs/{id}/reissue`
- P2.E.5 — `GET /debug/jobs/{id}/trace` full state per docs/07 §9.2
- P2.E.6 — `POST /debug/jobs/{id}/replay` with real DB
- P2.F.1–4 — CLI commands against real DB

### External-blocker conversations to start NOW

If you haven't already, drop a polite ping somewhere:

- **M365 admin** for `Mail.Send` permission (P3.A.1, Outlook
  notifications) — provisioning takes 1–2 weeks
- **Cloud team** for Azure subscription + deploy target (P5.D.*)
- **Regulatory Affairs** for retention + ZDR sign-off (P5.C.3, P5.E.1)

These don't block Phase 2 implementation but DO block Phase 3 and
Phase 5 deployment, so start the corp-IT clock now.

### Frontend (P2.G) — its own workstream

The React frontend is 8 items and can run in parallel with backend
work. **Dispatch as a dedicated agent** with the full P2.G scope as
its mission. Coordinate with backend on response shapes (P2.E.* endpoints).

## Working style

- **Python first.** C# port (docs/06) is reference only — don't write C#.
- **TDD for any pure logic** — failing test → minimal implementation →
  pass → commit. Per superpowers:test-driven-development.
- **Direct recommendations, no hedging.** Don't list 5 options when 1
  is right.
- **Concise chat summaries, comprehensive artifacts in files.** Ethan
  prefers tight chat replies + depth in committed files.
- **Commit per-item using ROADMAP IDs.** Format:
    `<scope>: <imperative summary> [P2.X.Y]`
  Examples from this session:
    `app: wire async SQLAlchemy engine + sessionmaker in lifespan [P2.A.1]`
    `repos: add FieldResultRepo.list + DiscrepancyRepo full surface [P2.A.3] [P2.A.4]`
  Use HEREDOC for multi-line bodies; include 2-3 line "why" + impact.
- **Match patterns established in V1 + Phase 2 Sprints 1-2.**
  Subdirectory CLAUDE.md files document the patterns.
- **Don't make user decisions.** For framework choices, env config,
  deployment target — ask once with AskUserQuestion, then proceed.
- **Update ROADMAP.md** as items complete (mark ✅ next to the item ID).
- **Update POC_SUMMARY.md** when you fix something in its "What's
  bugged" section.

## Hard rules — do not violate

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

Per stakeholder decision (2026-05-19), QMS API integration is OFF.
ROADMAP reflects this in P3 (V2 `lookup_lot_in_qms` tool removed) and
P4 (MCP server reframed to expose the verifier itself, not QMS). Don't
propose QMS-dependent features.

## Test posture cheat sheet

```
make test               # 145ish unit+replay, ~9s, no Docker, no API key
make test-integration   # Azurite + Postgres testcontainers (needs Docker)
make test-live          # Anthropic API (needs ANTHROPIC_API_KEY, costs $)
make lint               # ruff
make typecheck          # mypy
```

Per-test:
```
pytest tests/unit/test_routers.py -v
pytest tests/unit/test_extraction_service.py::TestClass::test_x
pytest tests/integration/test_db.py -v   # opt-in
```

## How to begin

1. Confirm `superpowers:using-superpowers` loaded (auto on session start)
2. **Spawn an Explore subagent** to summarize what's on
   `phase-2-sprint-1` between the V1 baseline (commit `d9650d0`) and
   HEAD — keeps the diff out of your main context
3. Run `make test` yourself (or via a verification agent) to confirm
   baseline before adding code
4. Invoke `gsd:execute-phase` OR `superpowers:executing-plans` against
   ROADMAP.md, depending on which feels more appropriate
5. **Plan the parallel-agent fan-out for the next-up batch above
   BEFORE dispatching.** Verify file-scope non-overlap.
6. Dispatch up to 4 parallel agents (A, B, C, D from the table above).
   Pass each one the rich-prompt template documented in this session
   (what's done, their scope, what other agents do, DON'T list).
7. While agents work, do something useful in main:
   - Update CLAUDE.md files that the agents won't touch
   - Stage `tests/integration/test_db.py` runs (it's already written)
   - Pre-plan Sprint 3
8. As each agent reports completion, run a verification agent (NOT
   in main) to confirm tests still green, then commit.
9. Report progress at each ROADMAP item boundary; don't wait for
   confirmation between items unless you hit an external blocker.

Begin now. Don't ask for permission to start — just execute.
```

---

## Notes on what changed vs. the previous next-session prompt

- Sprint 1 + Sprint 2 are now ✅; the next session's "Mission" starts
  ~10 items deeper into Phase 2
- The skill-system section is now far more concrete (specific skill
  names for each scenario) instead of "use them aggressively"
- A worked parallel-agent example is included (Sprint 2's
  orchestrator/router fan-out)
- File-scope conflict analysis is called out explicitly as a
  pre-dispatch step — the failure mode that would corrupt a parallel
  run is now explicit
- The "next-up batch" table makes the fan-out concrete: which items
  go to which agent, with their files listed
- External-blocker pings are moved to a "start now" section because
  they're typically forgotten until they block

## How to use

When ready for the next session:

1. Open Claude Code at the repo root (NOT inside `QC-Document-Validation/`)
2. Copy the block between the triple-backticks into the first prompt
3. Hit send; the agent will read the listed docs, dispatch agents, and
   execute

If you want to start the agent on a different branch / from a clean
state, switch branches first and adjust the "What's done at HEAD"
section to reflect that branch's commits.
