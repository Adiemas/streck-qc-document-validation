# 04 — Data Models & Schemas
## Streck QC Document Verification System

> Purpose of this file: Single source of truth for the data model used by every layer of the system. Pydantic models (Python), C# records, JSON Schema (what Claude sees), SQL DDL (what PostgreSQL stores), and YAML config (what QC tunes) are all defined here. **If any model changes, all four representations must be updated consistently.**

---

## 1. Conceptual Field Map

These are the fields the QC team typically cares about across both documents. Confirm against actual Streck PO and COC templates and prune/extend as needed.

| Field | PO has | COC has | V1 comparison rule | Notes |
|---|---|---|---|---|
| `lot_number` | ✅ source of truth | ✅ | `exact` | The primary identifier; mismatch is critical to catch |
| `product_code` | ✅ source of truth | ✅ | `exact` | SKU |
| `product_name` | ✅ source of truth | ✅ | `semantic` | Allows whitespace/casing variation |
| `manufacture_date` | ✅ source of truth | ✅ | `date` | Normalize to ISO 8601 |
| `expiration_date` | ✅ source of truth | ✅ | `date` | **Primary use case for normalization** |
| `completion_date` | ✅ source of truth | ✅ | `date` | When production was finalized |
| `quantity_produced` | ✅ source of truth | ✅ | `numeric` | Strip commas, whitespace |
| `unit_of_measure` | ✅ source of truth | ✅ | `exact` | e.g., "vials", "mL", "tubes" |
| `customer_name` | optional | ✅ | `semantic` | |
| `po_number` | ✅ | ✅ (often as reference) | `prefix` | COC may add prefix/suffix |
| `qc_approver` | n/a | ✅ COC-only | n/a | Captured but not compared |
| `coc_issue_date` | n/a | ✅ COC-only | n/a | Captured but not compared |

**Production Order is always the source of truth.** No field flips this assumption.

---

## 2. Pydantic Models (Python — Source of Truth)

```python
# app/models/extraction.py
"""
Single source of truth for the extraction schema.

These Pydantic models drive:
  - Claude's structured output (via output_format)
  - API request/response validation
  - Database column derivation
  - TypeScript types (via codegen if needed)

DO NOT modify these without also updating:
  - app/models/db.py (SQLAlchemy ORM)
  - The C# record equivalents in Streck.QC.Domain/Models/
  - validation_rules.yaml (if a new field is added)
  - The system prompt that mentions field names
"""
from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ============================================================
# Enums
# ============================================================

class FieldStatus(str, Enum):
    """Binary outcome — no severity, no priority. By design."""
    PASS = "PASS"
    FAIL = "FAIL"


class ComparisonType(str, Enum):
    """Comparison strategies supported by the validation engine."""
    EXACT = "exact"
    SEMANTIC = "semantic"           # whitespace/case-insensitive
    DATE = "date"                   # normalize → ISO → compare
    NUMERIC = "numeric"             # strip non-numeric → compare as decimal
    PREFIX = "prefix"               # one starts with the other


class ResolutionAction(str, Enum):
    """Possible reviewer actions on a failed field."""
    COC_INCORRECT = "COC_INCORRECT"          # COC value is wrong; needs correction
    REQUEST_REISSUE = "REQUEST_REISSUE"      # Trigger a COC reissue process
    FALSE_POSITIVE = "FALSE_POSITIVE"        # Extraction misread; not a real mismatch
    ESCALATED = "ESCALATED"                  # Bumped to QC lead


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
    page_number: int = Field(
        ge=1,
        description="1-indexed page number on the source PDF"
    )
    cited_text: str = Field(
        description="Verbatim text from the PDF, exactly as Claude saw it. "
                    "Used both for audit display and for locating the region "
                    "on the page in the highlight viewer."
    )
    quote_start_char: Optional[int] = Field(
        default=None,
        description="Optional character offset where the quote starts on the page"
    )
    quote_end_char: Optional[int] = Field(
        default=None,
        description="Optional character offset where the quote ends on the page"
    )


class ExtractedField(BaseModel):
    """One field extracted from one document.

    Critical invariants:
      - `value` is the NORMALIZED form used for comparison (ISO 8601 dates,
        canonical decimal numerics, etc.)
      - `raw_value_seen` is the VERBATIM string from the PDF, never altered
      - Source PDFs are never modified — normalization only affects `value`
    """
    field_name: str = Field(
        description="Stable identifier for this field (e.g., 'expiration_date')"
    )
    value: Optional[str] = Field(
        description="Normalized form used for comparison. None if absent on the document."
    )
    raw_value_seen: Optional[str] = Field(
        default=None,
        description="Verbatim text from the PDF before any normalization. "
                    "Always preserved; never modified."
    )
    confidence: float = Field(
        ge=0.0, le=1.0,
        description="Claude's self-reported confidence in this extraction. "
                    "Used by the validation engine to flag low-confidence cases "
                    "for human review even when values match."
    )
    citation: Optional[Citation] = Field(
        default=None,
        description="Source location reference. Should be populated for any "
                    "field where value is not None."
    )


# ============================================================
# Document-specific extraction models
# ============================================================

class ProductionOrderExtraction(BaseModel):
    """Structured extraction of the Production Order PDF.

    The Production Order is the SOURCE OF TRUTH in this system.
    """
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
    """Structured extraction of the Certification of Compliance PDF.

    The COC is what's being VERIFIED against the Production Order.
    """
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
        description="COC may reference the PO number with prefix/suffix conventions"
    )
    qc_approver: ExtractedField
    coc_issue_date: ExtractedField


class CrossDocumentExtraction(BaseModel):
    """The complete response from a single-call Claude extraction over both PDFs."""
    production_order: ProductionOrderExtraction
    coc: COCExtraction
    extraction_notes: Optional[str] = Field(
        default=None,
        description="Free-text notes from Claude about anomalies, illegibility, "
                    "or other observations worth surfacing to a reviewer."
    )


# ============================================================
# Validation outputs
# ============================================================

class FieldResult(BaseModel):
    """Per-field PASS/FAIL outcome from the validation engine.

    No severity tiering. A field either matches or it doesn't.
    """
    field_name: str
    status: FieldStatus
    po_value: Optional[str] = Field(description="PO's normalized value")
    coc_value: Optional[str] = Field(description="COC's normalized value")
    po_raw_value: Optional[str] = Field(description="PO's verbatim text")
    coc_raw_value: Optional[str] = Field(description="COC's verbatim text")
    comparison_type: ComparisonType
    explanation: str = Field(
        description="Human-readable explanation of why this field passed or failed"
    )
    po_citation: Optional[Citation] = None
    coc_citation: Optional[Citation] = None
    low_confidence_flag: bool = Field(
        default=False,
        description="True if either side had confidence below threshold, "
                    "even if values matched. Indicates 'reviewer should still look at this'."
    )


class ValidationReport(BaseModel):
    """Aggregate result of running the validation engine on a job."""
    job_id: str
    overall_status: str = Field(description="'PASSED' or 'FAILED'")
    field_results: list[FieldResult]
    fields_checked: int
    fields_passed: int
    fields_failed: int
    fields_with_low_confidence: int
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
    lot_number: Optional[str] = None       # denormalized for fast lookup
    po_number: Optional[str] = None        # denormalized for fast lookup
    po_blob_url: str
    coc_blob_url: str
    error_message: Optional[str] = None
    retry_count: int = 0


class Discrepancy(BaseModel):
    """A persisted record of a failed field, with reviewer context."""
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
    status: str = "OPEN"  # OPEN, IN_REVIEW, RESOLVED
    resolution_action: Optional[ResolutionAction] = None
    resolution_notes: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class AuditEvent(BaseModel):
    """Append-only audit log entry."""
    audit_id: int
    job_id: Optional[str]
    actor: str  # user_id or 'system'
    action: str  # 'EXTRACTION_COMPLETE', 'FIELD_RESOLVED', etc.
    payload: dict
    occurred_at: datetime
```

---

## 3. C# Record Equivalents

```csharp
// Streck.QC.Domain/Models/Extraction.cs
//
// PYTHON DEVELOPER NOTE:
//   - C# `record` ≈ Python's @dataclass with immutability built in
//   - C# `X?` ≈ Python's `Optional[X]`
//   - C# `IReadOnlyList<T>` ≈ Python's `list[T]` (immutable interface)
//   - C# attributes [JsonPropertyName] map field names for snake_case JSON
//
// MUST BE KEPT IN SYNC WITH:
//   - app/models/extraction.py (Pydantic)
//   - The SQL schema below
//   - validation_rules.yaml field references

using System.Text.Json.Serialization;

namespace Streck.QC.Domain.Models;

// ============================================================
// Enums
// ============================================================

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum FieldStatus
{
    PASS,
    FAIL
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ComparisonType
{
    [JsonStringEnumMemberName("exact")] Exact,
    [JsonStringEnumMemberName("semantic")] Semantic,
    [JsonStringEnumMemberName("date")] Date,
    [JsonStringEnumMemberName("numeric")] Numeric,
    [JsonStringEnumMemberName("prefix")] Prefix
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ResolutionAction
{
    COC_INCORRECT,
    REQUEST_REISSUE,
    FALSE_POSITIVE,
    ESCALATED
}

// ============================================================
// Core extraction primitives
// ============================================================

public record Citation(
    [property: JsonPropertyName("document_type")] string DocumentType,
    [property: JsonPropertyName("page_number")] int PageNumber,
    [property: JsonPropertyName("cited_text")] string CitedText,
    [property: JsonPropertyName("quote_start_char")] int? QuoteStartChar = null,
    [property: JsonPropertyName("quote_end_char")] int? QuoteEndChar = null
);

public record ExtractedField(
    [property: JsonPropertyName("field_name")] string FieldName,
    [property: JsonPropertyName("value")] string? Value,
    [property: JsonPropertyName("confidence")] double Confidence,
    [property: JsonPropertyName("citation")] Citation? Citation = null,
    [property: JsonPropertyName("raw_value_seen")] string? RawValueSeen = null
);

// ============================================================
// Document-specific extraction models
// ============================================================

public record ProductionOrderExtraction(
    [property: JsonPropertyName("lot_number")]        ExtractedField LotNumber,
    [property: JsonPropertyName("product_code")]      ExtractedField ProductCode,
    [property: JsonPropertyName("product_name")]      ExtractedField ProductName,
    [property: JsonPropertyName("manufacture_date")]  ExtractedField ManufactureDate,
    [property: JsonPropertyName("expiration_date")]   ExtractedField ExpirationDate,
    [property: JsonPropertyName("completion_date")]   ExtractedField CompletionDate,
    [property: JsonPropertyName("quantity_produced")] ExtractedField QuantityProduced,
    [property: JsonPropertyName("unit_of_measure")]   ExtractedField UnitOfMeasure,
    [property: JsonPropertyName("po_number")]         ExtractedField PoNumber,
    [property: JsonPropertyName("customer_name")]     ExtractedField? CustomerName = null
);

public record COCExtraction(
    [property: JsonPropertyName("lot_number")]           ExtractedField LotNumber,
    [property: JsonPropertyName("product_code")]         ExtractedField ProductCode,
    [property: JsonPropertyName("product_name")]         ExtractedField ProductName,
    [property: JsonPropertyName("manufacture_date")]     ExtractedField ManufactureDate,
    [property: JsonPropertyName("expiration_date")]      ExtractedField ExpirationDate,
    [property: JsonPropertyName("completion_date")]      ExtractedField CompletionDate,
    [property: JsonPropertyName("quantity_produced")]    ExtractedField QuantityProduced,
    [property: JsonPropertyName("unit_of_measure")]      ExtractedField UnitOfMeasure,
    [property: JsonPropertyName("customer_name")]        ExtractedField CustomerName,
    [property: JsonPropertyName("po_number_reference")]  ExtractedField? PoNumberReference,
    [property: JsonPropertyName("qc_approver")]          ExtractedField QcApprover,
    [property: JsonPropertyName("coc_issue_date")]       ExtractedField CocIssueDate
);

public record CrossDocumentExtraction(
    [property: JsonPropertyName("production_order")] ProductionOrderExtraction ProductionOrder,
    [property: JsonPropertyName("coc")] COCExtraction Coc,
    [property: JsonPropertyName("extraction_notes")] string? ExtractionNotes = null
);

// ============================================================
// Validation outputs
// ============================================================

public record FieldResult(
    string FieldName,
    FieldStatus Status,
    string? PoValue,
    string? CocValue,
    string? PoRawValue,
    string? CocRawValue,
    ComparisonType ComparisonType,
    string Explanation,
    Citation? PoCitation = null,
    Citation? CocCitation = null,
    bool LowConfidenceFlag = false
);

public record ValidationReport(
    string JobId,
    string OverallStatus,
    IReadOnlyList<FieldResult> FieldResults,
    int FieldsChecked,
    int FieldsPassed,
    int FieldsFailed,
    int FieldsWithLowConfidence,
    DateTime ValidatedAt
);

// ============================================================
// Domain objects (job lifecycle)
// ============================================================

public record VerificationJob(
    Guid JobId,
    string Status,
    string SubmittedBy,
    DateTime SubmittedAt,
    DateTime? CompletedAt,
    string? LotNumber,
    string? PoNumber,
    string PoBlobUrl,
    string CocBlobUrl,
    string? ErrorMessage,
    int RetryCount
);

public record Discrepancy(
    Guid DiscrepancyId,
    Guid JobId,
    string FieldName,
    string? PoValue,
    string? CocValue,
    ComparisonType ComparisonType,
    string Explanation,
    Citation? PoCitation,
    Citation? CocCitation,
    bool LowConfidenceFlag,
    string Status,
    ResolutionAction? ResolutionAction,
    string? ResolutionNotes,
    string? ResolvedBy,
    DateTime? ResolvedAt,
    DateTime CreatedAt
);

public record AuditEvent(
    long AuditId,
    Guid? JobId,
    string Actor,
    string Action,
    Dictionary<string, object> Payload,
    DateTime OccurredAt
);
```

---

## 4. JSON Schema (What Claude Actually Sees)

This is the schema passed to Claude's `output_format` parameter. Generated from Pydantic; the C# implementation should produce the same JSON.

```jsonc
{
  "type": "object",
  "properties": {
    "production_order": {
      "type": "object",
      "properties": {
        "lot_number":        { "$ref": "#/$defs/extracted_field" },
        "product_code":      { "$ref": "#/$defs/extracted_field" },
        "product_name":      { "$ref": "#/$defs/extracted_field" },
        "manufacture_date":  { "$ref": "#/$defs/extracted_field" },
        "expiration_date":   { "$ref": "#/$defs/extracted_field" },
        "completion_date":   { "$ref": "#/$defs/extracted_field" },
        "quantity_produced": { "$ref": "#/$defs/extracted_field" },
        "unit_of_measure":   { "$ref": "#/$defs/extracted_field" },
        "po_number":         { "$ref": "#/$defs/extracted_field" },
        "customer_name":     { "$ref": "#/$defs/extracted_field" }
      },
      "required": [
        "lot_number", "product_code", "product_name",
        "manufacture_date", "expiration_date", "completion_date",
        "quantity_produced", "unit_of_measure", "po_number"
      ],
      "additionalProperties": false
    },
    "coc": {
      "type": "object",
      "properties": {
        "lot_number":           { "$ref": "#/$defs/extracted_field" },
        "product_code":         { "$ref": "#/$defs/extracted_field" },
        "product_name":         { "$ref": "#/$defs/extracted_field" },
        "manufacture_date":     { "$ref": "#/$defs/extracted_field" },
        "expiration_date":      { "$ref": "#/$defs/extracted_field" },
        "completion_date":      { "$ref": "#/$defs/extracted_field" },
        "quantity_produced":    { "$ref": "#/$defs/extracted_field" },
        "unit_of_measure":      { "$ref": "#/$defs/extracted_field" },
        "customer_name":        { "$ref": "#/$defs/extracted_field" },
        "po_number_reference":  { "$ref": "#/$defs/extracted_field" },
        "qc_approver":          { "$ref": "#/$defs/extracted_field" },
        "coc_issue_date":       { "$ref": "#/$defs/extracted_field" }
      },
      "required": [
        "lot_number", "product_code", "product_name",
        "manufacture_date", "expiration_date", "completion_date",
        "quantity_produced", "unit_of_measure", "customer_name",
        "qc_approver", "coc_issue_date"
      ],
      "additionalProperties": false
    },
    "extraction_notes": { "type": ["string", "null"] }
  },
  "required": ["production_order", "coc"],
  "additionalProperties": false,
  "$defs": {
    "extracted_field": {
      "type": "object",
      "properties": {
        "field_name":      { "type": "string" },
        "value":           { "type": ["string", "null"] },
        "raw_value_seen":  { "type": ["string", "null"] },
        "confidence":      { "type": "number", "minimum": 0, "maximum": 1 },
        "citation": {
          "anyOf": [
            { "$ref": "#/$defs/citation" },
            { "type": "null" }
          ]
        }
      },
      "required": ["field_name", "value", "confidence"],
      "additionalProperties": false
    },
    "citation": {
      "type": "object",
      "properties": {
        "document_type": {
          "type": "string",
          "enum": ["production_order", "coc"]
        },
        "page_number": { "type": "integer", "minimum": 1 },
        "cited_text":  { "type": "string" },
        "quote_start_char": { "type": ["integer", "null"] },
        "quote_end_char":   { "type": ["integer", "null"] }
      },
      "required": ["document_type", "page_number", "cited_text"],
      "additionalProperties": false
    }
  }
}
```

---

## 5. PostgreSQL DDL

```sql
-- ============================================================
-- verification_jobs — one row per upload pair
-- ============================================================
CREATE TABLE verification_jobs (
    job_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    status           VARCHAR(32) NOT NULL,             -- PENDING, EXTRACTING, ..., PASSED, FAILED
    submitted_by     VARCHAR(128) NOT NULL,            -- user_id / email
    submitted_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at     TIMESTAMPTZ,
    lot_number       VARCHAR(64),                       -- denormalized for fast lookup
    po_number        VARCHAR(64),
    po_blob_url      TEXT NOT NULL,
    coc_blob_url     TEXT NOT NULL,
    error_message    TEXT,
    retry_count      INT NOT NULL DEFAULT 0
);

CREATE INDEX idx_jobs_status     ON verification_jobs(status);
CREATE INDEX idx_jobs_lot        ON verification_jobs(lot_number);
CREATE INDEX idx_jobs_submitted  ON verification_jobs(submitted_at DESC);

-- ============================================================
-- extraction_runs — raw Claude responses for replay + audit
-- ============================================================
CREATE TABLE extraction_runs (
    run_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id              UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    model               VARCHAR(64) NOT NULL,
    input_tokens        INT NOT NULL,
    output_tokens       INT NOT NULL,
    cache_read_tokens   INT NOT NULL DEFAULT 0,
    cache_write_tokens  INT NOT NULL DEFAULT 0,
    latency_ms          INT NOT NULL,
    raw_response        JSONB NOT NULL,                  -- full Claude response, preserved verbatim
    parsed_response     JSONB NOT NULL,                  -- CrossDocumentExtraction
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_runs_job ON extraction_runs(job_id);

-- ============================================================
-- extracted_fields — flattened, one row per (job, document, field)
-- ============================================================
CREATE TABLE extracted_fields (
    field_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    document_type   VARCHAR(32) NOT NULL,                 -- 'production_order' | 'coc'
    field_name      VARCHAR(64) NOT NULL,
    field_value     TEXT,                                 -- normalized value
    raw_value_seen  TEXT,                                 -- verbatim text from PDF
    confidence      NUMERIC(4,3) NOT NULL,                -- 0.000 - 1.000
    citation        JSONB,                                -- Citation object
    UNIQUE (job_id, document_type, field_name)
);

CREATE INDEX idx_fields_job_doc ON extracted_fields(job_id, document_type);
CREATE INDEX idx_fields_low_conf ON extracted_fields(job_id)
    WHERE confidence < 0.8;

-- ============================================================
-- field_results — per-field PASS/FAIL outcomes from validation
-- ============================================================
CREATE TABLE field_results (
    result_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id              UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    field_name          VARCHAR(64) NOT NULL,
    status              VARCHAR(8)  NOT NULL,             -- 'PASS' or 'FAIL'
    comparison_type     VARCHAR(32) NOT NULL,
    explanation         TEXT,
    low_confidence_flag BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (job_id, field_name)
);

CREATE INDEX idx_results_job_status ON field_results(job_id, status);

-- ============================================================
-- discrepancies — failed field records with reviewer context
-- ============================================================
CREATE TABLE discrepancies (
    discrepancy_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id             UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    field_name         VARCHAR(64) NOT NULL,
    po_value           TEXT,
    coc_value          TEXT,
    po_raw_value       TEXT,
    coc_raw_value      TEXT,
    comparison_type    VARCHAR(32) NOT NULL,
    explanation        TEXT NOT NULL,
    po_citation        JSONB,
    coc_citation       JSONB,
    low_confidence_flag BOOLEAN NOT NULL DEFAULT FALSE,
    status             VARCHAR(32) NOT NULL DEFAULT 'OPEN',  -- OPEN, IN_REVIEW, RESOLVED
    resolution_action  VARCHAR(32),                          -- COC_INCORRECT, REQUEST_REISSUE, FALSE_POSITIVE, ESCALATED
    resolution_notes   TEXT,
    resolved_by        VARCHAR(128),
    resolved_at        TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_disc_job    ON discrepancies(job_id);
CREATE INDEX idx_disc_status ON discrepancies(status);

-- ============================================================
-- audit_log — append-only event stream
-- ============================================================
CREATE TABLE audit_log (
    audit_id     BIGSERIAL PRIMARY KEY,
    job_id       UUID REFERENCES verification_jobs(job_id) ON DELETE SET NULL,
    actor        VARCHAR(128) NOT NULL,                    -- user_id or 'system'
    action       VARCHAR(64) NOT NULL,
    payload      JSONB,
    occurred_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_job  ON audit_log(job_id, occurred_at);
CREATE INDEX idx_audit_time ON audit_log(occurred_at DESC);

-- ============================================================
-- extraction_failures — quarantine for schema-violation cases
-- ============================================================
CREATE TABLE extraction_failures (
    failure_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID REFERENCES verification_jobs(job_id),
    raw_response    JSONB,
    schema_version  VARCHAR(64),
    error_message   TEXT,
    retry_count     INT NOT NULL DEFAULT 0,
    triaged_at      TIMESTAMPTZ,
    triaged_by      VARCHAR(128),
    triage_notes    TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

## 6. Validation Rules (YAML — User-Editable Config)

```yaml
# config/validation_rules.yaml
#
# Field-by-field comparison rules. Editable by the QC team; hot-reloaded on save.
#
# IMPORTANT:
#   - No severity tiering. Every rule is binary PASS/FAIL.
#   - Production Order is always the source of truth.
#   - Adding a new rule requires the corresponding field to exist in the
#     extraction schema (see app/models/extraction.py)

rules:
  - field: lot_number
    comparison: exact
    description: "Lot numbers must match exactly across both documents."

  - field: product_code
    comparison: exact
    description: "SKU codes must match exactly."

  - field: product_name
    comparison: semantic
    description: "Allow minor formatting differences (e.g., trademark symbols, whitespace, casing)."

  - field: manufacture_date
    comparison: date
    description: "Normalize both sides to ISO 8601 and compare."

  - field: expiration_date
    comparison: date
    description: "Normalize both sides to ISO 8601 and compare. Primary use case."

  - field: completion_date
    comparison: date
    description: "Normalize both sides to ISO 8601 and compare."

  - field: quantity_produced
    comparison: numeric
    description: "Strip commas and whitespace; compare canonical decimal forms."

  - field: unit_of_measure
    comparison: exact
    description: "e.g., 'vials', 'mL', 'tubes'."

  - field: po_number
    comparison: prefix
    description: "COC may reference PO with prefix like 'PO-' or order suffix. Either side may be a prefix of the other."

confidence_thresholds:
  # Confidence levels below which the field is flagged for review even if values match.
  # No severity tiering — these affect ROUTING (auto-pass vs requires-review),
  # not severity classification.
  auto_pass: 0.85          # >= this: trust the extraction
  require_review_below: 0.65  # < this: flag for human review even if matched
```

---

## 7. API Request / Response Shapes

### 7.1 POST /api/verifications

**Request (multipart/form-data):**
```
po_file:  binary PDF
coc_file: binary PDF
```

**Response (202 Accepted):**
```json
{
  "job_id": "5a3f9c7e-...",
  "status": "PENDING",
  "status_url": "/api/verifications/5a3f9c7e-..."
}
```

### 7.2 GET /api/verifications/{job_id}

**Response (200 OK, job complete):**
```json
{
  "job_id": "5a3f9c7e-...",
  "status": "FAILED",
  "submitted_by": "jdoe@streck.com",
  "submitted_at": "2026-05-18T14:32:00Z",
  "completed_at": "2026-05-18T14:32:14Z",
  "lot_number": "12345-A",
  "po_number": "PO-987654",
  "extraction": { /* CrossDocumentExtraction */ },
  "field_results": [
    {
      "field_name": "lot_number",
      "status": "PASS",
      "po_value": "12345-A",
      "coc_value": "12345-A",
      "comparison_type": "exact",
      "explanation": "Matched exactly."
    },
    {
      "field_name": "expiration_date",
      "status": "FAIL",
      "po_value": "2027-03-15",
      "coc_value": "2027-03-25",
      "po_raw_value": "03/15/2027",
      "coc_raw_value": "25-Mar-2027",
      "comparison_type": "date",
      "explanation": "Normalized dates differ: PO=2027-03-15 vs COC=2027-03-25.",
      "po_citation": { /* Citation */ },
      "coc_citation": { /* Citation */ }
    }
  ],
  "discrepancies": [ /* corresponding Discrepancy records */ ]
}
```

### 7.3 PATCH /api/field_results/{result_id}

**Request:**
```json
{
  "resolution_action": "FALSE_POSITIVE",
  "resolution_notes": "The COC template strips the '-A' suffix from lot numbers; not a real mismatch."
}
```

**Response (200 OK):**
```json
{
  "result_id": "...",
  "status": "RESOLVED",
  "resolved_by": "mreeves@streck.com",
  "resolved_at": "2026-05-18T15:47:00Z"
}
```

---

## 8. Python ↔ C# ↔ SQL Cheat Sheet

| Concept | Python (Pydantic) | C# (record) | SQL (PostgreSQL) |
|---|---|---|---|
| String | `str` | `string` | `VARCHAR` / `TEXT` |
| Optional string | `Optional[str]` | `string?` | `VARCHAR NULL` |
| Integer | `int` | `int` / `long` | `INT` / `BIGINT` |
| Decimal | `Decimal` | `decimal` | `NUMERIC(p, s)` |
| Bool | `bool` | `bool` | `BOOLEAN` |
| Datetime (UTC) | `datetime` | `DateTime` | `TIMESTAMPTZ` |
| UUID | `str` or `UUID` | `Guid` | `UUID` |
| Enum | `str, Enum` subclass | `enum` + `JsonStringEnumConverter` | `VARCHAR` with CHECK |
| List | `list[X]` | `IReadOnlyList<X>` | `[]` array or separate table |
| Free-form JSON | `dict` / `Any` | `Dictionary<string, object>` / `JsonElement` | `JSONB` |
| Optional foreign key | `Optional[UUID]` | `Guid?` | `UUID NULL REFERENCES ...` |

---

## 9. Schema Evolution Rules

When adding or modifying a field:

1. **Update Pydantic first** (`app/models/extraction.py`) — this is the source of truth.
2. **Update C# records** (`Streck.QC.Domain/Models/Extraction.cs`) to match.
3. **Update JSON Schema generation** — usually automatic from Pydantic/records, but verify the diff.
4. **Update PostgreSQL DDL** — add migration in `migrations/` directory.
5. **Update `validation_rules.yaml`** if the new field should be compared.
6. **Update the system prompt** if Claude needs awareness of the field.
7. **Update test fixtures** — regenerate `raw_response.json` for affected fixtures.
8. **Bump the schema version** if breaking — this gates replay test compatibility.

**Never:**
- Add fields without updating all four representations.
- Change semantics of `value` vs `raw_value_seen`.
- Add severity-related fields.

---

Continue to `05_PYTHON_IMPLEMENTATION_GUIDE.md` for the Python implementation reference.
