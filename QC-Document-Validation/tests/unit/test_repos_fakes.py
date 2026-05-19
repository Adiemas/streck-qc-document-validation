"""Parity tests for the fake repos in ``tests/fakes/repos.py``.

These pin the **public contract** that production code relies on; the fakes
substitute for the real SQLAlchemy repos via ``dependency_overrides`` in
router tests. Mismatches here surface as runtime KeyErrors / AttributeErrors
in routers, so the cheaper-than-Postgres unit test is worth it.

Real-engine round-trips live in ``tests/integration/test_db.py`` (P2.A.8).
"""
from __future__ import annotations

from uuid import UUID, uuid4

from app.models.enums import ComparisonType, FieldStatus
from app.models.extraction import FieldResult
from tests.fakes.repos import (
    FakeAuditRepo,
    FakeDiscrepancyRepo,
    FakeExtractionFailureRepo,
    FakeExtractionRunRepo,
    FakeFieldResultRepo,
    FakeJobRepo,
)


def _fr(name: str, status: FieldStatus = FieldStatus.PASS) -> FieldResult:
    return FieldResult(
        field_name=name,
        status=status,
        comparison_type=ComparisonType.EXACT,
        explanation="...",
        low_confidence_flag=False,
    )


class TestFakeFieldResultRepoList:
    async def test_list_returns_results_for_job(self) -> None:
        repo = FakeFieldResultRepo()
        job = uuid4()
        await repo.insert_many(job, [_fr("lot_number"), _fr("product_code")])

        out = await repo.list(job)

        assert [r.field_name for r in out] == ["lot_number", "product_code"]

    async def test_list_is_ordered_by_field_name(self) -> None:
        repo = FakeFieldResultRepo()
        job = uuid4()
        await repo.insert_many(
            job,
            [_fr("product_code"), _fr("expiration_date"), _fr("lot_number")],
        )

        out = await repo.list(job)

        assert [r.field_name for r in out] == [
            "expiration_date",
            "lot_number",
            "product_code",
        ]

    async def test_list_scopes_to_requested_job(self) -> None:
        repo = FakeFieldResultRepo()
        a, b = uuid4(), uuid4()
        await repo.insert_many(a, [_fr("lot_number")])
        await repo.insert_many(b, [_fr("product_code")])

        out_a = await repo.list(a)
        out_b = await repo.list(b)

        assert [r.field_name for r in out_a] == ["lot_number"]
        assert [r.field_name for r in out_b] == ["product_code"]

    async def test_list_empty_for_unknown_job(self) -> None:
        repo = FakeFieldResultRepo()
        out = await repo.list(uuid4())
        assert out == []


def _discrepancy_kwargs(**overrides):
    base = dict(
        job_id=uuid4(),
        field_name="lot_number",
        po_value="L0001",
        coc_value="L0002",
        po_raw_value="L0001",
        coc_raw_value="L0002",
        comparison_type="exact",
        explanation="lot_number mismatch",
    )
    base.update(overrides)
    return base


class TestFakeDiscrepancyRepo:
    async def test_create_and_get_round_trips(self) -> None:
        repo = FakeDiscrepancyRepo()
        did = await repo.create(**_discrepancy_kwargs())
        row = await repo.get(did)
        assert row is not None
        assert row.field_name == "lot_number"
        assert row.po_value == "L0001"
        assert row.coc_value == "L0002"
        assert row.status == "OPEN"

    async def test_get_by_field_result_resolves_via_bound_link(self) -> None:
        repo = FakeDiscrepancyRepo()
        job = uuid4()
        result_id = uuid4()
        await repo.create(**_discrepancy_kwargs(job_id=job, field_name="lot_number"))
        repo.bind_field_result(result_id, job, "lot_number")

        row = await repo.get_by_field_result(result_id)
        assert row is not None
        assert row.field_name == "lot_number"
        assert row.job_id == job

    async def test_get_by_field_result_unknown_id_returns_none(self) -> None:
        repo = FakeDiscrepancyRepo()
        assert await repo.get_by_field_result(uuid4()) is None

    async def test_set_resolution_transitions_status_and_records_reviewer(self) -> None:
        repo = FakeDiscrepancyRepo()
        did = await repo.create(**_discrepancy_kwargs())
        await repo.set_resolution(
            did, action="COC_INCORRECT", notes="reissue", resolved_by="qc@streck.local"
        )
        row = await repo.get(did)
        assert row is not None
        assert row.status == "RESOLVED"
        assert row.resolution_action == "COC_INCORRECT"
        assert row.resolution_notes == "reissue"
        assert row.resolved_by == "qc@streck.local"
        assert row.resolved_at is not None

    async def test_list_open_excludes_resolved_and_scopes_to_job(self) -> None:
        repo = FakeDiscrepancyRepo()
        job_a, job_b = uuid4(), uuid4()
        await repo.create(**_discrepancy_kwargs(job_id=job_a, field_name="lot_number"))
        d2 = await repo.create(**_discrepancy_kwargs(job_id=job_a, field_name="expiration_date"))
        await repo.create(**_discrepancy_kwargs(job_id=job_b, field_name="lot_number"))
        await repo.set_resolution(
            d2, action="FALSE_POSITIVE", notes="...", resolved_by="qc@streck.local"
        )

        out = await repo.list_open(job_a)
        assert [d.field_name for d in out] == ["lot_number"]


class TestFakeAuditRepoList:
    async def test_list_returns_events_for_job_in_time_order(self) -> None:
        repo = FakeAuditRepo()
        job = uuid4()
        await repo.insert(job_id=job, actor="qc@streck", action="JOB_SUBMITTED")
        await repo.insert(job_id=job, actor="worker", action="EXTRACTION_STARTED")
        await repo.insert(job_id=job, actor="worker", action="EXTRACTION_COMPLETED")

        out = await repo.list(job)

        assert [e["action"] for e in out] == [
            "JOB_SUBMITTED",
            "EXTRACTION_STARTED",
            "EXTRACTION_COMPLETED",
        ]

    async def test_list_scopes_to_requested_job(self) -> None:
        repo = FakeAuditRepo()
        job_a, job_b = uuid4(), uuid4()
        await repo.insert(job_id=job_a, actor="qc", action="JOB_SUBMITTED")
        await repo.insert(job_id=job_b, actor="qc", action="JOB_SUBMITTED")
        await repo.insert(job_id=job_a, actor="worker", action="EXTRACTION_COMPLETED")

        out = await repo.list(job_a)

        assert [e["action"] for e in out] == ["JOB_SUBMITTED", "EXTRACTION_COMPLETED"]

    async def test_list_empty_for_unknown_job(self) -> None:
        repo = FakeAuditRepo()
        assert await repo.list(uuid4()) == []


def _run_kwargs(job_id, **overrides):
    base = dict(
        job_id=job_id,
        model="claude-sonnet-4-5",
        input_tokens=100,
        output_tokens=200,
        cache_read_tokens=0,
        cache_write_tokens=0,
        latency_ms=1500,
        raw_response={"content": []},
        parsed_response={"po": {}, "coc": {}},
    )
    base.update(overrides)
    return base


class TestFakeExtractionRunRepoGetForJob:
    async def test_get_for_job_returns_latest_run(self) -> None:
        repo = FakeExtractionRunRepo()
        job = uuid4()
        await repo.insert(**_run_kwargs(job, latency_ms=1000))
        await repo.insert(**_run_kwargs(job, latency_ms=2000))

        latest = await repo.get_for_job(job)

        assert latest is not None
        # Last-inserted run wins (newest by insertion order ≈ created_at).
        assert latest.latency_ms == 2000

    async def test_get_for_job_scopes_to_requested_job(self) -> None:
        repo = FakeExtractionRunRepo()
        job_a, job_b = uuid4(), uuid4()
        await repo.insert(**_run_kwargs(job_a, latency_ms=1000))
        await repo.insert(**_run_kwargs(job_b, latency_ms=9999))

        run_a = await repo.get_for_job(job_a)

        assert run_a is not None
        assert run_a.job_id == job_a
        assert run_a.latency_ms == 1000

    async def test_get_for_job_returns_none_for_unknown_job(self) -> None:
        repo = FakeExtractionRunRepo()
        assert await repo.get_for_job(uuid4()) is None


async def _seed_jobs(repo: FakeJobRepo, statuses: list[str]) -> list[UUID]:
    """Create N jobs in order; return the list of job_ids (oldest first)."""
    ids: list[UUID] = []
    for i, status in enumerate(statuses):
        jid = uuid4()
        await repo.create(
            job_id=jid,
            submitted_by="qc@streck",
            po_blob_url=f"https://blob/po_{i}.pdf",
            coc_blob_url=f"https://blob/coc_{i}.pdf",
        )
        if status != "PENDING":
            await repo.update_status(jid, status)
        ids.append(jid)
    return ids


class TestFakeJobRepoList:
    async def test_list_returns_all_jobs_newest_first(self) -> None:
        repo = FakeJobRepo()
        ids = await _seed_jobs(repo, ["PENDING", "PENDING", "PENDING"])

        out = await repo.list()

        # Newest insert first → reverse insertion order.
        assert [r.job_id for r in out] == list(reversed(ids))

    async def test_list_filters_by_status(self) -> None:
        repo = FakeJobRepo()
        await _seed_jobs(repo, ["PASSED", "FAILED", "PENDING", "FAILED", "PASSED"])

        failed = await repo.list(status="FAILED")
        passed = await repo.list(status="PASSED")
        pending = await repo.list(status="PENDING")

        assert {r.status for r in failed} == {"FAILED"}
        assert len(failed) == 2
        assert {r.status for r in passed} == {"PASSED"}
        assert len(passed) == 2
        assert len(pending) == 1

    async def test_list_paginates_via_limit_and_offset(self) -> None:
        repo = FakeJobRepo()
        ids = await _seed_jobs(repo, ["PENDING"] * 5)

        page1 = await repo.list(limit=2, offset=0)
        page2 = await repo.list(limit=2, offset=2)
        page3 = await repo.list(limit=2, offset=4)

        # ids[4] is newest, ids[0] is oldest
        assert [r.job_id for r in page1] == [ids[4], ids[3]]
        assert [r.job_id for r in page2] == [ids[2], ids[1]]
        assert [r.job_id for r in page3] == [ids[0]]

    async def test_list_clamps_limit_to_max(self) -> None:
        repo = FakeJobRepo()
        await _seed_jobs(repo, ["PENDING"] * 3)

        # An absurd limit should not blow up; the fake clamps to 500.
        out = await repo.list(limit=10_000)

        assert len(out) == 3

    async def test_list_empty_when_no_jobs(self) -> None:
        repo = FakeJobRepo()
        assert await repo.list() == []
        assert await repo.list(status="FAILED") == []


class TestFakeExtractionFailureRepo:
    async def test_create_and_get_round_trips(self) -> None:
        repo = FakeExtractionFailureRepo()
        job = uuid4()
        fid = await repo.create(
            job_id=job,
            raw_response={"content": [{"type": "text", "text": "garbage"}]},
            schema_version="CrossDocumentExtraction.v1",
            error_message="1 validation error",
        )
        row = await repo.get(fid)
        assert row is not None
        assert row.job_id == job
        assert row.schema_version == "CrossDocumentExtraction.v1"
        assert row.retry_count == 0
        assert row.triaged_at is None

    async def test_create_accepts_null_job_id(self) -> None:
        """CLI-bypass path: the failure may not be attached to a queued job."""
        repo = FakeExtractionFailureRepo()
        fid = await repo.create(
            job_id=None,
            raw_response={},
            schema_version=None,
            error_message="boom",
        )
        row = await repo.get(fid)
        assert row is not None
        assert row.job_id is None

    async def test_list_unfixed_excludes_triaged_rows(self) -> None:
        repo = FakeExtractionFailureRepo()
        a = await repo.create(
            job_id=uuid4(), raw_response={}, schema_version=None, error_message="a"
        )
        b = await repo.create(
            job_id=uuid4(), raw_response={}, schema_version=None, error_message="b"
        )
        await repo.mark_triaged(a, triaged_by="dev", notes="fixed")

        out = await repo.list_unfixed()

        assert [r.failure_id for r in out] == [b]

    async def test_list_unfixed_is_fifo_oldest_first(self) -> None:
        repo = FakeExtractionFailureRepo()
        ids = [
            await repo.create(
                job_id=uuid4(),
                raw_response={},
                schema_version=None,
                error_message=f"err {i}",
            )
            for i in range(3)
        ]
        out = await repo.list_unfixed()
        assert [r.failure_id for r in out] == ids  # oldest first

    async def test_list_unfixed_clamps_limit(self) -> None:
        repo = FakeExtractionFailureRepo()
        for _ in range(3):
            await repo.create(
                job_id=uuid4(),
                raw_response={},
                schema_version=None,
                error_message="...",
            )
        out = await repo.list_unfixed(limit=10_000)
        assert len(out) == 3

    async def test_increment_retry_bumps_counter(self) -> None:
        repo = FakeExtractionFailureRepo()
        fid = await repo.create(
            job_id=uuid4(),
            raw_response={},
            schema_version=None,
            error_message="...",
        )
        await repo.increment_retry(fid)
        await repo.increment_retry(fid)

        row = await repo.get(fid)
        assert row is not None
        assert row.retry_count == 2

    async def test_mark_triaged_records_reviewer_and_excludes_from_list(self) -> None:
        repo = FakeExtractionFailureRepo()
        fid = await repo.create(
            job_id=uuid4(),
            raw_response={},
            schema_version=None,
            error_message="...",
        )
        await repo.mark_triaged(fid, triaged_by="self-heal", notes="auto-fixed")

        row = await repo.get(fid)
        assert row is not None
        assert row.triaged_at is not None
        assert row.triaged_by == "self-heal"
        assert row.triage_notes == "auto-fixed"
        assert await repo.list_unfixed() == []


# Touch FieldStatus to ensure import isn't dead — used by the helper.
_ = FieldStatus.FAIL
