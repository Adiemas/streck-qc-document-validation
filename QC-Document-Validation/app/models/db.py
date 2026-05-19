"""SQLAlchemy 2.0 async ORM tables + thin repo classes.

Mirrors the DDL in `migrations/0001_initial.sql` and
`docs/04_DATA_MODELS_AND_SCHEMAS.md` §5.

Repos here are intentionally minimal — just enough surface for the
extraction pipeline (P4) to persist a job end-to-end. Session factory
construction is wired in P5 (app.config + app.main).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.models.extraction import FieldResult


# ============================================================
# Declarative base
# ============================================================


class Base(DeclarativeBase):
    """Base class for all ORM-mapped tables."""


# ============================================================
# Tables
# ============================================================


class VerificationJobRow(Base):
    """One row per upload pair. See migrations/0001_initial.sql."""

    __tablename__ = "verification_jobs"

    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(128), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lot_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_blob_url: Mapped[str] = mapped_column(Text, nullable=False)
    coc_blob_url: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ExtractionRunRow(Base):
    """Raw Claude response and usage metadata, one row per extraction call."""

    __tablename__ = "extraction_runs"

    run_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
    )
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_response: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    parsed_response: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )


class ExtractedFieldRow(Base):
    """Flattened per-(job, document, field) extraction record."""

    __tablename__ = "extracted_fields"

    field_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    field_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_value_seen: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False)
    citation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)


class FieldResultRow(Base):
    """Per-field PASS/FAIL outcome from the validation engine."""

    __tablename__ = "field_results"

    result_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    comparison_type: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    low_confidence_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )


class DiscrepancyRow(Base):
    """Failed-field record with reviewer context."""

    __tablename__ = "discrepancies"

    discrepancy_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    po_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    coc_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    po_raw_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    coc_raw_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    comparison_type: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    po_citation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    coc_citation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    low_confidence_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    resolution_action: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )


class AuditLogRow(Base):
    """Append-only event stream."""

    __tablename__ = "audit_log"

    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id", ondelete="SET NULL"),
        nullable=True,
    )
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )


class ExtractionFailureRow(Base):
    """Quarantine table for schema-violation cases."""

    __tablename__ = "extraction_failures"

    failure_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("verification_jobs.job_id"),
        nullable=True,
    )
    raw_response: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    schema_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    triaged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    triaged_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    triage_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )


# ============================================================
# Minimal repository classes
# ============================================================
#
# Each repo takes an AsyncSession in its constructor. Higher-level code
# (services) is responsible for transaction boundaries.
#
# Surface intentionally narrow — expand in later phases as needed.


class JobRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def create(
        self,
        job_id: UUID,
        submitted_by: str,
        po_blob_url: str,
        coc_blob_url: str,
    ) -> None:
        row = VerificationJobRow(
            job_id=job_id,
            status="PENDING",
            submitted_by=submitted_by,
            po_blob_url=po_blob_url,
            coc_blob_url=coc_blob_url,
        )
        self._s.add(row)
        await self._s.flush()

    async def get(self, job_id: UUID) -> Optional[VerificationJobRow]:
        return await self._s.get(VerificationJobRow, job_id)

    async def update_status(self, job_id: UUID, status: str) -> None:
        row = await self.get(job_id)
        if row is not None:
            row.status = status
            await self._s.flush()

    async def set_completed(self, job_id: UUID) -> None:
        row = await self.get(job_id)
        if row is not None:
            row.completed_at = datetime.now(timezone.utc)
            await self._s.flush()

    async def increment_retry(self, job_id: UUID) -> int:
        """Bump ``retry_count`` and return the new value.

        Called by ``ExtractionService.process_job`` (P2.D.3) on each
        transient Anthropic failure. The orchestrator uses the returned
        value to decide whether to keep retrying (re-raise → worker
        requeue) or to DLQ the job by transitioning it to
        ``FAILED_PERMANENTLY``.

        Distinct from ``ExtractionFailureRepo.increment_retry`` which
        operates on the ``extraction_failures`` quarantine table —
        different table, different counter, different purpose.

        Returns ``0`` if the job row is missing (defensive — caller can
        treat that as "no retries observed").
        """
        row = await self.get(job_id)
        if row is None:
            return 0
        row.retry_count = (row.retry_count or 0) + 1
        await self._s.flush()
        return row.retry_count

    async def update_denormalized(
        self,
        job_id: UUID,
        lot_number: Optional[str],
        po_number: Optional[str],
    ) -> None:
        """Backfill the denormalized ``lot_number`` and ``po_number`` columns.

        Called by ``ExtractionService`` after extraction completes so the
        review queue can list jobs by lot without a deep JSONB query. Either
        value may be ``None`` — pass through.
        """
        row = await self.get(job_id)
        if row is not None:
            row.lot_number = lot_number
            row.po_number = po_number
            await self._s.flush()

    async def list(
        self,
        *,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[VerificationJobRow]:
        """Filtered + paginated job listing for the review queue (P2.E.2).

        When ``status`` is provided, narrows to that single status; otherwise
        all jobs. Newest jobs first (``submitted_at`` DESC), with ``job_id``
        as the deterministic tiebreak when timestamps collide (synthetic
        fixtures often share submission times).

        ``limit`` is clamped to ``[1, 500]`` defensively — paginated UIs
        should never need a single page larger than this, and a runaway
        request shouldn't be able to sweep the whole table.
        """
        bounded_limit = max(1, min(limit, 500))
        bounded_offset = max(0, offset)

        stmt = select(VerificationJobRow)
        if status is not None:
            stmt = stmt.where(VerificationJobRow.status == status)
        stmt = (
            stmt.order_by(
                VerificationJobRow.submitted_at.desc(),
                VerificationJobRow.job_id,
            )
            .offset(bounded_offset)
            .limit(bounded_limit)
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())


class ExtractionRunRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def insert(
        self,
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
        row = ExtractionRunRow(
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
        self._s.add(row)
        await self._s.flush()
        return row.run_id

    async def get_for_job(self, job_id: UUID) -> Optional[ExtractionRunRow]:
        """The latest extraction run for ``job_id`` (newest first), or None.

        Used by the debug-trace and replay endpoints (P2.E.5 / P2.E.6) +
        the CLI ``replay`` and ``highlight`` commands (P2.F.3 / P2.F.4).
        A job may have multiple runs from manual retries; the most recent
        is the canonical answer. ``run_id`` is the deterministic tiebreak
        when two rows share a creation timestamp.
        """
        stmt = (
            select(ExtractionRunRow)
            .where(ExtractionRunRow.job_id == job_id)
            .order_by(ExtractionRunRow.created_at.desc(), ExtractionRunRow.run_id.desc())
            .limit(1)
        )
        result = await self._s.execute(stmt)
        return result.scalar_one_or_none()


class FieldResultRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def insert_many(self, job_id: UUID, results: list[FieldResult]) -> None:
        for r in results:
            self._s.add(
                FieldResultRow(
                    job_id=job_id,
                    field_name=r.field_name,
                    status=r.status.value,
                    comparison_type=r.comparison_type.value,
                    explanation=r.explanation,
                    low_confidence_flag=r.low_confidence_flag,
                )
            )
        await self._s.flush()

    async def list(self, job_id: UUID) -> list[FieldResultRow]:
        """All per-field results for a job, ordered deterministically by field name."""
        stmt = (
            select(FieldResultRow)
            .where(FieldResultRow.job_id == job_id)
            .order_by(FieldResultRow.field_name)
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())


class AuditRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def insert(
        self,
        job_id: Optional[UUID],
        actor: str,
        action: str,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        self._s.add(
            AuditLogRow(
                job_id=job_id,
                actor=actor,
                action=action,
                payload=payload or {},
            )
        )
        await self._s.flush()

    async def list(self, job_id: UUID) -> list[AuditLogRow]:
        """All audit events for a job, ordered by ``occurred_at`` ascending.

        ``audit_id`` is the deterministic tiebreak for events sharing a
        timestamp (the column is a serial bigint so insertion order is
        preserved within a wall-clock tick).
        """
        stmt = (
            select(AuditLogRow)
            .where(AuditLogRow.job_id == job_id)
            .order_by(AuditLogRow.occurred_at, AuditLogRow.audit_id)
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())


class DiscrepancyRepo:
    """Persisted failed-field records with reviewer resolution state.

    A Discrepancy is created for every FieldResult with status==FAIL
    (P2.D.2). The reviewer UI patches one via PATCH /api/field_results/{id}
    (P2.E.3) — that endpoint receives a *result_id*, so we look up the
    Discrepancy via the (job_id, field_name) join in
    ``get_by_field_result``.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._s = session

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
        row = DiscrepancyRow(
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
        self._s.add(row)
        await self._s.flush()
        return row.discrepancy_id

    async def get(self, discrepancy_id: UUID) -> Optional[DiscrepancyRow]:
        return await self._s.get(DiscrepancyRow, discrepancy_id)

    async def get_by_field_result(self, result_id: UUID) -> Optional[DiscrepancyRow]:
        """Resolve a Discrepancy from a field_result row id.

        The PATCH /api/field_results/{result_id} endpoint receives the
        FieldResultRow PK; the matching Discrepancy shares (job_id, field_name)
        but has its own PK. Joins on those two columns and returns the latest
        row (there's normally one per failed field, but be defensive).
        """
        stmt = (
            select(DiscrepancyRow)
            .join(
                FieldResultRow,
                (FieldResultRow.job_id == DiscrepancyRow.job_id)
                & (FieldResultRow.field_name == DiscrepancyRow.field_name),
            )
            .where(FieldResultRow.result_id == result_id)
            .order_by(DiscrepancyRow.created_at.desc())
            .limit(1)
        )
        result = await self._s.execute(stmt)
        return result.scalar_one_or_none()

    async def set_resolution(
        self,
        discrepancy_id: UUID,
        *,
        action: str,
        notes: str,
        resolved_by: str,
    ) -> None:
        row = await self.get(discrepancy_id)
        if row is None:
            return
        row.status = "RESOLVED"
        row.resolution_action = action
        row.resolution_notes = notes
        row.resolved_by = resolved_by
        row.resolved_at = datetime.now(timezone.utc)
        await self._s.flush()

    async def list_open(self, job_id: UUID) -> list[DiscrepancyRow]:
        stmt = (
            select(DiscrepancyRow)
            .where(
                DiscrepancyRow.job_id == job_id,
                DiscrepancyRow.status == "OPEN",
            )
            .order_by(DiscrepancyRow.field_name)
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())


class ExtractionFailureRepo:
    """Quarantine repo: captures Claude responses that failed Pydantic
    schema validation so the worker doesn't crash (P3.B.1) and so the
    self-heal worker (P3.B.2) can reprompt with the validator's error
    message attached.

    A failure row holds the raw response Claude returned, the
    ``schema_version`` Pydantic was trying to validate against, and the
    ``error_message`` from the ``ValidationError``. ``retry_count`` is
    bumped on each self-heal pass; ``triaged_at`` / ``triaged_by`` /
    ``triage_notes`` flip when the failure is resolved (either by a
    successful reprompt or by a dev marking it triaged manually).

    A failure may be unattached to a job (``job_id`` is nullable) — e.g.
    a CLI ``streck-qc extract`` invocation that bypasses the queue —
    so all repo methods are job-agnostic.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def create(
        self,
        *,
        job_id: Optional[UUID],
        raw_response: dict[str, Any],
        schema_version: Optional[str],
        error_message: str,
    ) -> UUID:
        row = ExtractionFailureRow(
            job_id=job_id,
            raw_response=raw_response,
            schema_version=schema_version,
            error_message=error_message,
        )
        self._s.add(row)
        await self._s.flush()
        return row.failure_id

    async def get(self, failure_id: UUID) -> Optional[ExtractionFailureRow]:
        return await self._s.get(ExtractionFailureRow, failure_id)

    async def list_unfixed(self, limit: int = 50) -> list[ExtractionFailureRow]:
        """FIFO list of un-triaged failures, oldest first.

        Oldest first because the self-heal worker should chip away at
        the backlog deterministically — if 200 failures pile up while
        the worker is paused, we want to retry the earliest ones (most
        likely to inform a fix) before the newer ones.

        ``limit`` clamped to ``[1, 500]`` — same defensive bound as
        ``JobRepo.list``.
        """
        bounded_limit = max(1, min(limit, 500))
        stmt = (
            select(ExtractionFailureRow)
            .where(ExtractionFailureRow.triaged_at.is_(None))
            .order_by(
                ExtractionFailureRow.created_at,
                ExtractionFailureRow.failure_id,
            )
            .limit(bounded_limit)
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())

    async def increment_retry(self, failure_id: UUID) -> None:
        row = await self.get(failure_id)
        if row is not None:
            row.retry_count = (row.retry_count or 0) + 1
            await self._s.flush()

    async def mark_triaged(
        self,
        failure_id: UUID,
        *,
        triaged_by: str,
        notes: Optional[str] = None,
    ) -> None:
        row = await self.get(failure_id)
        if row is None:
            return
        row.triaged_at = datetime.now(timezone.utc)
        row.triaged_by = triaged_by
        row.triage_notes = notes
        await self._s.flush()
