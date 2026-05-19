# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

> Generated at the end of the 2026-05-19 session that closed Waves A, B,
> and C. HEAD on `main` is `3aa2093` (docs sync for Wave B+C close-out).
> 207 tests passing in ~15s. Verification verdict: GREEN.

---

You are joining the Streck QC Document Verification project mid-Phase 3.
The V2 feature set is **mostly shipped behind config flags** (Outlook
Graph notifications, self-healing extraction pipeline, downloadable PDF
reports, idempotency on uploads, periodic Anthropic Files cleanup).
The remaining Phase 3 work is the long tail: cassettes + live tests for
the Graph integration, observability glue (rate-limit middleware,
`/metrics`, send-failure alerts), the auditor-friendly report variant,
and a handful of API/CLI surface gaps from Phase 2 that didn't block V2.

## YOUR DOMINANT WORKING PATTERN: worktree-first agent waves

The previous session validated three dispatch patterns. Use the one
that matches your wave's file-scope profile:

| Pattern | When to use | Cost | Race risk |
|---|---|---|---|
| **In-tree parallel** (all agents on `main` working tree) | 2 agents max, scopes entirely non-overlapping | Cheapest setup | **Real.** Wave A (4 agents) and Wave B (3 agents) each hit races where one agent's `git add` swept in another's untracked files. Recoverable via soft-reset + restore-staged, but costs ~30s per recovery + cognitive load |
| **Worktree parallel** (each agent in `.worktrees/<name>/` on its own branch) | 2-4 agents with any chance of file overlap; the strict isolation default | Worktree creation + cherry-pick to merge | **None observed.** Wave C (2 agents in worktrees) finished with zero git issues |
| **Sequential** (one agent at a time) | When pre-conditions chain (item B depends on item A's commits) | No parallelism benefit | None |

**Default to worktree dispatch.** The mechanics:

```bash
cd <repo-root>
git worktree add .worktrees/<agent-name> -b wave-<id>-<slug> main
# .worktrees/ is already in .gitignore from b1eeb0f
```

Each agent's prompt should include:

```
WORKTREE_ROOT = C:/Users/ethan/AIEngineering/streck-QC-Document-Validation/.worktrees/<name>
PROJECT_ROOT  = $WORKTREE_ROOT/QC-Document-Validation
BRANCH        = wave-<id>-<slug>
```

— with the explicit instruction: "All `Read`/`Write`/`Edit` calls must
use absolute paths under `WORKTREE_ROOT`. All `Bash` calls must `cd` into
`PROJECT_ROOT` first." When the agent reports DONE with its branch SHA,
cherry-pick onto `main`:

```bash
git cherry-pick <sha1> [<sha2> ...]
git worktree remove .worktrees/<name>
git branch -D wave-<id>-<slug>
```

The Agent tool's `isolation: "worktree"` parameter does NOT work in this
repo because the harness CWD (`QC-Document-Validation/`) isn't the git
root — `.git/` is one level up. Use manual worktrees.

## Every productive session is a sequence of WAVES

  1. Plan the wave: identify 2-4 ROADMAP items. Build the file-scope
     conflict matrix BEFORE dispatching. If two items would touch the
     same file (most commonly `app/main.py`, `app/models/db.py`,
     `app/services/extraction.py`), either sequence them or merge into
     one agent prompt.
  2. **Default: dispatch in worktrees.** Each agent gets its own branch.
     Each agent's prompt: rich context, file ownership, forbidden files,
     commit format, verification commands. `run_in_background: true`.
  3. While agents work, do useful main-context work that doesn't touch
     their files (read docs, plan next wave, update docs outside the
     agent scope).
  4. As each agent completes, the harness notifies you. Do NOT poll or
     read the task output file.
  5. After ALL agents in the wave report DONE, dispatch ONE foreground
     verification agent to run the full test suite + sanity checks and
     report GREEN | YELLOW | RED in ≤250 words. Keeps raw test output
     OUT of your main context.
  6. If GREEN: cherry-pick each agent's commits into `main` in
     dependency order, run final verification, commit the docs-sync
     (ROADMAP ✅ + POC_SUMMARY status block + code-dir CLAUDE.md
     updates). Tear down worktrees + branches.
  7. If YELLOW or RED: dispatch a fix agent with a tight repro + the
     verification output.
  8. Repeat for the next wave.

Cadence targets (validated last session):
  - Wave latency: 20-45 minutes dispatch → cherry-pick → close
  - Wave breadth: 2-4 items closed per wave
  - Session output: 3-4 waves = 8-15 items shipped
  - Main-context cost per wave: ~5-10k tokens (because tests, full
    diffs, and big edits live inside agents)

Anti-patterns that erode cadence:
  - In-tree parallel dispatch when worktree isolation would cost
    nothing extra
  - Doing 1 item at a time in main context when 2-4 could run in parallel
  - Running pytest yourself instead of a verification agent
  - Reading the full sub-agent transcript instead of trusting the
    summary
  - Letting tasks linger in `in_progress` after the agent reports DONE
  - Forgetting to remove worktrees after merging (`git worktree list`
    will accumulate stale entries)

## CRITICAL: skills first, raw tools second

Three skill systems are available. Invoke BEFORE using raw tools.
**Process skills first**, implementation skills second.

### superpowers (process discipline)
- `superpowers:using-superpowers` (auto-loaded)
- `superpowers:dispatching-parallel-agents` — when 2+ items have
  non-overlapping file scopes
- `superpowers:using-git-worktrees` — REQUIRED before manual worktree
  setup (we've validated the pattern; load to refresh the safety steps)
- `superpowers:subagent-driven-development` — DEFAULT for this project
- `superpowers:executing-plans` — once per ROADMAP wave
- `superpowers:test-driven-development` — every pure-logic change
- `superpowers:systematic-debugging` — when something's broken
- `superpowers:finishing-a-development-branch` — at wave close

### gsd (planning + execution)
- `gsd:execute-phase`, `gsd:plan-phase`, `gsd:verify-work`
- `gsd:code-review`, `gsd:audit-milestone`, `gsd:add-tests`

### gstack (live QA + investigation)
- `gstack:investigate` for reported bugs
- `gstack:codex` for independent second opinions
- `gstack:health` for codebase quality snapshots
- `gstack:qa`, `gstack:design-review` when frontend work starts

## Read first (~10 minutes)

1. `CLAUDE.md` (repo root) — project invariants, doc map
2. `QC-Document-Validation/CLAUDE.md` — code dir entry + current status
   (V1 + Phase 2 Sprint 1/2 + Wave A/B/C all merged; 207 tests)
3. `QC-Document-Validation/.planning/CLAUDE.md` — 3 planning docs map
4. `QC-Document-Validation/.planning/POC_SUMMARY.md` — Wave A/B/C status
   blocks at the bottom
5. `QC-Document-Validation/.planning/ROADMAP.md` — Phase 3 ✅ items
   marked, Wave D candidates open
6. `QC-Document-Validation/app/services/CLAUDE.md` — new services map
   (ReportWriter, OutlookGraphNotificationService, IdempotencyStore)
7. `QC-Document-Validation/app/workers/CLAUDE.md` — new workers
   (self_heal_worker, file_cleanup_worker)

## What's done at HEAD (do NOT redo)

`main` branch, HEAD `3aa2093`. 23 commits since `ed1442b` (Phase 2 Sprints
1+2 merge).

**Wave A (Phase 2 closeout):** P2.A.2 Alembic + 0001 baseline,
P2.A.5/.6/.7 repo methods (`AuditRepo.list`, `ExtractionRunRepo.get_for_job`,
`JobRepo.list` with pagination), P2.B.2 per-job AsyncSession in worker,
P2.B.4 `WORKER_BACKEND` flag + `build_job_queue` factory, P2.H.1 GitHub
Actions CI matrix (3.11 + 3.12), P2.H.3 `.gitattributes`. Test count
141 → 155.

**Wave B (Phase 3 V2 primary):** P3.A.1/.2/.3/.6 Outlook Graph
notifications (`GraphMailClient` chokepoint + `OutlookGraphNotificationService`
+ `build_notification_service` factory + tenacity retry on `APIError` 429/5xx,
all lazy-imported so unit tests run without msgraph-sdk installed).
P3.B.1/.2 self-healing pipeline (`SchemaViolationError` quarantine path +
`ExtractionFailureRepo` + `self_heal_worker` pure loop). P3.C.1/.2/.3
downloadable PDF reports (`ReportWriter` + annotated source pages +
`/report.pdf` endpoint). Test count 155 → 190.

**Wave C (Phase 3 polish, in isolated worktrees):** P3.D.2 idempotency
on uploads (`Idempotency-Key` + SHA-256 fingerprint + `InMemoryIdempotencyStore`).
P2.D.4 Anthropic Files cleanup periodic worker (`AnthropicClient.list_files()`
+ `file_cleanup_worker.run_file_cleanup_loop`). Test count 190 → 207.

Test count: **207 unit+replay passing in ~15s**. Lint count climbed
182 → 252 (informational; CI marks ruff as `continue-on-error`).

## What still needs work

### Recommended Wave D dispatch (worktree-first; pick 2-4)

| Agent | Items | Files | Effort | Conflicts |
|---|---|---|---|---|
| D1 | P2.E.2 review queue + P2.E.4 reissue | `app/routers/jobs.py` (new) OR extend `verifications.py`; `app/main.py` (register if new router); tests | M+S | main.py only |
| D2 | P2.E.5 debug trace + P2.E.6 debug replay | `app/routers/debug.py`; tests | S+S | none |
| D3 | Lint cleanup (task #15) | ALL of `app/`, `tests/` — ruff --fix run + manual review for B008/UP045/I001 | M | wide-scope (worktree mandatory) |
| D4 | P3.D.1 rate-limit + P3.D.4 /metrics | `app/middleware/rate_limit.py` (new), `app/routers/metrics.py` (new), `app/main.py` (register); tests | M+S | main.py only (conflicts with D1 if D1 also touches main.py) |
| D5 | P2.F.1 db status + P2.F.4 replay-from-db CLI | `app/cli/commands/db.py`, `app/cli/commands/replay.py`; tests | S+S | none |

Suggested wave: **D1 + D2 + D3** in parallel worktrees. D1 conflicts
with D4 on main.py, so push D4 to a later wave. D5 (CLI) is independent
and small — bundle with D2 if you want a 4th agent.

### Phase 3 follow-ons (smaller, post-V2)

- **P3.A.4** Graph cassette recording — gated on M365 admin or hand-craft
  a minimal cassette; current contract test is module-skipped
- **P3.A.5** live Graph smoke test recipe — gated on M365 admin
- **P3.A.7** alert on `notification_send_failed` rate — needs P5.B.* observability
- **P3.B.3** triage UI for quarantined extractions — frontend, blocked on P2.G
- **P3.B.4** "mark as fixture-worthy" flow — auto-creates a fixture from corrected response
- **P3.B.5** schema-violation rate metrics — small, depends on observability
- **P3.C.4** frontend "Download report" button — frontend, blocked on P2.G
- **P3.C.5** auditor-friendly report variant — join `extracted_fields` + `discrepancies` for richer per-field values; **task #10 tracks**
- **P3.D.3** per-job webhook (alt to email)

### Phase 2 closeout still open

- **P2.A.8** add `testcontainers[postgres]` to pyproject → integration tests run
- **P2.B.3** worker integration test via docker-compose
- **P2.C.1-3** live Anthropic smoke tests + cassette capture (paid)
- **P2.C.4** live Redis round-trip
- **P2.D.3** retry-on-transient counter (small, touches extraction.py)
- **P2.F.2/.3/.5** richer CLI commands (db dump, highlight, compare-prompts)
- **P2.G.*** entire React frontend (independent workstream)
- **P2.H.2** snapshot-drift PR bot
- **P2.H.4** lint+mypy CI gates — **blocked by task #15 lint cleanup**
- **P2.H.5** coverage gate

### Backlog tasks from previous session

- **#9** Highlighter refactor — `highlighting.py` is path-based but
  `ReportWriter` wanted an in-memory `fitz.Document`. Factor the loop
  if a third caller emerges.
- **#10** P3.C.5 (auditor report variant)
- **#13** Introduce `JobStatus` enum — currently bare strings; new
  `QUARANTINED` value joined the set in P3.B.1
- **#14** Live/contract test for `self_heal_worker._main()` before
  cron-on
- **#15** Lint cleanup (252 → target ~150 errors)

### External-blocker conversations to continue

Drop polite pings; corp IT moves slowly:
- **M365 admin** for `Mail.Send` Graph permission — gates P3.A.4 cassette
  recording + P3.A.5 live test. ~1-2 weeks corp IT typical
- **Cloud team** for Azure subscription + deploy target (P5.D.*)
- **Regulatory Affairs** for retention sign-off + ZDR confirmation
  (P5.C.3, P5.E.1)
- **Ethan** for real PO/COC fixtures (file 10 §3.1) — still unblocks
  live extraction validation

## Working style

- **Python first.** C# port is reference only.
- **TDD for pure logic.** Every normalization / validation / service-level
  pure function gets a failing test first.
- **Direct recommendations, no hedging.** One right answer, not five.
- **Concise chat, depth in committed files.**
- **Commit per-item with `[P2.X.Y]` / `[P3.X.Y]` ROADMAP IDs.** Format:
    `<scope>: <imperative summary> [P3.X.Y]`
  HEREDOC for body; include 2-3 line why + impact.
- **Match patterns in CLAUDE.md files.** Subdirectory CLAUDE.mds are
  the single source of truth for layer responsibilities. Last session
  updated services/, integrations/, workers/, and tests/ CLAUDE.mds —
  they reflect current state.
- **Update ROADMAP.md as items complete.** Mark ✅; reference commit
  SHA. Same for POC_SUMMARY.md.
- **Don't make user decisions** for framework / env / deploy choices.
  Ask once with AskUserQuestion, then proceed.
- **Use worktree isolation by default for parallel agents.** The git-race
  recovery cost in main-tree dispatch isn't worth saving the worktree
  setup overhead.

## Hard rules — do not violate

1. Production Order is always source of truth
2. Source PDFs immutable (annotate copies, never originals)
3. Binary PASS/FAIL — no severity tiers ever
4. Citations always on
5. Verbatim + normalized values both persisted
6. No PHI / trend analytics / Slack / Teams / Azure DevOps
7. Outlook email only (V2 Graph; V1 stub; both still bound via
   `build_notification_service(settings)`)
8. YAML rules with hot reload (not in code)
9. Single chokepoint per external system (now: Anthropic, Blob, Graph)

## QMS is permanently dropped from scope

Per stakeholder decision (2026-05-19). ROADMAP reflects this in P3 (the
V2 `lookup_lot_in_qms` tool removed) and P4 (MCP server reframed to
expose the verifier itself, not QMS). Don't propose QMS-dependent
features.

## How to begin

1. Confirm `superpowers:using-superpowers` auto-loaded
2. Read the listed docs (Explore subagent if context is tight)
3. Run `gstack:health` for a quick codebase snapshot — establishes
   a baseline score you compare against at session end
4. **Dispatch Wave D as 3 worktree agents** (D1 + D2 + D3 from the
   table above). Use the worktree pattern: create
   `.worktrees/d1-endpoints`, `.worktrees/d2-debug-router`,
   `.worktrees/d3-lint-cleanup`. Verify file-scope non-overlap first.
5. While Wave D runs, do useful main-context work:
   - Plan Wave E (P3.D.1 rate-limit + P3.D.4 /metrics + P2.D.3 retry
     counter; conflicts with D1 on main.py so must follow)
   - Read `docs/02_REQUIREMENTS_AND_DECISIONS.md` ADRs you haven't seen
   - Update repo-root CLAUDE.md if you find drift
6. As Wave D completes, dispatch a foreground verification agent to
   confirm GREEN. Then cherry-pick each agent's commits to `main` in
   dependency order. Tear down worktrees.
7. **Dispatch Wave E** with rate-limit middleware + /metrics + retry
   counter, again in worktrees.
8. Repeat the cadence. Aim for 2-3 waves per session.
9. End the session with:
   - A docs-sync commit (CLAUDE.mds + ROADMAP + POC_SUMMARY)
   - An updated `.planning/NEXT_SESSION_PROMPT.md` reflecting what
     landed (you're reading the previous session's version now)
   - Worktree teardown verified (`git worktree list` shows only `main`)

Begin now. Don't ask for permission to start — just execute.
