# CLAUDE.md — Planning artifacts

Five documents, each serving a different time horizon or audience:

| Doc | Time horizon | Use when |
|---|---|---|
| **IMPLEMENTATION_PLAN.md** | Past — V1 (P0–P8) | Understanding why V1 looks the way it does. **Historical; do not edit.** |
| **POC_SUMMARY.md** | Present — what's done, what's bugged | Onboarding; status updates; distinguishing "shipped" from "wired but stubbed" |
| **ROADMAP.md** | Future — P2 → P5, ~105 items | **The active work plan.** Start here for any "what next?" question |
| **NEXT_SESSION_PROMPT.md** | Hand-off | Copy-paste briefing for the next Claude Code session: dispatch pattern, what's done at HEAD, recommended wave plan |
| **MANUAL_USAGE.md** | Operator handoff | curl examples per route, CLI command-surface table, quickstart recipe, ops runbook fragments. Maintained as the public-facing "how do I run this thing" doc |

## Document responsibilities

### IMPLEMENTATION_PLAN.md
Original V1 plan written by the prior session. Describes the 8 phases
(P0 scaffold → P8 fixtures + replay) and the TDD discipline + commit
boundaries followed. Each item links to the relevant `docs/` section.
**All items completed.** Useful as a learning artifact for how V1 was
built — don't update.

### POC_SUMMARY.md
Companion to V1's HEAD commit. Three sections:
- "What shipped" — verified working with test counts
- "What's bugged or needs work" — 4 buckets (A: untested live, B:
  actual runtime gaps, C: cosmetic, D: scope-by-design)
- "How to run locally"

Update when bugs in buckets A/B/C are fixed (move to "fixed in P2.X.Y")
or new ones discovered (add with reproduction steps).

### ROADMAP.md
4 phases × ~105 items. Each item carries:
- ID (P2.A.1, P3.B.4, etc.) — use these in commit messages
- Files affected
- Dependencies (which items must finish first)
- Effort (S = <1d, M = 1–3d, L = 3+d)
- Acceptance criteria
- External blocker (e.g. "M365 admin provisions Mail.Send")

Update with `✅` markers as items complete. Add new items in-place;
keep IDs stable.

## Linking patterns

ROADMAP items reference `../../docs/*` (canonical project memory) and
POC_SUMMARY bugs. Commit messages should reference item IDs:

```
feat: wire async sessionmaker [P2.A.1]
fix: backfill verification_jobs.lot_number after extraction [P2.D.1]
```

This makes `git log --grep="P2.A.1"` find the implementation for any
roadmap item.

## QMS reminder

QMS API integration is **permanently dropped** per stakeholder decision
(2026-05-19). ROADMAP reflects this in P3 (the V2 `lookup_lot_in_qms`
tool removed) and P4 (MCP server reframed to expose the verifier itself,
not QMS). Don't propose features that require QMS access.

## When to update which doc

| Trigger | Update |
|---|---|
| Finished a ROADMAP item | Mark ROADMAP item ✅; reference ID in commit |
| Found a bug | POC_SUMMARY bucket A/B/C |
| Fixed a known bug | Move from POC_SUMMARY → done (cite ROADMAP item) |
| New phase / scope change | New entries in ROADMAP; ADR in `../../docs/02` if architectural |
| Stakeholder answered an open question | `../../docs/10` "Decisions Made" section |
