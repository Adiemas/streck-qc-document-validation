"""Background worker: dequeues jobs from the queue and runs the
extraction pipeline.

Stateless. Scale horizontally — Redis BLPOP / Service Bus partitioning
handles distribution.

Run with:
    python -m app.workers.extraction_worker

Or via Make:
    make worker
"""
from __future__ import annotations

import asyncio
import signal
from typing import Optional
from uuid import UUID

import structlog

from app.config import settings
from app.workers.queue import JobQueue, RedisJobQueue

log = structlog.get_logger()


async def run_worker(
    queue: JobQueue,
    process_job,  # callable: async (job_id: UUID) -> None
    *,
    poll_timeout: float = 5.0,
    stop_event: Optional[asyncio.Event] = None,
) -> None:
    """Main worker loop. Pure function over the queue and processor;
    callers wire the actual JobQueue + ExtractionService.process_job.

    Stops cleanly when stop_event is set.
    """
    log.info("worker_started", backend=type(queue).__name__)
    stop_event = stop_event or asyncio.Event()

    while not stop_event.is_set():
        job_id: UUID | None = await queue.dequeue(timeout=poll_timeout)
        if job_id is None:
            continue
        try:
            await process_job(job_id)
        except Exception as exc:
            log.exception("job_failed", job_id=str(job_id), error=str(exc))
            await queue.send_to_dlq(job_id, reason=str(exc))

    log.info("worker_stopped")


async def _main() -> None:
    """Production entry point — wires real deps and starts the loop."""
    from app.integrations.anthropic_client import AnthropicClient
    from app.integrations.blob_storage import BlobStore
    from app.services.audit import AuditService
    from app.services.extraction import ExtractionService
    from app.services.notifications import StubNotificationService
    from app.services.rule_loader import RuleLoader
    from app.services.validation import ValidationEngine

    queue = RedisJobQueue.from_url(settings.redis_url)

    # NOTE: a real worker session-per-job lifecycle goes here; for the V1
    # POC the orchestrator is constructed once per process. When the DB
    # session pattern is wired (P5 todo), update this factory to open a
    # session per dequeued job.
    rule_loader = RuleLoader("config/validation_rules.yaml", watch=True)
    validator = ValidationEngine(rule_loader)
    anthropic = AnthropicClient()
    blob = BlobStore.from_connection_string(settings.azure_storage_conn)
    notifications = StubNotificationService()

    # Repos require an AsyncSession. The worker normally creates one per
    # dequeued job; for the V1 POC we raise a clear runtime error rather
    # than ship a half-wired worker.
    async def _process(job_id: UUID) -> None:
        raise RuntimeError(
            "Worker session factory not yet wired — see app/workers/extraction_worker.py "
            "for the integration point. Use the CLI or ExtractionService directly "
            "with constructed repos in the interim."
        )

    stop_event = asyncio.Event()

    def _shutdown(*_args):
        log.info("worker_shutdown_requested")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _shutdown)
        except (OSError, ValueError):
            # Some platforms (e.g. Windows) don't support all signals
            pass

    try:
        await run_worker(queue, _process, stop_event=stop_event)
    finally:
        await queue.close()


if __name__ == "__main__":
    asyncio.run(_main())
