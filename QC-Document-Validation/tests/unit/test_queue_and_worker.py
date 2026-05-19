"""Queue + worker tests using InMemoryJobQueue.

Redis is tested via fakeredis in the contract suite (left as a follow-up
once real Redis instances are configured for CI).
"""
from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.workers.queue import (
    InMemoryJobQueue,
    RedisJobQueue,
    build_job_queue,
)
from app.workers.extraction_worker import run_worker


# ============================================================
# In-memory queue
# ============================================================


@pytest.mark.asyncio
async def test_in_memory_queue_enqueue_dequeue_round_trip():
    q = InMemoryJobQueue()
    job_id = uuid4()
    await q.enqueue(job_id)
    received = await q.dequeue(timeout=1.0)
    assert received == job_id
    assert q.pending == []


@pytest.mark.asyncio
async def test_in_memory_queue_dequeue_times_out_when_empty():
    q = InMemoryJobQueue()
    result = await q.dequeue(timeout=0.1)
    assert result is None


@pytest.mark.asyncio
async def test_in_memory_queue_fifo_order():
    q = InMemoryJobQueue()
    ids = [uuid4() for _ in range(3)]
    for i in ids:
        await q.enqueue(i)
    received = [await q.dequeue(timeout=0.1) for _ in range(3)]
    assert received == ids


@pytest.mark.asyncio
async def test_in_memory_queue_dead_letter():
    q = InMemoryJobQueue()
    job_id = uuid4()
    await q.send_to_dlq(job_id, reason="too many retries")
    assert q.dlq == [(job_id, "too many retries")]


# ============================================================
# Worker loop
# ============================================================


@pytest.mark.asyncio
async def test_worker_processes_each_enqueued_job():
    q = InMemoryJobQueue()
    processed: list[UUID] = []

    async def process(job_id: UUID) -> None:
        processed.append(job_id)

    ids = [uuid4() for _ in range(3)]
    for i in ids:
        await q.enqueue(i)

    stop = asyncio.Event()

    async def stop_after_processing():
        # Give the worker a beat to drain the queue
        while len(processed) < len(ids):
            await asyncio.sleep(0.01)
        stop.set()

    await asyncio.gather(
        run_worker(q, process, poll_timeout=0.1, stop_event=stop),
        stop_after_processing(),
    )
    assert processed == ids


@pytest.mark.asyncio
async def test_worker_routes_exceptions_to_dlq_and_keeps_going():
    q = InMemoryJobQueue()
    processed: list[UUID] = []

    async def process(job_id: UUID) -> None:
        # First job blows up; others succeed
        if not processed:
            processed.append(job_id)
            raise RuntimeError("kaboom")
        processed.append(job_id)

    ids = [uuid4() for _ in range(2)]
    for i in ids:
        await q.enqueue(i)

    stop = asyncio.Event()

    async def stop_after_two():
        while len(processed) < 2:
            await asyncio.sleep(0.01)
        stop.set()

    await asyncio.gather(
        run_worker(q, process, poll_timeout=0.1, stop_event=stop),
        stop_after_two(),
    )

    assert len(q.dlq) == 1
    assert q.dlq[0][0] == ids[0]
    assert "kaboom" in q.dlq[0][1]
    # Second job still processed
    assert processed[1] == ids[1]


# ============================================================
# Queue factory + WORKER_BACKEND setting (P2.B.4)
# ============================================================


def test_build_job_queue_returns_in_memory_for_memory_backend():
    s = Settings(worker_backend="memory")
    q = build_job_queue(s)
    try:
        assert isinstance(q, InMemoryJobQueue)
    finally:
        # Best-effort cleanup; InMemoryJobQueue.close is sync-safe enough
        # for test scope but we don't await it here (no event loop running).
        pass


def test_build_job_queue_returns_redis_for_redis_backend():
    s = Settings(worker_backend="redis", redis_url="redis://localhost:6379/0")
    q = build_job_queue(s)
    # RedisJobQueue.from_url just constructs a client; no live connection
    # is opened until the first BLPOP, so this is safe without a real Redis.
    assert isinstance(q, RedisJobQueue)


def test_config_rejects_invalid_worker_backend():
    with pytest.raises(ValidationError):
        Settings(worker_backend="invalid")
