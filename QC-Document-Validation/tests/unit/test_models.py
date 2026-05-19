"""Round-trip + invariant tests for the extraction Pydantic models.

We don't test Pydantic itself — we test the shape we hand to Claude.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.models.enums import ComparisonType, FieldStatus, ResolutionAction
from app.models.extraction import (
    COCExtraction,
    Citation,
    CrossDocumentExtraction,
    ExtractedField,
    FieldResult,
    ProductionOrderExtraction,
    ValidationReport,
)


# ============================================================
# Helpers
# ============================================================


def _field(name: str, value: str, raw: str | None = None, conf: float = 0.95) -> ExtractedField:
    return ExtractedField(
        field_name=name,
        value=value,
        raw_value_seen=raw if raw is not None else value,
        confidence=conf,
        citation=Citation(
            document_type="production_order",
            page_number=1,
            cited_text=raw or value,
        ),
    )


def _po() -> ProductionOrderExtraction:
    return ProductionOrderExtraction(
        lot_number=_field("lot_number", "12345-A"),
        product_code=_field("product_code", "ABC-100"),
        product_name=_field("product_name", "CBC-XL Hematology Control"),
        manufacture_date=_field("manufacture_date", "2025-03-15", raw="03/15/2025"),
        expiration_date=_field("expiration_date", "2027-03-15", raw="03/15/2027"),
        completion_date=_field("completion_date", "2025-03-16", raw="03/16/2025"),
        quantity_produced=_field("quantity_produced", "1000", raw="1,000"),
        unit_of_measure=_field("unit_of_measure", "vials"),
        po_number=_field("po_number", "PO-987654"),
    )


def _coc() -> COCExtraction:
    return COCExtraction(
        lot_number=_field("lot_number", "12345-A"),
        product_code=_field("product_code", "ABC-100"),
        product_name=_field("product_name", "CBC-XL Hematology Control"),
        manufacture_date=_field("manufacture_date", "2025-03-15", raw="15-Mar-2025"),
        expiration_date=_field("expiration_date", "2027-03-15", raw="15-Mar-2027"),
        completion_date=_field("completion_date", "2025-03-16", raw="16-Mar-2025"),
        quantity_produced=_field("quantity_produced", "1000", raw="1000"),
        unit_of_measure=_field("unit_of_measure", "vials"),
        customer_name=_field("customer_name", "Acme Diagnostics"),
        qc_approver=_field("qc_approver", "M. Reeves"),
        coc_issue_date=_field("coc_issue_date", "2025-03-17"),
    )


# ============================================================
# Tests
# ============================================================


def test_enums_serialize_to_their_string_values():
    """JSON schema and YAML config both use string forms; verify enum members match."""
    assert FieldStatus.PASS.value == "PASS"
    assert FieldStatus.FAIL.value == "FAIL"
    assert ComparisonType.DATE.value == "date"
    assert ComparisonType.PREFIX.value == "prefix"
    assert ResolutionAction.COC_INCORRECT.value == "COC_INCORRECT"
    assert ResolutionAction.FALSE_POSITIVE.value == "FALSE_POSITIVE"


def test_extracted_field_rejects_out_of_range_confidence():
    with pytest.raises(ValueError):
        ExtractedField(field_name="x", value="y", confidence=1.5)
    with pytest.raises(ValueError):
        ExtractedField(field_name="x", value="y", confidence=-0.1)


def test_citation_rejects_zero_or_negative_page():
    with pytest.raises(ValueError):
        Citation(document_type="production_order", page_number=0, cited_text="x")


def test_cross_document_extraction_round_trip_json():
    """A full extraction must serialize → deserialize without loss."""
    original = CrossDocumentExtraction(
        production_order=_po(),
        coc=_coc(),
        extraction_notes="all fields clearly legible",
    )
    payload = original.model_dump_json()
    rebuilt = CrossDocumentExtraction.model_validate_json(payload)
    assert rebuilt == original


def test_cross_document_extraction_preserves_raw_value_separately_from_value():
    """raw_value_seen must NOT equal value when they differ in the source."""
    extraction = CrossDocumentExtraction(production_order=_po(), coc=_coc())
    assert extraction.production_order.expiration_date.value == "2027-03-15"
    assert extraction.production_order.expiration_date.raw_value_seen == "03/15/2027"
    assert extraction.coc.expiration_date.raw_value_seen == "15-Mar-2027"
    # Crucially: both normalize to the same value.
    assert (
        extraction.production_order.expiration_date.value
        == extraction.coc.expiration_date.value
    )


def test_field_result_supports_full_envelope():
    """FieldResult is what gets persisted + shipped to the UI."""
    fr = FieldResult(
        field_name="expiration_date",
        status=FieldStatus.FAIL,
        po_value="2027-03-15",
        coc_value="2027-03-25",
        po_raw_value="03/15/2027",
        coc_raw_value="25-Mar-2027",
        comparison_type=ComparisonType.DATE,
        explanation="off by 10 days",
    )
    json_form = fr.model_dump()
    assert json_form["status"] == "FAIL"
    assert json_form["comparison_type"] == "date"


def test_validation_report_aggregates_consistently():
    """fields_checked = passed + failed (no third bucket)."""
    pass_fr = FieldResult(
        field_name="lot_number",
        status=FieldStatus.PASS,
        po_value="12345-A",
        coc_value="12345-A",
        comparison_type=ComparisonType.EXACT,
        explanation="match",
    )
    fail_fr = FieldResult(
        field_name="expiration_date",
        status=FieldStatus.FAIL,
        po_value="2027-03-15",
        coc_value="2027-03-25",
        comparison_type=ComparisonType.DATE,
        explanation="off by 10 days",
    )
    report = ValidationReport(
        job_id="test",
        overall_status=FieldStatus.FAIL,
        field_results=[pass_fr, fail_fr],
        fields_checked=2,
        fields_passed=1,
        fields_failed=1,
        validated_at=datetime(2026, 5, 19, 12, 0, 0),
    )
    assert report.fields_checked == report.fields_passed + report.fields_failed
    # Round-trip through JSON keeps overall_status as an enum value
    rebuilt = ValidationReport.model_validate_json(report.model_dump_json())
    assert rebuilt.overall_status == FieldStatus.FAIL


def test_no_severity_field_anywhere():
    """Sanity check the architectural invariant: no severity tier in any model."""
    for model in (FieldResult, ValidationReport, ExtractedField):
        names = set(model.model_fields.keys())
        assert "severity" not in names, f"{model.__name__} must not have severity"
        assert "priority" not in names, f"{model.__name__} must not have priority"
