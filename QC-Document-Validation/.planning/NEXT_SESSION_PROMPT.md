# Initial Prompt for Next Claude Code Session

Copy/paste the block below into a new Claude Code session opened at the
repo root: `C:\Users\ethan\AIEngineering\streck-QC-Document-Validation\`

> Refreshed at the end of the 2026-05-19 session that closed Waves D, E,
> F, **and the Wave G read-only verification audit**. 255 tests passing
> in ~14s. Ruff: 0 errors. Routes: 15 registered. Idempotency, rate
> limit, `/metrics`, debug-trace/replay, review-queue, reissue,
> downloadable-report, self-heal, Files-cleanup, Graph notification —
> all spec-conformant. Mypy strict has 88 errors (mostly missing
> annotations on FastAPI router signatures + msgraph stub gaps) — known
> debt, not a regression. Repo published as a public GitHub project
> via `gh repo create` (see `git remote -v` at session start). The
> operator handoff lives at `.planning/MANUAL_USAGE.md`.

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

`main` HEAD includes 6 code waves (A–F) and one read-only verification
audit (Wave G). Items shipped since `ed1442b` (Phase 2 Sprints 1+2
merge):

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

**Wave G (4 parallel verification agents, read-only):** Audit-only.
No code changes. 4 agents reproduced + verified every shipped Wave
A–F claim: full test suite, every HTTP route via TestClient, every
`streck-qc` CLI command, every subdirectory `CLAUDE.md` against the
actual code. Net outcome: GREEN with 1 known YELLOW (mypy strict —
88 errors, mostly annotation gaps). Created
`.planning/MANUAL_USAGE.md` (622-line operator runbook: per-route
curl examples + CLI command surface + ops fragments). Fixed 4 HIGH
and 9 MED doc-staleness issues — most importantly the
`JobContext → RateLimit → CORS → app` inbound middleware order
(previously documented backwards in 4 places). After Wave G, the
repo was published as a public GitHub project; `git remote -v` at
session start shows the URL.

## What still needs work (Wave H candidates)

### Recommended Wave H dispatch (worktree-first; pick 2-3)

| Agent | Items | Files | Effort | Conflicts |
|---|---|---|---|---|
| H1 | P2.H.4 CI gate flip + P2.H.5 coverage gate | `.github/workflows/test.yml` | S | none |
| H2 | P3.C.5 auditor-friendly report variant | `app/services/report_writer.py`, `app/routers/verifications.py` (new endpoint or query flag) | M | report_writer.py only |
| H3 | P2.F.1 db status + P2.F.4 replay-from-db CLI | `app/cli/commands/db.py`, `app/cli/commands/replay.py` | S+S | none |
| H4 | P3.B.5 schema-violation rate metrics | `app/services/extraction.py` (instrumentation), `app/services/metrics.py` (counter names) | S | extraction.py only — defer if H2 also touches it |
| H5 | P3.D.3 per-job webhook | `app/services/webhooks.py` (new), `app/config.py` | M | config.py only |
| H6 | P2.A.8 `testcontainers[postgres]` in pyproject | `pyproject.toml`, possibly `tests/conftest.py` | S | none |
| H7 | Mypy strict cleanup (drive 88 → 0 across `app/`) | router signatures + `dependencies.py` + `workers/extraction_worker.py` + `main.py`; ignore msgraph.generated stubs | M | wide-scope; lint-only, no semantic changes — run as its own wave |

**Suggested Wave H:** H1 + H3 + H6 in parallel worktrees. All low-risk,
small, independent. H1 unblocks strict CI; H3 fills out the dev CLI;
H6 makes integration tests runnable. Keep H7 (mypy) for its own wave
because it touches every file under `app/`.

### Larger Wave I candidates

- P3.B.4 fixture-worthy promotion flow (auto-fixture creation)
- P3.C.5 + supporting work to enrich auditor PDF
- UP042 `(str, Enum)` → `StrEnum` migration with serialization snapshot
  tests (3 noqa'd in Wave F)
- `JobStatus` enum to replace bare strings — `QUARANTINED` and
  `FAILED_PERMANENTLY` keep accumulating (backlog #13)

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
  tests (proposed for Wave H6)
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
- **#10** P3.C.5 auditor variant — proposed for Wave H2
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

## End-to-end verification gap (Wave G punch list, 2026-05-19)

Wave G confirmed everything **automated** — tests, lint, type, route
contracts via TestClient, CLI commands against fakes. What remains is
proving the **runtime** flow against real infrastructure. Grouped by
gating factor:

### Achievable now (no external blocker)

| # | Check | Cost | How |
|---|---|---|---|
| 1 | **Azurite round-trip** (P2.C.2 ⚠️) — write + read a PDF through `BlobStore` against real Azurite | Docker only | `docker compose up azurite` → `pytest tests/integration/test_blob.py -m integration` |
| 2 | **Postgres repo round-trips** (P2.A.8 ⚠️) — exercise every repo against real asyncpg + migrations | Docker + 1-line pyproject add | Add `testcontainers[postgres]>=4.0` to `pyproject.toml`, then `pytest tests/integration/test_db.py -m integration` (Wave H6) |
| 3 | **Full local stack manual run** (P2.B.3) — boot uvicorn + worker against postgres+redis+azurite, POST 2 synthetic PDFs from `tests/fixtures/01_synthetic_clean_match/`, watch the worker transition `PENDING → EXTRACTING → VALIDATING → PASSED/FAILED`, GET the result | Docker only (uses `--from-json` no-API path) | `make dev` + `make worker` + curl recipe in `.planning/MANUAL_USAGE.md` §"End-to-end manual verification" |
| 4 | **Mypy strict cleanup** — 88 errors → 0 unblocks the strict CI gate | ~half a day | Proposed Wave H7 |

### Achievable for ~$0.10 in API cost

| # | Check | Cost | Unblocks |
|---|---|---|---|
| 5 | **First live Anthropic call** (P2.C.1 ⚠️) — confirms `beta.messages.parse` returns a validated `CrossDocumentExtraction` with citations against the current SDK version; resolves the defensive `.parsed_output` vs `.parsed` fallback | ~$0.05 per fixture pair | `export ANTHROPIC_API_KEY=sk-ant-...` → `pytest tests/integration/test_live_extraction.py -m live` |
| 6 | **Cassette capture** (P2.C.3) — record VCR cassette so `make test-contract` runs in CI without API key | included in (5) | First successful (5) writes the YAML cassette |

### Blocked on external

| # | Check | Blocker | Owner |
|---|---|---|---|
| 7 | Live Outlook email send (P3.A.4/.5) | M365 admin must grant `Mail.Send` Graph permission | IT / M365 admin (1–2 wk lag) |
| 8 | Field-list refinement + load-bearing fixtures | Real PO/COC pairs from Streck (synthetic fixtures are placeholders) | Ethan + Streck QC team |
| 9 | React frontend (P2.G) — review queue, override UI, PDF highlight viewer | Independent workstream; needs a React dev | Frontend hire |
| 10 | Azure deploy + Key Vault + immutable blob policy (P5.C–D) | Subscription + region from cloud team | Cloud team |

### Recommended order

To prove "the flow works" most efficiently: **do #1–#3 in one Docker
session (one afternoon, no API cost).** That goes from "tests pass
against fakes" to "uvicorn + worker actually process a job end-to-end
against real Postgres / Redis / Azurite." After that, **#5 (one paid
live call, ~$0.05) is the only thing standing between you and "this
app works against the real Anthropic API."** Everything else (mypy,
frontend, Azure deploy, Graph mail) is incremental polish or blocked
on someone else's timeline.

## Public GitHub remote + Streck-work clone workflow

The repo is now public at
**https://github.com/Adiemas/streck-qc-document-validation**.
GitHub Actions CI runs on every push (unit + replay + ruff on the
Python 3.11 / 3.12 matrix). First post-publication run completed in
~1m21s.

### Cloning into a Streck-internal environment

```bash
# Fresh clone (read-only is sufficient for Streck-side work)
git clone https://github.com/Adiemas/streck-qc-document-validation
cd streck-qc-document-validation/QC-Document-Validation
pip install -e .                            # editable install picks up app/ + cli
make test                                   # 255 pass in ~14s; no infra needed
```

If the Streck side wants to fork into a Streck-org GitHub repo, the
cleanest pattern is:

```bash
# On the Streck side: fork via the GitHub UI or
gh repo fork Adiemas/streck-qc-document-validation --org <streck-org> --clone

# Then add this public repo as `upstream` for ongoing syncs
git remote add upstream https://github.com/Adiemas/streck-qc-document-validation
git fetch upstream
git merge upstream/main                     # or rebase, depending on preference
```

### Pushing updates back to the public repo

The single-developer flow used so far (no PRs, just commit on `main`):

```bash
git checkout main
# ... do work, commit per-item with [P2.X.Y] / [P3.X.Y] tags ...
git push origin main                        # triggers CI automatically
gh run watch                                # tail the GitHub Actions run
```

If/when a second developer joins, switch to PR flow:

```bash
git checkout -b wave-i-<slug>
# ... work ...
git push -u origin wave-i-<slug>
gh pr create --base main --title "..." --body "..."
gh pr checks --watch                        # gate on green CI
gh pr merge --squash --delete-branch
```

### When the Streck environment needs private overrides

The codebase has two layers built for this:

- **`.env` (gitignored)** — `app/config.py` reads everything from env
  vars. Override `ANTHROPIC_API_KEY`, `DATABASE_URL`, `REDIS_URL`,
  `AZURE_STORAGE_CONN`, `NOTIFICATIONS_*`, `AZURE_AD_*` without
  touching code. The shipping `.env.example` enumerates every knob.
- **`config/validation_rules.yaml`** — hot-reloadable. Changing
  thresholds, adding fields to compare, switching comparison types
  does NOT require a code change or restart. The Streck QC team can
  own this file once they have real PO/COC templates.

If the Streck side needs to keep extensions private (custom rules,
internal-only fields, real fixture PDFs), the pattern is: keep the
private files in a Streck-internal repo and reference this public
repo as a pinned dependency, OR fork into a private mirror and merge
upstream selectively. Don't push real customer PDFs or lot numbers
to the public repo.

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
4. **Dispatch Wave H as 3 worktree agents** (H1 + H3 + H6 from the
   table above). Create `.worktrees/h1-ci-gates`,
   `.worktrees/h3-cli-db`, `.worktrees/h6-testcontainers`.
5. While Wave H runs, do useful main-context work:
   - Plan Wave I (P3.C.5 auditor PDF + P3.B.5 schema-violation
     metrics + P3.D.3 webhook). All have isolatable scopes.
   - Read remaining `docs/02_REQUIREMENTS_AND_DECISIONS.md` ADRs you
     haven't seen
6. As Wave H completes, dispatch a foreground verification agent to
   confirm GREEN. Then cherry-pick each agent's commits to `main` in
   dependency order. Tear down worktrees.
7. **Dispatch Wave I** with the bigger feature items, again in
   worktrees.
8. Repeat the cadence. Aim for 2-3 waves per session.
9. End the session with:
   - A docs-sync commit (CLAUDE.mds + ROADMAP + POC_SUMMARY)
   - An updated `.planning/NEXT_SESSION_PROMPT.md` reflecting what
     landed (you're reading the previous session's version now)
   - Worktree teardown verified (`git worktree list` shows only `main`)

Begin now. Don't ask for permission to start — just execute.
