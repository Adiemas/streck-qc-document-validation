"""RuleLoader tests.

We test the load + validate path directly (calling `_reload()`). The
watchdog-based hot-reload is filesystem-event-driven and flaky in CI;
we cover it via a manual reload trigger instead.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.services.rule_loader import RuleLoader, RuleValidationError


# ============================================================
# Fixtures
# ============================================================


VALID_YAML = """
rules:
  - field: lot_number
    comparison: exact
    description: "Lot numbers must match exactly"
  - field: expiration_date
    comparison: date
    description: "Normalize to ISO and compare"
confidence_thresholds:
  auto_pass: 0.85
  require_review_below: 0.65
"""

# Missing `comparison` on the second rule
INVALID_MISSING_COMPARISON = """
rules:
  - field: lot_number
    comparison: exact
  - field: expiration_date
"""

# Unknown comparison type
INVALID_BAD_COMPARISON = """
rules:
  - field: lot_number
    comparison: cosmic_ray_count
"""

INVALID_NOT_A_DICT = """
- just a list of strings
- not the expected shape
"""

INVALID_NO_RULES_KEY = """
not_rules:
  - field: foo
    comparison: exact
"""


@pytest.fixture
def yaml_path(tmp_path: Path) -> Path:
    p = tmp_path / "validation_rules.yaml"
    p.write_text(VALID_YAML, encoding="utf-8")
    return p


# ============================================================
# Tests
# ============================================================


def test_loader_loads_valid_yaml_on_construction(yaml_path: Path):
    loader = RuleLoader(str(yaml_path), watch=False)
    rules = loader.rules
    assert len(rules) == 2
    assert rules[0]["field"] == "lot_number"
    assert rules[1]["comparison"] == "date"


def test_loader_exposes_confidence_thresholds(yaml_path: Path):
    loader = RuleLoader(str(yaml_path), watch=False)
    assert loader.confidence_thresholds["auto_pass"] == 0.85
    assert loader.confidence_thresholds["require_review_below"] == 0.65


def test_loader_rules_property_returns_a_copy_not_a_reference(yaml_path: Path):
    """Callers must not be able to mutate loader state by editing the returned list."""
    loader = RuleLoader(str(yaml_path), watch=False)
    rules_a = loader.rules
    rules_a.append({"field": "garbage", "comparison": "exact"})
    rules_b = loader.rules
    assert len(rules_b) == 2, "second .rules call leaked the mutation from the first"


def test_loader_rejects_invalid_yaml_on_initial_construction(tmp_path: Path):
    p = tmp_path / "bad.yaml"
    p.write_text(INVALID_BAD_COMPARISON, encoding="utf-8")
    with pytest.raises(RuleValidationError):
        RuleLoader(str(p), watch=False)


@pytest.mark.parametrize(
    "bad_yaml",
    [INVALID_MISSING_COMPARISON, INVALID_BAD_COMPARISON, INVALID_NOT_A_DICT, INVALID_NO_RULES_KEY],
)
def test_loader_preserves_previous_rules_on_invalid_reload(yaml_path: Path, bad_yaml: str):
    """Hot-reload guarantee: a broken edit must not crash the running app."""
    loader = RuleLoader(str(yaml_path), watch=False)
    original = loader.rules

    yaml_path.write_text(bad_yaml, encoding="utf-8")
    # _reload returns False on failure; rules stay as they were
    success = loader.reload()
    assert success is False
    assert loader.rules == original


def test_loader_picks_up_changes_on_explicit_reload(yaml_path: Path):
    loader = RuleLoader(str(yaml_path), watch=False)
    assert len(loader.rules) == 2

    new_yaml = yaml.safe_dump(
        {
            "rules": [
                {"field": "lot_number", "comparison": "prefix"},
            ],
            "confidence_thresholds": {"auto_pass": 0.9, "require_review_below": 0.7},
        }
    )
    yaml_path.write_text(new_yaml, encoding="utf-8")

    assert loader.reload() is True
    assert len(loader.rules) == 1
    assert loader.rules[0]["comparison"] == "prefix"
    assert loader.confidence_thresholds["auto_pass"] == 0.9


def test_loader_loads_the_project_default_rules_file():
    """Sanity check the actual config/validation_rules.yaml shipped in the repo."""
    loader = RuleLoader("config/validation_rules.yaml", watch=False)
    rule_fields = [r["field"] for r in loader.rules]
    # All fields described in docs/04 §1 with a comparison rule
    for required in (
        "lot_number",
        "product_code",
        "product_name",
        "manufacture_date",
        "expiration_date",
        "completion_date",
        "quantity_produced",
        "unit_of_measure",
        "po_number",
    ):
        assert required in rule_fields
