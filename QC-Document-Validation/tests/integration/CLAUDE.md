# CLAUDE.md — Integration tests (live API + Docker)

The only layer in the test pyramid that **spends money or hits real
external systems**. Everything here is gated and opt-in.

Files currently here:

| File | Mark | Needs |
|---|---|---|
| `test_live_extraction.py` | `@pytest.mark.live` | Real `ANTHROPIC_API_KEY` (~$0.10/run) |
| `test_blob.py` | `@pytest.mark.integration` | Docker + testcontainers (Azurite) |
| `test_db.py` | `@pytest.mark.integration` | Docker + `testcontainers[postgres]` in pyproject (P2.A.8 partial) |

## Run

```bash
# Default test runs DO NOT touch this directory.
make test                                # unit + replay only

# Opt in to the live tier:
export ANTHROPIC_API_KEY=sk-ant-...      # real key (not the DUMMY default)
pytest tests/integration -m live -v      # explicit -m live required

# Single test:
pytest tests/integration/test_live_extraction.py::test_live_extract_cross_document_returns_validated_model -m live -v -s

# Collect-only to confirm what's here without running:
pytest --collect-only tests/integration
```

Without `-m live`, tests collect but skip with `live: requires real
Anthropic API key`. That's intentional — running `pytest tests/` in a
fresh checkout should never charge a card.

## Cost expectations

Each test that hits the Anthropic API costs roughly **$0.05** at
current `claude-sonnet-4-5` pricing for the synthetic clean-match
fixture (small PDFs, ~4-6k input tokens, ~2k output tokens). The full
file currently has two live tests, so a full live run is **~$0.10**.

If you add a new live test, ballpark its cost in the docstring and keep
fixtures small. If you need to stress-test with a large doc, mark it
`@pytest.mark.live` and document the elevated cost.

## ANTHROPIC_API_KEY requirement

Tests in this directory check for `ANTHROPIC_API_KEY` at collection
time and skip themselves if:

- The variable is unset, OR
- The value starts with `sk-ant-DUMMY` (the config default for
  CI/local dev without a key)

This pairs with `app.config.settings.anthropic_api_key`, which defaults
to `sk-ant-DUMMY-FOR-TESTS` so unit tests can construct an
`AnthropicClient` without exploding.

## Why these aren't in CI

1. **Cost.** Every PR would burn $0.10+ on every push.
2. **Flakiness.** Real API calls can rate-limit, time out, or return
   nondeterministic output. CI flakes erode trust.
3. **Secret handling.** Putting a billable production key into a CI
   secret store widens the blast radius if a workflow file is
   compromised.
4. **They're not regression tests.** That's what
   `tests/replay/` is for — replay tests pin the validation logic
   against captured `raw_response.json` and run in milliseconds with
   zero API cost.

Live tests are **smoke tests + diagnostic tools**, run manually when:

- You bump the `anthropic` SDK version (does the response shape still parse?)
- You change `AnthropicClient` itself
- You change `config/prompts/system.md` or `extraction.md` and want to
  confirm the live model still returns the expected schema
- You're investigating a production extraction failure

## P2.C.1 — the gate test

`test_live_extraction.py` is the first live test in the project. Its
job is to confirm — once, against a real API — that:

1. The Files API upload path works
2. `beta.messages.parse` actually returns a validated
   `CrossDocumentExtraction`
3. Citations are enabled and present in the response
4. The defensive `.parsed_output` / `.parsed` fallback in
   `AnthropicClient` can be tightened (the diagnostic test prints which
   attribute the current SDK populates)

Once that test passes against a known SDK version, log the SDK version
+ which attribute won in `.planning/POC_SUMMARY.md` (or wherever
P2.C.1 lives) and consider deleting the fallback branch in the
wrapper. Until then, the defensive read stays.

## Adding a new live test

1. Put it in `tests/integration/test_<feature>_live.py`
2. Decorate with `@pytest.mark.live`
3. Decorate with the same `ANTHROPIC_API_KEY` skip guard used in
   `test_live_extraction.py`
4. Document expected cost in the docstring
5. Clean up any external resources (uploaded files, blobs, etc.) in a
   `finally` block — leaked Files API entries auto-expire in ~24h but
   explicit cleanup is the contract per
   `app/integrations/CLAUDE.md`
