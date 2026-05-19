"""Job queue abstraction.

Two implementations:
  - InMemoryJobQueue — local dev, tests, single-process scenarios
  - RedisJobQueue    — production-ish; horizontally scalable workers

Production target on Azure is Service Bus (ADR-018) — when that wiring
lands, add `AzureServiceBusJobQueue` here and pick via config flag. The
ABC stays stable; only the implementation swaps.

Queue contract (docs/03 §3.6):
  - enqueue(job_id)        push a job ID onto the queue
  - dequeue(timeout)       blocking pop; returns None on timeout
  - send_to_dlq(job_id, reason)  push to dead-letter queue
"""
from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from collections import deque
from typing import Optional
from uuid import UUID

import structlog

log = structlog.get_logger()


class JobQueue(ABC):
    @abstractmethod
    async def enqueue(self, job_id: UUID) -> None: ...

    @abstractmethod
    async def dequeue(self, timeout: float = 5.0) -> Optional[UUID]: ...

    @abstractmethod
    async def send_to_dlq(self, job_id: UUID, reason: str) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...


# ============================================================
# In-memory queue
# ============================================================


class InMemoryJobQueue(JobQueue):
    """Process-local queue for tests and single-process dev runs."""

    def __init__(self) -> None:
        self._q: deque[UUID] = deque()
        self._dlq: list[tuple[UUID, str]] = []
        self._available = asyncio.Event()

    async def enqueue(self, job_id: UUID) -> None:
        self._q.append(job_id)
        self._available.set()
        log.info("job_enqueued", job_id=str(job_id), backend="in_memory")

    async def dequeue(self, timeout: float = 5.0) -> Optional[UUID]:
        if not self._q:
            try:
                await asyncio.wait_for(self._available.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                return None
        if not self._q:
            return None
        job_id = self._q.popleft()
        if not self._q:
            self._available.clear()
        return job_id

    async def send_to_dlq(self, job_id: UUID, reason: str) -> None:
        self._dlq.append((job_id, reason))
        log.warning("job_dead_lettered", job_id=str(job_id), reason=reason)

    async def close(self) -> None:
        self._q.clear()
        self._available.clear()

    # ── inspection helpers (handy for tests) ────────────────────────────
    @property
    def pending(self) -> list[UUID]:
        return list(self._q)

    @property
    def dlq(self) -> list[tuple[UUID, str]]:
        return list(self._dlq)


# ============================================================
# Redis queue (production-ish)
# ============================================================


_QUEUE_KEY = "streck_qc:jobs:pending"
_DLQ_KEY = "streck_qc:jobs:dlq"


class RedisJobQueue(JobQueue):
    """Redis-backed queue using LIST + BLPOP.

    Suitable for multi-worker / multi-process deployments. For the production
    Azure target we'll swap in Service Bus per ADR-018; the interface is
    identical so workers don't change.
    """

    def __init__(self, redis_client) -> None:
        self._r = redis_client

    @classmethod
    def from_url(cls, url: str) -> "RedisJobQueue":
        from redis.asyncio import from_url

        return cls(from_url(url, decode_responses=True))

    async def enqueue(self, job_id: UUID) -> None:
        await self._r.rpush(_QUEUE_KEY, str(job_id))
        log.info("job_enqueued", job_id=str(job_id), backend="redis")

    async def dequeue(self, timeout: float = 5.0) -> Optional[UUID]:
        result = await self._r.blpop(_QUEUE_KEY, timeout=int(timeout))
        if result is None:
            return None
        _, raw = result
        return UUID(raw)

    async def send_to_dlq(self, job_id: UUID, reason: str) -> None:
        await self._r.rpush(
            _DLQ_KEY,
            json.dumps({"job_id": str(job_id), "reason": reason}),
        )
        log.warning("job_dead_lettered", job_id=str(job_id), reason=reason)

    async def close(self) -> None:
        try:
            await self._r.aclose()
        except AttributeError:
            await self._r.close()


# ============================================================
# Factory
# ============================================================


def build_job_queue(settings) -> JobQueue:
    """Construct the JobQueue implementation selected by settings.

    Keeps queue-backend knowledge in the queue module so callers
    (`app/main.py` lifespan, `extraction_worker._main`) don't have to
    know about the available backends. Validation of the string value
    happens in `Settings._check_worker_backend`; this function trusts it.
    """
    if settings.worker_backend == "redis":
        return RedisJobQueue.from_url(settings.redis_url)
    return InMemoryJobQueue()
