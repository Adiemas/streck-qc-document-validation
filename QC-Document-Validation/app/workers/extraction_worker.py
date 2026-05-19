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
from app.workers.queue import JobQueue, build_job_queue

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
    from app.db import create_engine_and_sessionmaker
    from app.integrations.anthropic_client import AnthropicClient
    from app.integrations.blob_storage import BlobStore
    from app.models.db import (
        AuditRepo,
        DiscrepancyRepo,
        ExtractionFailureRepo,
        ExtractionRunRepo,
        FieldResultRepo,
        JobRepo,
    )
    from app.services.audit import AuditService
    from app.services.extraction import ExtractionService
    from app.services.notifications import StubNotificationService
    from app.services.rule_loader import RuleLoader
    from app.services.validation import ValidationEngine

    queue = build_job_queue(settings)

    # Process-wide singletons: the engine + sessionmaker pair (sessions
    # are still per-job, see _process below); the rule loader (with file
    # watcher); the SDK chokepoints; and the notification stub.
    engine, session_maker = create_engine_and_sessionmaker(settings.database_url)
    rule_loader = RuleLoader("config/validation_rules.yaml", watch=True)
    validator = ValidationEngine(rule_loader)
    anthropic = AnthropicClient()
    blob = BlobStore.from_connection_string(settings.azure_storage_conn)
    notifications = StubNotificationService()

    async def _process(job_id: UUID) -> None:
        """Open a fresh AsyncSession per dequeued job, build per-session
        repos, run the orchestrator, commit on success / rollback on failure.

        Exceptions bubble so `run_worker` can DLQ the job with full context.
        """
        async with session_maker() as session:
            try:
                job_repo = JobRepo(session)
                run_repo = ExtractionRunRepo(session)
                field_result_repo = FieldResultRepo(session)
                audit_repo = AuditRepo(session)
                discrepancy_repo = DiscrepancyRepo(session)
                extraction_failure_repo = ExtractionFailureRepo(session)
                audit = AuditService(audit_repo)
                service = ExtractionService(
                    anthropic=anthropic,
                    blob=blob,
                    validator=validator,
                    job_repo=job_repo,
                    run_repo=run_repo,
                    field_result_repo=field_result_repo,
                    discrepancy_repo=discrepancy_repo,
                    audit=audit,
                    notifications=notifications,
                    extraction_failure_repo=extraction_failure_repo,
                )
                await service.process_job(job_id)
                await session.commit()
            except Exception:
                await session.rollback()
                raise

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
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
