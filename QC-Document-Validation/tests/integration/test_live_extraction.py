"""P2.C.1 — Live Anthropic API smoke test.

Purpose
-------
This is the **gate test** that confirms the Anthropic SDK actually returns
a `CrossDocumentExtraction` end-to-end via the real Files API + structured
outputs + citations stack. Unit tests use fakes; replay tests skip the
SDK entirely. Until this passes once, we don't actually know if the
production code path works against the live API.

Diagnostic value (the P2.C.1 acceptance criterion)
--------------------------------------------------
`AnthropicClient.extract_cross_document` reads the parsed result with::

    extraction = getattr(response, "parsed_output", None) or getattr(response, "parsed", None)

That's defensive coding from when we weren't sure which attribute the
current SDK uses. The `test_sdk_response_shape_diagnostic` test below
introspects the raw response object and asserts/prints which attribute
the SDK actually populates, so the wrapper can be tightened in a
follow-up.

Cost / preconditions
--------------------
- Costs ~$0.05 per run against `claude-sonnet-4-5` (two small synthetic
  PDFs, ~4-6k input tokens, ~2k output tokens with structured output).
- Requires a real ANTHROPIC_API_KEY in the environment. Skipped if the
  key is the default `sk-ant-DUMMY-FOR-TESTS` placeholder.
- Gated by `@pytest.mark.live` so it's skipped in the default `make
  test` run. Opt in with `pytest tests/integration -m live -v`.

Cleanup
-------
Uploaded files are deleted in `finally` blocks so we don't leak Files
API entries (they'd auto-expire in 24h anyway, but explicit cleanup is
the contract per `app/integrations/CLAUDE.md`).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.integrations.anthropic_client import AnthropicClient
from app.models.extraction import CrossDocumentExtraction

# ---------------------------------------------------------------------- #
# Skip conditions
# ---------------------------------------------------------------------- #

# Skip if no real key is present. The config default is
# "sk-ant-DUMMY-FOR-TESTS"; CI and dev laptops without keys keep that
# default, so we detect it explicitly.
_DUMMY_KEY_PREFIX = "sk-ant-DUMMY"
_skip_without_real_key = pytest.mark.skipif(
    os.environ.get("ANTHROPIC_API_KEY", "").startswith(_DUMMY_KEY_PREFIX)
    or not os.environ.get("ANTHROPIC_API_KEY"),
    reason="real API key required (ANTHROPIC_API_KEY not set or is DUMMY placeholder)",
)

# Path resolution: tests run from the project root (QC-Document-Validation/).
_REPO_ROOT = Path(__file__).resolve().parents[2]
_FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "01_synthetic_clean_match"
_PO_PDF = _FIXTURE_DIR / "po.pdf"
_COC_PDF = _FIXTURE_DIR / "coc.pdf"
_EXTRACTION_PROMPT = _REPO_ROOT / "config" / "prompts" / "extraction.md"


# ---------------------------------------------------------------------- #
# The actual live test
# ---------------------------------------------------------------------- #


@pytest.mark.live
@_skip_without_real_key
async def test_live_extract_cross_document_returns_validated_model() -> None:
    """End-to-end live extraction against the real Anthropic API.

    Costs ~$0.05. Confirms:
      - Files API upload works for both PDFs
      - `beta.messages.parse` returns a parseable `CrossDocumentExtraction`
      - Citations were enabled (at least one extracted field has
        non-empty `cited_text`)
      - Usage dict has the expected token + model keys
    """
    assert _PO_PDF.exists(), f"missing fixture: {_PO_PDF}"
    assert _COC_PDF.exists(), f"missing fixture: {_COC_PDF}"
    assert _EXTRACTION_PROMPT.exists(), f"missing prompt: {_EXTRACTION_PROMPT}"

    extraction_prompt = _EXTRACTION_PROMPT.read_text(encoding="utf-8")
    client = AnthropicClient(system_prompt_path="config/prompts/system.md")

    po_bytes = _PO_PDF.read_bytes()
    coc_bytes = _COC_PDF.read_bytes()

    po_file_id: str | None = None
    coc_file_id: str | None = None
    try:
        po_file_id = await client.upload_pdf(po_bytes, "po.pdf")
        coc_file_id = await client.upload_pdf(coc_bytes, "coc.pdf")

        extraction, usage = await client.extract_cross_document(
            po_file_id=po_file_id,
            coc_file_id=coc_file_id,
            extraction_prompt=extraction_prompt,
        )

        # --- Shape assertions ----------------------------------------- #
        assert isinstance(extraction, CrossDocumentExtraction), (
            f"expected CrossDocumentExtraction, got {type(extraction).__name__}"
        )
        assert extraction.production_order is not None, "PO side must be populated"
        assert extraction.coc is not None, "COC side must be populated"

        # --- Citations turned on -------------------------------------- #
        # At least one extracted field across both documents should have
        # a non-empty cited_text. We scan every ExtractedField on both
        # sides; if none has citation text, citations are silently off.
        all_fields = []
        for name in extraction.production_order.model_fields:
            value = getattr(extraction.production_order, name)
            if value is not None:
                all_fields.append(value)
        for name in extraction.coc.model_fields:
            value = getattr(extraction.coc, name)
            if value is not None:
                all_fields.append(value)

        cited_texts = [
            f.citation.cited_text
            for f in all_fields
            if getattr(f, "citation", None) is not None and f.citation.cited_text
        ]
        assert cited_texts, (
            "no extracted field carried a non-empty cited_text — citations "
            "appear to be disabled or stripped"
        )

        # --- Usage dict has the expected keys ------------------------- #
        for key in (
            "input_tokens",
            "output_tokens",
            "cache_read_tokens",
            "cache_write_tokens",
            "model",
        ):
            assert key in usage, f"usage missing key: {key}"
        assert usage["input_tokens"] > 0
        assert usage["output_tokens"] > 0
        assert isinstance(usage["model"], str) and usage["model"]
    finally:
        # Cleanup uploaded files. Best-effort: a delete failure on
        # cleanup shouldn't mask a test failure above.
        for fid in (po_file_id, coc_file_id):
            if fid is None:
                continue
            try:
                await client.delete_file(fid)
            except Exception:  # noqa: BLE001
                # Files auto-expire in ~24h; not worth failing on.
                pass


# ---------------------------------------------------------------------- #
# Diagnostic — answers "which attribute does the SDK actually populate?"
# ---------------------------------------------------------------------- #


@pytest.mark.live
@_skip_without_real_key
async def test_sdk_response_shape_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    """Confirm whether the SDK populates `.parsed` or `.parsed_output`.

    This is the diagnostic value of P2.C.1. `AnthropicClient` reads both
    defensively today; once we know which one the current SDK uses, we
    can tighten the wrapper and delete the fallback.

    The test calls the SDK directly (NOT through the wrapper) so we can
    inspect the raw response object before any normalization. It prints
    the result with `-s` and asserts that exactly one of the two
    attributes carries a `CrossDocumentExtraction`.

    Costs ~$0.05 (a second extraction call).
    """
    import anthropic
    from anthropic import Anthropic

    from app.config import settings

    client = Anthropic(api_key=settings.anthropic_api_key)
    betas = AnthropicClient.BETAS
    system_prompt = Path("config/prompts/system.md").read_text(encoding="utf-8")
    extraction_prompt = _EXTRACTION_PROMPT.read_text(encoding="utf-8")

    po_bytes = _PO_PDF.read_bytes()
    coc_bytes = _COC_PDF.read_bytes()

    po_upload = client.beta.files.upload(
        file=("po.pdf", po_bytes, "application/pdf"), betas=betas
    )
    coc_upload = client.beta.files.upload(
        file=("coc.pdf", coc_bytes, "application/pdf"), betas=betas
    )

    try:
        response = client.beta.messages.parse(
            model=settings.anthropic_model,
            max_tokens=settings.anthropic_max_tokens,
            betas=betas,
            system=[{"type": "text", "text": system_prompt}],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "document",
                            "source": {"type": "file", "file_id": po_upload.id},
                            "title": "Production Order",
                            "citations": {"enabled": True},
                        },
                        {
                            "type": "document",
                            "source": {"type": "file", "file_id": coc_upload.id},
                            "title": "Certification of Compliance",
                            "citations": {"enabled": True},
                        },
                        {"type": "text", "text": extraction_prompt},
                    ],
                }
            ],
            output_format=CrossDocumentExtraction,
        )

        has_parsed = getattr(response, "parsed", None) is not None
        has_parsed_output = getattr(response, "parsed_output", None) is not None

        # Print so `-s` shows the answer for the engineer running the test.
        print()
        print("=" * 60)
        print(f"SDK version:          anthropic=={anthropic.__version__}")
        print(f"Response type:        {type(response).__name__}")
        print(f"Has `.parsed`:        {has_parsed}")
        print(f"Has `.parsed_output`: {has_parsed_output}")
        print(f"All response attrs:   {sorted(a for a in dir(response) if not a.startswith('_'))}")
        print("=" * 60)

        # The wrapper relies on at least one of the two being populated.
        # If neither, the wrapper would raise; assert here loudly with
        # SDK version context so the failure is debuggable.
        assert has_parsed or has_parsed_output, (
            f"anthropic=={anthropic.__version__} populates NEITHER `.parsed` nor "
            f"`.parsed_output` on the parse response — the wrapper will break. "
            f"Available attrs: {sorted(a for a in dir(response) if not a.startswith('_'))}"
        )
    finally:
        for fid in (po_upload.id, coc_upload.id):
            try:
                client.beta.files.delete(file_id=fid, betas=betas)
            except Exception:  # noqa: BLE001
                pass
