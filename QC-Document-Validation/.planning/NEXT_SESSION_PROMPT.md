# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

This session enters **Phase 3 (V2 features — Outlook, self-heal, PDF
reports)** while a parallel track closes the remaining Phase 2 items.
The dominant working pattern is **agent-cadence parallelism**: every
session is a sequence of waves, each wave dispatches 3-5 background
agents on non-overlapping file scopes, verification agents close each
wave before the next dispatches.

---

```
You are joining the Streck QC Document Verification project at the
start of Phase 3 (V2 features — Outlook notifications, self-healing
pipeline, downloadable PDF reports). Phase 2 Sprints 1 and 2 are
merged to `main` (commit `ed1442b`, 2026-05-19). About 25 Phase 2
items remain and run as a parallel closeout track alongside Phase 3.

## YOUR DOMINANT WORKING PATTERN: agent-cadence parallelism

Every productive session is a sequence of WAVES. A wave is:

  1. Plan the wave: identify 3-5 ROADMAP items with non-overlapping
     file scopes. Build the file-scope conflict matrix BEFORE
     dispatching — if two agents touch the same file, sequence them
     or consolidate.
  2. Dispatch 3-5 background general-purpose agents in a single
     message (Agent tool, run_in_background: true). Each agent gets
     a rich prompt: what's already done, their scope, files they MUST
     NOT touch, expected test count delta, commit-message format.
  3. While agents work, do something useful in main context that
     doesn't touch their files (CLAUDE.md updates outside their
     scope, planning docs, P3-prep research, etc.).
  4. As each agent completes, the harness notifies you via task-
     notification. Do NOT poll or read the task output file — just
     wait for notifications.
  5. After ALL agents in the wave report done, dispatch ONE
     foreground verification agent: it runs the full test suite,
     reads the diff summary, and reports GREEN | YELLOW | RED in
     under 250 words. This keeps test output OUT of your main context.
  6. If GREEN: commit each agent's work as separate atomic commits
     (one per ROADMAP ID). If YELLOW or RED: dispatch a fix agent
     with a tight repro + acceptance criteria.
  7. Update ROADMAP.md (mark ✅) and POC_SUMMARY.md as part of a
     final wave-close commit.
  8. Repeat for the next wave.

Cadence targets:
  - Wave latency: 30-60 minutes from dispatch to commit
  - Wave breadth: 3-5 items closed per wave
  - Session output: 2-3 waves per session = 6-15 items shipped
  - Main-context cost per wave: ~5-10k tokens (because tests, full
    diffs, and big edits live inside agents)

Anti-patterns that erode cadence:
  - Doing 1 item at a time in main context when 4 could run in
    parallel
  - Running pytest yourself instead of a verification agent
  - Reading the full sub-agent transcript instead of trusting the
    summary
  - Dispatching agents WITHOUT a file-scope conflict matrix (causes
    merge conflicts; you've been warned)
  - Letting tasks linger in `in_progress` after the agent reports
    done (mark completed immediately on notification)

## CRITICAL: skills first, raw tools second

Three skill systems are available. Invoke BEFORE using raw tools:

### superpowers (process discipline)
- `superpowers:using-superpowers` (auto-loaded)
- `superpowers:executing-plans` — once per ROADMAP wave
- `superpowers:subagent-driven-development` — DEFAULT for this
  project; agent-cadence parallelism IS this skill applied
- `superpowers:dispatching-parallel-agents` — when 2+ items have
  non-overlapping file scopes (use the matrix-first pattern)
- `superpowers:test-driven-development` — every pure-logic change
- `superpowers:systematic-debugging` — when something's broken
- `superpowers:requesting-code-review` — at phase boundary
- `superpowers:finishing-a-development-branch` — at wave close

### gsd (planning + execution)
- `gsd:execute-phase` — primary driver of Phase 3 waves
- `gsd:plan-phase` — if you need to subdivide a phase before exec
- `gsd:verify-work` — at every item boundary
- `gsd:code-review`, `gsd:code-review-fix` — at sprint boundaries
- `gsd:audit-milestone`, `gsd:audit-fix` — at phase close
- `gsd:add-tests` — when you discover missing coverage

### gstack (live QA + investigation)
- `gstack:investigate` — for any reported bug; uses scientific method
- `gstack:codex` (challenge / review / consult) — independent model
  second opinion on tricky decisions
- `gstack:health` — quick codebase quality snapshot at session start
- `gstack:qa`, `gstack:design-review` — when frontend work starts
- `gstack:land-and-deploy` — after Phase 3 first deploy
- `gstack:canary` — post-deploy regression watching

**Skill priority when multiple apply:** process skills (executing-
plans, debugging) BEFORE implementation skills (frontend-design,
mcp-builder). For a Phase 3 wave: `gsd:execute-phase` ≫ `superpowers:
subagent-driven-development` ≫ TDD inside individual agent prompts.

## Read first (in order — ~10 minutes)

1. `CLAUDE.md` (repo root) — project invariants, doc map
2. `QC-Document-Validation/CLAUDE.md` — code dir entry + current status
3. `QC-Document-Validation/.planning/CLAUDE.md` — 3 planning docs map
4. `QC-Document-Validation/.planning/POC_SUMMARY.md` — what shipped,
   including Sprint 1 + Sprint 2 progress
5. `QC-Document-Validation/.planning/ROADMAP.md` — Phase 2 ✅ items
   marked, Phase 3+ open
6. `QC-Document-Validation/docs/02_REQUIREMENTS_AND_DECISIONS.md` §1.2
   — V2 feature spec (Phase 3 work)
7. `QC-Document-Validation/docs/08_NOTIFICATIONS.md` — Outlook Graph
   wire format + cassette pattern (P3.A.*)

## What's done at HEAD (do NOT redo)

`main` branch, commit `ed1442b` (merge of phase-2-sprint-1).

**Phase 2 Sprint 1 ✅** — lifespan wires sessionmaker + queue;
integration scaffolding for live Anthropic + Azurite.

**Phase 2 Sprint 2 ✅** — FieldResultRepo.list, DiscrepancyRepo full
surface, orchestrator backfills lot/po + persists Discrepancies on
FAIL, both GET and PATCH endpoints hydrate real values from real
repos.

Test count: 141 unit+replay passing in ~9s. 16 integration tests
written, all skip cleanly without Docker / API key / postgres extra.

## What still needs work

### Phase 2 closeout (parallel track — Wave A candidates)

These 4 items have non-overlapping file scopes and form a clean wave:

| Agent | Items | Files | Effort |
|---|---|---|---|
| A1 | P2.A.2 Alembic | `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial.py`, `Makefile` | M |
| A2 | P2.A.5–7 more repos + fakes + parity tests | `app/models/db.py` (AuditRepo.list, ExtractionRunRepo.get_for_job, JobRepo.list), `tests/fakes/repos.py`, `tests/unit/test_repos_fakes.py` | M |
| A3 | P2.B.2 worker session + P2.B.4 WORKER_BACKEND flag | `app/workers/extraction_worker.py`, `app/config.py`, `tests/unit/test_queue_and_worker.py` | M |
| A4 | P2.H.1 CI + P2.H.3 .gitattributes | `.github/workflows/test.yml`, `.gitattributes` | M |

### Phase 3 — V2 features (PRIMARY focus — Wave B candidates)

After Wave A, dispatch Wave B with 3 Phase 3 items:

| Agent | Items | Files | External blocker | Effort |
|---|---|---|---|---|
| B1 | P3.A.1–3 Outlook Graph notifications (code against fakes + vcrpy cassette; toggle off in dev) | `app/services/notifications.py`, `app/integrations/graph_client.py` (new), `app/config.py`, `tests/contract/test_outlook_graph.py`, `tests/contract/cassettes/graph_send_mail.yaml` | Mail.Send perm only blocks live test, NOT impl | L |
| B2 | P3.B.1 quarantine + P3.B.2 self-heal worker | `app/integrations/anthropic_client.py`, `app/services/extraction.py`, `app/workers/self_heal_worker.py` (new), `app/models/db.py` (ExtractionFailureRepo) | none | L |
| B3 | P3.C.1–3 PDF report generator + endpoint | `app/services/report_writer.py` (new), `app/routers/verifications.py` (`/report.pdf` endpoint) | none | L |

### Wave C candidates (after B)

- P3.D.1 rate limiting middleware
- P3.D.2 idempotency keys on uploads
- P3.D.4 Prometheus /metrics endpoint
- P3.B.3 triage UI (frontend work — coordinate with P2.G if it starts)
- P2.D.3 retry-on-transient-error counter
- P2.D.4 Anthropic Files API cleanup periodic worker

### External-blocker conversations to start NOW

Drop polite pings; corp IT moves slowly:

- **M365 admin** for `Mail.Send` Graph permission (P3.A.1 live test) —
  1-2 weeks typical
- **Cloud team** for Azure subscription + deploy target (P5.D.*)
- **Regulatory Affairs** for retention sign-off + ZDR confirmation
  (P5.C.3, P5.E.1)

## Working style

- **Python first.** C# port is reference only.
- **TDD for pure logic.** Every normalization / validation / service-
  level pure function gets a failing test first.
- **Direct recommendations, no hedging.** One right answer, not five.
- **Concise chat, depth in committed files.**
- **Commit per-item with [P2.X.Y] / [P3.X.Y] ROADMAP IDs.** Format:
    `<scope>: <imperative summary> [P3.A.1]`
  HEREDOC for body; include 2-3 line why + impact.
- **Match patterns in CLAUDE.md files.** Subdirectory CLAUDE.mds are
  the single source of truth for layer responsibilities.
- **Update ROADMAP.md as items complete.** Mark ✅; reference commit
  SHA. Same for POC_SUMMARY.md.
- **Don't make user decisions** for framework / env / deploy choices.
  Ask once with AskUserQuestion, then proceed.

## Hard rules — do not violate

1. Production Order is always source of truth
2. Source PDFs immutable (annotate copies, never originals)
3. Binary PASS/FAIL — no severity tiers ever
4. Citations always on
5. Verbatim + normalized values both persisted
6. No PHI / trend analytics / Slack / Teams / Azure DevOps
7. Outlook email only (V2 Graph; V1 stub already wired)
8. YAML rules with hot reload (not in code)
9. Single chokepoint per external system

## QMS is permanently dropped from scope

Per stakeholder decision (2026-05-19). ROADMAP P3 lookup_lot_in_qms
removed; P4 MCP server reframed to expose the verifier itself, not
QMS. Don't propose QMS-dependent features.

## How to begin

1. Confirm `superpowers:using-superpowers` auto-loaded
2. Read the listed docs (use Explore subagent if context is tight)
3. Run `gstack:health` for a quick codebase snapshot — establishes
   a baseline score you compare against at session end
4. **Dispatch a 4-agent Wave A** for Phase 2 closeout (table above).
   Use the rich-prompt template; verify file-scope non-overlap first
5. While Wave A runs, do useful main-context work that doesn't
   touch their files:
   - Read `docs/08_NOTIFICATIONS.md` to prep for Wave B prompts
   - Read `docs/02 §1.2` to confirm V2 scope hasn't drifted
   - Update repo-root CLAUDE.md if you find drift
6. As Wave A completes, dispatch a foreground verification agent
   to confirm GREEN. Then commit each agent's work as a separate
   atomic commit (you may need to git-add file-by-file if agents
   left work uncommitted).
7. **Dispatch a 3-agent Wave B** for Phase 3 primary work.
8. Repeat the cadence. Aim for 2-3 waves per session.
9. End the session with:
   - A docs-sync commit (CLAUDE.mds + ROADMAP + POC_SUMMARY)
   - An updated `.planning/NEXT_SESSION_PROMPT.md` reflecting what
     landed (you're reading the previous session's version now)
   - A merge to `main` (use `--no-ff` for the merge commit)

Begin now. Don't ask for permission to start — just execute.
```

---

## Notes on this prompt (vs. the previous version)

This is the **Phase 3 entry** prompt. Key changes vs. the previous
(Sprint-3-of-Phase-2) version:

- **Agent-cadence pattern is now the dominant section** — moved from
  scattered tips to a 7-step rhythm at the top of the prompt. The
  "wave" terminology is concrete and measurable (latency target,
  breadth target, session-output target).
- **Two-track structure** — Phase 2 closeout (Wave A, 4 agents) +
  Phase 3 primary (Wave B, 3 agents) lets the next session ship in
  both phases simultaneously, not serially.
- **Anti-patterns are called out explicitly** — the failure modes
  observed this session (1-at-a-time in main, polling sub-agents,
  reading transcripts) get explicit "don't do this" treatment.
- **Wave C is sketched but not specified** — leaves the next
  session room to plan its own third wave based on Wave A/B
  outcomes (which can't be predicted at prompt-write time).

## How to use

When ready for the next session:

1. Open Claude Code at the repo root (NOT inside `QC-Document-Validation/`)
2. Copy the block between the triple-backticks above into the first
   prompt
3. The agent will read the docs, dispatch Wave A in parallel,
   execute. Expected output: 2-3 waves × 3-5 items = 6-15 items
   landed per session.
