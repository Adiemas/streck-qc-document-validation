"""Self-heal worker: reprompts quarantined extraction failures (P3.B.2).

When ``AnthropicClient.extract_cross_document`` returns JSON that
fails Pydantic schema validation, ``ExtractionService.process_job``
captures the response in the ``extraction_failures`` table (P3.B.1)
instead of crashing the worker. This worker chips at that backlog
overnight — for each unfixed row it:

  1. Increments the retry counter
  2. If we've hit MAX_RETRIES, marks the row triaged with a
     ``MAX_RETRIES`` note so it stops looping
  3. Otherwise, re-runs the extraction against the original PDFs with
     the validator's prior error message appended to the prompt as
     context — Claude often self-corrects on retry
  4. On a successful reprompt, marks the row triaged so it leaves the
     queue

Not run by default — opt-in, separate process. Schedule with cron or a
Kubernetes ``CronJob``; locally run with::

    python -m app.workers.self_heal_worker

Mirrors ``extraction_worker.py``'s shape: a pure ``run_self_heal_loop``
function (the unit-tested seam) plus an ``_main()`` that wires real
deps and starts the loop.
"""
from __future__ import annotations

import asyncio
import signal
from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

import structlog

log = structlog.get_logger()


# Cap retries at 3 — Claude either fixes its output within a few passes
# or it's stuck on a real schema drift that needs a dev to triage. Past
# that we'd just be burning tokens.
MAX_RETRIES = 3


class FailureRowLike(Protocol):
    """Duck-typed shape the loop needs from a failure row.

    The real ``ExtractionFailureRow`` (ORM) and ``_FailureState`` (fake)
    both expose these attributes — the loop body doesn't care which it
    has.
    """

    failure_id: UUID
    job_id: UUID | None
    raw_response: dict
    schema_version: str | None
    error_message: str
    retry_count: int


class FailureRepoLike(Protocol):
    """Duck-typed shape the loop needs from the repo."""

    async def list_unfixed(self, limit: int = 50) -> list: ...  # noqa: E704
    async def increment_retry(self, failure_id: UUID) -> None: ...  # noqa: E704
    async def mark_triaged(
        self,
        failure_id: UUID,
        *,
        triaged_by: str,
        notes: str | None = None,
    ) -> None: ...  # noqa: E704


# Caller-supplied processor: given a row + repo, attempt the reprompt.
# Returns True on a successful reprompt (loop will mark triaged), False
# if Claude still can't fix it (loop leaves it for the next pass —
# unless we've hit MAX_RETRIES, in which case the loop triages it
# itself with ``MAX_RETRIES`` notes).
ProcessFn = Callable[[FailureRowLike, FailureRepoLike], Awaitable[bool]]


async def run_self_heal_loop(
    failure_repo: FailureRepoLike,
    run_process: ProcessFn,
    *,
    interval_seconds: float = 60.0,
    stop_event: asyncio.Event | None = None,
    batch_size: int = 50,
    max_retries: int = MAX_RETRIES,
) -> None:
    """Pure async loop. Iterates unfixed failures, dispatches each to
    ``run_process``, sleeps ``interval_seconds`` between passes.

    Callers wire the actual ``ExtractionFailureRepo`` + a real reprompt
    function in ``_main()``; unit tests pass in fakes and a tiny in-line
    processor.

    Stops cleanly when ``stop_event`` is set. Sleeps in short ticks
    rather than one long await so shutdown is responsive.
    """
    log.info("self_heal_worker_started", interval_seconds=interval_seconds)
    stop_event = stop_event or asyncio.Event()

    while not stop_event.is_set():
        try:
            unfixed = await failure_repo.list_unfixed(limit=batch_size)
        except Exception as exc:
            log.exception("self_heal_list_failed", error=str(exc))
            unfixed = []

        for row in unfixed:
            if stop_event.is_set():
                break
            await _process_one(row, failure_repo, run_process, max_retries=max_retries)

        # Sleep in 1s ticks so shutdown signals stop us promptly.
        ticks = max(1, int(interval_seconds))
        for _ in range(ticks):
            if stop_event.is_set():
                break
            await asyncio.sleep(min(1.0, interval_seconds))

    log.info("self_heal_worker_stopped")


async def _process_one(
    row: FailureRowLike,
    failure_repo: FailureRepoLike,
    run_process: ProcessFn,
    *,
    max_retries: int,
) -> None:
    """One failure → one reprompt attempt. Bumps retry, dispatches to
    ``run_process``, marks triaged on success or on MAX_RETRIES.

    Exceptions inside ``run_process`` are logged + swallowed so one bad
    row doesn't poison the whole batch. The row stays in the queue for
    the next pass (still un-triaged).
    """
    # Bump first so a crashing reprompt still counts against the cap.
    await failure_repo.increment_retry(row.failure_id)
    next_count = (row.retry_count or 0) + 1

    if next_count > max_retries:
        await failure_repo.mark_triaged(
            row.failure_id,
            triaged_by="self-heal",
            notes="MAX_RETRIES",
        )
        log.warning(
            "self_heal_giving_up",
            failure_id=str(row.failure_id),
            retry_count=next_count,
        )
        return

    try:
        success = await run_process(row, failure_repo)
    except Exception as exc:
        # One bad row doesn't poison the batch — log + move on; the row
        # stays un-triaged so the next pass picks it up (until cap).
        log.exception(
            "self_heal_reprompt_failed",
            failure_id=str(row.failure_id),
            error=str(exc),
        )
        return

    if success:
        await failure_repo.mark_triaged(
            row.failure_id,
            triaged_by="self-heal",
            notes="auto-resolved",
        )
        log.info(
            "self_heal_resolved",
            failure_id=str(row.failure_id),
            retry_count=next_count,
        )


# ====================================================================
# Production wiring
# ====================================================================


def _build_self_heal_prompt(base_prompt: str, prior_error: str) -> str:
    """Append the validator's prior error message to the extraction
    prompt so Claude can self-correct.

    Claude often returns invalid JSON because it misread a header or
    swapped two field positions; surfacing the validator's exact
    message ("``production_order.lot_number``: Input should be a valid
    string") usually fixes that on the very next pass.
    """
    return (
        f"{base_prompt}\n\n"
        "---\n"
        "RETRY CONTEXT (your previous response was rejected):\n"
        f"{prior_error}\n"
        "Please correct your output to match the schema exactly. "
        "All required fields must be present and typed correctly."
    )


async def _main() -> None:
    """Production entry point — opens a fresh AsyncSession per failure,
    constructs an AnthropicClient + BlobStore, re-runs extraction with
    the validator's prior error message appended to the prompt,
    persists the result (or leaves the row in the queue if Claude
    still can't parse).

    Mirrors ``extraction_worker._main``'s wiring shape — per-job
    session lifecycle, sigterm/sigint handlers, engine disposal on
    shutdown.
    """
    from pathlib import Path

    from app.config import settings
    from app.db import create_engine_and_sessionmaker
    from app.integrations.anthropic_client import (
        AnthropicClient,
        SchemaViolationError,
    )
    from app.integrations.blob_storage import BlobStore
    from app.models.db import ExtractionFailureRepo, JobRepo

    engine, session_maker = create_engine_and_sessionmaker(settings.database_url)
    anthropic = AnthropicClient()
    blob = BlobStore.from_connection_string(settings.azure_storage_conn)
    base_extraction_prompt = Path("config/prompts/extraction.md").read_text(
        encoding="utf-8"
    )

    async def _reprompt(row: FailureRowLike, _repo: FailureRepoLike) -> bool:
        """Re-run extraction for one quarantined failure.

        Pulls the original PDFs from blob storage via the failure's
        ``job_id`` link, uploads fresh to the Files API, calls
        ``extract_cross_document`` with the error-context prompt.
        Returns True if Claude's new response validates; False if it
        still violates the schema. Any other exception bubbles to the
        loop's try/except.
        """
        if row.job_id is None:
            # Detached failure (CLI bypass path) — nothing to reprompt
            # against. Leave for manual triage.
            log.info("self_heal_skip_detached", failure_id=str(row.failure_id))
            return False

        async with session_maker() as session:
            job_repo = JobRepo(session)
            job = await job_repo.get(row.job_id)

        if job is None:
            log.warning(
                "self_heal_missing_job",
                failure_id=str(row.failure_id),
                job_id=str(row.job_id),
            )
            return False

        po_bytes, coc_bytes = await asyncio.gather(
            blob.download(job.po_blob_url),
            blob.download(job.coc_blob_url),
        )
        po_file_id, coc_file_id = await asyncio.gather(
            anthropic.upload_pdf(po_bytes, "production_order.pdf"),
            anthropic.upload_pdf(coc_bytes, "coc.pdf"),
        )
        try:
            await anthropic.extract_cross_document(
                po_file_id=po_file_id,
                coc_file_id=coc_file_id,
                extraction_prompt=_build_self_heal_prompt(
                    base_extraction_prompt, row.error_message
                ),
            )
        except SchemaViolationError:
            # Still mis-shaped — leave the row for next pass.
            return False
        finally:
            await asyncio.gather(
                anthropic.delete_file(po_file_id),
                anthropic.delete_file(coc_file_id),
                return_exceptions=True,
            )
        return True

    stop_event = asyncio.Event()

    def _shutdown(*_args):
        log.info("self_heal_shutdown_requested")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _shutdown)
        except (OSError, ValueError):
            # Some platforms (e.g. Windows) don't support all signals
            pass

    # Open a fresh session for repo operations done by the loop itself
    # (list_unfixed / increment_retry / mark_triaged). The reprompt
    # function opens its own short-lived session via the closure above.
    async def _repo_proxy() -> ExtractionFailureRepo:
        # Helper for the typer at the call site only — actual session is
        # opened below in the loop body.
        raise NotImplementedError

    async with session_maker() as session:
        try:
            repo = ExtractionFailureRepo(session)
            try:
                await run_self_heal_loop(
                    repo,
                    _reprompt,
                    interval_seconds=settings.self_heal_interval_seconds
                    if hasattr(settings, "self_heal_interval_seconds")
                    else 300.0,
                    stop_event=stop_event,
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        finally:
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
