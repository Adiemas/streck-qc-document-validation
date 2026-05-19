"""Self-contained PDF verification report builder (P3.C.1).

A QC reviewer (or downstream auditor) can download a single PDF that
captures everything that happened to a verification job: which fields
matched, which failed, and the verbatim citations from each source PDF.

Layout:
  Page 1     Summary cover — job header, overall PASS/FAIL, totals,
             extraction model + token usage (if a run is supplied),
             submitted/completed timestamps.
  Page 2..N  One section per validated field — name, status, comparison
             type, PO value (raw + normalized), COC value (raw + normalized),
             citation page numbers + verbatim cited_text, explanation.
  Final pages  Inline annotated views of the PO + COC source PDFs are
               appended in P3.C.2 (next commit). The signature already
               accepts the bytes so the endpoint contract is stable.

Hard invariants this module upholds (see `../../../CLAUDE.md`):
  - Source PDFs are immutable. We open from bytes, never write back.
  - Binary PASS/FAIL only — no severity tiers anywhere.
  - Citations always shown when present.
  - Production Order is the source of truth — laid out first.

This service is stateless: instantiate freely per request.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import pymupdf

from app.models.enums import FieldStatus
from app.models.extraction import (
    Citation,
    CrossDocumentExtraction,
    FieldResult,
    ValidationReport,
)


# --------------------------------------------------------------------------- #
# Layout constants — kept here so future tweaks are one-stop.
# --------------------------------------------------------------------------- #

# A4-ish page (the highlighter uses the same dims). Using points; PyMuPDF
# default unit.
_PAGE_W = 595.0
_PAGE_H = 842.0
_MARGIN_X = 56.0
_MARGIN_Y = 64.0
_TEXT_W = _PAGE_W - 2 * _MARGIN_X

# Colors
_BLACK = (0.0, 0.0, 0.0)
_PASS_GREEN = (0.0, 0.55, 0.20)
_FAIL_RED = (0.78, 0.10, 0.10)
_MUTED = (0.40, 0.40, 0.40)

# Fonts (PyMuPDF base14 short names)
_FONT = "helv"
_FONT_BOLD = "hebo"


class ReportWriter:
    """Builds a self-contained verification report PDF.

    The writer is stateless; one instance per process is fine. Each
    `build_report` call produces a fresh PDF byte string.
    """

    async def build_report(
        self,
        *,
        job: Any,
        validation_report: ValidationReport,
        extraction: CrossDocumentExtraction,
        po_pdf_bytes: bytes,
        coc_pdf_bytes: bytes,
        run: Any = None,
    ) -> bytes:
        """Render the full report and return its bytes.

        Args:
          job:    A job-shaped object — duck-typed on `job_id`/`id`,
                  `status`, `submitted_by`, `submitted_at`, `completed_at`,
                  `lot_number`, `po_number`. Real production: `VerificationJobRow`.
                  Tests: `_JobState` from `tests/fakes/repos.py`.
          validation_report: The ValidationReport for the job.
          extraction: The full CrossDocumentExtraction (drives the citation
                      highlights on the appended source PDFs).
          po_pdf_bytes: Bytes of the Production Order PDF. Not modified.
          coc_pdf_bytes: Bytes of the COC PDF. Not modified.
          run: Optional extraction run record (duck-typed on `model`,
               `input_tokens`, `output_tokens`, `latency_ms`). When
               supplied, the summary page shows the API usage block.
        """
        report = pymupdf.open()
        try:
            self._render_summary_page(report, job, validation_report, run)
            self._render_field_detail_pages(report, validation_report)
            # NOTE: annotated PO + COC source views land in P3.C.2 (next
            # commit). The bytes are accepted in the signature now so the
            # endpoint contract is stable.
            _ = (po_pdf_bytes, coc_pdf_bytes, extraction)
            return report.tobytes()
        finally:
            report.close()

    # ------------------------------------------------------------------ #
    # Page builders
    # ------------------------------------------------------------------ #

    def _render_summary_page(
        self,
        report: pymupdf.Document,
        job: Any,
        vr: ValidationReport,
        run: Any,
    ) -> None:
        page = report.new_page(width=_PAGE_W, height=_PAGE_H)
        y = _MARGIN_Y

        # Header — title
        page.insert_text(
            (_MARGIN_X, y),
            "Streck QC Verification Report",
            fontname=_FONT_BOLD,
            fontsize=20,
            color=_BLACK,
        )
        y += 30

        # Overall outcome — color-coded, large
        overall = vr.overall_status
        outcome_color = _PASS_GREEN if overall == FieldStatus.PASS else _FAIL_RED
        page.insert_text(
            (_MARGIN_X, y),
            f"Overall: {overall.value}",
            fontname=_FONT_BOLD,
            fontsize=16,
            color=outcome_color,
        )
        y += 28

        # Job metadata block
        job_id = _job_id_str(job)
        rows: list[tuple[str, str]] = [
            ("Job ID", job_id),
            ("Status", str(getattr(job, "status", "—"))),
            ("Submitted by", str(getattr(job, "submitted_by", "—"))),
            ("Submitted at", _fmt_dt(getattr(job, "submitted_at", None))),
            ("Completed at", _fmt_dt(getattr(job, "completed_at", None))),
            ("Lot number", str(getattr(job, "lot_number", None) or "—")),
            ("PO number", str(getattr(job, "po_number", None) or "—")),
        ]
        y = _draw_kv_block(page, rows, y)

        # Totals block
        y += 12
        page.insert_text(
            (_MARGIN_X, y),
            "Field check totals",
            fontname=_FONT_BOLD,
            fontsize=13,
            color=_BLACK,
        )
        y += 20
        totals: list[tuple[str, str]] = [
            ("Fields checked", str(vr.fields_checked)),
            ("Fields passed", str(vr.fields_passed)),
            ("Fields failed", str(vr.fields_failed)),
            ("Low-confidence flags", str(vr.fields_with_low_confidence)),
            ("Validated at", _fmt_dt(vr.validated_at)),
        ]
        y = _draw_kv_block(page, totals, y)

        # Extraction-run block — optional; only if `run` was supplied
        if run is not None:
            y += 12
            page.insert_text(
                (_MARGIN_X, y),
                "Extraction call",
                fontname=_FONT_BOLD,
                fontsize=13,
                color=_BLACK,
            )
            y += 20
            run_rows: list[tuple[str, str]] = [
                ("Model", str(getattr(run, "model", "—"))),
                ("Input tokens", str(getattr(run, "input_tokens", "—"))),
                ("Output tokens", str(getattr(run, "output_tokens", "—"))),
                ("Cache read tokens", str(getattr(run, "cache_read_tokens", "—"))),
                ("Cache write tokens", str(getattr(run, "cache_write_tokens", "—"))),
                ("Latency (ms)", str(getattr(run, "latency_ms", "—"))),
            ]
            y = _draw_kv_block(page, run_rows, y)

        # Footer hint
        page.insert_text(
            (_MARGIN_X, _PAGE_H - 36),
            "Generated " + _fmt_dt(datetime.now(timezone.utc)) + ".  "
            "PO is the source of truth; COC is being verified.",
            fontname=_FONT,
            fontsize=8,
            color=_MUTED,
        )

    def _render_field_detail_pages(
        self,
        report: pymupdf.Document,
        vr: ValidationReport,
    ) -> None:
        """Lay each field result out one-after-the-other across pages.

        New page when a section would overflow the current one. Each
        section keeps its name + status + values + citations together so
        a reviewer can read one field in one place.
        """
        page = report.new_page(width=_PAGE_W, height=_PAGE_H)
        y = _MARGIN_Y
        page.insert_text(
            (_MARGIN_X, y),
            "Per-field detail",
            fontname=_FONT_BOLD,
            fontsize=16,
            color=_BLACK,
        )
        y += 28

        for fr in vr.field_results:
            block_h = _estimate_field_block_height(fr)
            if y + block_h > _PAGE_H - _MARGIN_Y:
                page = report.new_page(width=_PAGE_W, height=_PAGE_H)
                y = _MARGIN_Y
            y = _draw_field_section(page, fr, y)
            y += 10  # gap between sections

# --------------------------------------------------------------------------- #
# Module-level helpers (pure)
# --------------------------------------------------------------------------- #


def _job_id_str(job: Any) -> str:
    """Pull a job-id string off either an ORM row (`job_id`) or a fake (`job_id`).

    Falls back to ``id`` for hand-built test doubles.
    """
    for attr in ("job_id", "id"):
        v = getattr(job, attr, None)
        if v is not None:
            return str(v)
    return "—"


def _fmt_dt(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    if isinstance(dt, datetime):
        # Always render in UTC for audit clarity
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return str(dt)


def _draw_kv_block(
    page: pymupdf.Page,
    rows: list[tuple[str, str]],
    y: float,
    *,
    label_w: float = 130.0,
    line_h: float = 16.0,
) -> float:
    """Render a stack of `label : value` lines. Returns the next y-cursor."""
    for label, value in rows:
        page.insert_text(
            (_MARGIN_X, y),
            f"{label}:",
            fontname=_FONT_BOLD,
            fontsize=10,
            color=_MUTED,
        )
        page.insert_text(
            (_MARGIN_X + label_w, y),
            value,
            fontname=_FONT,
            fontsize=10,
            color=_BLACK,
        )
        y += line_h
    return y


def _estimate_field_block_height(fr: FieldResult) -> float:
    """Rough height (points) the field-detail section needs.

    Used only for page-break decisions; precision isn't important.
    """
    h = 0.0
    h += 22  # heading line (field name + status)
    h += 14  # comparison type / explanation header
    h += _wrap_text_height(fr.explanation, fontsize=10) + 4
    # PO + COC value lines
    h += 14  # "Production Order"
    h += 14  # value line
    if fr.po_raw_value and fr.po_raw_value != fr.po_value:
        h += 14
    h += 14  # "Certificate of Compliance"
    h += 14  # value line
    if fr.coc_raw_value and fr.coc_raw_value != fr.coc_value:
        h += 14
    # Citations
    if fr.po_citation is not None:
        h += 14 + _wrap_text_height(fr.po_citation.cited_text, fontsize=9)
    if fr.coc_citation is not None:
        h += 14 + _wrap_text_height(fr.coc_citation.cited_text, fontsize=9)
    return h


def _wrap_text_height(text: Optional[str], *, fontsize: float, line_h: float = 12.0) -> float:
    """Estimate the height needed to lay `text` out as wrapped lines in
    `_TEXT_W` at `fontsize`. Conservative — overestimates slightly so we
    don't clip.
    """
    if not text:
        return 0.0
    # Heuristic: ~0.5 * fontsize chars per point of width on average for helv.
    chars_per_line = max(40, int(_TEXT_W / (fontsize * 0.5)))
    lines = max(1, (len(text) + chars_per_line - 1) // chars_per_line)
    return lines * line_h


def _draw_field_section(page: pymupdf.Page, fr: FieldResult, y: float) -> float:
    """Render one field's result block. Returns the next y-cursor."""
    # Heading: "field_name — STATUS"
    status_color = _PASS_GREEN if fr.status == FieldStatus.PASS else _FAIL_RED
    page.insert_text(
        (_MARGIN_X, y),
        fr.field_name,
        fontname=_FONT_BOLD,
        fontsize=13,
        color=_BLACK,
    )
    # Status badge at the right
    page.insert_text(
        (_MARGIN_X + _TEXT_W - 70, y),
        fr.status.value,
        fontname=_FONT_BOLD,
        fontsize=13,
        color=status_color,
    )
    y += 18

    page.insert_text(
        (_MARGIN_X, y),
        f"Comparison: {fr.comparison_type.value}"
        + ("   (low confidence)" if fr.low_confidence_flag else ""),
        fontname=_FONT,
        fontsize=9,
        color=_MUTED,
    )
    y += 14

    # Explanation
    y = _draw_wrapped(page, fr.explanation, y, fontsize=10, color=_BLACK)
    y += 4

    # PO block
    y = _draw_doc_value_block(
        page, "Production Order", fr.po_value, fr.po_raw_value, fr.po_citation, y
    )
    # COC block
    y = _draw_doc_value_block(
        page, "Certificate of Compliance", fr.coc_value, fr.coc_raw_value, fr.coc_citation, y
    )
    return y


def _draw_doc_value_block(
    page: pymupdf.Page,
    label: str,
    value: Optional[str],
    raw: Optional[str],
    citation: Optional[Citation],
    y: float,
) -> float:
    page.insert_text(
        (_MARGIN_X, y),
        label,
        fontname=_FONT_BOLD,
        fontsize=10,
        color=_MUTED,
    )
    y += 13
    page.insert_text(
        (_MARGIN_X + 16, y),
        f"value: {value if value is not None else '—'}",
        fontname=_FONT,
        fontsize=10,
        color=_BLACK,
    )
    y += 13
    if raw is not None and raw != value:
        page.insert_text(
            (_MARGIN_X + 16, y),
            f"raw:   {raw}",
            fontname=_FONT,
            fontsize=10,
            color=_MUTED,
        )
        y += 13
    if citation is not None:
        page.insert_text(
            (_MARGIN_X + 16, y),
            f"citation: page {citation.page_number}",
            fontname=_FONT,
            fontsize=9,
            color=_MUTED,
        )
        y += 12
        y = _draw_wrapped(
            page,
            f"“{citation.cited_text}”",
            y,
            fontsize=9,
            color=_MUTED,
            indent=16,
        )
    return y


def _draw_wrapped(
    page: pymupdf.Page,
    text: Optional[str],
    y: float,
    *,
    fontsize: float,
    color: tuple,
    indent: float = 0.0,
    line_h: float = 12.0,
) -> float:
    if not text:
        return y
    x = _MARGIN_X + indent
    width = _TEXT_W - indent
    # `insert_textbox` handles wrapping for us. Compute a generous height.
    box_h = _wrap_text_height(text, fontsize=fontsize, line_h=line_h) + line_h
    rect = pymupdf.Rect(x, y, x + width, y + box_h)
    page.insert_textbox(
        rect,
        text,
        fontname=_FONT,
        fontsize=fontsize,
        color=color,
        align=0,
    )
    return y + box_h
