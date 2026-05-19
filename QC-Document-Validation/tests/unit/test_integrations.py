"""Smoke tests for integration wrappers.

These do NOT make live API calls. They verify:
  - module imports and class construction succeed
  - the configured beta headers match what the architecture documents
  - the prompt file is loaded into the client
  - the blob URL parser handles both Azurite and Azure-prod URL shapes
"""
from __future__ import annotations

import pytest


def test_anthropic_client_constructs_and_loads_system_prompt(monkeypatch):
    """Construct the client (uses dummy key from config default)."""
    from app.integrations.anthropic_client import AnthropicClient

    client = AnthropicClient()
    assert client.system_prompt, "system prompt should be loaded from disk"
    assert "Production Order" in client.system_prompt
    assert "Certification of Compliance" in client.system_prompt
    # The prompt must explicitly forbid severity assignment (ADR-005).
    # We don't assert "severity" is absent — it appears in the prohibition itself.
    lower = client.system_prompt.lower()
    assert "do not assign severity" in lower or "no severity" in lower


def test_anthropic_client_beta_headers_match_architecture():
    """Both betas required by docs/03 §3.10 must be present."""
    from app.integrations.anthropic_client import AnthropicClient

    assert "structured-outputs-2025-11-13" in AnthropicClient.BETAS
    assert "files-api-2025-04-14" in AnthropicClient.BETAS


def test_blob_store_constructs_from_azurite_connection_string():
    """The BlobStore must accept the Azurite default connection string."""
    from app.config import settings
    from app.integrations.blob_storage import BlobStore

    store = BlobStore.from_connection_string(settings.azure_storage_conn)
    assert store is not None


@pytest.mark.parametrize(
    "url,expected_container,expected_blob",
    [
        # Azurite: http://host:port/<account>/<container>/<blob path>
        (
            "http://localhost:10000/devstoreaccount1/streck-qc-sources/jobs/abc-123/po.pdf",
            "streck-qc-sources",
            "jobs/abc-123/po.pdf",
        ),
        # Azure prod: https://<acct>.blob.core.windows.net/<container>/<blob>
        (
            "https://streckqc.blob.core.windows.net/streck-qc-sources/jobs/abc-123/coc.pdf",
            "streck-qc-sources",
            "jobs/abc-123/coc.pdf",
        ),
    ],
)
def test_blob_url_parser_handles_both_azurite_and_prod_url_shapes(
    url: str, expected_container: str, expected_blob: str
):
    from app.integrations.blob_storage import BlobStore

    assert BlobStore._container_from_url(url) == expected_container
    assert BlobStore._blob_path_from_url(url) == expected_blob
