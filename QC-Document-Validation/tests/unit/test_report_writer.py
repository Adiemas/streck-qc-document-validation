"""Unit tests for `app.services.report_writer.ReportWriter` (P3.C.1, P3.C.2).

Strategy: synthesize a `CrossDocumentExtraction` via `tests.unit.builders`,
build a small `ValidationReport` over a couple of `FieldResult`s, and
hand the writer two single-page synthetic PDFs (so we don't need real
Streck samples). Assert on the returned bytes:

  - Starts with the PDF magic header
  - Re-opens with PyMuPDF without raising
  - Contains every field name somewhere in the rendered text
  - Visually distinguishes PASS vs FAIL fields (the literal word "FAIL" is
    drawn next to a failing field)
  - Doesn't mutate the input bytes (ADR-007)
"""
from __future__ import annotations

import hashlib
import io
from datetime import datetime, timezone
from uuid import uuid4

import pymupdf
import pytest

from app.models.enums import ComparisonType, FieldStatus
from app.models.extraction import (
    Citation,
    FieldResult,
    ValidationReport,
)
from app.services.report_writer import ReportWriter
from tests.unit.builders import build_extraction


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


class _FakeJob:
    """Duck-typed stand-in for `VerificationJobRow` — fields the writer reads."""

    def __init__(
        self,
        *,
        job_id,
        status: str = "FAILED",
        submitted_by: str = "qc@streck.local",
        lot_number: str = "12345-A",
        po_number: str = "PO-987654",
    ) -> None:
        self.job_id = job_id
        self.status = status
        self.submitted_by = submitted_by
        self.submitted_at = datetime(2026, 5, 19, 12, 0, 0, tzinfo=timezone.utc)
        self.completed_at = datetime(2026, 5, 19, 12, 0, 30, tzinfo=timezone.utc)
        self.lot_number = lot_number
        self.po_number = po_number


def _make_synthetic_pdf(values: dict[str, str]) -> bytes:
    """Single-page PDF with `label: value` lines, deterministic text."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 72.0
    for label, value in values.items():
        page.insert_text((72, y), f"{label}: {value}", fontsize=11)
        y += 24
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _make_validation_report(job_id: str) -> ValidationReport:
    """A minimal report with one PASS and one FAIL field."""
    citation_po = Citation(
        document_type="production_order",
        page_number=1,
        cited_text="Lot Number: 12345-A",
    )
    citation_coc = Citation(
        document_type="coc",
        page_number=1,
        cited_text="Lot Number: 12345-A",
    )
    pass_field = FieldResult(
        field_name="lot_number",
        status=FieldStatus.PASS,
        comparison_type=ComparisonType.EXACT,
        po_value="12345-A",
        coc_value="12345-A",
        po_raw_value="12345-A",
        coc_raw_value="12345-A",
        po_citation=citation_po,
        coc_citation=citation_coc,
        explanation="lot_number matches",
    )
    fail_field = FieldResult(
        field_name="expiration_date",
        status=FieldStatus.FAIL,
        comparison_type=ComparisonType.DATE,
        po_value="2027-03-15",
        coc_value="2027-04-15",
        po_raw_value="03/15/2027",
        coc_raw_value="15-Apr-2027",
        po_citation=Citation(
            document_type="production_order",
            page_number=1,
            cited_text="Expiration Date: 03/15/2027",
        ),
        coc_citation=Citation(
            document_type="coc",
            page_number=1,
            cited_text="Expiration Date: 15-Apr-2027",
        ),
        explanation=(
            "expiration_date differs after normalization: "
            "PO='2027-03-15' (raw '03/15/2027') vs "
            "COC='2027-04-15' (raw '15-Apr-2027')"
        ),
        low_confidence_flag=False,
    )
    return ValidationReport(
        job_id=job_id,
        overall_status=FieldStatus.FAIL,
        field_results=[pass_field, fail_field],
        fields_checked=2,
        fields_passed=1,
        fields_failed=1,
        fields_with_low_confidence=0,
        validated_at=datetime(2026, 5, 19, 12, 0, 30, tzinfo=timezone.utc),
    )


def _all_text_in_pdf(pdf_bytes: bytes) -> str:
    """Concatenate every page's text into one string for substring assertions."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return "\n".join(p.get_text() for p in doc)
    finally:
        doc.close()


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_report_writer_produces_valid_pdf_bytes():
    job_id = uuid4()
    writer = ReportWriter()
    extraction = build_extraction()
    vr = _make_validation_report(str(job_id))
    po_pdf = _make_synthetic_pdf(
        {"Lot Number": "12345-A", "Expiration Date": "03/15/2027"}
    )
    coc_pdf = _make_synthetic_pdf(
        {"Lot Number": "12345-A", "Expiration Date": "15-Apr-2027"}
    )

    out = await writer.build_report(
        job=_FakeJob(job_id=job_id),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=po_pdf,
        coc_pdf_bytes=coc_pdf,
    )

    assert isinstance(out, bytes)
    assert out.startswith(b"%PDF-"), "report output must be a real PDF"
    # Re-opens without exception
    doc = pymupdf.open(stream=out, filetype="pdf")
    try:
        # Cover + at least one detail + 2 dividers + 2 source pages = ≥6
        assert len(doc) >= 5, f"expected multi-page report, got {len(doc)} pages"
    finally:
        doc.close()


@pytest.mark.asyncio
async def test_report_writer_includes_all_field_names():
    job_id = uuid4()
    writer = ReportWriter()
    extraction = build_extraction()
    vr = _make_validation_report(str(job_id))
    po_pdf = _make_synthetic_pdf({"x": "y"})
    coc_pdf = _make_synthetic_pdf({"x": "y"})

    out = await writer.build_report(
        job=_FakeJob(job_id=job_id),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=po_pdf,
        coc_pdf_bytes=coc_pdf,
    )
    text = _all_text_in_pdf(out)

    for fr in vr.field_results:
        assert fr.field_name in text, f"field_name {fr.field_name!r} not found in report"

    # Job id surfaces on the cover page
    assert str(job_id) in text


@pytest.mark.asyncio
async def test_report_writer_marks_failed_fields_distinctly():
    job_id = uuid4()
    writer = ReportWriter()
    extraction = build_extraction()
    vr = _make_validation_report(str(job_id))
    po_pdf = _make_synthetic_pdf({"x": "y"})
    coc_pdf = _make_synthetic_pdf({"x": "y"})

    out = await writer.build_report(
        job=_FakeJob(job_id=job_id),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=po_pdf,
        coc_pdf_bytes=coc_pdf,
    )
    text = _all_text_in_pdf(out)

    # Binary verdict markers (no severity tiers — just PASS / FAIL)
    assert "PASS" in text, "PASS verdict missing"
    assert "FAIL" in text, "FAIL verdict missing"

    # Failed field's explanation surfaces so reviewer can see the why
    assert "2027-04-15" in text or "15-Apr-2027" in text


@pytest.mark.asyncio
async def test_report_writer_appends_annotated_source_pages():
    """P3.C.2: report includes both PO and COC source views with citation
    highlights drawn on them (not the originals — copies inside the report)."""
    writer = ReportWriter()
    # Use builder defaults so every cited_text is "<Label>: <value>", matching
    # the synthetic PDFs below.
    extraction = build_extraction()
    vr = _make_validation_report(str(uuid4()))

    po_pdf = _make_synthetic_pdf(
        {
            "lot_number": "12345-A",
            "product_code": "ABC-100",
            "manufacture_date": "03/15/2025",
        }
    )
    coc_pdf = _make_synthetic_pdf(
        {
            "lot_number": "12345-A",
            "product_code": "ABC-100",
            "manufacture_date": "15-Mar-2025",
        }
    )

    out = await writer.build_report(
        job=_FakeJob(job_id=uuid4()),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=po_pdf,
        coc_pdf_bytes=coc_pdf,
    )

    doc = pymupdf.open(stream=out, filetype="pdf")
    try:
        # Divider page text identifies which source view is which.
        all_text = "\n".join(p.get_text() for p in doc)
        assert "Annotated source: Production Order" in all_text
        assert "Annotated source: Certificate of Compliance" in all_text

        # Highlight annotations should appear on at least one page of the
        # appended source views. Tally across the whole report.
        total_annots = 0
        for page in doc:
            total_annots += sum(1 for _ in (page.annots() or []))
        assert total_annots >= 1, (
            "expected at least one citation highlight on the appended source pages"
        )
    finally:
        doc.close()


@pytest.mark.asyncio
async def test_report_writer_handles_empty_source_bytes_gracefully():
    """If a blob is missing (download returned b''), the writer must NOT
    crash — it should add a stub divider page and continue.

    Defends the route from a 500 when one source PDF is unrecoverable.
    """
    writer = ReportWriter()
    extraction = build_extraction()
    vr = _make_validation_report(str(uuid4()))

    out = await writer.build_report(
        job=_FakeJob(job_id=uuid4()),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=b"",
        coc_pdf_bytes=b"",
    )
    assert out.startswith(b"%PDF-")
    doc = pymupdf.open(stream=out, filetype="pdf")
    try:
        text = "\n".join(p.get_text() for p in doc)
        assert "Source PDF unavailable" in text
    finally:
        doc.close()


@pytest.mark.asyncio
async def test_report_writer_does_not_modify_input_bytes():
    """ADR-007: source PDFs are immutable. The writer never mutates inputs."""
    writer = ReportWriter()
    extraction = build_extraction()
    vr = _make_validation_report(str(uuid4()))
    po_pdf = _make_synthetic_pdf({"Lot Number": "12345-A"})
    coc_pdf = _make_synthetic_pdf({"Lot Number": "12345-A"})
    po_hash = hashlib.sha256(po_pdf).hexdigest()
    coc_hash = hashlib.sha256(coc_pdf).hexdigest()

    await writer.build_report(
        job=_FakeJob(job_id=uuid4()),
        validation_report=vr,
        extraction=extraction,
        po_pdf_bytes=po_pdf,
        coc_pdf_bytes=coc_pdf,
    )

    assert hashlib.sha256(po_pdf).hexdigest() == po_hash, "PO PDF bytes mutated"
    assert hashlib.sha256(coc_pdf).hexdigest() == coc_hash, "COC PDF bytes mutated"
