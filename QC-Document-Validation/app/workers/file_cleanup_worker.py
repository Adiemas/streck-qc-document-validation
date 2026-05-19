"""Background worker: periodically deletes stale Anthropic Files API uploads.

Belt-and-suspenders safety net behind two existing layers:

1. Anthropic itself auto-expires Files API uploads after ~24h.
2. ``ExtractionService`` deletes each uploaded file best-effort on job
   completion.

In the (small) intersection of cases where (a) Anthropic's auto-expiry
slips, (b) the post-job delete didn't run (worker crash mid-job, network
glitch), and (c) we're paying storage for orphans we'll never reuse,
this worker sweeps the Files API and deletes anything older than the
configured cut-off (``settings.file_cleanup_max_age_days``, default 7d).

Mirrors the shape of ``extraction_worker``: a pure async loop function
(``run_file_cleanup_loop``) parameterized by its dependencies for
testability, plus a ``_main()`` that wires real deps + signal handlers
for production. Cron-scheduled by ops; intended to be run as a
short-lived process that exits after one or two ticks, but the loop
function will run indefinitely if invoked with a long-lived interval.

Run with:
    python -m app.workers.file_cleanup_worker
"""
from __future__ import annotations

import asyncio
import signal
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog

from app.config import settings

log = structlog.get_logger()


def _coerce_created_at(value: Any) -> Optional[datetime]:
    """Best-effort: turn an SDK file's ``created_at`` into a tz-aware datetime.

    Different SDK versions expose this as either a Unix timestamp
    (int/float seconds since epoch) or an ISO-8601 string, and on newer
    versions a ``datetime`` directly. We accept all three and return
    ``None`` for anything we can't parse — callers treat ``None`` as
    "unknown age, don't delete".
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        # Normalize trailing Z to +00:00 for fromisoformat compatibility.
        s = value.rstrip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(s)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


async def run_file_cleanup_loop(
    anthropic_client,
    *,
    max_age_days: int,
    interval_seconds: float,
    stop_event: Optional[asyncio.Event] = None,
) -> None:
    """Pure async loop: list Files → delete those older than cut-off → sleep.

    Parameters
    ----------
    anthropic_client
        Anything exposing ``async list_files()`` and ``async
        delete_file(file_id)``. The real ``AnthropicClient`` and the
        test ``FakeAnthropicClient`` both qualify.
    max_age_days
        Files whose ``created_at`` is older than ``now - max_age_days``
        are deleted. Files with unparseable ``created_at`` are *kept*
        (logged) — better to leak storage than to delete prematurely.
    interval_seconds
        Sleep between ticks. The wait is responsive to ``stop_event`` —
        a Ctrl-C mid-sleep exits within a few ms, not a full interval.
    stop_event
        Optional. Auto-created if not supplied.

    Returns when ``stop_event`` is set. Never raises out of the loop:
    list-files errors abort the *current* tick (next tick retries);
    individual delete failures are logged + counted, and the loop
    continues with the remaining files in the same tick.
    """
    stop_event = stop_event or asyncio.Event()
    log.info(
        "file_cleanup_worker_started",
        max_age_days=max_age_days,
        interval_seconds=interval_seconds,
    )

    while not stop_event.is_set():
        await _run_tick(anthropic_client, max_age_days=max_age_days)
        if stop_event.is_set():
            break
        # Sleep responsive to stop_event: wake immediately on shutdown
        # instead of waiting out the full interval.
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            # Normal path: interval elapsed without a stop signal.
            pass

    log.info("file_cleanup_worker_stopped")


async def _run_tick(anthropic_client, *, max_age_days: int) -> None:
    """One sweep: list-then-delete. Isolated for clarity + testability."""
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=max_age_days)
    try:
        files = await anthropic_client.list_files()
    except Exception as exc:  # noqa: BLE001 — retry on next tick
        log.exception("file_cleanup_list_failed", error=str(exc))
        return

    kept = 0
    deleted = 0
    errors = 0
    for f in files:
        created_at = _coerce_created_at(getattr(f, "created_at", None))
        file_id = getattr(f, "id", None)
        if file_id is None:
            errors += 1
            log.warning("file_cleanup_missing_id", file=repr(f))
            continue
        if created_at is None or created_at >= cutoff:
            kept += 1
            continue
        try:
            await anthropic_client.delete_file(file_id)
            deleted += 1
        except Exception as exc:  # noqa: BLE001 — keep going on this tick
            errors += 1
            log.exception(
                "file_cleanup_delete_failed",
                file_id=file_id,
                error=str(exc),
            )

    log.info(
        "file_cleanup_tick",
        kept=kept,
        deleted=deleted,
        errors=errors,
        cutoff=cutoff.isoformat(),
    )


async def _main() -> None:
    """Production entry point — wires real deps and starts the loop."""
    from app.integrations.anthropic_client import AnthropicClient

    anthropic = AnthropicClient()

    stop_event = asyncio.Event()

    def _shutdown(*_args: Any) -> None:
        log.info("file_cleanup_worker_shutdown_requested")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _shutdown)
        except (OSError, ValueError):
            # Windows / non-main thread can't install some signal handlers.
            pass

    # One tick per hour by default — cheap, well under the 24h auto-expiry.
    # Ops can override by wrapping this entry point in their cron job and
    # passing a different interval to ``run_file_cleanup_loop`` directly.
    await run_file_cleanup_loop(
        anthropic,
        max_age_days=settings.file_cleanup_max_age_days,
        interval_seconds=3600.0,
        stop_event=stop_event,
    )


if __name__ == "__main__":
    asyncio.run(_main())
