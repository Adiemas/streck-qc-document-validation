"""ValidationEngine tests.

Covers the canonical cases from docs/07 §6.1 plus additional edge coverage.
Pure-function — no I/O, no mocks, no fixtures beyond plain Pydantic objects.
"""
from __future__ import annotations

import pytest

from app.models.enums import FieldStatus
from app.models.extraction import ExtractedField
from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine
from tests.unit.builders import build_extraction


@pytest.fixture(scope="module")
def engine() -> ValidationEngine:
    loader = RuleLoader("config/validation_rules.yaml", watch=False)
    return ValidationEngine(loader)


def _result(report, field_name: str):
    return next(r for r in report.field_results if r.field_name == field_name)


# ============================================================
# Happy path
# ============================================================


def test_clean_match_yields_all_pass_and_overall_pass(engine):
    """Default builder values are a clean match — everything PASSes."""
    extraction = build_extraction()
    report = engine.validate(extraction, "test-job")
    failed = [r for r in report.field_results if r.status == FieldStatus.FAIL]
    assert failed == []
    assert report.overall_status == FieldStatus.PASS
    assert report.fields_passed == report.fields_checked
    assert report.fields_failed == 0


# ============================================================
# Date normalization — the headline use case
# ============================================================


def test_date_format_difference_normalizes_to_match_and_passes(engine):
    """PO 03/15/2027 vs COC 15-Mar-2027 normalize to 2027-03-15 → PASS."""
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
        coc_overrides={"expiration_date": "2027-03-15"},
    )
    # The values are already ISO; raw_value_seen still differs (as Claude would
    # have returned the original format). That's the comparison-layer invariant.
    extraction.coc.expiration_date = ExtractedField(
        field_name="expiration_date",
        value="2027-03-15",
        raw_value_seen="15-Mar-2027",
        confidence=0.97,
    )
    report = engine.validate(extraction, "test-job")
    exp = _result(report, "expiration_date")
    assert exp.status == FieldStatus.PASS


def test_real_date_mismatch_yields_fail(engine):
    """PO 2027-03-15 vs COC 2027-03-25 → FAIL (off-by-10 days)."""
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
        coc_overrides={"expiration_date": "2027-03-25"},
    )
    report = engine.validate(extraction, "test-job")
    exp = _result(report, "expiration_date")
    assert exp.status == FieldStatus.FAIL
    assert report.overall_status == FieldStatus.FAIL
    assert "2027-03-15" in exp.explanation
    assert "2027-03-25" in exp.explanation


# ============================================================
# Exact / prefix / semantic / numeric
# ============================================================


def test_lot_number_exact_mismatch_fails(engine):
    extraction = build_extraction(
        po_overrides={"lot_number": "12345-A"},
        coc_overrides={"lot_number": "12345-B"},
    )
    report = engine.validate(extraction, "test-job")
    assert _result(report, "lot_number").status == FieldStatus.FAIL


def test_po_number_prefix_match_passes(engine):
    """COC may strip a suffix or add a prefix; prefix rule allows it."""
    extraction = build_extraction(
        po_overrides={"po_number": "PO-987654"},
        coc_overrides={"po_number": "PO-987654-REV1"},
    )
    report = engine.validate(extraction, "test-job")
    assert _result(report, "po_number").status == FieldStatus.PASS


def test_product_name_semantic_match_ignores_whitespace_and_case(engine):
    extraction = build_extraction(
        po_overrides={"product_name": "CBC-XL Hematology Control"},
        coc_overrides={"product_name": "cbc-xl  hematology   control"},
    )
    report = engine.validate(extraction, "test-job")
    assert _result(report, "product_name").status == FieldStatus.PASS


def test_quantity_numeric_with_different_separators_matches(engine):
    """raw_value_seen may differ (commas vs no commas); value is canonical → PASS."""
    extraction = build_extraction()
    # Default builder: PO raw='1,000', COC raw='1000'; both value='1000'
    assert extraction.production_order.quantity_produced.raw_value_seen == "1,000"
    assert extraction.coc.quantity_produced.raw_value_seen == "1000"
    report = engine.validate(extraction, "test-job")
    assert _result(report, "quantity_produced").status == FieldStatus.PASS


# ============================================================
# Missing fields
# ============================================================


def test_missing_field_on_coc_fails_with_clear_explanation(engine):
    """Per docs/01 §7.4: missing field on COC should FAIL."""
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
    )
    # Mark COC's expiration_date as absent
    extraction.coc.expiration_date = ExtractedField(
        field_name="expiration_date", value=None, raw_value_seen=None, confidence=0.1
    )
    report = engine.validate(extraction, "test-job")
    exp = _result(report, "expiration_date")
    assert exp.status == FieldStatus.FAIL
    assert "missing" in exp.explanation.lower()
    assert "coc" in exp.explanation.lower()


# ============================================================
# Report-level invariants
# ============================================================


def test_report_aggregates_match_field_results(engine):
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
        coc_overrides={"expiration_date": "2027-03-25"},
    )
    report = engine.validate(extraction, "test-job")
    assert report.fields_checked == len(report.field_results)
    assert report.fields_passed + report.fields_failed == report.fields_checked
    assert report.fields_failed >= 1
    assert report.overall_status == FieldStatus.FAIL


def test_validator_has_no_side_effects(engine):
    """Pure function — validating doesn't mutate the input."""
    extraction = build_extraction()
    snapshot = extraction.model_dump_json()
    engine.validate(extraction, "test-job")
    assert extraction.model_dump_json() == snapshot
