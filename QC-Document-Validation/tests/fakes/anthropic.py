"""Fake AnthropicClient — returns a pre-supplied CrossDocumentExtraction.

Used by ExtractionService tests. No HTTP, no SDK calls.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.models.extraction import CrossDocumentExtraction


@dataclass
class FakeFile:
    """Minimal stand-in for an Anthropic SDK file object.

    Real SDK exposes additional fields (``filename``, ``size_bytes``,
    etc.); we only need ``id`` and ``created_at`` for cleanup-worker
    tests. ``created_at`` is intentionally typed as ``Any`` so individual
    tests can use either a Unix timestamp (int/float) or a ``datetime``
    — the worker handles both shapes defensively.
    """

    id: str
    created_at: Any = None
    filename: str | None = None


class FakeAnthropicClient:
    """Mimics the AnthropicClient surface that ExtractionService needs."""

    def __init__(
        self,
        extraction: CrossDocumentExtraction | None = None,
        usage: dict[str, Any] | None = None,
        *,
        files: list[FakeFile] | None = None,
        delete_file_raises: Callable[[str], BaseException | None] | None = None,
        errors_to_raise: list[BaseException] | None = None,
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
        # P2.D.3: FIFO queue of exceptions to raise on successive
        # ``extract_cross_document`` calls. Each entry is popped on the
        # call that would otherwise return the extraction; once the
        # queue is empty, behavior reverts to the normal success path.
        # Lets tests exercise transient-failure retry loops without
        # rebuilding the whole fake.
        self._errors_to_raise: list[BaseException] = list(errors_to_raise or [])

        # ── Files-cleanup-worker (P2.D.4) test surface ────────────────
        # ``_files`` is mutated by ``delete_file`` so list_files reflects
        # the deletion if a test calls list_files again. ``list_calls``
        # and ``delete_calls`` track invocations explicitly for asserts.
        self._files: list[FakeFile] = list(files) if files else []
        self._delete_file_raises = delete_file_raises
        self.list_calls: int = 0
        self.delete_calls: list[str] = []

    async def upload_pdf(self, pdf_bytes: bytes, filename: str) -> str:
        self.uploaded.append((filename, len(pdf_bytes)))
        # Return a deterministic file_id based on filename
        return f"file_{filename}_id"

    async def delete_file(self, file_id: str) -> None:
        # Tests for the cleanup worker can inject failures here while
        # still exercising the success path for the remaining files in
        # the same tick.
        self.delete_calls.append(file_id)
        if self._delete_file_raises is not None:
            exc = self._delete_file_raises(file_id)
            if exc is not None:
                raise exc
        self.deleted.append(file_id)
        # Drop from the simulated listing so a follow-up list_files call
        # reflects reality.
        self._files = [f for f in self._files if f.id != file_id]

    async def list_files(self) -> list[FakeFile]:
        """Stand-in for ``AnthropicClient.list_files`` (P2.D.4)."""
        self.list_calls += 1
        return list(self._files)

    async def extract_cross_document(
        self,
        po_file_id: str,
        coc_file_id: str,
        extraction_prompt: str,
    ) -> tuple[CrossDocumentExtraction, dict[str, Any]]:
        self.extract_calls.append((po_file_id, coc_file_id))
        # Errors-to-raise queue (P2.D.3): pop one off per call until
        # empty. Tracked in ``extract_calls`` *before* raising so tests
        # can assert call counts even on the error path.
        if self._errors_to_raise:
            raise self._errors_to_raise.pop(0)
        if self._extraction is None:
            raise RuntimeError(
                "FakeAnthropicClient was constructed without an extraction; "
                "pass one in if you intend to call extract_cross_document."
            )
        return self._extraction, dict(self._usage)
