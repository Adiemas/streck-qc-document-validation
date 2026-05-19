"""Deterministic normalizer tests.

Per the architectural invariant in docs/03 §6 and ADR-008: normalization
happens in the comparison layer only. `value` is canonicalized;
`raw_value_seen` is preserved verbatim.

Parametrized cases from docs/07 §6.1, expanded for edge coverage.
"""
from __future__ import annotations

import pytest

from app.services.normalization import (
    normalize_date,
    normalize_lot_number,
    normalize_numeric,
    normalize_string,
)


# ============================================================
# Dates
# ============================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        # ISO 8601 (preferred)
        ("2027-03-15", "2027-03-15"),
        # US-style slash
        ("03/15/2027", "2027-03-15"),
        # Day-Mon-Year (common on COCs)
        ("15-Mar-2027", "2027-03-15"),
        ("15-March-2027", "2027-03-15"),
        # English month name forms
        ("Mar 15, 2027", "2027-03-15"),
        ("March 15, 2027", "2027-03-15"),
        # Slash ISO
        ("2027/03/15", "2027-03-15"),
        # European dot
        ("15.03.2027", "2027-03-15"),
        # Whitespace tolerance
        ("  03/15/2027  ", "2027-03-15"),
    ],
)
def test_normalize_date_handles_common_streck_formats(raw, expected):
    assert normalize_date(raw) == expected


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        "   ",
        "next Tuesday",
        "Q3 2027",
        "13/15/2027",  # month 13
        "not a date",
        "0000-00-00",
    ],
)
def test_normalize_date_raises_on_unparseable_input(garbage):
    with pytest.raises(ValueError):
        normalize_date(garbage)


def test_normalize_date_eu_locale_resolves_ambiguity_to_day_first():
    """When both 03/05 and 05/03 are valid, EU prefers day-first."""
    assert normalize_date("05/03/2027", prefer_locale="EU") == "2027-03-05"
    assert normalize_date("05/03/2027", prefer_locale="US") == "2027-05-03"


# ============================================================
# Numerics
# ============================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,234.56", "1234.56"),
        ("  42  ", "42"),
        ("1 234,56", "1234.56"),  # European: dot/space thousands + comma decimal
        ("1.234,56", "1234.56"),  # European: dot thousands + comma decimal
        ("1234.56", "1234.56"),
        ("-1,000", "-1000"),
        ("0", "0"),
    ],
)
def test_normalize_numeric(raw, expected):
    assert normalize_numeric(raw) == expected


@pytest.mark.parametrize("garbage", ["", "  ", "not a number", "abc"])
def test_normalize_numeric_raises_on_unparseable(garbage):
    with pytest.raises((ValueError, Exception)):
        normalize_numeric(garbage)


# ============================================================
# Strings
# ============================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("CBC-XL Hematology Control", "cbc-xl hematology control"),
        ("  CBC-XL    Hematology   Control  ", "cbc-xl hematology control"),
        ("\tCBC-XL\nHematology\nControl\t", "cbc-xl hematology control"),
        ("ALL CAPS", "all caps"),
    ],
)
def test_normalize_string_casefolds_and_collapses_whitespace(raw, expected):
    assert normalize_string(raw) == expected


# ============================================================
# Lot numbers
# ============================================================


def test_normalize_lot_number_strips_outer_whitespace_only():
    """Suffixes are meaningful (e.g. '12345-A' != '12345'); preserve them."""
    assert normalize_lot_number("  12345-A  ") == "12345-A"
    assert normalize_lot_number("12345-A") == "12345-A"


def test_normalize_lot_number_does_not_casefold():
    """Lot numbers may include case-sensitive suffix letters."""
    assert normalize_lot_number("12345-A") == "12345-A"
    assert normalize_lot_number("12345-a") == "12345-a"
    assert normalize_lot_number("12345-A") != normalize_lot_number("12345-a")
