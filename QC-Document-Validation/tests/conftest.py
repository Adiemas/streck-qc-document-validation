"""Shared pytest fixtures."""
from __future__ import annotations

import pytest

from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine


@pytest.fixture(scope="session")
def rule_loader() -> RuleLoader:
    return RuleLoader("config/validation_rules.yaml", watch=False)


@pytest.fixture(scope="session")
def engine(rule_loader: RuleLoader) -> ValidationEngine:
    return ValidationEngine(rule_loader)
