"""Anthropic SDK wrapper — the single chokepoint for all Claude API calls.

Centralization lets us apply retries, prompt caching, structured outputs,
telemetry, and error handling in one place. Per docs/05 §6:
  - Files API for PDF transport (reusable file_id, smaller payloads)
  - beta.messages.parse() with Pydantic output_format for structured outputs
  - Citations always enabled on every document
  - cache_control on the system prompt (~90% input cost savings)
  - Tenacity exponential backoff for transient failures

The SDK methods we use (.beta.files.upload, .beta.messages.parse) are
currently sync in the Python SDK. We wrap them in asyncio.to_thread so the
calling layers (FastAPI, workers) stay genuinely async.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import anthropic
import structlog
from anthropic import Anthropic
from pydantic import ValidationError
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import settings
from app.models.extraction import CrossDocumentExtraction

log = structlog.get_logger()
_stdlib_log = logging.getLogger(__name__)


class SchemaViolationError(Exception):
    """Raised when Claude returns JSON that fails Pydantic schema validation.

    The Anthropic SDK's ``beta.messages.parse`` validates the model's text
    response against the supplied ``output_format`` Pydantic model and
    raises ``pydantic.ValidationError`` on mismatch. We surface that as a
    domain exception so the orchestrator can quarantine the response in
    the ``extraction_failures`` table (P3.B.1) instead of crashing the
    worker — and so the self-heal worker (P3.B.2) can reprompt with the
    validator's error message attached.

    Carries the raw text Claude actually returned and the underlying
    validator message verbatim. The orchestrator persists both.
    """

    def __init__(
        self,
        raw_response: dict[str, Any],
        validator_message: str,
        schema_version: str | None = None,
    ) -> None:
        super().__init__(validator_message)
        self.raw_response = raw_response
        self.validator_message = validator_message
        self.schema_version = schema_version


class AnthropicClient:
    """Thin async wrapper around the Anthropic SDK.

    Usage
    -----
    client = AnthropicClient()
    po_id  = await client.upload_pdf(po_bytes,  "po.pdf")
    coc_id = await client.upload_pdf(coc_bytes, "coc.pdf")
    extraction, usage = await client.extract_cross_document(po_id, coc_id, prompt)
    """

    # Beta headers required for Files API + structured outputs (docs/03 §3.10).
    BETAS: list[str] = [
        "structured-outputs-2025-11-13",
        "files-api-2025-04-14",
    ]

    def __init__(self, *, system_prompt_path: str = "config/prompts/system.md") -> None:
        self.client = Anthropic(api_key=settings.anthropic_api_key)
        self.model = settings.anthropic_model
        self.system_prompt = Path(system_prompt_path).read_text(encoding="utf-8")

    # ------------------------------------------------------------------ #
    # Files API
    # ------------------------------------------------------------------ #

    async def upload_pdf(self, pdf_bytes: bytes, filename: str) -> str:
        """Upload a PDF to the Files API; return the reusable file_id."""
        def _upload() -> Any:
            return self.client.beta.files.upload(
                file=(filename, pdf_bytes, "application/pdf"),
                betas=self.BETAS,
            )

        result = await asyncio.to_thread(_upload)
        log.info(
            "file_uploaded",
            file_id=result.id,
            filename=filename,
            size_bytes=len(pdf_bytes),
        )
        return result.id

    async def delete_file(self, file_id: str) -> None:
        """Clean up an uploaded file (auto-expires after 24h regardless)."""
        def _delete() -> Any:
            return self.client.beta.files.delete(file_id=file_id, betas=self.BETAS)

        await asyncio.to_thread(_delete)

    # ------------------------------------------------------------------ #
    # Extraction
    # ------------------------------------------------------------------ #

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception_type(
            (
                anthropic.RateLimitError,
                anthropic.APIConnectionError,
                anthropic.InternalServerError,
            )
        ),
        before_sleep=before_sleep_log(_stdlib_log, logging.WARNING),
        reraise=True,
    )
    async def extract_cross_document(
        self,
        po_file_id: str,
        coc_file_id: str,
        extraction_prompt: str,
    ) -> tuple[CrossDocumentExtraction, dict[str, Any]]:
        """Single-call cross-document extraction.

        Returns
        -------
        (extraction, usage)
            extraction: Pydantic-validated CrossDocumentExtraction
            usage: dict with input/output/cache_read/cache_write tokens + model
        """
        def _create() -> Any:
            return self.client.beta.messages.parse(
                model=self.model,
                max_tokens=settings.anthropic_max_tokens,
                betas=self.BETAS,
                system=[
                    {
                        "type": "text",
                        "text": self.system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "document",
                                "source": {"type": "file", "file_id": po_file_id},
                                "title": "Production Order",
                                "citations": {"enabled": True},
                            },
                            {
                                "type": "document",
                                "source": {"type": "file", "file_id": coc_file_id},
                                "title": "Certification of Compliance",
                                "citations": {"enabled": True},
                            },
                            {"type": "text", "text": extraction_prompt},
                        ],
                    }
                ],
                output_format=CrossDocumentExtraction,
            )

        # Schema-violation translation (P3.B.1): the SDK's ``parse_text``
        # helper calls ``TypeAdapter(CrossDocumentExtraction).validate_json``
        # under the hood, which raises ``pydantic.ValidationError`` when
        # Claude's JSON doesn't match the schema. Translate to a domain
        # exception so the orchestrator can quarantine the response
        # without crashing the worker. Not retried by tenacity — a bad
        # response won't fix itself on backoff.
        try:
            response = await asyncio.to_thread(_create)
        except ValidationError as exc:
            raw = self._extract_raw_text(exc)
            raise SchemaViolationError(
                raw_response=raw,
                validator_message=str(exc),
                schema_version=CrossDocumentExtraction.__name__,
            ) from exc

        usage = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
            "cache_read_tokens": getattr(response.usage, "cache_read_input_tokens", 0) or 0,
            "cache_write_tokens": getattr(response.usage, "cache_creation_input_tokens", 0) or 0,
            "model": self.model,
        }

        # Defensive: ValidationError translation above swallows it if it
        # bubbles up; usage logging only runs on a happy path.
        log.info("extraction_complete", **usage)
        # Newer SDK returns the parsed object on `.parsed`; older field is `.parsed_output`.
        extraction = getattr(response, "parsed_output", None) or getattr(response, "parsed", None)
        if extraction is None:
            raise RuntimeError(
                "Anthropic SDK returned no parsed_output / parsed field; "
                "check SDK version compatibility."
            )
        return extraction, usage

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _extract_raw_text(exc: ValidationError) -> dict[str, Any]:
        """Best-effort: pull the offending Claude JSON out of a Pydantic
        ``ValidationError`` for the quarantine row.

        Pydantic's per-error dicts carry the ``input`` value that was
        being validated when the error fired. For top-level type
        mismatches, that's the whole document; for nested ones, it's a
        sub-tree. We persist all errors verbatim so the self-heal worker
        and the future triage UI can reconstruct what Claude actually
        said.
        """
        try:
            errors = exc.errors(include_url=False)
        except TypeError:
            # Older Pydantic 2.x: include_url not a kwarg
            errors = exc.errors()
        return {
            "errors": errors,
            "error_count": len(errors),
            # The full validator string (multi-line) lives on the exception.
            "validator_repr": str(exc),
        }

    # ============================================================
    # Files cleanup support (P2.D.4)
    # ============================================================

    async def list_files(self) -> list:
        """List all live Files API uploads for the configured API key.

        Returns SDK file objects; caller filters by age/owner/etc. Used by
        the periodic file-cleanup worker as a safety net behind
        Anthropic's own 24h auto-expiry and the best-effort
        post-job delete in ``ExtractionService``.
        """
        def _list() -> Any:
            return self.client.beta.files.list(betas=self.BETAS)

        result = await asyncio.to_thread(_list)
        files = list(result.data) if hasattr(result, "data") else list(result)
        log.info("files_listed", count=len(files))
        return files
