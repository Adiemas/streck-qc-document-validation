"""Single source of truth for the extraction schema.

These Pydantic models drive:
  - Claude's structured output (via output_format)
  - API request/response validation
  - Database column derivation
  - TypeScript types (via codegen if needed)

DO NOT modify these without also updating:
  - app/models/db.py (SQLAlchemy ORM)
  - migrations/0001_initial.sql
  - The C# record equivalents in Streck.QC.Domain/Models/ (file 06)
  - validation_rules.yaml (if a new field is added)
  - The system prompt that mentions field names

Canonical definitions: docs/04_DATA_MODELS_AND_SCHEMAS.md §2.

Hard invariants encoded here:
  - PASS/FAIL is binary. No severity.
  - `value` is the normalized comparison form. `raw_value_seen` is verbatim
    from the PDF; never altered.
  - Production Order is the source of truth.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.enums import ComparisonType, FieldStatus, ResolutionAction


# ============================================================
# Core extraction primitives
# ============================================================


class Citation(BaseModel):
    """Reference back to the source location in the PDF.

    Returned by Claude for every extracted field when citations are enabled.
    """

    document_type: str = Field(
        description="'production_order' or 'coc' — which document the citation refers to"
    )
    page_number: int = Field(ge=1, description="1-indexed page number on the source PDF")
    cited_text: str = Field(
        description=(
            "Verbatim text from the PDF, exactly as Claude saw it. Used both for audit "
            "display and for locating the region on the page in the highlight viewer."
        )
    )
    quote_start_char: Optional[int] = Field(default=None)
    quote_end_char: Optional[int] = Field(default=None)


class ExtractedField(BaseModel):
    """One field extracted from one document.

    Invariants:
      - `value` is the NORMALIZED form used for comparison.
      - `raw_value_seen` is the VERBATIM string from the PDF, never altered.
      - Source PDFs are never modified — normalization only affects `value`.
    """

    field_name: str = Field(description="Stable identifier (e.g., 'expiration_date')")
    value: Optional[str] = Field(description="Normalized form. None if absent on the document.")
    raw_value_seen: Optional[str] = Field(
        default=None,
        description="Verbatim PDF text. Always preserved; never modified.",
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Claude's self-reported confidence.")
    citation: Optional[Citation] = Field(default=None)


# ============================================================
# Document-specific extraction models
# ============================================================


class ProductionOrderExtraction(BaseModel):
    """Structured extraction of the Production Order PDF (SOURCE OF TRUTH)."""

    lot_number: ExtractedField
    product_code: ExtractedField
    product_name: ExtractedField
    manufacture_date: ExtractedField
    expiration_date: ExtractedField
    completion_date: ExtractedField
    quantity_produced: ExtractedField
    unit_of_measure: ExtractedField
    po_number: ExtractedField
    customer_name: Optional[ExtractedField] = None


class COCExtraction(BaseModel):
    """Structured extraction of the Certification of Compliance PDF (being VERIFIED)."""

    lot_number: ExtractedField
    product_code: ExtractedField
    product_name: ExtractedField
    manufacture_date: ExtractedField
    expiration_date: ExtractedField
    completion_date: ExtractedField
    quantity_produced: ExtractedField
    unit_of_measure: ExtractedField
    customer_name: ExtractedField
    po_number_reference: Optional[ExtractedField] = Field(
        default=None,
        description="COC may reference the PO number with prefix/suffix conventions",
    )
    qc_approver: ExtractedField
    coc_issue_date: ExtractedField


class CrossDocumentExtraction(BaseModel):
    """The complete response from a single-call Claude extraction over both PDFs."""

    production_order: ProductionOrderExtraction
    coc: COCExtraction
    extraction_notes: Optional[str] = Field(default=None)


# ============================================================
# Validation outputs
# ============================================================


class FieldResult(BaseModel):
    """Per-field PASS/FAIL outcome from the validation engine."""

    field_name: str
    status: FieldStatus
    po_value: Optional[str] = None
    coc_value: Optional[str] = None
    po_raw_value: Optional[str] = None
    coc_raw_value: Optional[str] = None
    comparison_type: ComparisonType
    explanation: str
    po_citation: Optional[Citation] = None
    coc_citation: Optional[Citation] = None
    low_confidence_flag: bool = False


class ValidationReport(BaseModel):
    """Aggregate result of running the validation engine on a job."""

    job_id: str
    overall_status: FieldStatus
    field_results: list[FieldResult]
    fields_checked: int
    fields_passed: int
    fields_failed: int
    fields_with_low_confidence: int = 0
    validated_at: datetime


# ============================================================
# Domain objects (job lifecycle)
# ============================================================


class VerificationJob(BaseModel):
    """Top-level job record."""

    job_id: str
    status: str  # PENDING, EXTRACTING, ..., PASSED, FAILED, RESOLVED, CANCELLED
    submitted_by: str
    submitted_at: datetime
    completed_at: Optional[datetime] = None
    lot_number: Optional[str] = None
    po_number: Optional[str] = None
    po_blob_url: str
    coc_blob_url: str
    error_message: Optional[str] = None
    retry_count: int = 0


class Discrepancy(BaseModel):
    """Persisted record of a failed field, with reviewer context."""

    discrepancy_id: str
    job_id: str
    field_name: str
    po_value: Optional[str]
    coc_value: Optional[str]
    comparison_type: ComparisonType
    explanation: str
    po_citation: Optional[Citation] = None
    coc_citation: Optional[Citation] = None
    low_confidence_flag: bool = False
    status: str = "OPEN"
    resolution_action: Optional[ResolutionAction] = None
    resolution_notes: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class AuditEvent(BaseModel):
    """Append-only audit log entry."""

    audit_id: int
    job_id: Optional[str]
    actor: str
    action: str
    payload: dict[str, Any]
    occurred_at: datetime
