"""Replay test harness.

Replays every fixture's raw_response.json through the current validation
engine and asserts the resulting report matches expected_report.json.
Catches regressions in validation logic instantly, without API calls
(docs/07 §6.2).

Run via:  pytest tests/replay -v
Or:       make test-replay
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.models.extraction import CrossDocumentExtraction
from app.services.validation import ValidationEngine


FIXTURES_DIR = Path("tests/fixtures")
FIXTURES = sorted(
    p for p in FIXTURES_DIR.iterdir()
    if p.is_dir() and (p / "raw_response.json").exists()
) if FIXTURES_DIR.exists() else []


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_replay_matches_expected_per_field_status(fixture: Path, engine: ValidationEngine):
    """Per-field status (PASS/FAIL) must match the expected report exactly."""
    raw = json.loads((fixture / "raw_response.json").read_text(encoding="utf-8"))
    extraction = CrossDocumentExtraction.model_validate(raw)
    expected = json.loads((fixture / "expected_report.json").read_text(encoding="utf-8"))

    report = engine.validate(extraction, fixture.name)
    actual = {r.field_name: r.status.value for r in report.field_results}
    want = {r["field_name"]: r["status"] for r in expected["field_results"]}
    assert actual == want, (
        f"{fixture.name}: per-field status drift\n  actual:   {actual}\n  expected: {want}"
    )


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_replay_overall_status_matches_expected(fixture: Path, engine: ValidationEngine):
    raw = json.loads((fixture / "raw_response.json").read_text(encoding="utf-8"))
    extraction = CrossDocumentExtraction.model_validate(raw)
    expected = json.loads((fixture / "expected_report.json").read_text(encoding="utf-8"))

    report = engine.validate(extraction, fixture.name)
    assert report.overall_status.value == expected["overall_status"], (
        f"{fixture.name}: overall_status drift "
        f"actual={report.overall_status.value} expected={expected['overall_status']}"
    )


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_replay_aggregate_counts_match(fixture: Path, engine: ValidationEngine):
    raw = json.loads((fixture / "raw_response.json").read_text(encoding="utf-8"))
    extraction = CrossDocumentExtraction.model_validate(raw)
    expected = json.loads((fixture / "expected_report.json").read_text(encoding="utf-8"))

    report = engine.validate(extraction, fixture.name)
    assert report.fields_passed == expected["fields_passed"], f"{fixture.name}: fields_passed"
    assert report.fields_failed == expected["fields_failed"], f"{fixture.name}: fields_failed"
    assert report.fields_checked == expected["fields_checked"], f"{fixture.name}: fields_checked"


def test_at_least_one_fixture_exists_to_replay():
    """Sanity check — if there are no fixtures, the replay suite is a no-op."""
    assert FIXTURES, "no fixtures found under tests/fixtures/"
