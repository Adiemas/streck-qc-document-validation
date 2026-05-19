"""In-memory fakes for the repository classes.

Conform to just the public surface the ExtractionService calls. Each fake
keeps a list of received calls or a dict of entities so tests can assert
on what was persisted.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from app.models.extraction import FieldResult


@dataclass
class _JobState:
    job_id: UUID
    status: str
    submitted_by: str
    po_blob_url: str
    coc_blob_url: str
    completed_at: Optional[datetime] = None
    lot_number: Optional[str] = None
    po_number: Optional[str] = None
    retry_count: int = 0
    # Monotonic insertion counter — used by ``FakeJobRepo.list`` to mimic
    # ``submitted_at DESC`` ordering without faking timestamps. Newer rows
    # get larger values.
    _insert_seq: int = 0


class FakeJobRepo:
    def __init__(self) -> None:
        self.jobs: dict[UUID, _JobState] = {}
        self.status_transitions: list[tuple[UUID, str]] = []
        self._next_seq: int = 0

    async def create(
        self,
        job_id: UUID,
        submitted_by: str,
        po_blob_url: str,
        coc_blob_url: str,
    ) -> None:
        self.jobs[job_id] = _JobState(
            job_id=job_id,
            status="PENDING",
            submitted_by=submitted_by,
            po_blob_url=po_blob_url,
            coc_blob_url=coc_blob_url,
            _insert_seq=self._next_seq,
        )
        self._next_seq += 1

    async def get(self, job_id: UUID) -> Optional[_JobState]:
        return self.jobs.get(job_id)

    async def update_status(self, job_id: UUID, status: str) -> None:
        self.status_transitions.append((job_id, status))
        if job_id in self.jobs:
            self.jobs[job_id].status = status

    async def set_completed(self, job_id: UUID) -> None:
        if job_id in self.jobs:
            self.jobs[job_id].completed_at = datetime.now(timezone.utc)

    async def update_denormalized(
        self,
        job_id: UUID,
        lot_number: Optional[str],
        po_number: Optional[str],
    ) -> None:
        if job_id in self.jobs:
            self.jobs[job_id].lot_number = lot_number
            self.jobs[job_id].po_number = po_number

    async def increment_retry(self, job_id: UUID) -> int:
        """In-memory mirror of ``JobRepo.increment_retry`` (P2.D.3)."""
        if job_id not in self.jobs:
            return 0
        self.jobs[job_id].retry_count += 1
        return self.jobs[job_id].retry_count

    async def list(
        self,
        *,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[_JobState]:
        """Newest-first paginated listing, optionally filtered by status.

        Mirrors ``JobRepo.list``: insertion order (``_insert_seq``) stands
        in for ``submitted_at``, with ``job_id`` as the deterministic
        tiebreak. ``limit`` clamped to ``[1, 500]`` to match the real repo.
        """
        bounded_limit = max(1, min(limit, 500))
        bounded_offset = max(0, offset)

        rows = list(self.jobs.values())
        if status is not None:
            rows = [r for r in rows if r.status == status]
        rows.sort(key=lambda r: (-r._insert_seq, r.job_id))
        return rows[bounded_offset : bounded_offset + bounded_limit]


@dataclass
class _RunRecord:
    run_id: UUID
    job_id: UUID
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    latency_ms: int
    raw_response: dict[str, Any]
    parsed_response: dict[str, Any]


class FakeExtractionRunRepo:
    def __init__(self) -> None:
        self.runs: list[_RunRecord] = []

    async def insert(
        self,
        *,
        job_id: UUID,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_read_tokens: int,
        cache_write_tokens: int,
        latency_ms: int,
        raw_response: dict[str, Any],
        parsed_response: dict[str, Any],
    ) -> UUID:
        run_id = uuid4()
        self.runs.append(
            _RunRecord(
                run_id=run_id,
                job_id=job_id,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                cache_write_tokens=cache_write_tokens,
                latency_ms=latency_ms,
                raw_response=raw_response,
                parsed_response=parsed_response,
            )
        )
        return run_id

    async def get_for_job(self, job_id: UUID) -> Optional[_RunRecord]:
        """Latest run for ``job_id`` (last-inserted wins) or None.

        Insertion order in the fake's list ≈ ``created_at`` order in the
        real repo, so iterating in reverse gives the newest match.
        """
        for record in reversed(self.runs):
            if record.job_id == job_id:
                return record
        return None


class FakeFieldResultRepo:
    def __init__(self) -> None:
        self.inserts: list[tuple[UUID, list[FieldResult]]] = []

    async def insert_many(self, job_id: UUID, results: list[FieldResult]) -> None:
        self.inserts.append((job_id, list(results)))

    async def list(self, job_id: UUID) -> list[FieldResult]:
        """All FieldResults persisted for a job, ordered by field_name.

        Returns the original Pydantic ``FieldResult`` objects (not ORM rows);
        consumers should access fields via attribute regardless of the
        underlying repo type.
        """
        flat: list[FieldResult] = []
        for jid, results in self.inserts:
            if jid == job_id:
                flat.extend(results)
        return sorted(flat, key=lambda r: r.field_name)


@dataclass
class _DiscrepancyState:
    discrepancy_id: UUID
    job_id: UUID
    field_name: str
    po_value: Optional[str]
    coc_value: Optional[str]
    po_raw_value: Optional[str] = None
    coc_raw_value: Optional[str] = None
    comparison_type: str = "exact"
    explanation: str = ""
    po_citation: Optional[dict[str, Any]] = None
    coc_citation: Optional[dict[str, Any]] = None
    low_confidence_flag: bool = False
    status: str = "OPEN"
    resolution_action: Optional[str] = None
    resolution_notes: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None


class FakeDiscrepancyRepo:
    """In-memory fake for `DiscrepancyRepo`.

    Captures both the linkage by `result_id` (for `get_by_field_result`)
    and by `discrepancy_id` (for `get` / `set_resolution`). Tests register
    a `result_id → (job_id, field_name)` mapping via `bind_field_result`
    so the join lookup works without a real session.
    """

    def __init__(self) -> None:
        self.discrepancies: dict[UUID, _DiscrepancyState] = {}
        # result_id -> (job_id, field_name) — populated by tests / orchestrator.
        self._result_links: dict[UUID, tuple[UUID, str]] = {}

    def bind_field_result(self, result_id: UUID, job_id: UUID, field_name: str) -> None:
        """Register a FieldResultRow.result_id linkage so the join lookup works."""
        self._result_links[result_id] = (job_id, field_name)

    async def create(
        self,
        *,
        job_id: UUID,
        field_name: str,
        po_value: Optional[str],
        coc_value: Optional[str],
        po_raw_value: Optional[str],
        coc_raw_value: Optional[str],
        comparison_type: str,
        explanation: str,
        po_citation: Optional[dict[str, Any]] = None,
        coc_citation: Optional[dict[str, Any]] = None,
        low_confidence_flag: bool = False,
    ) -> UUID:
        did = uuid4()
        self.discrepancies[did] = _DiscrepancyState(
            discrepancy_id=did,
            job_id=job_id,
            field_name=field_name,
            po_value=po_value,
            coc_value=coc_value,
            po_raw_value=po_raw_value,
            coc_raw_value=coc_raw_value,
            comparison_type=comparison_type,
            explanation=explanation,
            po_citation=po_citation,
            coc_citation=coc_citation,
            low_confidence_flag=low_confidence_flag,
        )
        return did

    async def get(self, discrepancy_id: UUID) -> Optional[_DiscrepancyState]:
        return self.discrepancies.get(discrepancy_id)

    async def get_by_field_result(self, result_id: UUID) -> Optional[_DiscrepancyState]:
        link = self._result_links.get(result_id)
        if link is None:
            return None
        job_id, field_name = link
        # Return the most recent OPEN-or-otherwise discrepancy matching (job, field).
        matches = [
            d
            for d in self.discrepancies.values()
            if d.job_id == job_id and d.field_name == field_name
        ]
        return matches[-1] if matches else None

    async def set_resolution(
        self,
        discrepancy_id: UUID,
        *,
        action: str,
        notes: str,
        resolved_by: str,
    ) -> None:
        d = self.discrepancies.get(discrepancy_id)
        if d is None:
            return
        d.status = "RESOLVED"
        d.resolution_action = action
        d.resolution_notes = notes
        d.resolved_by = resolved_by
        d.resolved_at = datetime.now(timezone.utc)

    async def list_open(self, job_id: UUID) -> list[_DiscrepancyState]:
        return sorted(
            (d for d in self.discrepancies.values() if d.job_id == job_id and d.status == "OPEN"),
            key=lambda d: d.field_name,
        )


@dataclass
class _FailureState:
    failure_id: UUID
    job_id: Optional[UUID]
    raw_response: dict[str, Any]
    schema_version: Optional[str]
    error_message: str
    retry_count: int = 0
    triaged_at: Optional[datetime] = None
    triaged_by: Optional[str] = None
    triage_notes: Optional[str] = None
    # Monotonic insertion counter — used by ``list_unfixed`` to mimic
    # ``created_at ASC`` ordering without faking timestamps. Oldest rows
    # get smaller values.
    _insert_seq: int = 0


class FakeExtractionFailureRepo:
    """In-memory fake for ``ExtractionFailureRepo``.

    Mirrors the public surface: ``create``, ``get``, ``list_unfixed``,
    ``increment_retry``, ``mark_triaged``. ``list_unfixed`` returns
    oldest first (FIFO) and excludes any row whose ``triaged_at`` is set,
    matching the real repo.
    """

    def __init__(self) -> None:
        self.failures: dict[UUID, _FailureState] = {}
        self._next_seq: int = 0

    async def create(
        self,
        *,
        job_id: Optional[UUID],
        raw_response: dict[str, Any],
        schema_version: Optional[str],
        error_message: str,
    ) -> UUID:
        fid = uuid4()
        self.failures[fid] = _FailureState(
            failure_id=fid,
            job_id=job_id,
            raw_response=raw_response,
            schema_version=schema_version,
            error_message=error_message,
            _insert_seq=self._next_seq,
        )
        self._next_seq += 1
        return fid

    async def get(self, failure_id: UUID) -> Optional[_FailureState]:
        return self.failures.get(failure_id)

    async def list_unfixed(self, limit: int = 50) -> list[_FailureState]:
        bounded_limit = max(1, min(limit, 500))
        rows = [f for f in self.failures.values() if f.triaged_at is None]
        rows.sort(key=lambda r: (r._insert_seq, r.failure_id))
        return rows[:bounded_limit]

    async def increment_retry(self, failure_id: UUID) -> None:
        row = self.failures.get(failure_id)
        if row is not None:
            row.retry_count += 1

    async def mark_triaged(
        self,
        failure_id: UUID,
        *,
        triaged_by: str,
        notes: Optional[str] = None,
    ) -> None:
        row = self.failures.get(failure_id)
        if row is None:
            return
        row.triaged_at = datetime.now(timezone.utc)
        row.triaged_by = triaged_by
        row.triage_notes = notes


class FakeAuditRepo:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def insert(
        self,
        *,
        job_id: Optional[UUID],
        actor: str,
        action: str,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        self.events.append(
            {
                "job_id": job_id,
                "actor": actor,
                "action": action,
                "payload": payload or {},
            }
        )

    async def list(self, job_id: UUID) -> list[dict[str, Any]]:
        """Events for one job, in insertion order (≈ time order for the fake).

        Mirrors ``AuditRepo.list`` — callers iterate the returned objects
        via attribute/key access. The fake returns dicts (consistent with
        ``insert``); the real repo returns ORM rows. Both are duck-typed
        on ``actor``, ``action``, ``payload``, ``job_id``.
        """
        return [e for e in self.events if e["job_id"] == job_id]
