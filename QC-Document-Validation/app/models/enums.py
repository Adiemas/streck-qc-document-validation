"""Enums shared across extraction, validation, and persistence layers.

See `../../docs/04_DATA_MODELS_AND_SCHEMAS.md` §2 for the canonical definitions.
All enums are string-valued so they serialize naturally into JSON and persist
into VARCHAR columns without converters.
"""
from __future__ import annotations

from enum import Enum


class FieldStatus(str, Enum):  # noqa: UP042  -- StrEnum migration deferred (see ROADMAP)
    """Binary outcome per field. No severity tiering — by design (ADR-005)."""

    PASS = "PASS"
    FAIL = "FAIL"


class ComparisonType(str, Enum):  # noqa: UP042  -- StrEnum migration deferred (see ROADMAP)
    """Comparison strategies supported by the validation engine."""

    EXACT = "exact"
    SEMANTIC = "semantic"
    DATE = "date"
    NUMERIC = "numeric"
    PREFIX = "prefix"


class ResolutionAction(str, Enum):  # noqa: UP042  -- StrEnum migration deferred (see ROADMAP)
    """Reviewer actions on a failed field."""

    COC_INCORRECT = "COC_INCORRECT"
    REQUEST_REISSUE = "REQUEST_REISSUE"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    ESCALATED = "ESCALATED"
