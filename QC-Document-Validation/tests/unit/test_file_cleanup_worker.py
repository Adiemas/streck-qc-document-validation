"""Unit tests for the periodic Anthropic Files cleanup worker (P2.D.4).

Covers the pure loop function (``run_file_cleanup_loop``) — production
wiring in ``_main()`` is intentionally not exercised here; that goes
through the manual ``-m live`` integration path.

Pattern mirrors ``test_queue_and_worker.py``: drive the loop in one
task, set ``stop_event`` from a sibling task once the side-effects
we're asserting on have occurred.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.workers.file_cleanup_worker import (
    _coerce_created_at,
    run_file_cleanup_loop,
)
from tests.fakes.anthropic import FakeAnthropicClient, FakeFile


def _ts(days_ago: float) -> float:
    """Helper: Unix timestamp ``days_ago`` days before now."""
    return (datetime.now(tz=timezone.utc) - timedelta(days=days_ago)).timestamp()


async def _stop_after(stop_event: asyncio.Event, predicate, timeout: float = 2.0):
    """Poll ``predicate()`` until true, then set ``stop_event``.

    Bounded by ``timeout`` so a buggy implementation can't hang the suite.
    """
    deadline = asyncio.get_event_loop().time() + timeout
    while not predicate():
        if asyncio.get_event_loop().time() > deadline:
            stop_event.set()
            raise AssertionError("predicate never became true within timeout")
        await asyncio.sleep(0.01)
    stop_event.set()


@pytest.mark.asyncio
async def test_file_cleanup_skips_recent_files():
    """Fresh files are kept; only the old one is deleted."""
    fake = FakeAnthropicClient(
        files=[
            FakeFile(id="fresh-1", created_at=_ts(days_ago=1)),
            FakeFile(id="old-1", created_at=_ts(days_ago=30)),
        ],
    )
    stop = asyncio.Event()

    await asyncio.gather(
        run_file_cleanup_loop(
            fake,
            max_age_days=7,
            interval_seconds=0.01,
            stop_event=stop,
        ),
        _stop_after(stop, lambda: len(fake.deleted) >= 1),
    )

    assert fake.deleted == ["old-1"]
    assert "fresh-1" not in fake.deleted


@pytest.mark.asyncio
async def test_file_cleanup_deletes_old_files():
    """All files older than the cut-off get deleted in a single tick."""
    fake = FakeAnthropicClient(
        files=[
            FakeFile(id="old-1", created_at=_ts(days_ago=10)),
            FakeFile(id="old-2", created_at=_ts(days_ago=15)),
            FakeFile(id="old-3", created_at=_ts(days_ago=8)),
        ],
    )
    stop = asyncio.Event()

    await asyncio.gather(
        run_file_cleanup_loop(
            fake,
            max_age_days=7,
            interval_seconds=0.01,
            stop_event=stop,
        ),
        _stop_after(stop, lambda: len(fake.deleted) >= 3),
    )

    assert sorted(fake.deleted) == ["old-1", "old-2", "old-3"]


@pytest.mark.asyncio
async def test_file_cleanup_continues_on_delete_error():
    """One delete raises; remaining deletes in the same tick still succeed."""

    def _raises_for_bad_id(file_id: str):
        if file_id == "old-bad":
            return RuntimeError("simulated Anthropic 5xx")
        return None

    fake = FakeAnthropicClient(
        files=[
            FakeFile(id="old-good-1", created_at=_ts(days_ago=10)),
            FakeFile(id="old-bad", created_at=_ts(days_ago=10)),
            FakeFile(id="old-good-2", created_at=_ts(days_ago=10)),
        ],
        delete_file_raises=_raises_for_bad_id,
    )
    stop = asyncio.Event()

    # Loop is asserted to keep running through the failure: it should
    # *attempt* all three deletes (delete_calls includes the failed one)
    # but only succeed on two (`deleted` excludes the failure).
    await asyncio.gather(
        run_file_cleanup_loop(
            fake,
            max_age_days=7,
            interval_seconds=0.01,
            stop_event=stop,
        ),
        _stop_after(stop, lambda: len(fake.delete_calls) >= 3),
    )

    assert sorted(fake.delete_calls) == ["old-bad", "old-good-1", "old-good-2"]
    assert sorted(fake.deleted) == ["old-good-1", "old-good-2"]


@pytest.mark.asyncio
async def test_file_cleanup_loop_stops_on_event():
    """Loop exits cleanly once ``stop_event`` is set, within a few ticks."""
    fake = FakeAnthropicClient(files=[])  # nothing to do
    stop = asyncio.Event()

    # Pre-setting the stop event means we still run *at least one* tick
    # before checking, which exercises the "set during sleep" path: the
    # `asyncio.wait_for(stop_event.wait(), …)` must return promptly.
    async def stopper():
        # Let one tick run (empty list → instant)
        await asyncio.sleep(0.05)
        stop.set()

    await asyncio.wait_for(
        asyncio.gather(
            run_file_cleanup_loop(
                fake,
                max_age_days=7,
                interval_seconds=10.0,  # long — would hang if wait isn't responsive
                stop_event=stop,
            ),
            stopper(),
        ),
        timeout=2.0,
    )

    assert fake.list_calls >= 1


@pytest.mark.asyncio
async def test_file_cleanup_loop_uses_passed_client():
    """Sanity: the loop dispatches to the supplied client, not a global."""
    fake = FakeAnthropicClient(
        files=[FakeFile(id="abc", created_at=_ts(days_ago=100))],
    )
    stop = asyncio.Event()

    await asyncio.gather(
        run_file_cleanup_loop(
            fake,
            max_age_days=7,
            interval_seconds=0.01,
            stop_event=stop,
        ),
        _stop_after(stop, lambda: fake.list_calls >= 1 and len(fake.deleted) >= 1),
    )

    assert fake.list_calls >= 1
    assert fake.delete_calls == ["abc"]
    assert fake.deleted == ["abc"]


# ────────────────────────────────────────────────────────────────────────
# created_at coercion — defensive for SDK shape drift
# ────────────────────────────────────────────────────────────────────────


def test_coerce_created_at_handles_unix_timestamp():
    ts = _ts(days_ago=1)
    result = _coerce_created_at(ts)
    assert result is not None
    assert result.tzinfo is not None


def test_coerce_created_at_handles_iso_string():
    result = _coerce_created_at("2026-01-01T00:00:00Z")
    assert result is not None
    assert result.year == 2026
    assert result.tzinfo is not None


def test_coerce_created_at_handles_none_and_garbage():
    assert _coerce_created_at(None) is None
    assert _coerce_created_at("not a date") is None
    assert _coerce_created_at(object()) is None
