"""Unit tests for the self-heal worker (P3.B.2).

Exercises ``run_self_heal_loop`` against ``FakeExtractionFailureRepo``
with a tiny in-line processor — no real Anthropic SDK, no DB, no blob
storage. The reprompt logic itself (``_main`` / ``_reprompt`` in the
worker file) is wired but not unit-tested; the chokepoint integration
test is the place for that.
"""
from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from app.workers.self_heal_worker import run_self_heal_loop
from tests.fakes.repos import FakeExtractionFailureRepo


async def _seed_failures(repo: FakeExtractionFailureRepo, n: int) -> list:
    """Create N quarantined failures; return the failure_ids in order."""
    ids = []
    for i in range(n):
        fid = await repo.create(
            job_id=uuid4(),
            raw_response={"errors": [{"loc": ["x"]}]},
            schema_version="CrossDocumentExtraction",
            error_message=f"validation error #{i}",
        )
        ids.append(fid)
    return ids


async def _run_once(repo, processor) -> None:
    """Drive the loop through exactly one pass, then stop.

    Sets the stop_event after the first batch dispatches, and uses a
    tiny interval so the sleep loop exits fast.
    """
    stop = asyncio.Event()

    async def stop_after_one_pass():
        # Wait until the processor has seen at least one row OR the repo
        # is empty (so passes complete trivially).
        for _ in range(50):
            if processor.calls or not repo.failures or all(
                f.triaged_at is not None for f in repo.failures.values()
            ):
                break
            await asyncio.sleep(0.01)
        # Give the loop one more tick to mark-triaged / sleep, then stop.
        await asyncio.sleep(0.02)
        stop.set()

    await asyncio.gather(
        run_self_heal_loop(repo, processor, interval_seconds=1, stop_event=stop),
        stop_after_one_pass(),
    )


class _Processor:
    """Callable test double. Records every (failure_id, retry_count_at_call)
    and returns a configurable success bool.
    """

    def __init__(self, *, success: bool = True) -> None:
        self.success = success
        self.calls: list[tuple] = []  # (failure_id, retry_count)

    async def __call__(self, row, _repo) -> bool:
        self.calls.append((row.failure_id, row.retry_count))
        return self.success


@pytest.mark.asyncio
async def test_self_heal_loop_processes_each_unfixed_failure():
    repo = FakeExtractionFailureRepo()
    ids = await _seed_failures(repo, 3)
    processor = _Processor(success=True)

    await _run_once(repo, processor)

    seen = {fid for (fid, _) in processor.calls}
    assert seen == set(ids)


@pytest.mark.asyncio
async def test_self_heal_loop_skips_already_triaged_failures():
    repo = FakeExtractionFailureRepo()
    ids = await _seed_failures(repo, 3)
    # Triage the middle one manually before the loop starts.
    await repo.mark_triaged(ids[1], triaged_by="dev", notes="manual")
    processor = _Processor(success=True)

    await _run_once(repo, processor)

    seen = {fid for (fid, _) in processor.calls}
    assert ids[1] not in seen
    assert seen == {ids[0], ids[2]}


@pytest.mark.asyncio
async def test_self_heal_loop_increments_retry_count_on_each_pass():
    repo = FakeExtractionFailureRepo()
    [fid] = await _seed_failures(repo, 1)
    # Processor returns False so the row stays un-triaged across passes.
    processor = _Processor(success=False)

    # Two manual passes.
    stop = asyncio.Event()

    async def stop_after_two_passes():
        # Wait until 2 calls have landed.
        for _ in range(100):
            if len(processor.calls) >= 2:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)
        stop.set()

    await asyncio.gather(
        run_self_heal_loop(
            repo, processor, interval_seconds=0.05, stop_event=stop, max_retries=99
        ),
        stop_after_two_passes(),
    )

    row = await repo.get(fid)
    assert row is not None
    assert row.retry_count >= 2


@pytest.mark.asyncio
async def test_self_heal_loop_marks_triaged_on_successful_reprompt():
    repo = FakeExtractionFailureRepo()
    [fid] = await _seed_failures(repo, 1)
    processor = _Processor(success=True)

    await _run_once(repo, processor)

    row = await repo.get(fid)
    assert row is not None
    assert row.triaged_at is not None
    assert row.triaged_by == "self-heal"
    assert row.triage_notes == "auto-resolved"


@pytest.mark.asyncio
async def test_self_heal_loop_caps_retries_at_3():
    """After 3 attempts without success, the row should be marked
    triaged with ``MAX_RETRIES`` notes so the worker stops looping on
    it. Otherwise we'd burn tokens forever on a row Claude can't fix.
    """
    repo = FakeExtractionFailureRepo()
    [fid] = await _seed_failures(repo, 1)
    # Pre-set retry count to MAX_RETRIES — the next pass should give up.
    await repo.increment_retry(fid)
    await repo.increment_retry(fid)
    await repo.increment_retry(fid)  # retry_count = 3 now
    processor = _Processor(success=False)

    stop = asyncio.Event()

    async def stop_after_one_pass():
        for _ in range(100):
            row = await repo.get(fid)
            if row is not None and row.triaged_at is not None:
                break
            await asyncio.sleep(0.01)
        stop.set()

    await asyncio.gather(
        run_self_heal_loop(repo, processor, interval_seconds=0.05, stop_event=stop),
        stop_after_one_pass(),
    )

    row = await repo.get(fid)
    assert row is not None
    assert row.triaged_at is not None
    assert row.triage_notes == "MAX_RETRIES"
    # Processor should NOT have been invoked — we gave up before reprompting.
    assert processor.calls == []


@pytest.mark.asyncio
async def test_self_heal_loop_swallows_processor_exceptions():
    """One bad row mustn't poison the whole batch. An exception in the
    processor is logged + swallowed; the row stays un-triaged (will be
    retried) and other rows in the batch still process.
    """
    repo = FakeExtractionFailureRepo()
    ids = await _seed_failures(repo, 3)

    boom_id = ids[1]
    successes: list = []

    async def processor(row, _repo) -> bool:
        if row.failure_id == boom_id:
            raise RuntimeError("kaboom")
        successes.append(row.failure_id)
        return True

    stop = asyncio.Event()

    async def stop_after_two_successes():
        for _ in range(200):
            if len(successes) >= 2:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)
        stop.set()

    await asyncio.gather(
        run_self_heal_loop(repo, processor, interval_seconds=0.05, stop_event=stop),
        stop_after_two_successes(),
    )

    # Other two succeeded and were triaged.
    assert set(successes) == {ids[0], ids[2]}
    # The kaboom row's retry was bumped but it's not triaged.
    boom_row = await repo.get(boom_id)
    assert boom_row is not None
    assert boom_row.triaged_at is None
    assert boom_row.retry_count >= 1
