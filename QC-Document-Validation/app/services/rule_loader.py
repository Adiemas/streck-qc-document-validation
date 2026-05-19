"""Hot-reloadable validation rules.

Watches `config/validation_rules.yaml`. On change, parses, validates, and
atomically swaps the in-memory rules. The validation engine always reads
from `loader.rules`, so the next job picks up new rules without restart.

Invalid YAML never crashes the running app — the previous good state is
retained and the error is logged. See docs/05 §18 and docs/07 §7.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import structlog
import yaml
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

log = structlog.get_logger()


# Allowed values for the `comparison` field on each rule.
# Mirror of app.models.enums.ComparisonType — kept as a plain set here so
# this module has no dependency on the models package.
_ALLOWED_COMPARISONS: frozenset[str] = frozenset(
    {"exact", "semantic", "date", "numeric", "prefix"}
)


class RuleValidationError(ValueError):
    """Raised when the YAML file does not have the expected structure."""


def _validate_payload(data: Any) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """Strict structural validation. Returns (rules, confidence_thresholds).

    Raises RuleValidationError with a precise message on any structural problem.
    """
    if not isinstance(data, dict):
        raise RuleValidationError(
            f"top-level YAML must be a mapping, got {type(data).__name__}"
        )
    if "rules" not in data:
        raise RuleValidationError("missing required key 'rules'")
    rules = data["rules"]
    if not isinstance(rules, list):
        raise RuleValidationError(f"'rules' must be a list, got {type(rules).__name__}")

    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise RuleValidationError(f"rule #{i} must be a mapping, got {type(rule).__name__}")
        if "field" not in rule:
            raise RuleValidationError(f"rule #{i} missing 'field'")
        if "comparison" not in rule:
            raise RuleValidationError(f"rule #{i} ({rule.get('field')!r}) missing 'comparison'")
        if rule["comparison"] not in _ALLOWED_COMPARISONS:
            raise RuleValidationError(
                f"rule #{i} ({rule['field']!r}) has unknown comparison "
                f"{rule['comparison']!r}; expected one of {sorted(_ALLOWED_COMPARISONS)}"
            )

    thresholds = data.get("confidence_thresholds", {}) or {}
    if not isinstance(thresholds, dict):
        raise RuleValidationError(
            f"'confidence_thresholds' must be a mapping, got {type(thresholds).__name__}"
        )
    return rules, thresholds


class _ChangeHandler(FileSystemEventHandler):
    """Adapter that routes watchdog events to the owning loader."""

    def __init__(self, target_filename: str, on_change):
        self._target = target_filename
        self._on_change = on_change

    def on_modified(self, event: FileSystemEvent) -> None:
        src = Path(str(event.src_path))
        if src.name == self._target:
            self._on_change()


class RuleLoader:
    """Holds the current rules; reloads from disk on demand or via watchdog."""

    def __init__(self, path: str, *, watch: bool = True) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._rules: list[dict[str, Any]] = []
        self._thresholds: dict[str, float] = {}
        self._observer: Observer | None = None

        # First load is strict: if it fails, the app is in an unrecoverable state
        # and should refuse to start. After that, failed reloads are non-fatal.
        rules, thresholds = self._load_strict()
        self._rules = rules
        self._thresholds = thresholds

        if watch:
            self._start_watcher()

    # ---- public API ----

    @property
    def rules(self) -> list[dict[str, Any]]:
        """Defensive copy — callers cannot mutate loader state."""
        with self._lock:
            return [dict(r) for r in self._rules]

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        with self._lock:
            return dict(self._thresholds)

    def reload(self) -> bool:
        """Re-read the YAML file. Returns True on success, False on failure.

        On failure, the previous rules are preserved (the running app keeps
        working) and the error is logged. Intended for both watchdog-triggered
        reloads and manual test calls.
        """
        try:
            rules, thresholds = self._load_strict()
        except (RuleValidationError, yaml.YAMLError, OSError) as exc:
            log.error("rule_reload_failed", path=str(self._path), error=str(exc))
            return False
        with self._lock:
            self._rules = rules
            self._thresholds = thresholds
        log.info("rules_reloaded", path=str(self._path), rule_count=len(rules))
        return True

    def stop(self) -> None:
        """Tear down the file watcher (call in app shutdown)."""
        obs = self._observer
        if obs is not None:
            obs.stop()
            obs.join(timeout=2.0)
            self._observer = None

    # ---- internals ----

    def _load_strict(self) -> tuple[list[dict[str, Any]], dict[str, float]]:
        text = self._path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        return _validate_payload(data)

    def _start_watcher(self) -> None:
        observer = Observer()
        observer.schedule(
            _ChangeHandler(self._path.name, lambda: self.reload()),
            path=str(self._path.parent),
            recursive=False,
        )
        observer.daemon = True
        observer.start()
        self._observer = observer
        log.info("rule_watcher_started", path=str(self._path))
