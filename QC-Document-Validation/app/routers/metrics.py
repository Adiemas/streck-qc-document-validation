"""GET /metrics — Prometheus text-format scrape endpoint (P3.D.4).

Hand-rolled, deliberately library-free: the registry that backs this
endpoint is ``app/services/metrics.py``'s ``MetricsRegistry``, and the
serialization happens there. This router is just the HTTP envelope.

The endpoint is hidden from the OpenAPI schema (``include_in_schema=False``)
because Prometheus is the only intended consumer.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.dependencies import get_metrics_registry
from app.services.metrics import MetricsRegistry

router = APIRouter(tags=["metrics"])


@router.get("/metrics", include_in_schema=False)
async def metrics(
    registry: MetricsRegistry = Depends(get_metrics_registry),
) -> Response:
    body = registry.to_prometheus_text()
    return Response(content=body, media_type="text/plain; version=0.0.4")
