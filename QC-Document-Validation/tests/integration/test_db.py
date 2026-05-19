"""Repo round-trip integration tests against ephemeral Postgres (P2.A.8).

Boots a throwaway Postgres via `testcontainers[postgres]`, applies the ORM
schema, and exercises every public method on every repo against a real
asyncpg session. Skips cleanly if Docker isn't available or
`testcontainers[postgres]` isn't installed (the latter is the default until
`pip install -e ".[dev]"` after the dep lands in pyproject).

Run with:  `make test-integration`  or  `pytest tests/integration -v`

Acceptance for P2.A.8: a full job persists end-to-end after `alembic
upgrade head` (or, here, `Base.metadata.create_all`), round-tripping
through every repo class.
"""
from __future__ import annotations

from uuid import uuid4

import pytest

# Three importorskips so this module is a no-op until both Docker and the
# testcontainers[postgres] extra are present. `make test` excludes
# integration anyway; this just keeps direct `pytest tests/` runs green.
pytest.importorskip("docker")
pytest.importorskip("testcontainers.postgres")
pytest.importorskip("asyncpg")

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from testcontainers.postgres import PostgresContainer  # noqa: E402

from app.models.db import (  # noqa: E402
    AuditRepo,
    Base,
    DiscrepancyRepo,
    ExtractionRunRepo,
    FieldResultRepo,
    JobRepo,
)
from app.models.enums import ComparisonType, FieldStatus  # noqa: E402
from app.models.extraction import FieldResult  # noqa: E402

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def pg_container():
    """One Postgres for the whole module (~3-5s startup)."""
    try:
        container = PostgresContainer("postgres:16")
        container.start()
    except Exception as exc:  # docker daemon down, no socket, etc.
        pytest.skip(f"Docker not available for Postgres container: {exc}")
    try:
        yield container
    finally:
        try:
            container.stop()
        except Exception:
            pass


@pytest.fixture(scope="module")
def async_dsn(pg_container) -> str:
    """testcontainers returns a sync DSN (psycopg2). Rewrite for asyncpg."""
    raw = pg_container.get_connection_url()
    # postgresql+psycopg2://user:pw@host:port/db -> postgresql+asyncpg://...
    return raw.replace("postgresql+psycopg2", "postgresql+asyncpg").replace(
        "postgresql://", "postgresql+asyncpg://"
    )


@pytest.fixture(scope="module")
async def engine(async_dsn: str):
    engine = create_async_engine(async_dsn, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def session(engine):
    """Fresh AsyncSession per test, rolled back on exit."""
    sm = async_sessionmaker(engine, expire_on_commit=False)
    async with sm() as s:
        yield s
        await s.rollback()


# ---------------------------------------------------------------------------
# JobRepo
# ---------------------------------------------------------------------------


class TestJobRepo:
    async def test_create_then_get_round_trips(self, session) -> None:
        repo = JobRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc@streck.local",
            po_blob_url="http://blob/po.pdf",
            coc_blob_url="http://blob/coc.pdf",
        )
        row = await repo.get(job_id)
        assert row is not None
        assert row.status == "PENDING"
        assert row.submitted_by == "qc@streck.local"

    async def test_update_status_transitions(self, session) -> None:
        repo = JobRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="http://blob/po.pdf",
            coc_blob_url="http://blob/coc.pdf",
        )
        await repo.update_status(job_id, "EXTRACTING")
        row = await repo.get(job_id)
        assert row.status == "EXTRACTING"

    async def test_update_denormalized_backfills_lot_and_po(self, session) -> None:
        """P2.D.1: after extraction, lot_number + po_number land on the job row."""
        repo = JobRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="http://blob/po.pdf",
            coc_blob_url="http://blob/coc.pdf",
        )
        # If `update_denormalized` hasn't landed yet, this is the test that
        # tells us.
        assert hasattr(repo, "update_denormalized"), (
            "JobRepo.update_denormalized missing — P2.D.1 not yet landed"
        )
        await repo.update_denormalized(job_id, lot_number="L0001", po_number="PO-9")
        row = await repo.get(job_id)
        assert row.lot_number == "L0001"
        assert row.po_number == "PO-9"


# ---------------------------------------------------------------------------
# FieldResultRepo
# ---------------------------------------------------------------------------


class TestFieldResultRepo:
    async def test_insert_many_then_list_returns_ordered(self, session) -> None:
        repo = JobRepo(session)
        fr_repo = FieldResultRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="b",
            coc_blob_url="b",
        )

        results = [
            FieldResult(
                field_name="product_code",
                status=FieldStatus.PASS,
                comparison_type=ComparisonType.EXACT,
                explanation="...",
            ),
            FieldResult(
                field_name="expiration_date",
                status=FieldStatus.FAIL,
                comparison_type=ComparisonType.DATE,
                explanation="dates differ",
            ),
            FieldResult(
                field_name="lot_number",
                status=FieldStatus.PASS,
                comparison_type=ComparisonType.EXACT,
                explanation="...",
            ),
        ]
        await fr_repo.insert_many(job_id, results)

        out = await fr_repo.list(job_id)
        assert [r.field_name for r in out] == [
            "expiration_date",
            "lot_number",
            "product_code",
        ]
        # Status is persisted as a VARCHAR — comes back as a string, not enum.
        assert out[0].status == "FAIL"
        assert out[1].status == "PASS"


# ---------------------------------------------------------------------------
# DiscrepancyRepo
# ---------------------------------------------------------------------------


class TestDiscrepancyRepo:
    async def _seed_job(self, session) -> "tuple":
        repo = JobRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="b",
            coc_blob_url="b",
        )
        return repo, job_id

    async def test_create_and_get_round_trip(self, session) -> None:
        _, job_id = await self._seed_job(session)
        disc_repo = DiscrepancyRepo(session)
        did = await disc_repo.create(
            job_id=job_id,
            field_name="lot_number",
            po_value="L0001",
            coc_value="L0002",
            po_raw_value="L0001",
            coc_raw_value="L0002",
            comparison_type="exact",
            explanation="mismatch",
        )
        row = await disc_repo.get(did)
        assert row is not None
        assert row.field_name == "lot_number"
        assert row.status == "OPEN"

    async def test_get_by_field_result_via_join(self, session) -> None:
        _, job_id = await self._seed_job(session)
        fr_repo = FieldResultRepo(session)
        disc_repo = DiscrepancyRepo(session)

        # Insert a field_result so the join has something to find.
        await fr_repo.insert_many(
            job_id,
            [
                FieldResult(
                    field_name="lot_number",
                    status=FieldStatus.FAIL,
                    comparison_type=ComparisonType.EXACT,
                    explanation="mismatch",
                )
            ],
        )
        # Get the result_id back so we can look up by it.
        rows = await fr_repo.list(job_id)
        result_id = rows[0].result_id

        await disc_repo.create(
            job_id=job_id,
            field_name="lot_number",
            po_value="L0001",
            coc_value="L0002",
            po_raw_value="L0001",
            coc_raw_value="L0002",
            comparison_type="exact",
            explanation="mismatch",
        )

        found = await disc_repo.get_by_field_result(result_id)
        assert found is not None
        assert found.field_name == "lot_number"
        assert found.job_id == job_id

    async def test_set_resolution_transitions_status(self, session) -> None:
        _, job_id = await self._seed_job(session)
        disc_repo = DiscrepancyRepo(session)
        did = await disc_repo.create(
            job_id=job_id,
            field_name="lot_number",
            po_value="L1",
            coc_value="L2",
            po_raw_value="L1",
            coc_raw_value="L2",
            comparison_type="exact",
            explanation="x",
        )
        await disc_repo.set_resolution(
            did, action="COC_INCORRECT", notes="reissue", resolved_by="qc"
        )
        row = await disc_repo.get(did)
        assert row.status == "RESOLVED"
        assert row.resolution_action == "COC_INCORRECT"
        assert row.resolved_by == "qc"
        assert row.resolved_at is not None

    async def test_list_open_excludes_resolved(self, session) -> None:
        _, job_id = await self._seed_job(session)
        disc_repo = DiscrepancyRepo(session)
        for name in ("lot_number", "expiration_date"):
            await disc_repo.create(
                job_id=job_id,
                field_name=name,
                po_value="x",
                coc_value="y",
                po_raw_value="x",
                coc_raw_value="y",
                comparison_type="exact",
                explanation="x",
            )
        # Resolve one of them.
        all_open = await disc_repo.list_open(job_id)
        assert len(all_open) == 2
        await disc_repo.set_resolution(
            all_open[0].discrepancy_id,
            action="FALSE_POSITIVE",
            notes="...",
            resolved_by="qc",
        )
        remaining = await disc_repo.list_open(job_id)
        assert len(remaining) == 1


# ---------------------------------------------------------------------------
# AuditRepo
# ---------------------------------------------------------------------------


class TestAuditRepo:
    async def test_insert_persists_event(self, session) -> None:
        repo = JobRepo(session)
        audit = AuditRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="b",
            coc_blob_url="b",
        )
        await audit.insert(
            job_id=job_id,
            actor="system",
            action="EXTRACTION_STARTED",
            payload={"foo": "bar"},
        )
        # Round-trip sanity: nothing raises, and a subsequent insert works.
        await audit.insert(
            job_id=job_id, actor="qc", action="OVERRIDE_FALSE_POSITIVE", payload=None
        )


# ---------------------------------------------------------------------------
# ExtractionRunRepo
# ---------------------------------------------------------------------------


class TestExtractionRunRepo:
    async def test_insert_returns_run_id(self, session) -> None:
        repo = JobRepo(session)
        run_repo = ExtractionRunRepo(session)
        job_id = uuid4()
        await repo.create(
            job_id=job_id,
            submitted_by="qc",
            po_blob_url="b",
            coc_blob_url="b",
        )
        run_id = await run_repo.insert(
            job_id=job_id,
            model="claude-sonnet-4-5",
            input_tokens=100,
            output_tokens=50,
            cache_read_tokens=0,
            cache_write_tokens=0,
            latency_ms=1234,
            raw_response={"hello": "world"},
            parsed_response={"hello": "world"},
        )
        assert run_id is not None
