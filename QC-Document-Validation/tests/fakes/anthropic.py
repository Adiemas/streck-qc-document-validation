"""Fake AnthropicClient — returns a pre-supplied CrossDocumentExtraction.

Used by ExtractionService tests. No HTTP, no SDK calls.
"""
from __future__ import annotations

from typing import Any

from app.models.extraction import CrossDocumentExtraction


class FakeAnthropicClient:
    """Mimics the AnthropicClient surface that ExtractionService needs."""

    def __init__(
        self,
        extraction: CrossDocumentExtraction,
        usage: dict[str, Any] | None = None,
    ) -> None:
        self._extraction = extraction
        self._usage = usage or {
            "input_tokens": 12345,
            "output_tokens": 1234,
            "cache_read_tokens": 10000,
            "cache_write_tokens": 0,
            "model": "claude-sonnet-4-5",
        }
        self.uploaded: list[tuple[str, int]] = []   # (filename, size)
        self.deleted: list[str] = []
        self.extract_calls: list[tuple[str, str]] = []  # (po_file_id, coc_file_id)

    async def upload_pdf(self, pdf_bytes: bytes, filename: str) -> str:
        self.uploaded.append((filename, len(pdf_bytes)))
        # Return a deterministic file_id based on filename
        return f"file_{filename}_id"

    async def delete_file(self, file_id: str) -> None:
        self.deleted.append(file_id)

    async def extract_cross_document(
        self,
        po_file_id: str,
        coc_file_id: str,
        extraction_prompt: str,
    ) -> tuple[CrossDocumentExtraction, dict[str, Any]]:
        self.extract_calls.append((po_file_id, coc_file_id))
        return self._extraction, dict(self._usage)
