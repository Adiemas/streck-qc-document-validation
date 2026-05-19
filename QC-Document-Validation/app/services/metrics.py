"""In-process metrics registry (P3.D.4).

Stateless service-shaped wrapper around a couple of dicts. The lifespan
hook constructs one instance and stashes it on ``app.state.metrics``;
callsites (currently: the rate-limit middleware and ``ExtractionService``)
pull it via DI / constructor kwarg and call ``incr`` / ``observe``.

Hand-rolled, no ``prometheus_client`` dependency — the surface is small
enough that wiring the official client is not yet worth the import cost.

Thread-safety: increments are guarded by an asyncio-friendly lock so
concurrent FastAPI requests don't race the dict update.
"""
from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping

_LabelTuple = tuple[tuple[str, str], ...]


def _label_key(labels: Mapping[str, str] | None) -> _LabelTuple:
    """Normalize a labels mapping into a hashable, order-stable key."""
    if not labels:
        return ()
    return tuple(sorted((k, str(v)) for k, v in labels.items()))


def _format_labels(label_key: _LabelTuple) -> str:
    """Render a label-key tuple as Prometheus ``{k="v",k2="v2"}`` syntax.

    Returns an empty string for an empty key so callers can append it
    unconditionally to the metric name.
    """
    if not label_key:
        return ""
    parts = ",".join(f'{k}="{_escape(v)}"' for k, v in label_key)
    return "{" + parts + "}"


def _escape(value: str) -> str:
    """Escape backslashes, double-quotes, and newlines per the Prometheus
    text exposition format spec."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class MetricsRegistry:
    """In-memory counter + gauge store, exposed in Prometheus text format.

    Counters are monotonic uint64-ish — ``incr(name)`` adds one to the
    series ``(name, label_key)``. Gauges record the most recent observed
    value via ``observe(name, value)`` (last-value semantics for V1; a
    moving average is a follow-on).
    """

    def __init__(self) -> None:
        self._counters: dict[tuple[str, _LabelTuple], int] = {}
        self._gauges: dict[tuple[str, _LabelTuple], float] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Write API
    # ------------------------------------------------------------------ #

    def incr(
        self,
        name: str,
        labels: Mapping[str, str] | None = None,
        *,
        by: int = 1,
    ) -> None:
        key = (name, _label_key(labels))
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + by

    def observe(
        self,
        name: str,
        value: float,
        labels: Mapping[str, str] | None = None,
    ) -> None:
        """Record the most-recent observed value for a gauge."""
        key = (name, _label_key(labels))
        with self._lock:
            self._gauges[key] = float(value)

    # ------------------------------------------------------------------ #
    # Read API
    # ------------------------------------------------------------------ #

    def get_counter(
        self,
        name: str,
        labels: Mapping[str, str] | None = None,
    ) -> int:
        """Test helper. Returns 0 if the series hasn't been touched."""
        return self._counters.get((name, _label_key(labels)), 0)

    def get_gauge(
        self,
        name: str,
        labels: Mapping[str, str] | None = None,
    ) -> float | None:
        return self._gauges.get((name, _label_key(labels)))

    def to_prometheus_text(self) -> str:
        """Render the registry as a Prometheus text exposition payload.

        Format per https://prometheus.io/docs/instrumenting/exposition_formats/:

            # TYPE <name> counter|gauge
            <name>{label="value"} <number>

        Lines are sorted by ``(name, label_key)`` for deterministic output —
        tests rely on this. ``# TYPE`` headers are emitted once per metric
        name even when there are multiple label series.
        """
        with self._lock:
            counter_keys = sorted(self._counters.keys())
            gauge_keys = sorted(self._gauges.keys())
            counter_snapshot = dict(self._counters)
            gauge_snapshot = dict(self._gauges)

        lines: list[str] = []
        emitted_types: set[str] = set()

        for kind, keys, snapshot in (
            ("counter", counter_keys, counter_snapshot),
            ("gauge", gauge_keys, gauge_snapshot),
        ):
            for name, label_key in keys:
                if name not in emitted_types:
                    lines.append(f"# TYPE {name} {kind}")
                    emitted_types.add(name)
                value = snapshot[(name, label_key)]
                rendered = (
                    f"{value:g}" if isinstance(value, float) else str(value)
                )
                lines.append(f"{name}{_format_labels(label_key)} {rendered}")

        # Always end with a trailing newline — some scrapers are picky.
        return "\n".join(lines) + ("\n" if lines else "")

    # ------------------------------------------------------------------ #
    # Convenience
    # ------------------------------------------------------------------ #

    def all_counters(self) -> Iterable[tuple[str, _LabelTuple, int]]:
        with self._lock:
            return [(n, lk, v) for (n, lk), v in self._counters.items()]
