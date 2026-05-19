# 10 — Open Questions & Needs
## Streck QC Document Verification System

> Purpose of this file: Track the project's current status, list every open question, identify blockers, and capture what's needed from Ethan and other Streck stakeholders to keep moving. Future Claude sessions should consult this file when asked "where does the project stand?" or "what's blocking us?" — and should update it when decisions are made or new questions surface.

---

## 1. Snapshot — Where We Are

**Phase:** Architecture and planning complete. POC implementation has not started.

**Documentation:** This Claude Project memory (files 00–10) captures every architectural decision, data model, implementation pattern, and roadmap item discussed to date.

**Next milestone:** Sprint 1 POC — see `07_DEV_EXPERIENCE_AND_TESTING.md` §12 for the suggested two-week scope.

**Owner:** Ethan, with team support from Streck's broader C# / TypeScript engineering team.

---

## 2. Decisions Made (Locked In)

These are settled. If a future session proposes reversing one, push back unless the user explicitly opens the question.

### 2.1 Architectural

- ✅ Production Order is **always** the source of truth
- ✅ COC is what's being **validated against** the PO
- ✅ Per-field result is **binary** — PASS or FAIL
- ✅ **No severity tiering** anywhere in the system
- ✅ Source PDFs are **immutable** — read-only blob storage, never modified
- ✅ **Date normalization** happens in the comparison layer only; verbatim originals preserved in `raw_value_seen`
- ✅ **Citations always enabled** — required for audit and dev tooling
- ✅ **Cross-document single-call extraction** (Strategy A) — both PDFs in one Messages API call
- ✅ **Structured outputs** via `messages.parse()` with Pydantic / C# records
- ✅ **Prompt caching** on system prompt + schema
- ✅ **PDF highlight viewer** is a V1 deliverable, not a future extension
- ✅ Validation rules in **YAML config** with hot-reload (not in code)
- ✅ Raw Claude responses **persisted verbatim** for replay and audit
- ✅ Asynchronous pipeline — uploads return 202, worker processes queue

### 2.2 Notifications

- ✅ **Outlook email** via Microsoft Graph API
- ✅ Two triggers: FAILED job + reviewer OVERRIDE
- ✅ Plain text bodies (V1)
- ✅ **Stub in V1** behind `INotificationService`; concrete Graph impl in V2
- ✅ No Slack, no Teams, no PagerDuty, no SMS

### 2.3 Out of scope

- ✅ **Trend analytics / dashboarding** — owned by another developer on the team
- ✅ **Batch API** — V1 workload doesn't justify async batching
- ✅ **Azure DevOps work item creation** — not part of V1 or V2
- ✅ **PHI / HIPAA handling** — these are business records, not patient data
- ✅ **Server-side web search / computer use / bash tool** — none fit the use case

### 2.4 V2 / V3 sequencing

- ✅ Stay deterministic in V1; defer custom tools to V2
- ✅ Most valuable V2 enhancement is `lookup_lot_in_qms` custom tool (when QMS API available)
- ✅ MCP server for Streck QMS is a V3 strategic investment
- ✅ Sub-agents only relevant once V3 multi-doc workflows are scoped

---

## 3. Open Questions — Critical (Block Design or Build)

These need answers before substantive build work can proceed. Roughly ordered by impact.

### 3.1 Sample PO and COC PDFs

**Question:** Can Ethan share 5–10 representative (anonymized) PO/COC pairs to use as fixtures?

**Why it matters:**
- The field list in `04_DATA_MODELS_AND_SCHEMAS.md` is informed guesswork. Real templates will refine it (which fields actually exist, which are optional, what the typical layout is).
- The replay test fixtures (`07_DEV_EXPERIENCE_AND_TESTING.md` §5) need real documents to be useful.
- Without real samples, every Claude session is reasoning about a hypothetical document.

**Blocks:**
- Sprint 1 implementation cannot start meaningfully without at least one real pair
- Prompt engineering iterations need real fields to extract

**Mitigation if not available:**
- Build with synthetic test PDFs that approximate Streck's templates
- Confirm schema with Ethan based on description rather than samples

**Status:** ⏳ Pending — not yet shared

### 3.2 Python or C# for production

**Question:** Will the production system be Python (FastAPI) or C# (ASP.NET Core)?

**Why it matters:**
- POC is recommended in Python (matches Ethan's skill set, fastest iteration)
- Production target shapes early library choices and tooling investment
- Diverting to C# late means re-implementing the POC

**Options:**
- **A.** Build POC in Python; keep Python in production. **Risk:** Streck's C#/TS team has to learn Python to maintain
- **B.** Build POC in Python; port to C# for production. **Risk:** Port adds 2–4 weeks
- **C.** Build POC in C# directly. **Risk:** Slowest iteration; Ethan is less comfortable

**Recommendation:** Option A or B — start in Python regardless. Decide A vs B after POC is working.

**Status:** ⏳ Open — Ethan to consult with team

### 3.3 QMS API availability

**Question:** Does Streck's QMS expose a usable REST API today? If yes, what are the relevant endpoints, auth model, and rate limits?

**Why it matters:**
- The single highest-value V2 enhancement (`lookup_lot_in_qms` custom tool) depends on this
- If no API exists, V2 timeline must include building or contracting for one
- If an API exists but is slow/unreliable, the tool-use approach needs more defensive design

**Blocks:**
- V2 roadmap (does not block V1)

**Status:** ⏳ Open — Ethan to investigate with IT / QMS owner

---

## 4. Open Questions — Operational (Block V2 or Production Deployment)

### 4.1 M365 admin contact for `Mail.Send`

**Question:** Who at Streck owns Azure AD / M365 admin? Specifically, who can:
1. Create an app registration for "Streck QC Verifier — Notifications"
2. Grant the `Mail.Send` application permission and admin-consent
3. Identify or create a sender mailbox (e.g. `qc-notifications@streck.com`)
4. Grant mailbox-scoped `Mail.Send` to the app via Exchange admin

**Why it matters:**
- V2 notification wiring is fully blocked on this
- V1 ships fine without it (stub logs only)

**Lead time:** Typically 1–2 weeks for permissions to flow through corporate IT

**Status:** ⏳ Open — needs Ethan to identify the right admin

### 4.2 Azure environment specifics

**Question:** What Azure subscription, region, and resource group conventions does Streck use? Any networking constraints (private endpoints, VNet-only services, ExpressRoute)?

**Why it matters:**
- Drives infrastructure-as-code choices (Bicep / Terraform / ARM)
- Affects Azure Blob, Service Bus, Container Apps / App Service decisions
- Private endpoint requirements significantly change the deployment model

**Status:** ⏳ Open — needs cloud / platform team input

### 4.3 Auth provider setup

**Question:** Specific Azure AD tenant, app registration for the verifier app itself (separate from notifications), group(s) authorized to access the app, SSO requirements.

**Why it matters:**
- Routes 404s/401s for unauthorized users
- Determines RBAC model (who can review? who can override? who's admin?)

**Status:** ⏳ Open

### 4.4 Retention requirements

**Question:** What are the retention periods for:
- Source PDFs in blob storage
- Raw Claude responses
- Extracted field values
- Audit log entries

Plus: is there a hard requirement for Zero Data Retention (ZDR) on the Anthropic API call?

**Why it matters:**
- Drives blob lifecycle policies
- Drives DB archival strategy
- ZDR requires confirming with Anthropic that the API key/org has ZDR enabled

**Who decides:** Streck's Regulatory Affairs team

**Status:** ⏳ Open — needs Regulatory Affairs sign-off

### 4.5 Deployment target

**Question:** Where does the app run in production? Azure App Service? Azure Container Apps? AKS? On-prem?

**Why it matters:**
- Container Apps / AKS support background workers naturally
- App Service requires a separate WebJob or Functions app for the worker
- On-prem changes nearly everything

**Status:** ⏳ Open

---

## 5. Open Questions — Process & Scope

### 5.1 Failure handling downstream

**Question:** When a verification fails, what's the desired path beyond email notification? Should the app:
- Just notify and let QC handle it manually
- Block COC release in the QMS until reviewed
- Create a task in Streck's existing task system
- Something else

**Why it matters:**
- "Just notify" is what V1 does today
- Downstream integration changes the integration scope significantly

**Status:** ⏳ Open — needs QC team input

### 5.2 Reviewer permissions / RBAC

**Question:** Who in QC has authority to record which override actions?

| Action | Who can record it? |
|---|---|
| `COC_INCORRECT` (the COC is wrong, needs reissue) | ? |
| `REQUEST_REISSUE` | ? |
| `FALSE_POSITIVE` (extraction was wrong, no actual issue) | ? |
| `ESCALATE` | ? |

**Why it matters:**
- Drives the RBAC model
- Affects whether we need approval workflows or single-reviewer-decides

**Status:** ⏳ Open — needs QC lead input

### 5.3 Integration scope ceiling

**Question:** Does this app's responsibility end at "surface the discrepancy to the reviewer," or does it own the workflow through to COC reissue?

**Why it matters:**
- "End at reviewer" is V1 scope
- "Through to reissue" adds QMS write-back, possibly customer notification, audit-trail synchronization

**Recommendation:** End at reviewer for V1. Add downstream automation only when the V1 workflow is proven.

**Status:** ⏳ Open

### 5.4 Date format universe

**Question:** What date formats does Streck actually encounter on POs and COCs in practice?

The normalizer in `05_PYTHON_IMPLEMENTATION_GUIDE.md` §9 currently handles:
- `YYYY-MM-DD` (ISO)
- `MM/DD/YYYY` (US)
- `DD/MM/YYYY` (EU)
- `DD-MMM-YYYY` (e.g. `15-Mar-2027`)
- `Month DD, YYYY` (e.g. `March 15, 2027`)
- A few others

**Why it matters:**
- Tighter test coverage if we know the actual universe
- Locale ambiguity (`03/05/2027` — is that March 5 or May 3?) is resolved by knowing Streck's conventions

**Status:** ⏳ Open — Ethan can probably answer from sample documents

### 5.5 PO and COC template stability

**Question:** Are PO and COC templates standardized across all Streck product lines? Or do different facilities / products use different layouts?

**Why it matters:**
- Single template → schema is rigid, comparison rules are simple
- Multiple templates → schema needs to be more flexible, may need template-detection logic
- New templates appearing over time → self-healing pipeline (file 06 §5) becomes more important

**Status:** ⏳ Open

### 5.6 Existing QC review workflow

**Question:** How does the QC team currently catch these mismatches?

**Why it matters:**
- Current process tells us what UX would feel natural
- Avoids the trap of building something that contradicts existing habits
- Identifies the actual workflow bottleneck the app should target

**Status:** ⏳ Open — needs QC team input, ideally a job-shadowing session

### 5.7 Sprint timeline / team capacity

**Question:** What's the timeline target? Who's available to build alongside Ethan? Who's reviewing?

**Why it matters:**
- Affects scope decisions (V1 minimum vs V1 plus polish)
- Determines whether the C# port is realistic in-window

**Status:** ⏳ Open

---

## 6. Open Questions — Nice to Have

These don't block anything but would inform better decisions.

### 6.1 Anthropic API tier

**Question:** What Anthropic API plan/tier does Streck use? Rate limits? ZDR available on this tier?

**Why it matters:**
- Drives whether prompt caching's 60-minute TTL is available
- Affects worker concurrency design
- Confirms ZDR eligibility if Regulatory Affairs requires it

**Status:** ⏳ Open

### 6.2 Frontend framework specifics

**Question:** React + TypeScript is assumed. Specific framework? Next.js? Plain React? Vite-bundled SPA?

**Why it matters:**
- Mostly cosmetic for this project
- Affects auth wiring (Next.js has built-in patterns; SPA needs manual MSAL)

**Status:** ⏳ Open

### 6.3 Logging destination

**Question:** Where do structured logs go in production? Application Insights? A SIEM? Just stdout to container logs?

**Why it matters:**
- Drives logger config (Serilog sinks, structlog processors)
- Affects observability stack

**Status:** ⏳ Open

### 6.4 Existing CI/CD platform

**Question:** GitHub Actions, Azure DevOps Pipelines, or something else?

**Why it matters:**
- File 07 provides examples for both; need to pick which is canonical for this project

**Status:** ⏳ Open

### 6.5 Customer-name redaction policy for emails

**Question:** Is including the customer name in failure notification emails acceptable, or should it be redacted to lot/product only?

**Why it matters:**
- Notifications go to a distribution list; not everyone on the list may have a need-to-know for every customer
- Affects email body templates in file 08

**Status:** ⏳ Open — needs QC + legal input

---

## 7. What's Needed from Ethan Specifically

Things only he can provide or decide:

| # | Item | Why |
|---|---|---|
| 1 | 5–10 representative anonymized PO/COC pairs | Fixtures and schema validation |
| 2 | Decision: Python vs C# for production | Implementation language |
| 3 | Connection to whoever owns the QMS | V2 tool use |
| 4 | Connection to whoever owns M365 admin | V2 notifications |
| 5 | Connection to whoever owns cloud / platform | Azure environment specifics |
| 6 | Connection to whoever owns Regulatory Affairs | Retention + ZDR |
| 7 | A meeting with a QC reviewer | Understand existing workflow |
| 8 | Existing CI/CD platform of choice | Pipeline target |
| 9 | Anthropic API key for the project (separate from any personal key) | Build + test |
| 10 | Sprint timeline / team capacity | Scope decisions |

---

## 8. What's Needed from Other Streck Stakeholders

| Stakeholder | What we need |
|---|---|
| **QC team lead** | Sample documents (with Ethan); review of override action taxonomy; workflow walkthrough; recipient list for notifications |
| **QC reviewer (any)** | 30-min job shadow to understand current process |
| **QMS owner** | API contract; auth model; test environment access |
| **M365 admin** | App registration; `Mail.Send` permission; sender mailbox provisioning |
| **Cloud / platform team** | Subscription, region, networking model, naming conventions, deployment target |
| **Regulatory Affairs** | Retention policy; ZDR requirement decision; audit/compliance review of design |
| **Security team** | Sign-off on Anthropic API egress; review of immutable blob policy; auth model approval |
| **Engineering management** | Approval to allocate team time; team-member allocation for the build |

---

## 9. Risks (Tracked, Not Yet Mitigated)

| Risk | Likelihood | Impact | Mitigation status |
|---|---|---|---|
| QMS has no usable API → blocks V2 high-value tool use | Medium | High (V2 only) | Open question — investigate |
| M365 admin process is slow → V2 notifications delayed | Medium | Medium | Start the request early; V1 ships without it |
| Template variants too numerous to schematize cleanly | Medium | Medium | Self-healing pipeline (file 06 §5); start with V1 schema and iterate |
| Streck Regulatory Affairs requires ZDR but Anthropic tier doesn't have it | Low | High | Confirm tier early; escalate to Anthropic if needed |
| C# C# port adds significant rework | Medium | Medium | Decide on production language before committing to large Python investment |
| Real PDFs have scanning artifacts that hurt extraction quality | Medium | Medium | OCR-quality fixture; lower-confidence handling; fallback to higher-tier model (Opus) for hard cases |
| Date format encountered that the normalizer doesn't handle | Medium | Low | Easy fix; just expand the format list and re-run replay tests |
| Reviewers don't adopt the app, prefer current manual process | Low | High (kills the project) | Workflow walkthrough; co-design with QC reviewers; small pilot before broad rollout |

---

## 10. Assumptions Worth Stating Out Loud

These have been baked into the design. If any turn out to be wrong, design needs revisiting.

1. **Streck has an Azure tenant.** Multiple file 06/08 sections assume this.
2. **PDF documents are text-based, not pure scans.** OCR is supported (Claude handles it) but quality degrades.
3. **The QC team is comfortable with web-based tools.** A React PWA is the right UI surface.
4. **Sample volumes are low to moderate.** Hundreds of jobs per month, not tens of thousands. If volumes are 10×+ higher, batch API and concurrency design need revisiting.
5. **English-language documents only.** No internationalization scope for V1.
6. **The Production Order is generated *before* the COC.** Therefore the PO is always available when verification runs.
7. **One PO ↔ one COC** mapping. Not many-to-one or one-to-many. (If COCs can reference multiple POs or vice versa, schema needs to flex.)
8. **Document size is under 32 MB each.** Anthropic Files API limit. Most COCs and POs are well under this; if any exceed, we'll need to split.
9. **Lot numbers are unique within Streck.** No need to disambiguate by product, facility, or year.

---

## 11. How to Update This File

When a question gets answered or a decision gets made:

1. Move the resolved item from "Open" to "Decided" in section 2
2. Add the date and brief reasoning
3. Update any other memory files that reference the resolved item (use `grep -r` across `claude_project_memory/`)
4. If the decision was non-obvious, add a note explaining why this choice over alternatives

When a new question surfaces:

1. Add it to the appropriate section (Critical / Operational / Process / Nice-to-Have)
2. Tag the status (⏳ Open, 🔍 Investigating, ✋ Blocked-on)
3. Note who can answer it
4. Cross-reference any related file(s)

---

## 12. Quick Status Dashboard

```
┌─────────────────────────────────────────────────────────────┐
│  STRECK QC VERIFIER — PROJECT STATUS                        │
├─────────────────────────────────────────────────────────────┤
│  Phase:          Architecture & Planning (complete)         │
│  Next:           Sprint 1 POC (Python)                      │
│  Documentation:  ✅ 11 memory files                         │
│  Decisions:      ✅ ~30 architectural decisions locked      │
│  Open critical:  ⏳ 3 (samples, language, QMS API)          │
│  Open ops:       ⏳ 5 (M365, Azure, auth, retention, target)│
│  Open process:   ⏳ 7                                       │
│  Open nice:      ⏳ 5                                       │
│  Blockers:       None for V1 build start                    │
│                  M365 admin for V2 notifications            │
│                  QMS API for V2 tool use                    │
└─────────────────────────────────────────────────────────────┘
```

---

## 13. Closing Note for Future Sessions

If you're a future Claude session reading this and the user is asking what to do next:

1. **If they have sample PDFs to share** — start the POC. File 05 has the implementation guide; file 07 has the dev environment setup.
2. **If they're still in planning** — work through the open questions in §3 with them. Don't push toward implementation prematurely.
3. **If they're asking for a specific implementation** — match the patterns in files 04, 05, 06. Don't re-derive the architecture.
4. **If they're proposing a new requirement** — check §2 for conflicts; add new questions to §3–§6 if applicable.
5. **If they're frustrated with progress** — acknowledge what's done (architecture is solid, ~30 decisions made, ~3,500 lines of memory) and propose the smallest next step that unblocks them. Often that's "share one sample PDF pair" or "decide on Python or C#."

The architecture is good. The memory is thorough. The remaining work is **getting answers from Streck stakeholders and writing real code against real documents**.
