"""Pure-function validation engine.

Given a CrossDocumentExtraction and a rule set, produces a ValidationReport
with one FieldResult per rule. No I/O, no side effects, fully unit-testable.

Architectural invariants (docs/00 §"Hard rules", ADR-005, ADR-006):
  - Production Order is always the source of truth.
  - Each field is binary PASS or FAIL — no severity tiering.
  - Comparison uses the normalized `value` field; the verbatim
    `raw_value_seen` is carried into the result so reviewers can see
    exactly what each document said.

The engine is intentionally agnostic of the field set — adding a new
field is a YAML edit + schema update, never a code change here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from app.models.enums import ComparisonType, FieldStatus
from app.models.extraction import (
    CrossDocumentExtraction,
    FieldResult,
    ValidationReport,
)
from app.services.normalization import (
    normalize_date,
    normalize_lot_number,
    normalize_numeric,
    normalize_string,
)


# COC schema renames a few conceptual fields (docs/01 §2.2). The validation
# rules in config/validation_rules.yaml use the conceptual name (`po_number`);
# this map translates to the actual attribute on the COC extraction.
_COC_FIELD_ALIASES: dict[str, str] = {
    "po_number": "po_number_reference",
}


class ValidationEngine:
    """Runs YAML-defined rules over a `CrossDocumentExtraction`."""

    def __init__(self, rule_loader) -> None:  # rule_loader: RuleLoader (avoid hard import for testing)
        self._rule_loader = rule_loader

    # ------------------------------------------------------------------ #
    # Public surface
    # ------------------------------------------------------------------ #

    def validate(
        self,
        extraction: CrossDocumentExtraction,
        job_id: str,
        confidence_threshold: float = 0.65,
    ) -> ValidationReport:
        """Run every rule against the extraction; return the aggregate report."""
        po_dump = extraction.production_order.model_dump()
        coc_dump = extraction.coc.model_dump()

        results: list[FieldResult] = []
        for rule in self._rule_loader.rules:
            field_name = rule["field"]
            coc_attr = _COC_FIELD_ALIASES.get(field_name, field_name)
            po_field = po_dump.get(field_name)
            coc_field = coc_dump.get(coc_attr)
            results.append(
                self._compare(rule, po_field, coc_field, confidence_threshold)
            )

        passed = sum(1 for r in results if r.status == FieldStatus.PASS)
        failed = sum(1 for r in results if r.status == FieldStatus.FAIL)
        low_conf = sum(1 for r in results if r.low_confidence_flag)

        overall = FieldStatus.FAIL if failed > 0 else FieldStatus.PASS

        return ValidationReport(
            job_id=job_id,
            overall_status=overall,
            field_results=results,
            fields_checked=len(results),
            fields_passed=passed,
            fields_failed=failed,
            fields_with_low_confidence=low_conf,
            validated_at=datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    def _compare(
        self,
        rule: dict[str, Any],
        po_field: Optional[dict[str, Any]],
        coc_field: Optional[dict[str, Any]],
        confidence_threshold: float,
    ) -> FieldResult:
        field_name = rule["field"]
        comparison = ComparisonType(rule["comparison"])

        # Missing-on-either-side handling
        if po_field is None or po_field.get("value") is None:
            return self._missing_result(field_name, comparison, "production_order", po_field, coc_field)
        if coc_field is None or coc_field.get("value") is None:
            return self._missing_result(field_name, comparison, "coc", po_field, coc_field)

        po_value = str(po_field["value"])
        coc_value = str(coc_field["value"])

        try:
            matches = self._apply_comparison(comparison, po_value, coc_value)
        except (ValueError, ArithmeticError) as exc:
            return self._build_result(
                field_name=field_name,
                comparison=comparison,
                status=FieldStatus.FAIL,
                po_field=po_field,
                coc_field=coc_field,
                explanation=f"Normalization error during comparison: {exc}",
                confidence_threshold=confidence_threshold,
            )

        status = FieldStatus.PASS if matches else FieldStatus.FAIL
        explanation = self._explain(field_name, po_field, coc_field, matches)
        return self._build_result(
            field_name=field_name,
            comparison=comparison,
            status=status,
            po_field=po_field,
            coc_field=coc_field,
            explanation=explanation,
            confidence_threshold=confidence_threshold,
        )

    def _apply_comparison(self, comparison: ComparisonType, po: str, coc: str) -> bool:
        match comparison:
            case ComparisonType.EXACT:
                return po.strip() == coc.strip()
            case ComparisonType.SEMANTIC:
                return normalize_string(po) == normalize_string(coc)
            case ComparisonType.DATE:
                # Claude returns ISO in `value`; renormalize defensively
                return normalize_date(po) == normalize_date(coc)
            case ComparisonType.NUMERIC:
                return Decimal(normalize_numeric(po)) == Decimal(normalize_numeric(coc))
            case ComparisonType.PREFIX:
                p = normalize_lot_number(po)
                c = normalize_lot_number(coc)
                return p.startswith(c) or c.startswith(p)
            case _:
                raise ValueError(f"Unknown comparison type: {comparison}")

    def _missing_result(
        self,
        field_name: str,
        comparison: ComparisonType,
        missing_on: str,
        po_field: Optional[dict[str, Any]],
        coc_field: Optional[dict[str, Any]],
    ) -> FieldResult:
        return FieldResult(
            field_name=field_name,
            status=FieldStatus.FAIL,
            comparison_type=comparison,
            po_value=(po_field or {}).get("value"),
            coc_value=(coc_field or {}).get("value"),
            po_raw_value=(po_field or {}).get("raw_value_seen"),
            coc_raw_value=(coc_field or {}).get("raw_value_seen"),
            po_citation=(po_field or {}).get("citation"),
            coc_citation=(coc_field or {}).get("citation"),
            explanation=f"Field {field_name!r} missing on {missing_on}",
            low_confidence_flag=False,
        )

    def _build_result(
        self,
        field_name: str,
        comparison: ComparisonType,
        status: FieldStatus,
        po_field: dict[str, Any],
        coc_field: dict[str, Any],
        explanation: str,
        confidence_threshold: float,
    ) -> FieldResult:
        po_conf = float(po_field.get("confidence") or 0.0)
        coc_conf = float(coc_field.get("confidence") or 0.0)
        low_conf = min(po_conf, coc_conf) < confidence_threshold
        return FieldResult(
            field_name=field_name,
            status=status,
            comparison_type=comparison,
            po_value=po_field.get("value"),
            coc_value=coc_field.get("value"),
            po_raw_value=po_field.get("raw_value_seen"),
            coc_raw_value=coc_field.get("raw_value_seen"),
            po_citation=po_field.get("citation"),
            coc_citation=coc_field.get("citation"),
            explanation=explanation,
            low_confidence_flag=low_conf,
        )

    def _explain(
        self,
        field_name: str,
        po_field: dict[str, Any],
        coc_field: dict[str, Any],
        matches: bool,
    ) -> str:
        if matches:
            return f"{field_name} matches"
        po_v = po_field.get("value")
        coc_v = coc_field.get("value")
        po_raw = po_field.get("raw_value_seen")
        coc_raw = coc_field.get("raw_value_seen")
        if (po_raw is not None and po_raw != po_v) or (coc_raw is not None and coc_raw != coc_v):
            return (
                f"{field_name} differs after normalization: "
                f"PO={po_v!r} (raw {po_raw!r}) vs COC={coc_v!r} (raw {coc_raw!r})"
            )
        return f"{field_name} differs: PO={po_v!r} vs COC={coc_v!r}"
