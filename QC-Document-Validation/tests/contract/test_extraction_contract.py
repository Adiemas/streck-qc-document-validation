"""Contract test scaffolding — vcrpy cassettes for the Anthropic API.

V1 scaffolding: the actual cassette is captured the first time a developer
runs the test against a real API key (and a real PO/COC PDF pair). Until
then this file documents the test shape so the infrastructure is ready.

Run live (records on first run, replays after):
    pytest tests/contract -v

To re-record after a deliberate change:
    rm tests/contract/cassettes/*.yaml
    pytest tests/contract -v -m live
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.skip(
    reason="V1 scaffold — cassettes captured once real PO/COC fixtures land "
    "(docs/10 §3.1). Unskip and run with --vcr-record-mode=once."
)


@pytest.fixture
def cassette_dir() -> Path:
    return Path("tests/contract/cassettes")


@pytest.mark.asyncio
async def test_clean_match_extraction_contract(cassette_dir: Path):
    """Verify the Anthropic API contract holds for a clean-match extraction.

    Asserts:
      - Response parses into CrossDocumentExtraction without raising
      - Every required field has a citation
      - All confidence scores are in [0, 1]
      - The structured-outputs beta header is honored (schema-conformant JSON)
    """
    # Full implementation once a real po.pdf + coc.pdf are available:
    #
    # import vcr
    # from app.integrations.anthropic_client import AnthropicClient
    #
    # my_vcr = vcr.VCR(
    #     cassette_library_dir=str(cassette_dir),
    #     filter_headers=["x-api-key", "authorization", "anthropic-api-key"],
    #     record_mode="once",
    # )
    #
    # with my_vcr.use_cassette("clean_match.yaml"):
    #     client = AnthropicClient()
    #     po_bytes = Path("tests/fixtures/<real_clean_match>/po.pdf").read_bytes()
    #     coc_bytes = Path("tests/fixtures/<real_clean_match>/coc.pdf").read_bytes()
    #     po_id = await client.upload_pdf(po_bytes, "po.pdf")
    #     coc_id = await client.upload_pdf(coc_bytes, "coc.pdf")
    #     extraction, _ = await client.extract_cross_document(
    #         po_id, coc_id, "Extract."
    #     )
    #     assert extraction.production_order.lot_number.value
    #     assert extraction.production_order.lot_number.citation is not None
    raise NotImplementedError("waiting on real PO/COC fixtures")
