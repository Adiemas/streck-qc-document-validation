# 09 — Claude Platform Roadmap
## Streck QC Document Verification System

> Purpose of this file: Strategic analysis of how Claude's broader platform features — custom tools, server-provided tools (code execution, memory), MCP servers, sub-agents via the Agent SDK, and custom Skills — could enhance the deterministic V1 pipeline. **The core takeaway: V1 stays deterministic. Enhancements layer on selectively, by value-per-complexity, in V2 and V3.** Future Claude sessions should consult this file before proposing any addition of tool use, agentic workflows, or new Claude platform features.

---

## 1. Why This File Exists Separately

Files 03–08 describe the V1 system. It's a deterministic pipeline: single Messages API call with both PDFs, structured output, citations, validation engine, persistence, optional notification. Predictable cost, predictable latency, easy to test, tight control.

That's the right design *for V1*. But the Claude platform offers more — tool use, code execution, memory, MCP, sub-agents, custom skills. Knowing **when each is justified** prevents two failure modes:

1. **Premature complexity** — adding agentic loops to a workflow that doesn't need them. Cost goes up, latency goes up, tests get harder, debugging gets harder.
2. **Missed leverage** — failing to use the right tool when the cost of *not* using it is real (e.g., not integrating with the QMS even when a clean API exists).

This file gives future sessions a decision framework, not a checklist.

---

## 2. Decision Framework — When to Reach for What

```mermaid
flowchart TD
    Start[Feature request comes in] --> Q1{Can the deterministic<br/>pipeline handle this?}
    Q1 -->|Yes| Keep[Stay with Messages API<br/>+ structured outputs]
    Q1 -->|No| Q2{Does Claude need<br/>external data<br/>mid-extraction?}
    Q2 -->|Yes| Tools[Custom tool use]
    Q2 -->|No| Q3{Does it need autonomous<br/>multi-step planning?}
    Q3 -->|Yes| Agent[Sub-agents via Agent SDK]
    Q3 -->|No| Q4{Same data needs<br/>to be reusable across<br/>multiple Claude products?}
    Q4 -->|Yes| MCP[MCP server]
    Q4 -->|No| Q5{Should QC team<br/>invoke from Claude.ai<br/>directly?}
    Q5 -->|Yes| Skill[Custom Skill]
    Q5 -->|No| Keep
```

**Default answer for V1: stay with the deterministic pipeline.** Adding capability is a decision; *not* adding capability is the default.

When a particular feature does merit one of these tools, the analysis below covers the trade-offs.

---

## 3. Custom Tool Use — Highest Near-Term Value

**The single highest-leverage enhancement** for Streck. Once a custom tool is defined, Claude can call it during extraction to consult external systems and incorporate the result into the structured output.

### 3.1 Tool: `lookup_lot_in_qms`

The most valuable possible tool. Today the verifier compares **PO ↔ COC**. With this tool, it becomes a true **three-way match against the QMS** (system of record):

```mermaid
flowchart LR
    Extract[Claude extracts<br/>fields from PDFs] --> Tool[Claude calls<br/>lookup_lot_in_qms]
    Tool --> QMS[(Streck QMS)]
    QMS --> Result[Returns QMS truth:<br/>expected lot, expiration,<br/>quantity, status]
    Result --> Compare[Claude includes QMS data<br/>in extraction output]
    Compare --> Validate[Validator now compares<br/>PO vs COC vs QMS]
```

**Why this is high-value:**

Today, if the Production Order itself was issued incorrectly, the verifier has no way to know — it treats the PO as truth. The QMS lookup catches errors **upstream** of the PO. If the QMS shows expiration 2027-03-15, the PO shows 2027-03-15, but the COC shows 2027-03-25, we know exactly where the error was introduced (the COC).

Conversely, if the QMS shows 2027-03-15 but **both** the PO and COC show 2027-03-25, that's a different kind of finding — the entire downstream chain is wrong, possibly due to a corrected QMS record after production.

### 3.2 Tool definition

```python
# app/integrations/anthropic_tools.py
LOT_LOOKUP_TOOL = {
    "name": "lookup_lot_in_qms",
    "description": (
        "Look up a manufacturing lot in Streck's Quality Management System (QMS). "
        "Use this to cross-verify a lot number found on either document against the "
        "canonical system of record. Returns null if the lot is not found in the QMS. "
        "Call this exactly once per lot number that appears on the documents."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "lot_number": {
                "type": "string",
                "description": "The lot number to look up, exactly as it appears on the document.",
            },
        },
        "required": ["lot_number"],
        "additionalProperties": False,
    },
}


# Handler the orchestrator routes the tool_use to
async def handle_lot_lookup(lot_number: str, qms_client) -> dict | None:
    record = await qms_client.get_lot(lot_number)
    if record is None:
        return None
    return {
        "lot_number": record.lot_number,
        "product_code": record.product_code,
        "qms_expiration_date": record.expiration_date.isoformat(),
        "qms_manufacture_date": record.manufacture_date.isoformat(),
        "qms_quantity": str(record.quantity),
        "qms_unit_of_measure": record.unit_of_measure,
        "qms_status": record.status,   # "released" | "quarantine" | "discarded"
    }
```

### 3.3 Tool: `validate_date_format`

Useful as defense in depth for ambiguous date strings. Claude can call it to verify its own date parsing:

```python
DATE_VALIDATOR_TOOL = {
    "name": "validate_date_format",
    "description": (
        "Parse a date string and return its ISO 8601 form. Call this when you're "
        "uncertain how a date should be normalized. The function tries multiple "
        "format hypotheses and returns the canonical date plus which format matched."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "date_string": {"type": "string"},
            "hint": {
                "type": "string",
                "description": "Optional hint about format origin",
                "enum": ["US", "EU", "ISO", "any"],
            },
        },
        "required": ["date_string"],
        "additionalProperties": False,
    },
}


async def handle_date_validation(date_string: str, hint: str = "any") -> dict:
    from app.services.normalization import normalize_date
    try:
        iso = normalize_date(date_string, prefer_locale=hint if hint != "any" else "US")
        return {"iso_date": iso, "parsed_successfully": True}
    except ValueError as e:
        return {"iso_date": None, "parsed_successfully": False, "reason": str(e)}
```

### 3.4 Tool: `get_product_metadata`

Pulls master-data context that helps Claude reason about the document:

```python
PRODUCT_METADATA_TOOL = {
    "name": "get_product_metadata",
    "description": (
        "Get expected metadata for a product code from Streck's product master: "
        "typical shelf-life window, valid units of measure, common COC template version. "
        "Use to sanity-check extracted fields against known product characteristics."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"product_code": {"type": "string"}},
        "required": ["product_code"],
        "additionalProperties": False,
    },
}
```

**Example use:** If the COC says expiration_date is 5 years out but the product's typical shelf life is 2 years, Claude can flag it in `extraction_notes`.

### 3.5 Wiring tool use into the extraction call

```python
# app/integrations/anthropic_client.py (V2 extension)
async def extract_with_tools(
    self, po_file_id, coc_file_id, extraction_prompt
) -> tuple[CrossDocumentExtraction, dict]:
    tools = [LOT_LOOKUP_TOOL, DATE_VALIDATOR_TOOL, PRODUCT_METADATA_TOOL]

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "document", "source": {"type": "file", "file_id": po_file_id},
                 "title": "Production Order", "citations": {"enabled": True}},
                {"type": "document", "source": {"type": "file", "file_id": coc_file_id},
                 "title": "Certification of Compliance", "citations": {"enabled": True}},
                {"type": "text", "text": extraction_prompt},
            ],
        }
    ]

    # Tool-call loop — usually 0-2 iterations for this use case
    while True:
        response = await asyncio.to_thread(lambda: self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            tools=tools,
            messages=messages,
            system=[{"type": "text", "text": self.system_prompt,
                     "cache_control": {"type": "ephemeral"}}],
        ))

        if response.stop_reason != "tool_use":
            break  # Final response — parse and return

        # Execute every tool Claude requested, in parallel
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        results = await asyncio.gather(*[self._dispatch_tool(t) for t in tool_uses])

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tu.id, "content": json.dumps(r)}
            for tu, r in zip(tool_uses, results)
        ]})

    # Validate against schema — once tools are involved we lose `messages.parse()`
    # so re-parse manually:
    text_block = next(b for b in response.content if b.type == "text")
    extraction = CrossDocumentExtraction.model_validate_json(text_block.text)
    return extraction, usage_from(response)


async def _dispatch_tool(self, tool_use_block):
    if tool_use_block.name == "lookup_lot_in_qms":
        return await handle_lot_lookup(tool_use_block.input["lot_number"], self._qms_client)
    elif tool_use_block.name == "validate_date_format":
        return await handle_date_validation(**tool_use_block.input)
    elif tool_use_block.name == "get_product_metadata":
        return await handle_product_metadata(tool_use_block.input["product_code"], self._product_client)
    else:
        raise ValueError(f"Unknown tool: {tool_use_block.name}")
```

### 3.6 Strict tool use

For production reliability, set `strict: true` on tool definitions so Claude's tool inputs are grammar-constrained to match the schema exactly:

```python
LOT_LOOKUP_TOOL = {
    "name": "lookup_lot_in_qms",
    "strict": True,                      # ← grammar-constrained input
    "description": "...",
    "input_schema": {...},
}
```

This eliminates the "Claude called my tool with a malformed argument" class of bug.

### 3.7 Cost / latency expectations

Each tool call adds one round trip and a small amount of input tokens. For Streck's use case, expect:

| Document quality | Likely tool calls |
|---|---|
| Clean PDFs, no QMS lookup needed | 0 |
| Typical jobs | 1–2 (one QMS lookup, possibly one date validation) |
| Ambiguous documents | 3–5 |

Even at 5 tool calls, end-to-end latency stays under ~15 seconds — well within tolerance for the QC workflow.

### 3.8 What this changes about the data model

The QMS data shouldn't replace the existing PO/COC fields — it should be a **third set of fields**. Extend the extraction schema:

```python
class CrossDocumentExtraction(BaseModel):
    production_order: ProductionOrderExtraction
    coc: COCExtraction
    qms_record: Optional[QMSRecord] = None    # ← new, populated via tool use
    extraction_notes: Optional[str] = None
```

And extend the validation engine to do three-way comparison when `qms_record` is present.

This is a **V2 schema migration**. Update `04_DATA_MODELS_AND_SCHEMAS.md` when adding.

---

## 4. Code Execution — Anthropic Server Tool

The code execution tool lets Claude run Python in a sandboxed environment. Anthropic hosts the sandbox; you enable it by listing it in `tools`.

### 4.1 When it's useful for Streck

- Verifying date arithmetic ("is this expiration exactly 24 months after manufacture?")
- Parsing unusual numeric formats with embedded units ("250 mL/100 vials")
- Sanity-checking quantity calculations against expected ranges
- Computing checksums on lot numbers that have embedded check digits

### 4.2 Enabling it

```python
response = client.messages.create(
    model="claude-sonnet-4-5",
    max_tokens=4096,
    tools=[
        {"type": "code_execution_20250522", "name": "code_execution"},
        # ... plus our custom tools and document content
    ],
    messages=[...]
)
```

Claude decides when to invoke it. Example: "the COC says manufacture 2026-05-15 and expiration 2028-05-15 — let me verify that's exactly 24 months."

### 4.3 Trade-offs

| Pro | Con |
|---|---|
| No infrastructure (Anthropic runs the sandbox) | Adds 1–3s per execution |
| Catches arithmetic-style edge cases | Small additional cost |
| No server-side code to maintain | Cannot access Streck's network |

**Recommendation:** Enable in V2 once a real use case has emerged from production traffic. Don't enable speculatively in V1.

---

## 5. Memory Tool — Anthropic Server Tool

The memory tool gives Claude a persistent key-value store across calls.

### 5.1 Plausible Streck use cases

- "This lot was verified yesterday — here's what we found then"
- "This COC template variant appeared three times this week — note the pattern"
- "User `mreeves@streck.com` tends to override `lot_number` false positives — be more careful with that field"

### 5.2 Honest assessment

Probably overkill for V1 and V2. The PostgreSQL database already stores everything. The memory tool's benefit is letting Claude *autonomously* recall context without us writing the retrieval code — useful for chatbot-style assistants, less so for a deterministic pipeline where we know exactly what context to inject.

### 5.3 When to revisit

If/when QC users want to **talk to the system about verifications** ("show me all the failed lots from last week for product ABC-100", "what's the most common failure pattern this month?"), memory becomes useful. That's a V3 conversation, not V1/V2.

---

## 6. MCP Server for Streck QMS — Strategic Long-Term Play

This is the highest-leverage **strategic** investment. Build a Model Context Protocol (MCP) server that exposes Streck's QMS, and it becomes reusable across every Claude-powered product Streck adopts.

```mermaid
flowchart LR
    QMS[(Streck QMS)] --> MCP[Streck QMS MCP Server<br/>HTTPS, OAuth, network-internal]
    MCP --> A[This QC Verifier App<br/>via tool use]
    MCP --> B[Claude.ai<br/>QC team direct Q&A]
    MCP --> C[Claude Code<br/>Devs querying QMS while coding]
    MCP --> D[Cowork<br/>Power users automating QMS tasks]
    MCP --> E[Future Claude products<br/>they all just work]
```

### 6.1 Why this matters

- **Build once, reuse everywhere.** Same auth, same audit logging, same rate limiting across all Claude usage.
- **Decouples data access from any specific app.** Future apps don't need to re-implement QMS integration.
- **Future-proofs.** When Anthropic ships a new Claude product, it can use the QMS without modification.

### 6.2 What it exposes

Suggested MCP server surface for Streck's QMS:

- `lookup_lot(lot_number)` — single-record lookup, same as the custom tool
- `search_lots(criteria)` — find lots matching filters (product, date range, status)
- `get_product(product_code)` — master data
- `get_recent_cocs(product_code)` — recent COC issuance history
- `get_template_versions()` — list known COC template variants
- `get_quality_holds()` — current quality holds in effect

### 6.3 Implementation considerations

- Anthropic publishes the spec at modelcontextprotocol.io
- Python + TypeScript reference implementations are available
- Streck can run the MCP server **inside its own network** — no data leaves the perimeter
- The verifier app references the MCP server URL instead of defining tools inline:

```python
options = ClaudeAgentOptions(
    mcp_servers={
        "streck_qms": {
            "url": "https://qms-mcp.internal.streck.com",
            "headers": {"Authorization": f"Bearer {token}"},
        },
    },
    allowed_tools=["mcp__streck_qms__lookup_lot", "mcp__streck_qms__get_product"],
)
```

### 6.4 V3 milestone

Not blocked on anything technical for V1 — just sequenced after the core verifier is proven, and after Streck has decided whether the broader MCP investment is worth the platform-team effort. Worth raising the conversation early so the right teams are involved when it becomes timely.

---

## 7. Sub-Agents via the Agent SDK

The Agent SDK is the right tool when the workflow needs autonomous decision-making, multi-step planning, or branching across many tools. **Not the right tool for V1's deterministic pipeline.**

### 7.1 When sub-agents become valuable

Once V3 multi-document workflows kick in (3-way matches, supplier qualification, stability studies), the workflow gets richer:

```mermaid
flowchart TD
    Orchestrator[Orchestrator Agent<br/>plans the verification]

    Orchestrator --> Extractor1[Extraction Sub-Agent<br/>Production Order]
    Orchestrator --> Extractor2[Extraction Sub-Agent<br/>COC]
    Orchestrator --> Extractor3[Extraction Sub-Agent<br/>Vendor COA]

    Extractor1 --> Verifier[Verifier Sub-Agent<br/>three-way match]
    Extractor2 --> Verifier
    Extractor3 --> Verifier

    Verifier --> Triage{Any failures?}
    Triage -->|Yes| TriageAgent[Triage Sub-Agent<br/>categorize + route]
    Triage -->|No| Done([Complete])
    TriageAgent --> Done
```

Each sub-agent has a narrow prompt, its own tools, and clear input/output contracts. The orchestrator coordinates.

### 7.2 Agent SDK skeleton (Python — conceptual)

```python
# This is what V3 might look like — DO NOT add to V1
from claude_agent_sdk import query, AgentDefinition, ClaudeAgentOptions

verifier_agent = AgentDefinition(
    description="Three-way match across PO, COC, and Vendor COA",
    prompt="You verify alignment across three QC documents...",
    tools=["lookup_lot_in_qms", "validate_date_format"],
    model="sonnet",
)

triage_agent = AgentDefinition(
    description="Categorize verification failures and propose next steps",
    prompt="When given a verification report with failures, ...",
    tools=["get_product_metadata", "get_recent_cocs"],
    model="sonnet",
)

options = ClaudeAgentOptions(
    agents={"verifier": verifier_agent, "triage": triage_agent},
    output_format=VerificationReportSchema,
)

async for message in query(prompt="Verify lot 12345", options=options):
    # Process streamed agent activity
    ...
```

### 7.3 V1 recommendation

**Don't use the Agent SDK for V1.** The Messages API with structured outputs gives:

- Better cost predictability (no autonomous tool-call loops)
- Easier testing (deterministic input → output, no agent state to mock)
- Simpler debugging (single round trip, single response, single traceable call)
- Cheaper (no orchestration overhead)

Revisit when V3 multi-doc workflows are scoped, not before.

### 7.4 Hybrid pattern (V2 candidate)

A middle ground: keep the deterministic pipeline as the spine, but **add a "second pass" sub-agent** for FAILED jobs that suggests root causes:

```mermaid
flowchart LR
    V1Pipeline[V1 Pipeline<br/>extract + validate] --> Result{Result}
    Result -->|PASS| Done([Done])
    Result -->|FAIL| SubAgent[Triage Sub-Agent<br/>looks at field results,<br/>cites template variants,<br/>suggests next action]
    SubAgent --> EnrichedResult[Enriched report:<br/>FAIL + suggested cause]
    EnrichedResult --> Done
```

This adds value (faster reviewer triage) without changing the V1 spine. Worth scoping in V2 alongside QMS tool use.

---

## 8. Custom Skills — For QC Self-Serve

Claude Skills are bundled instructions + scripts + reference materials that Claude can invoke. Anthropic ships built-in skills (PDF processing, docx, etc.); we can build custom ones.

### 8.1 Built-in PDF Skill (already in use)

When Claude processes PDFs through the Files API, it implicitly uses Anthropic's built-in PDF skill for text + vision extraction. **No action needed — it just works.** No further skill code required for V1.

### 8.2 Custom "Streck QC Verifier" Skill (V3 candidate)

Bundles:
- The system prompt
- The extraction schema
- The QMS lookup tool reference (assumes the QMS MCP server exists)
- Reference documentation about COC template variants

Once published, QC team members can use it from **Claude.ai directly**:

> **User in Claude.ai:** "Verify these two documents" *[attaches PO and COC]*
> **Claude:** invokes the Streck QC Verifier skill → returns the same structured report

This bypasses the web app entirely for ad-hoc verifications. The web app remains the system of record for tracked verifications, but Claude.ai becomes a "what would the verifier say about these PDFs?" sandbox.

### 8.3 Skill layout

```
streck-qc-skill/
├── SKILL.md                    # Top-level instructions
├── extraction_schema.json      # Reused from app
├── validation_rules.yaml       # Reused from app
├── template_variants.md        # Known COC layouts
└── scripts/
    └── format_report.py        # Render the final report
```

### 8.4 V3 deliverable

Worth raising with the QC team to gauge interest. If QC team members are already comfortable with Claude.ai, this is a high-leverage way to extend the system without building UI.

---

## 9. Decision Matrix — What Goes Where

| Capability | Effort | V1 Value | V2 Value | V3 Value |
|---|---|---|---|---|
| Citations (Messages API param) | Already done | **Required** | — | — |
| Prompt caching | Already done | **Required** | — | — |
| Structured outputs (`messages.parse()`) | Already done | **Required** | — | — |
| Files API | Already done | **Required** | — | — |
| Custom tool: `lookup_lot_in_qms` | Medium (needs QMS API) | Skip | **High** | High |
| Custom tool: `validate_date_format` | Low | Skip | Medium | Medium |
| Custom tool: `get_product_metadata` | Medium | Skip | Medium | High |
| Code execution server tool | Low (just enable) | Skip | Low–Medium | Medium |
| Memory tool | Low | Skip | Skip | Low–Medium |
| Hybrid triage sub-agent | Medium | Skip | Medium | High |
| Streck QMS MCP server | High | Skip | Skip | **High (strategic)** |
| Full Agent SDK orchestration | High | Skip | Skip | High (for multi-doc) |
| Custom Skill for QC self-serve | Medium | Skip | Skip | Medium |

---

## 10. Recommended Progression

```mermaid
flowchart LR
    subgraph V1["V1 — Deterministic Core"]
        V1a[Messages API single call]
        V1b[Structured outputs]
        V1c[Citations always-on]
        V1d[Prompt caching]
        V1e[Files API]
    end

    subgraph V2["V2 — Targeted Tools"]
        V2a[lookup_lot_in_qms tool]
        V2b[validate_date_format tool]
        V2c[Code execution<br/>for edge cases]
        V2d[Hybrid triage sub-agent<br/>optional]
    end

    subgraph V3["V3 — Platform Reach"]
        V3a[Streck QMS MCP server]
        V3b[Custom QC Skill]
        V3c[Multi-doc sub-agents]
    end

    V1 --> V2 --> V3
```

**V1 (now):** Stay simple. Messages API, structured outputs, citations, caching. No tools, no agents.

**V2 (after V1 ships, ~3 months):**
- Add `lookup_lot_in_qms` as soon as a QMS API contract exists
- Add `validate_date_format` if production reveals date edge cases
- Optionally enable code execution for arithmetic-heavy fields
- Optionally add a triage sub-agent that enriches FAILED reports

**V3 (~6–12 months):**
- If the platform succeeds and broader QC use cases appear, invest in the MCP server
- Sub-agents become natural for multi-document workflows (3-way matches, supplier qualification)
- Custom Skills extend reach to Claude.ai for ad-hoc verifications

---

## 11. Capabilities the Architecture Does NOT Need

Worth being explicit about what's available on the Claude platform but doesn't fit Streck's use case. If a future session proposes any of these, push back unless requirements have changed.

| Capability | Why not |
|---|---|
| **Web search server tool** | All documents are internal; no external research needed during extraction |
| **Computer use tool** | We have PDFs already; no UI to navigate |
| **Bash tool** | The code execution server tool covers any in-call code needs; bash adds attack surface for nothing |
| **Text editor tool** | We're extracting from PDFs, not editing files |
| **Server tool: web fetch** | Same as web search — internal documents only |

Being clear about non-fits avoids speculative complexity creep.

---

## 12. How Tool Use Affects Other Architecture

If V2 adds tool use, several other files need coordinated updates:

| File | What changes |
|---|---|
| `04_DATA_MODELS_AND_SCHEMAS.md` | Add `QMSRecord` model; extend `CrossDocumentExtraction` to include `qms_record: Optional[QMSRecord]` |
| `04_DATA_MODELS_AND_SCHEMAS.md` | Add SQL columns for QMS-derived fields in `extracted_fields` table |
| `05_PYTHON_IMPLEMENTATION_GUIDE.md` § AnthropicClient | Switch from `messages.parse()` to `messages.create()` + tool loop |
| `05_PYTHON_IMPLEMENTATION_GUIDE.md` § ValidationEngine | Add three-way comparison logic (PO vs COC vs QMS) |
| `06_CSHARP_IMPLEMENTATION_GUIDE.md` | Mirror the Python changes |
| `07_DEV_EXPERIENCE_AND_TESTING.md` | Add fixtures that exercise tool-use flows (need to record cassettes for both Claude call + QMS call) |
| `09` (this file) | Move "lookup_lot_in_qms" from V2 plans to V2 ships |
| `10_OPEN_QUESTIONS_AND_NEEDS.md` | Remove QMS API as a blocker; add tool-use-specific concerns |

Plan the coordinated update in a single PR series, not piecemeal.

---

## 13. Cost Implications of V2 Tool Use

V1 cost per job (rough estimate, mostly cached):
- Input: ~12,000 tokens (PDFs + prompt + schema) — mostly cache reads at ~$0.0003 / 1k
- Output: ~1,200 tokens (extraction) at $15 / 1M
- **Per job: ~$0.02 with caching**

V2 with QMS lookup tool added:
- One additional round trip (Claude → tool → Claude)
- Maybe ~2,000 additional cached input tokens, ~200 additional output tokens
- **Per job: ~$0.03 with caching** (+50%, but absolute cost is still low)

V2 with full tool set (QMS + date validator + product metadata):
- Maybe 2–3 tool calls per job
- **Per job: ~$0.05 with caching**

Even at 1,000 verifications/month (high estimate for Streck), monthly Claude spend is well under $100. **Cost is not a constraint** for adding V2 tool use. Latency might be a constraint depending on QMS API speed.

---

## 14. Risks Specific to Tool Use

| Risk | Mitigation |
|---|---|
| QMS API is slow → entire job is slow | Set tool call timeout to 5s; if it times out, Claude proceeds without QMS data and notes it in `extraction_notes` |
| QMS is down → all jobs fail | Circuit breaker on tool dispatch; fall back to PO ↔ COC only when QMS unavailable |
| Tool call returns malformed data → Claude confused | `strict: true` on tool input schema; validate output structure server-side before returning to Claude |
| Tool use loop never terminates | Cap iterations at 5; abort with structured error |
| Token usage balloons due to tool loops | Monitor `cache_read_tokens` ratio; alert if it drops below threshold |

---

## 15. What Each Block Does — Summary

| Block | Purpose | When |
|---|---|---|
| Custom tool: `lookup_lot_in_qms` | Three-way match against system of record | V2 |
| Custom tool: `validate_date_format` | Defense in depth on date parsing | V2 |
| Custom tool: `get_product_metadata` | Sanity-check against product master | V2 |
| Code execution server tool | Arithmetic verification | V2 (selective) |
| Memory tool | Cross-job context | V3 |
| MCP server for QMS | Strategic platform investment | V3 |
| Hybrid triage sub-agent | Enriches FAIL reports with root-cause hints | V2/V3 |
| Full Agent SDK orchestration | Multi-document workflows | V3 |
| Custom Skill | QC team self-serve from Claude.ai | V3 |

---

## 16. Open Questions for V2 Tool Use

Before any V2 tool work begins, get answers to:

1. **Does Streck's QMS expose a REST API today?** If yes, document the endpoints relevant to lot lookup. If no, what's the path to building one?
2. **Auth model for QMS API?** Service principal? API key? Mutual TLS?
3. **QMS performance characteristics?** P95 latency? Rate limits?
4. **What does the QMS consider authoritative if it disagrees with the Production Order?** This shapes the validation rules.
5. **Is there appetite for an MCP server long-term?** It's a meaningful infrastructure investment; pays off across multiple Claude products, not just this app.

Tracked in `10_OPEN_QUESTIONS_AND_NEEDS.md`.

---

Continue to `10_OPEN_QUESTIONS_AND_NEEDS.md` for the current status, blockers, and what's needed from various Streck stakeholders to keep moving.
