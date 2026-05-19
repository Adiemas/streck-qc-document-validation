"""Idempotency store for safe upload retries (P3.D.2).

Clients submitting POST /api/verifications can include an
``Idempotency-Key: <opaque>`` header. The server fingerprints the request
body (SHA-256 over ``po_bytes || coc_bytes``) and consults this store:

- Hit, fingerprint matches → return the prior ``job_id`` (HTTP 200)
- Hit, fingerprint differs → HTTP 409 (key reused with different body)
- Miss → process normally, persist ``(key, fingerprint) -> job_id``,
  return 202

Why a separate store and not just a DB column on ``jobs``? Two reasons:

1. We want lookups to be O(1) without a DB round-trip for the common case
   of a real double-click (sub-second retry).
2. Durable storage is a follow-on (P3.D.2.b). Today an in-memory map keyed
   off the FastAPI app instance is enough — a single replica handles the
   POC traffic, and the only correctness loss on restart is rejecting
   duplicates that arrive after the process bounce. That's a strictly
   better than today (which rejects nothing).

The ABC keeps the contract narrow so the durable impl can drop in later.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID


@dataclass(frozen=True)
class IdempotencyEntry:
    """One stored record. ``fingerprint`` is the SHA-256 hex digest of
    ``po_bytes || coc_bytes``; ``job_id`` is the original verification job.
    """

    fingerprint: str
    job_id: UUID
    created_at: datetime


class IdempotencyStore(ABC):
    """Async map from opaque client key -> (fingerprint, job_id, created_at).

    Implementations must be safe for concurrent ``get`` / ``put``.
    """

    @abstractmethod
    async def get(self, key: str) -> Optional[IdempotencyEntry]:
        """Return the entry for ``key``, or ``None`` if unknown."""

    @abstractmethod
    async def put(self, key: str, fingerprint: str, job_id: UUID) -> None:
        """Persist ``(key) -> (fingerprint, job_id, now)``. Overwrites silently
        if the key already exists with the same fingerprint; callers should
        guard the mismatch case before calling.
        """

    @abstractmethod
    async def prune_older_than(self, delta: timedelta) -> int:
        """Drop entries older than ``delta``. Returns count removed.

        Optional but encouraged — the in-memory map grows unbounded
        otherwise. A background worker (P3.D.2.b) will call this.
        """


class InMemoryIdempotencyStore(IdempotencyStore):
    """Single-process dict-backed store. Adequate for the V1 POC.

    Not durable across restarts; not coherent across replicas. Both
    limitations are acceptable for the POC (single-replica deploy) and
    addressed by P3.D.2.b (durable storage) when we scale out.
    """

    def __init__(self) -> None:
        self._entries: dict[str, IdempotencyEntry] = {}

    async def get(self, key: str) -> Optional[IdempotencyEntry]:
        return self._entries.get(key)

    async def put(self, key: str, fingerprint: str, job_id: UUID) -> None:
        self._entries[key] = IdempotencyEntry(
            fingerprint=fingerprint,
            job_id=job_id,
            created_at=datetime.now(timezone.utc),
        )

    async def prune_older_than(self, delta: timedelta) -> int:
        cutoff = datetime.now(timezone.utc) - delta
        stale = [k for k, e in self._entries.items() if e.created_at < cutoff]
        for k in stale:
            del self._entries[k]
        return len(stale)
