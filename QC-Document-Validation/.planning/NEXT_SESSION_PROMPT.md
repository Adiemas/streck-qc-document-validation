# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

> Generated at the end of the 2026-05-19 session that closed Waves D, E,
> and F. HEAD on `main` is `fe05f79` (last Wave F lint commit; docs-sync
> at session end will roll forward by one commit). 255 tests passing in
> ~14s. Ruff: 0 errors. Verification verdict: GREEN.

---

You are joining the Streck QC Document Verification project deep into
Phase 3. The V2 feature set is **fully shipped behind config flags** —
Outlook Graph notifications, self-healing pipeline, downloadable PDF
reports, idempotency on uploads, Files-API cleanup, retry-with-DLQ,
rate-limit middleware, `/metrics` Prometheus endpoint, and the entire
P2.E router surface (review queue, reissue, debug trace, debug replay).
What remains is the long tail: cassettes + live tests for Graph (gated
on M365), CLI completion against real DB, the React frontend (P2.G,
independent workstream), the auditor-friendly report variant, and
production hardening (P5.*).

## YOUR DOMINANT WORKING PATTERN: worktree-first agent waves

The last 3 sessions validated three dispatch patterns. Default to
worktree parallel.

| Pattern | When | Race risk |
|---|---|---|
| **Worktree parallel** (each agent in `.worktrees/<name>/` on its own branch) | 2-4 agents; any chance of file overlap | **None observed across 6 waves** |
| **In-tree parallel** (all agents on `main` working tree) | 2 agents max, scopes entirely non-overlapping | Real (Wave A/B hit git races; ~30s recovery each) |
| **Sequential** | When pre-conditions chain (B depends on A's commits) | None |

**Default: worktree dispatch.** Mechanics:

```bash
cd <repo-root>
git worktree add .worktrees/<agent-name> -b wave-<id>-<slug> main
```

Each agent's prompt MUST include:

```
WORKTREE_ROOT = C:/Users/ethan/AIEngineering/streck-QC-Document-Validation/.worktrees/<name>
PROJECT_ROOT  = $WORKTREE_ROOT/QC-Document-Validation
BRANCH        = wave-<id>-<slug>
```

— with the explicit instruction: "All `Read`/`Write`/`Edit` calls must
use absolute paths under `WORKTREE_ROOT`. All `Bash` calls must `cd`
into `PROJECT_ROOT` first." When the agent reports DONE, cherry-pick
each commit (smaller branch first to minimize cherry-pick conflicts on
shared files like `tests/unit/test_routers.py` or `app/main.py`):

```bash
git cherry-pick <sha1> [<sha2> ...]
git worktree remove .worktrees/<name>
git branch -D wave-<id>-<slug>
```

The Agent tool's `isolation: "worktree"` parameter does NOT work in this
repo because the harness CWD (`QC-Document-Validation/`) isn't the git
root — `.git/` is one level up. Always use manual worktrees.

## Wave cadence pattern

Every productive session is a sequence of WAVES:

1. **Plan the wave** — pick 2-4 ROADMAP items. Build a file-scope
   conflict matrix BEFORE dispatching. Both Wave D and Wave E had two
   agents that touched shared files (`test_routers.py`, `extraction.py`,
   `config.py`) — additive changes in non-overlapping sections always
   auto-merged at cherry-pick time. Truly conflicting scope (e.g. lint
   cleanup that touches every file vs. agents adding new lines to the
   same files) needs to run in a separate wave.
2. **Dispatch in worktrees.** `run_in_background: true`. Each prompt:
   rich context, file ownership, forbidden files, commit format,
   verification commands.
3. **While agents work, do useful main-context work that does NOT
   touch their files.** Reading docs, planning the next wave, writing
   the next-session prompt are good options. Writing files in main is
   risky if it overlaps any agent's scope.
4. As each agent completes, the harness notifies you. **Do NOT poll
   or read the task output file.**
5. After ALL agents report DONE, dispatch ONE foreground verification
   agent to run the full test suite + sanity checks and report
   GREEN | YELLOW | RED in ≤250 words. Keeps raw test output OUT of
   your main context.
6. If GREEN: cherry-pick commits in dependency order (typically
   smaller branch first), commit the docs-sync (ROADMAP ✅ +
   POC_SUMMARY status block + relevant CLAUDE.mds), tear down
   worktrees + branches.
7. If YELLOW or RED: dispatch a fix agent with a tight repro + the
   verification output.

**Cadence targets (validated across 6 waves now):**
- Wave latency: 15-40 minutes dispatch → cherry-pick → close
- Wave breadth: 1-4 items per wave (Wave F was 1 wide-scope item; D/E
  were 2-3 items each)
- Session output: 3-4 waves = 6-15 items shipped
- Main-context cost per wave: ~5-10k tokens (because tests, full diffs,
  and big edits live inside agents)

Anti-patterns:
- In-tree parallel dispatch when worktree isolation would cost nothing
- Doing 1 item at a time in main when 2-3 could parallel-run
- Running pytest yourself instead of a verification agent
- Reading full sub-agent transcripts instead of trusting the summary
- Letting tasks linger in `in_progress` after the agent reports DONE
- Forgetting to remove worktrees after merging

## CRITICAL: skills first, raw tools second

Three skill systems are available. Invoke BEFORE using raw tools.
**Process skills first**, implementation skills second.

### superpowers (process discipline)
- `superpowers:using-superpowers` (auto-loaded)
- `superpowers:subagent-driven-development` — DEFAULT for this project
- `superpowers:dispatching-parallel-agents` — when 2+ items have
  non-overlapping file scopes
- `superpowers:using-git-worktrees` — REQUIRED before manual worktree
  setup (pattern validated 6 waves; reload to refresh safety steps)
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
2. `QC-Document-Validation/CLAUDE.md` — code dir entry; current status
   (Waves A–F merged; 255 tests; 0 ruff errors)
3. `QC-Document-Validation/.planning/CLAUDE.md` — 3 planning docs map
4. `QC-Document-Validation/.planning/POC_SUMMARY.md` — Wave A–F status
   blocks at the bottom
5. `QC-Document-Validation/.planning/ROADMAP.md` — Phase 3 mostly ✅;
   remaining items grouped at end of each section
6. `QC-Document-Validation/app/services/CLAUDE.md` — services map
   (now includes MetricsRegistry; ExtractionService gained `metrics`
   and `max_retries` kwargs)
7. `QC-Document-Validation/app/routers/CLAUDE.md` — routes map (15
   routes now; middleware order doc)

## What's done at HEAD (do NOT redo)

`main` HEAD includes 6 waves' worth of work since `ed1442b` (Phase 2
Sprints 1+2 merge):

**Wave A:** P2.A.2 (Alembic), P2.A.5/.6/.7 (repo methods), P2.B.2 (per-job
session), P2.B.4 (WORKER_BACKEND flag), P2.H.1 (GitHub Actions),
P2.H.3 (.gitattributes). 141 → 155 tests.

**Wave B:** P3.A.1/.2/.3/.6 (Outlook Graph), P3.B.1/.2 (self-healing
pipeline), P3.C.1/.2/.3 (downloadable PDF reports). 155 → 190 tests.

**Wave C (worktree):** P3.D.2 (idempotency), P2.D.4 (Files cleanup
worker). 190 → 207 tests.

**Wave D (worktree):** P2.E.2 (`GET /api/jobs`), P2.E.4 (reissue),
P2.E.5 (debug trace), P2.E.6 (debug replay). 207 → 220 tests.
Routes 12 → 14.

**Wave E (worktree):** P2.D.3 (retry counter + DLQ), P3.D.1
(`RateLimitMiddleware`), P3.D.4 (`/metrics` Prometheus). 220 → 255
tests. Routes 14 → 15. Middleware 2 → 3.

**Wave F (worktree, single agent):** P2.H.4 partial — full ruff
cleanup, 269 → 0 errors. 1 real F821 bug fix; everything else pure
formatting. Tests 255 → 255 (no regressions).

## What still needs work (Wave G candidates)

### Recommended Wave G dispatch (worktree-first; pick 2-3)

| Agent | Items | Files | Effort | Conflicts |
|---|---|---|---|---|
| G1 | P2.H.4 CI gate flip + P2.H.5 coverage gate | `.github/workflows/test.yml` | S | none |
| G2 | P3.C.5 auditor-friendly report variant | `app/services/report_writer.py`, `app/routers/verifications.py` (new endpoint or query flag) | M | report_writer.py only |
| G3 | P2.F.1 db status + P2.F.4 replay-from-db CLI | `app/cli/commands/db.py`, `app/cli/commands/replay.py` | S+S | none |
| G4 | P3.B.5 schema-violation rate metrics | `app/services/extraction.py` (instrumentation), `app/services/metrics.py` (counter names) | S | extraction.py only — defer if G2 also touches it |
| G5 | P3.D.3 per-job webhook | `app/services/webhooks.py` (new), `app/config.py` | M | config.py only |
| G6 | P2.A.8 `testcontainers[postgres]` in pyproject | `pyproject.toml`, possibly `tests/conftest.py` | S | none |

**Suggested Wave G:** G1 + G3 + G6 in parallel worktrees. All low-risk,
small, independent. G1 unblocks strict CI; G3 fills out the dev CLI;
G6 makes integration tests runnable.

### Larger Wave H candidates

- P3.B.4 fixture-worthy promotion flow (auto-fixture creation)
- P3.C.5 + supporting work to enrich auditor PDF
- UP042 `(str, Enum)` → `StrEnum` migration with serialization snapshot
  tests (3 noqa'd in Wave F)
- `JobStatus` enum to replace bare strings — `QUARANTINED` and
  `FAILED_PERMANENTLY` keep accumulating

### Phase 3 follow-ons gated on external blockers

- **P3.A.4** Graph cassette recording — gated on M365 admin or
  hand-crafted minimal cassette; current contract test module-skipped
- **P3.A.5** live Graph smoke test recipe — gated on M365 admin
- **P3.A.7** alert on `notification_send_failed` rate — needs P5.B.*
  observability stack
- **P3.B.3** triage UI for quarantined extractions — frontend, blocked
  on P2.G
- **P3.C.4** frontend "Download report" button — frontend, blocked on
  P2.G

### Phase 2 closeout still open

- **P2.A.8** testcontainers[postgres] in pyproject → unblocks integration
  tests (proposed for Wave G)
- **P2.B.3** worker integration test via docker-compose
- **P2.C.1-3** live Anthropic smoke tests + cassette capture (paid)
- **P2.C.4** live Redis round-trip
- **P2.F.2/.3/.5** richer CLI commands (db dump, highlight,
  compare-prompts)
- **P2.G.*** entire React frontend (independent workstream)
- **P2.H.2** snapshot-drift PR bot

### Backlog tasks from previous sessions

- **#9** Highlighter refactor — `highlighting.py` is path-based but
  `ReportWriter` wanted an in-memory `fitz.Document`. Factor the loop
  if a third caller emerges.
- **#10** P3.C.5 auditor variant — proposed for Wave G
- **#13** `JobStatus` enum — currently bare strings; PASSED, FAILED,
  QUARANTINED, FAILED_PERMANENTLY all in the wild
- **#14** Live/contract test for `self_heal_worker._main()` before
  cron-on

### External-blocker conversations to continue

- **M365 admin** for `Mail.Send` Graph permission — gates P3.A.4/.5.
  Typical lag: 1-2 weeks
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
  HEREDOC for body; include 2-3 line why + impact. End each commit body
  with `Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>`.
- **Match patterns in CLAUDE.md files.** Subdirectory CLAUDE.mds are
  the single source of truth for layer responsibilities. After every
  wave check whether the touched layer's CLAUDE.md still reflects
  reality.
- **Update ROADMAP.md as items complete.** Mark ✅; reference commit
  SHA. Same for POC_SUMMARY.md.
- **Don't make user decisions** for framework / env / deploy choices.
  Ask once with AskUserQuestion, then proceed.
- **Use worktree isolation by default for parallel agents.** Six waves
  in, zero regrets.

## Hard rules — do not violate

1. Production Order is always source of truth
2. Source PDFs immutable (annotate copies, never originals)
3. Binary PASS/FAIL — no severity tiers ever (verified by
   `test_no_severity_field_anywhere`)
4. Citations always on
5. Verbatim + normalized values both persisted
6. No PHI / trend analytics / Slack / Teams / Azure DevOps
7. Outlook email only (V2 Graph; V1 stub; both bound via
   `build_notification_service(settings)`)
8. YAML rules with hot reload (not in code)
9. Single chokepoint per external system (Anthropic, Blob, Graph)

## QMS is permanently dropped from scope

Per stakeholder decision (2026-05-19). ROADMAP reflects this in P3 (the
V2 `lookup_lot_in_qms` tool removed) and P4 (MCP server reframed to
expose the verifier itself, not QMS). Don't propose QMS-dependent
features.

## How to begin

1. Confirm `superpowers:using-superpowers` auto-loaded
2. Read the listed docs (Explore subagent if context is tight)
3. Optional: run `gstack:health` for a baseline (Wave F already drove
   ruff to 0, so the score should be high)
4. **Dispatch Wave G as 3 worktree agents** (G1 + G3 + G6 from the
   table above). Create `.worktrees/g1-ci-gates`,
   `.worktrees/g3-cli-db`, `.worktrees/g6-testcontainers`.
5. While Wave G runs, do useful main-context work:
   - Plan Wave H (P3.C.5 auditor PDF + P3.B.5 schema-violation
     metrics + P3.D.3 webhook). All have isolatable scopes.
   - Read remaining `docs/02_REQUIREMENTS_AND_DECISIONS.md` ADRs you
     haven't seen
6. As Wave G completes, dispatch a foreground verification agent to
   confirm GREEN. Then cherry-pick each agent's commits to `main` in
   dependency order. Tear down worktrees.
7. **Dispatch Wave H** with the bigger feature items, again in
   worktrees.
8. Repeat the cadence. Aim for 2-3 waves per session.
9. End the session with:
   - A docs-sync commit (CLAUDE.mds + ROADMAP + POC_SUMMARY)
   - An updated `.planning/NEXT_SESSION_PROMPT.md` reflecting what
     landed (you're reading the previous session's version now)
   - Worktree teardown verified (`git worktree list` shows only `main`)

Begin now. Don't ask for permission to start — just execute.
