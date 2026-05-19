"""Deterministic normalization for date / numeric / string values.

Invoked AFTER Claude returns extracted fields. The normalized form populates
the `value` column; `raw_value_seen` is preserved unchanged from Claude's
response (ADR-008, docs/03 §6).

CRITICAL: this module never modifies source PDFs. It operates only on string
representations of values already extracted from documents.

Defense in depth: even though Claude returns canonicalized values, we
re-normalize on the backend before comparison. If Claude returns something
the comparison engine doesn't expect, the backend normalizer catches it.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation


# Date formats we recognize, in US-first priority order.
# Order matters: the first format that parses wins.
_DATE_FORMATS_US_FIRST: tuple[str, ...] = (
    "%Y-%m-%d",   # 2027-03-15 (ISO 8601 — preferred)
    "%m/%d/%Y",   # 03/15/2027 (US)
    "%d-%b-%Y",   # 15-Mar-2027
    "%d-%B-%Y",   # 15-March-2027
    "%b %d, %Y",  # Mar 15, 2027
    "%B %d, %Y",  # March 15, 2027
    "%Y/%m/%d",   # 2027/03/15
    "%d.%m.%Y",   # 15.03.2027 (European)
    "%d/%m/%Y",   # 15/03/2027 (EU)
)

# Same set, re-ordered so day-first slash format is tried before US-first.
_DATE_FORMATS_EU_FIRST: tuple[str, ...] = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%m/%d/%Y",
)


def normalize_date(raw: str, *, prefer_locale: str = "US") -> str:
    """Convert a date string to ISO 8601 (YYYY-MM-DD).

    `prefer_locale` resolves the US/EU ambiguity for slash-separated dates
    where the day is <= 12. Streck's documents are predominantly US-format,
    so we default to US.

    Raises ValueError if the input is empty/whitespace or cannot be parsed
    by any recognized format.
    """
    s = raw.strip()
    if not s:
        raise ValueError("Empty date string")

    formats = _DATE_FORMATS_EU_FIRST if prefer_locale.upper() == "EU" else _DATE_FORMATS_US_FIRST
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {raw!r}")


# `1.234,56` and `1 234,56` — European-style grouped thousands with comma decimal.
# Must contain at least one dot/space-separated group of three digits *before*
# the comma so we don't conflate `-1,000` (US thousands) with `-1,000` (EU decimal).
_EURO_NUMERIC_GROUPED = re.compile(r"^-?\d{1,3}([.\s]\d{3})+,\d+$")


def normalize_numeric(raw: str) -> str:
    """Strip thousands separators and whitespace; return a canonical decimal string.

    Streck documents are predominantly US-formatted, so when a string is
    ambiguous (e.g. `-1,000` could be US thousands or EU decimal), US wins.
    European-grouped forms (`1.234,56`, `1 234,56`) are detected by their
    distinctive `<group>,<decimal>` shape and converted explicitly.

    Examples
    --------
    '1,234.56'  -> '1234.56'   (US: thousands `,` + decimal `.`)
    '  42  '    -> '42'
    '1 234,56'  -> '1234.56'   (EU: space thousands + comma decimal)
    '1.234,56'  -> '1234.56'   (EU: dot thousands + comma decimal)
    '-1,000'    -> '-1000'     (US thousands; EU decimal not supported here)
    '0'         -> '0'

    Raises ValueError if the input is empty or cannot be parsed as a decimal
    after separator removal.
    """
    s = raw.strip()
    if not s:
        raise ValueError("Empty numeric string")

    if _EURO_NUMERIC_GROUPED.match(s):
        s = s.replace(".", "").replace(" ", "").replace(",", ".")
    else:
        s = s.replace(",", "")

    s = re.sub(r"\s+", "", s)

    try:
        Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"Unparseable numeric: {raw!r}") from exc
    return s


def normalize_string(raw: str) -> str:
    """Casefold + collapse internal whitespace + strip outer whitespace."""
    return " ".join(raw.split()).casefold()


def normalize_lot_number(raw: str) -> str:
    """Lot numbers compare strictly. Strip outer whitespace only.

    Do NOT casefold and do NOT strip embedded characters — suffix letters
    and dashes are part of the identifier (`12345-A` is distinct from
    `12345` and from `12345-a`).
    """
    return raw.strip()
