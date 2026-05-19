# CLAUDE.md — Configuration files

## validation_rules.yaml

Hot-reloaded by `app/services/rule_loader.py` (watchdog observes the
file; on save, the loader validates strictly and atomically swaps).
Editable by the QC team without redeploy (NFR-16, `docs/02`).

**Schema:**
```yaml
rules:
  - field: <name>
    comparison: exact | semantic | date | numeric | prefix
    description: "<human-readable explanation>"
confidence_thresholds:
  auto_pass: 0.85
  require_review_below: 0.65
```

**When you add a field rule:**
1. Add the rule here
2. Ensure the field exists in `app/models/extraction.py` (on both PO
   and COC sides — see schema sync chain in `app/models/CLAUDE.md`)
3. If COC uses a different field name (e.g. `po_number` →
   `po_number_reference`), add to `_COC_FIELD_ALIASES` in `validation.py`
4. Run `python -m app.cli rules check` to validate YAML
5. Run `python -m app.cli replay-all` to confirm no fixture regressed

## prompts/

| File | Cached? | Sent | Editable by |
|---|---|---|---|
| `system.md` | YES (`cache_control: ephemeral`, ~90% input savings) | every extraction call | Devs only — changes invalidate cache + can affect every extraction |
| `extraction.md` | No (small) | every extraction call | Devs only |

**When you change `system.md`:**
- Cache invalidates — next call pays the write cost (~25% premium)
- If you change *behavior* (vs. *wording*), regenerate fixtures:
  `python scripts/generate_synthetic_fixtures.py`
- Re-record cassettes: `pytest tests/contract --vcr-record-mode=all`
  (P2.C.3 once cassettes exist)

**Hard rule:** The system prompt must explicitly forbid severity
tier assignment. Verified by
`tests/unit/test_integrations.py::test_anthropic_client_constructs_and_loads_system_prompt`.

## Schema invariants (verified by tests)

- No `severity`, `priority`, `weight` fields anywhere
- All field names in YAML rules match a field in `extraction.py`
- Comparison values ∈ {`exact`, `semantic`, `date`, `numeric`, `prefix`}
- Confidence thresholds ∈ [0.0, 1.0]

## DON'T

- Don't add a new comparison type without also adding a case in
  `ValidationEngine._apply_comparison` (Python `match` statement);
  the loader will reject unknown types
- Don't edit `system.md` to handle new fields without also updating
  the Pydantic schema first (Claude will return unexpected JSON shape
  that fails structured-output validation)
- Don't put environment-specific values (URLs, secrets) in these files
  — use `.env` instead
