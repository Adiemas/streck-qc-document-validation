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


class FakeJobRepo:
    def __init__(self) -> None:
        self.jobs: dict[UUID, _JobState] = {}
        self.status_transitions: list[tuple[UUID, str]] = []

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
        )

    async def get(self, job_id: UUID) -> Optional[_JobState]:
        return self.jobs.get(job_id)

    async def update_status(self, job_id: UUID, status: str) -> None:
        self.status_transitions.append((job_id, status))
        if job_id in self.jobs:
            self.jobs[job_id].status = status

    async def set_completed(self, job_id: UUID) -> None:
        if job_id in self.jobs:
            self.jobs[job_id].completed_at = datetime.now(timezone.utc)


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


class FakeFieldResultRepo:
    def __init__(self) -> None:
        self.inserts: list[tuple[UUID, list[FieldResult]]] = []

    async def insert_many(self, job_id: UUID, results: list[FieldResult]) -> None:
        self.inserts.append((job_id, list(results)))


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
