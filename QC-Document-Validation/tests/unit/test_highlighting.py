"""Highlighter tests using a synthesized PDF — no real Streck PDFs required."""
from __future__ import annotations

import io
from pathlib import Path

import pymupdf
import pytest

from app.models.extraction import COCExtraction, Citation, ExtractedField
from app.services.highlighting import highlight_pdf_from_extraction


def _make_synthetic_pdf(values: dict[str, str]) -> bytes:
    """Build a single-page PDF whose text we can later cite exactly.

    Each value is rendered on its own line. The text is deterministic so
    we can search for it later.
    """
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4
    y = 72.0
    for label, value in values.items():
        page.insert_text((72, y), f"{label}: {value}", fontsize=11)
        y += 24
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _ef(name: str, value: str, page: int, cited_text: str, conf: float = 0.95) -> ExtractedField:
    return ExtractedField(
        field_name=name,
        value=value,
        raw_value_seen=value,
        confidence=conf,
        citation=Citation(
            document_type="coc",
            page_number=page,
            cited_text=cited_text,
        ),
    )


def _coc_for(values: dict[str, str]) -> COCExtraction:
    """Build a COCExtraction populated from the synthetic PDF's values."""
    def f(name: str) -> ExtractedField:
        v = values[name]
        return _ef(name, v, page=1, cited_text=f"{name.replace('_', ' ').title()}: {v}")

    # Use the synthetic text label "Lot Number: 12345-A" etc. exactly.
    return COCExtraction(
        lot_number=_ef("lot_number", values["lot_number"], 1, f"Lot Number: {values['lot_number']}"),
        product_code=_ef("product_code", values["product_code"], 1, f"Product Code: {values['product_code']}"),
        product_name=_ef("product_name", values["product_name"], 1, f"Product Name: {values['product_name']}"),
        manufacture_date=_ef("manufacture_date", values["manufacture_date"], 1, f"Manufacture Date: {values['manufacture_date']}"),
        expiration_date=_ef("expiration_date", values["expiration_date"], 1, f"Expiration Date: {values['expiration_date']}"),
        completion_date=_ef("completion_date", values["completion_date"], 1, f"Completion Date: {values['completion_date']}"),
        quantity_produced=_ef("quantity_produced", values["quantity_produced"], 1, f"Quantity Produced: {values['quantity_produced']}"),
        unit_of_measure=_ef("unit_of_measure", values["unit_of_measure"], 1, f"Unit Of Measure: {values['unit_of_measure']}"),
        customer_name=_ef("customer_name", values["customer_name"], 1, f"Customer Name: {values['customer_name']}"),
        qc_approver=_ef("qc_approver", values["qc_approver"], 1, f"Qc Approver: {values['qc_approver']}"),
        coc_issue_date=_ef("coc_issue_date", values["coc_issue_date"], 1, f"Coc Issue Date: {values['coc_issue_date']}"),
    )


def _count_annotations(pdf_bytes: bytes) -> int:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        total = 0
        for page in doc:
            total += len(list(page.annots() or []))
        return total
    finally:
        doc.close()


def test_highlighter_creates_annotations_for_each_cited_field(tmp_path: Path):
    values = {
        "lot_number": "12345-A",
        "product_code": "ABC-100",
        "product_name": "CBC-XL Hematology Control",
        "manufacture_date": "2025-03-15",
        "expiration_date": "2027-03-15",
        "completion_date": "2025-03-16",
        "quantity_produced": "1000",
        "unit_of_measure": "vials",
        "customer_name": "Acme Diagnostics",
        "qc_approver": "M. Reeves",
        "coc_issue_date": "2025-03-17",
    }
    pdf = _make_synthetic_pdf({
        "Lot Number": values["lot_number"],
        "Product Code": values["product_code"],
        "Product Name": values["product_name"],
        "Manufacture Date": values["manufacture_date"],
        "Expiration Date": values["expiration_date"],
        "Completion Date": values["completion_date"],
        "Quantity Produced": values["quantity_produced"],
        "Unit Of Measure": values["unit_of_measure"],
        "Customer Name": values["customer_name"],
        "Qc Approver": values["qc_approver"],
        "Coc Issue Date": values["coc_issue_date"],
    })
    coc = _coc_for(values)
    out = tmp_path / "annotated.pdf"

    highlight_pdf_from_extraction(pdf, coc, out)

    assert out.exists()
    # 11 fields, each should have produced at least one highlight annotation
    n_annots = _count_annotations(out.read_bytes())
    assert n_annots >= 11, f"expected ≥11 highlight annotations, got {n_annots}"


def test_highlighter_does_not_modify_input_bytes(tmp_path: Path):
    """ADR-007: source PDFs are never modified."""
    pdf = _make_synthetic_pdf({"Lot Number": "12345-A"})
    snapshot = pdf
    coc_min = _coc_for({
        "lot_number": "12345-A",
        "product_code": "X",
        "product_name": "X",
        "manufacture_date": "2025-01-01",
        "expiration_date": "2027-01-01",
        "completion_date": "2025-01-02",
        "quantity_produced": "1",
        "unit_of_measure": "u",
        "customer_name": "X",
        "qc_approver": "X",
        "coc_issue_date": "2025-01-03",
    })
    highlight_pdf_from_extraction(pdf, coc_min, tmp_path / "out.pdf")
    assert pdf == snapshot, "input bytes were mutated by highlight_pdf_from_extraction"


def test_highlighter_skips_fields_with_no_citation(tmp_path: Path):
    """Fields without a citation should be silently skipped, not raise."""
    pdf = _make_synthetic_pdf({"Lot Number": "12345-A"})
    field_no_citation = ExtractedField(
        field_name="lot_number",
        value="12345-A",
        raw_value_seen="12345-A",
        confidence=0.9,
        citation=None,
    )
    coc_partial = _coc_for({
        "lot_number": "12345-A",
        "product_code": "X",
        "product_name": "X",
        "manufacture_date": "2025-01-01",
        "expiration_date": "2027-01-01",
        "completion_date": "2025-01-02",
        "quantity_produced": "1",
        "unit_of_measure": "u",
        "customer_name": "X",
        "qc_approver": "X",
        "coc_issue_date": "2025-01-03",
    })
    coc_partial.lot_number = field_no_citation  # one field has no citation
    out = tmp_path / "partial.pdf"
    highlight_pdf_from_extraction(pdf, coc_partial, out)
    assert out.exists()  # didn't crash


def test_highlighter_skips_citations_with_out_of_range_page(tmp_path: Path):
    """An out-of-range page_number should not crash the highlighter."""
    pdf = _make_synthetic_pdf({"Lot Number": "12345-A"})
    # Synthesized PDF has 1 page; cite page 5
    coc = _coc_for({
        "lot_number": "12345-A",
        "product_code": "X",
        "product_name": "X",
        "manufacture_date": "2025-01-01",
        "expiration_date": "2027-01-01",
        "completion_date": "2025-01-02",
        "quantity_produced": "1",
        "unit_of_measure": "u",
        "customer_name": "X",
        "qc_approver": "X",
        "coc_issue_date": "2025-01-03",
    })
    coc.lot_number = ExtractedField(
        field_name="lot_number",
        value="12345-A",
        raw_value_seen="12345-A",
        confidence=0.9,
        citation=Citation(
            document_type="coc",
            page_number=999,  # nonsense
            cited_text="anything",
        ),
    )
    out = tmp_path / "bad_page.pdf"
    highlight_pdf_from_extraction(pdf, coc, out)
    assert out.exists()
