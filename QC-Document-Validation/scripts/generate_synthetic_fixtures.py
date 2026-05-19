"""Synthesize the 3 V1 fixture pairs.

Until real anonymized Streck PO/COC pairs are available (docs/10 §3.1),
the test harness runs against deterministic synthetic fixtures. Each
fixture has:
  - po.pdf + coc.pdf (PyMuPDF-synthesized, mimic a real layout)
  - raw_response.json (CrossDocumentExtraction; what Claude would return)
  - expected_extraction.json (alias of raw_response for V1 — diverges if
    we later introduce a backend normalization step that mutates value)
  - expected_report.json (validation output for the shipped rules)
  - README.md (scenario notes)

Run via:  python scripts/generate_synthetic_fixtures.py

Idempotent — overwrites existing files.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pymupdf

# Make the app package importable when running the script directly.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.models.extraction import (  # noqa: E402
    COCExtraction,
    Citation,
    CrossDocumentExtraction,
    ExtractedField,
    ProductionOrderExtraction,
)
from app.services.rule_loader import RuleLoader  # noqa: E402
from app.services.validation import ValidationEngine  # noqa: E402


FIXTURES_DIR = ROOT / "tests" / "fixtures"
RULES_PATH = ROOT / "config" / "validation_rules.yaml"


# ============================================================
# PDF synthesis
# ============================================================


def synth_pdf(title: str, lines: list[tuple[str, str]]) -> bytes:
    """Render a single-page A4 PDF with a heading and 'label: value' lines."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), title, fontsize=18)
    y = 120.0
    for label, value in lines:
        page.insert_text((72, y), f"{label}: {value}", fontsize=12)
        y += 26
    page.insert_text(
        (72, 800),
        f"-- synthesized fixture; not a real Streck document --",
        fontsize=8,
    )
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


# ============================================================
# Field synthesis
# ============================================================


def _field(
    name: str,
    value: str | None,
    raw: str | None,
    document_type: str,
    *,
    confidence: float = 0.95,
) -> ExtractedField:
    return ExtractedField(
        field_name=name,
        value=value,
        raw_value_seen=raw if raw is not None else value,
        confidence=confidence,
        citation=(
            Citation(
                document_type=document_type,
                page_number=1,
                cited_text=f"{name.replace('_', ' ').title()}: {raw if raw is not None else value}",
            )
            if value is not None
            else None
        ),
    )


def build_po(values: dict[str, tuple[str, str]]) -> ProductionOrderExtraction:
    """values: {field_name: (canonical_value, raw_string_on_pdf)}"""
    return ProductionOrderExtraction(
        lot_number=_field("lot_number", *values["lot_number"], document_type="production_order"),
        product_code=_field("product_code", *values["product_code"], document_type="production_order"),
        product_name=_field("product_name", *values["product_name"], document_type="production_order"),
        manufacture_date=_field("manufacture_date", *values["manufacture_date"], document_type="production_order"),
        expiration_date=_field("expiration_date", *values["expiration_date"], document_type="production_order"),
        completion_date=_field("completion_date", *values["completion_date"], document_type="production_order"),
        quantity_produced=_field("quantity_produced", *values["quantity_produced"], document_type="production_order"),
        unit_of_measure=_field("unit_of_measure", *values["unit_of_measure"], document_type="production_order"),
        po_number=_field("po_number", *values["po_number"], document_type="production_order"),
    )


def build_coc(values: dict[str, tuple[str, str]]) -> COCExtraction:
    return COCExtraction(
        lot_number=_field("lot_number", *values["lot_number"], document_type="coc"),
        product_code=_field("product_code", *values["product_code"], document_type="coc"),
        product_name=_field("product_name", *values["product_name"], document_type="coc"),
        manufacture_date=_field("manufacture_date", *values["manufacture_date"], document_type="coc"),
        expiration_date=_field("expiration_date", *values["expiration_date"], document_type="coc"),
        completion_date=_field("completion_date", *values["completion_date"], document_type="coc"),
        quantity_produced=_field("quantity_produced", *values["quantity_produced"], document_type="coc"),
        unit_of_measure=_field("unit_of_measure", *values["unit_of_measure"], document_type="coc"),
        customer_name=_field("customer_name", *values["customer_name"], document_type="coc"),
        po_number_reference=_field(
            "po_number_reference", *values["po_number_reference"], document_type="coc"
        ),
        qc_approver=_field("qc_approver", *values["qc_approver"], document_type="coc"),
        coc_issue_date=_field("coc_issue_date", *values["coc_issue_date"], document_type="coc"),
    )


# ============================================================
# Fixture writer
# ============================================================


def write_fixture(
    name: str,
    *,
    po_pdf_lines: list[tuple[str, str]],
    coc_pdf_lines: list[tuple[str, str]],
    extraction: CrossDocumentExtraction,
    scenario_md: str,
    engine: ValidationEngine,
) -> None:
    out = FIXTURES_DIR / name
    out.mkdir(parents=True, exist_ok=True)

    (out / "po.pdf").write_bytes(synth_pdf("STRECK PRODUCTION ORDER (synthetic)", po_pdf_lines))
    (out / "coc.pdf").write_bytes(synth_pdf("CERTIFICATION OF COMPLIANCE (synthetic)", coc_pdf_lines))

    extraction_json = extraction.model_dump_json(indent=2)
    (out / "raw_response.json").write_text(extraction_json, encoding="utf-8")
    (out / "expected_extraction.json").write_text(extraction_json, encoding="utf-8")

    report = engine.validate(extraction, job_id=name)
    (out / "expected_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")

    (out / "README.md").write_text(scenario_md, encoding="utf-8")
    print(f"[OK] {name}  ({report.overall_status.value}, {report.fields_failed} failed of {report.fields_checked})")


# ============================================================
# Fixtures
# ============================================================


def fixture_01_clean_match(engine: ValidationEngine) -> None:
    """All fields agree. Date formats differ but normalize to the same date."""
    po_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "03/15/2025"),
        "expiration_date": ("2027-03-15", "03/15/2027"),
        "completion_date": ("2025-03-16", "03/16/2025"),
        "quantity_produced": ("1000", "1,000"),
        "unit_of_measure": ("vials", "vials"),
        "po_number": ("PO-987654", "PO-987654"),
    }
    coc_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "15-Mar-2025"),
        "expiration_date": ("2027-03-15", "15-Mar-2027"),
        "completion_date": ("2025-03-16", "16-Mar-2025"),
        "quantity_produced": ("1000", "1000"),
        "unit_of_measure": ("vials", "vials"),
        "customer_name": ("Acme Diagnostics", "Acme Diagnostics"),
        "po_number_reference": ("PO-987654", "PO-987654"),
        "qc_approver": ("M. Reeves", "M. Reeves"),
        "coc_issue_date": ("2025-03-17", "17-Mar-2025"),
    }
    extraction = CrossDocumentExtraction(
        production_order=build_po(po_values),
        coc=build_coc(coc_values),
        extraction_notes="synthetic — clean match",
    )
    md = (
        "# Fixture 01 — Clean Match (synthetic)\n\n"
        "## Scenario\nAll fields match. PO uses US slash dates (e.g. 03/15/2027); "
        "COC uses day-mon-year (15-Mar-2027). Both normalize to the same ISO 8601 "
        "value — this is the primary use case for the normalization layer.\n\n"
        "## Expected behavior\nEvery field PASSes. Overall PASS.\n\n"
        "## Source\nSynthesized via scripts/generate_synthetic_fixtures.py.\n"
    )
    write_fixture(
        "01_synthetic_clean_match",
        po_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in po_values.items()],
        coc_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in coc_values.items()],
        extraction=extraction,
        scenario_md=md,
        engine=engine,
    )


def fixture_02_date_normalizes(engine: ValidationEngine) -> None:
    """Same as 01, distinguished by mismatched raw formats across more fields."""
    po_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "03/15/2025"),
        "expiration_date": ("2027-03-15", "03/15/2027"),
        "completion_date": ("2025-03-16", "03/16/2025"),
        "quantity_produced": ("1000", "1,000"),
        "unit_of_measure": ("vials", "vials"),
        "po_number": ("PO-987654", "PO-987654"),
    }
    coc_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "March 15, 2025"),
        "expiration_date": ("2027-03-15", "March 15, 2027"),
        "completion_date": ("2025-03-16", "March 16, 2025"),
        "quantity_produced": ("1000", "1000"),
        "unit_of_measure": ("vials", "vials"),
        "customer_name": ("Acme Diagnostics", "Acme Diagnostics"),
        "po_number_reference": ("PO-987654-A", "PO-987654-A"),  # COC adds suffix
        "qc_approver": ("M. Reeves", "M. Reeves"),
        "coc_issue_date": ("2025-03-17", "March 17, 2025"),
    }
    extraction = CrossDocumentExtraction(
        production_order=build_po(po_values),
        coc=build_coc(coc_values),
        extraction_notes="synthetic — date format variation, COC adds PO suffix",
    )
    md = (
        "# Fixture 02 — Date Format Normalizes to Match (synthetic)\n\n"
        "## Scenario\nPO uses MM/DD/YYYY; COC uses 'Month DD, YYYY'. COC also "
        "adds a '-A' suffix to the PO number reference — prefix-rule should "
        "still PASS that field.\n\n"
        "## Expected behavior\nAll fields PASS after normalization. Overall PASS.\n\n"
        "## Source\nSynthesized via scripts/generate_synthetic_fixtures.py.\n"
    )
    write_fixture(
        "02_synthetic_date_format_normalizes",
        po_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in po_values.items()],
        coc_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in coc_values.items()],
        extraction=extraction,
        scenario_md=md,
        engine=engine,
    )


def fixture_03_real_mismatch(engine: ValidationEngine) -> None:
    """Off-by-10-days transcription error on expiration_date. Should FAIL."""
    po_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "03/15/2025"),
        "expiration_date": ("2027-03-15", "03/15/2027"),
        "completion_date": ("2025-03-16", "03/16/2025"),
        "quantity_produced": ("1000", "1,000"),
        "unit_of_measure": ("vials", "vials"),
        "po_number": ("PO-987654", "PO-987654"),
    }
    coc_values: dict[str, tuple[str, str]] = {
        "lot_number": ("12345-A", "12345-A"),
        "product_code": ("ABC-100", "ABC-100"),
        "product_name": ("CBC-XL Hematology Control", "CBC-XL Hematology Control"),
        "manufacture_date": ("2025-03-15", "15-Mar-2025"),
        "expiration_date": ("2027-03-25", "25-Mar-2027"),  # ← 10 days off
        "completion_date": ("2025-03-16", "16-Mar-2025"),
        "quantity_produced": ("1000", "1000"),
        "unit_of_measure": ("vials", "vials"),
        "customer_name": ("Acme Diagnostics", "Acme Diagnostics"),
        "po_number_reference": ("PO-987654", "PO-987654"),
        "qc_approver": ("M. Reeves", "M. Reeves"),
        "coc_issue_date": ("2025-03-17", "17-Mar-2025"),
    }
    extraction = CrossDocumentExtraction(
        production_order=build_po(po_values),
        coc=build_coc(coc_values),
        extraction_notes="synthetic — off-by-10-days transcription error on expiration_date",
    )
    md = (
        "# Fixture 03 — Real Mismatch (synthetic)\n\n"
        "## Scenario\nThe COC's expiration date is off by 10 days (typo: 25 instead "
        "of 15). All other fields agree. This is the exact class of error this app "
        "is built to catch.\n\n"
        "## Expected behavior\nexpiration_date FAILs. All other fields PASS. Overall FAIL.\n\n"
        "## Source\nSynthesized via scripts/generate_synthetic_fixtures.py.\n"
    )
    write_fixture(
        "03_synthetic_real_mismatch",
        po_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in po_values.items()],
        coc_pdf_lines=[(label.replace("_", " ").title(), v[1]) for label, v in coc_values.items()],
        extraction=extraction,
        scenario_md=md,
        engine=engine,
    )


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    engine = ValidationEngine(RuleLoader(str(RULES_PATH), watch=False))
    fixture_01_clean_match(engine)
    fixture_02_date_normalizes(engine)
    fixture_03_real_mismatch(engine)
    print(f"\nDone. Fixtures at {FIXTURES_DIR}")


if __name__ == "__main__":
    main()
