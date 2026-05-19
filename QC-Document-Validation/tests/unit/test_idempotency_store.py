"""Unit tests for InMemoryIdempotencyStore (P3.D.2).

Pure async tests — no HTTP, no DB. Validates the store contract
documented in `app/services/idempotency.py`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.services.idempotency import (
    IdempotencyEntry,
    InMemoryIdempotencyStore,
)


@pytest.mark.asyncio
async def test_put_then_get_round_trip():
    store = InMemoryIdempotencyStore()
    job_id = uuid4()

    await store.put("key-abc", "fp-1", job_id)
    entry = await store.get("key-abc")

    assert entry is not None
    assert entry.fingerprint == "fp-1"
    assert entry.job_id == job_id
    # created_at is set to roughly now()
    delta = datetime.now(timezone.utc) - entry.created_at
    assert delta < timedelta(seconds=5)


@pytest.mark.asyncio
async def test_get_returns_none_for_unknown_key():
    store = InMemoryIdempotencyStore()
    assert await store.get("never-stored") is None


@pytest.mark.asyncio
async def test_put_overwrites_existing_entry():
    """Same key re-put updates the entry. The router guards against
    overwriting with a different fingerprint, but the store itself
    is permissive — the contract is just "last write wins".
    """
    store = InMemoryIdempotencyStore()
    first_job = uuid4()
    second_job = uuid4()

    await store.put("k", "fp-1", first_job)
    await store.put("k", "fp-2", second_job)

    entry = await store.get("k")
    assert entry is not None
    assert entry.fingerprint == "fp-2"
    assert entry.job_id == second_job


@pytest.mark.asyncio
async def test_prune_older_than_removes_old_entries():
    store = InMemoryIdempotencyStore()
    fresh_key, stale_key = "fresh", "stale"

    await store.put(fresh_key, "fp-fresh", uuid4())
    await store.put(stale_key, "fp-stale", uuid4())

    # Backdate one entry by hand — easier than mocking the clock.
    stale_entry = await store.get(stale_key)
    assert stale_entry is not None
    store._entries[stale_key] = IdempotencyEntry(  # type: ignore[attr-defined]
        fingerprint=stale_entry.fingerprint,
        job_id=stale_entry.job_id,
        created_at=datetime.now(timezone.utc) - timedelta(hours=25),
    )

    removed = await store.prune_older_than(timedelta(hours=24))
    assert removed == 1
    assert await store.get(stale_key) is None
    assert await store.get(fresh_key) is not None


@pytest.mark.asyncio
async def test_prune_when_empty_returns_zero():
    store = InMemoryIdempotencyStore()
    assert await store.prune_older_than(timedelta(hours=1)) == 0
