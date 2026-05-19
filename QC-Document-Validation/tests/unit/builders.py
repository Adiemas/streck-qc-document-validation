"""Test builders for synthesizing extraction objects without PDF round-trips.

`build_extraction(po_overrides, coc_overrides)` returns a clean
`CrossDocumentExtraction` populated with default sensible field values,
then applies per-field overrides — either a string (replaces `value`) or
a full `ExtractedField` (replaces the whole field).
"""
from __future__ import annotations

from typing import Any

from app.models.extraction import (
    Citation,
    COCExtraction,
    CrossDocumentExtraction,
    ExtractedField,
    ProductionOrderExtraction,
)

# ============================================================
# Defaults — a clean-match baseline
# ============================================================

_DEFAULT_PO_VALUES: dict[str, tuple[str, str]] = {
    # field_name: (value, raw_value_seen)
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

_DEFAULT_COC_VALUES: dict[str, tuple[str, str]] = {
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


def _ef(
    field_name: str,
    value: str | None,
    raw: str | None = None,
    confidence: float = 0.95,
    document_type: str = "production_order",
) -> ExtractedField:
    return ExtractedField(
        field_name=field_name,
        value=value,
        raw_value_seen=raw if raw is not None else value,
        confidence=confidence,
        citation=(
            Citation(
                document_type=document_type,
                page_number=1,
                cited_text=(raw if raw is not None else value) or "",
            )
            if value is not None
            else None
        ),
    )


def _apply_overrides(
    defaults: dict[str, tuple[str, str]],
    overrides: dict[str, Any] | None,
    document_type: str,
) -> dict[str, ExtractedField | None]:
    fields: dict[str, ExtractedField | None] = {}
    for name, (value, raw) in defaults.items():
        fields[name] = _ef(name, value, raw, document_type=document_type)
    if not overrides:
        return fields
    for name, override in overrides.items():
        if isinstance(override, ExtractedField):
            fields[name] = override
        elif override is None:
            # Allow setting a field to None for "missing on document" scenarios
            fields[name] = None
        else:
            # String → replace value (keep raw == value)
            fields[name] = _ef(name, str(override), document_type=document_type)
    return fields


def build_extraction(
    po_overrides: dict[str, Any] | None = None,
    coc_overrides: dict[str, Any] | None = None,
) -> CrossDocumentExtraction:
    """Build a CrossDocumentExtraction with default fields + per-field overrides.

    Each override can be:
      - a string: replaces the field's `value` (and `raw_value_seen` to match)
      - an `ExtractedField`: replaces the whole field
      - `None`: removes the field (only valid for optional fields like
        `customer_name` on the PO and `po_number_reference` on the COC)
    """
    po_fields = _apply_overrides(_DEFAULT_PO_VALUES, po_overrides, "production_order")
    coc_fields = _apply_overrides(_DEFAULT_COC_VALUES, coc_overrides, "coc")

    # Required PO fields
    po = ProductionOrderExtraction(
        lot_number=po_fields["lot_number"],
        product_code=po_fields["product_code"],
        product_name=po_fields["product_name"],
        manufacture_date=po_fields["manufacture_date"],
        expiration_date=po_fields["expiration_date"],
        completion_date=po_fields["completion_date"],
        quantity_produced=po_fields["quantity_produced"],
        unit_of_measure=po_fields["unit_of_measure"],
        po_number=po_fields["po_number"],
    )

    coc = COCExtraction(
        lot_number=coc_fields["lot_number"],
        product_code=coc_fields["product_code"],
        product_name=coc_fields["product_name"],
        manufacture_date=coc_fields["manufacture_date"],
        expiration_date=coc_fields["expiration_date"],
        completion_date=coc_fields["completion_date"],
        quantity_produced=coc_fields["quantity_produced"],
        unit_of_measure=coc_fields["unit_of_measure"],
        customer_name=coc_fields["customer_name"],
        po_number_reference=coc_fields.get("po_number_reference"),
        qc_approver=coc_fields["qc_approver"],
        coc_issue_date=coc_fields["coc_issue_date"],
    )

    return CrossDocumentExtraction(production_order=po, coc=coc)
