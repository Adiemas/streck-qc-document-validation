"""Tests for the rate-limit middleware + in-memory store (P3.D.1).

Two layers:

1. Pure store: ``InMemoryRateLimitStore.hit`` bucket math, minute
   rollover, eviction of stale buckets.
2. Middleware: end-to-end via TestClient, asserting 429 body + headers
   + that GETs are exempt + that ``rate_limit_enabled=False`` bypasses.

All tests use ``monkeypatch`` on ``time.time`` to control bucket
boundaries — no real waiting.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.middleware.rate_limit import (
    InMemoryRateLimitStore,
    RateLimitMiddleware,
)


# =============================================================================
# Pure store
# =============================================================================


@pytest.mark.asyncio
async def test_store_allows_up_to_limit_then_blocks(monkeypatch):
    """N hits at limit=N succeed; the N+1 is denied."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1_000_000.0)
    store = InMemoryRateLimitStore()
    limit = 5

    for i in range(limit):
        allowed, remaining = await store.hit("user@x", limit)
        assert allowed is True, f"hit {i} should be allowed"
        assert remaining == limit - (i + 1)

    allowed, remaining = await store.hit("user@x", limit)
    assert allowed is False
    assert remaining == 0


@pytest.mark.asyncio
async def test_store_bucket_resets_on_minute_boundary(monkeypatch):
    """Crossing a minute boundary gives the user a fresh quota."""
    import app.middleware.rate_limit as mod

    # Inside the first minute: exhaust the bucket.
    monkeypatch.setattr(mod.time, "time", lambda: 60.0)  # minute=1
    store = InMemoryRateLimitStore()
    limit = 2

    assert (await store.hit("u", limit))[0] is True
    assert (await store.hit("u", limit))[0] is True
    assert (await store.hit("u", limit))[0] is False

    # Cross into minute 2 — new bucket, full quota.
    monkeypatch.setattr(mod.time, "time", lambda: 120.0)  # minute=2
    allowed, remaining = await store.hit("u", limit)
    assert allowed is True
    assert remaining == limit - 1


@pytest.mark.asyncio
async def test_store_evicts_stale_buckets(monkeypatch):
    """Buckets older than 2 minutes are pruned on every ``hit`` call."""
    import app.middleware.rate_limit as mod

    # Minute 1: populate one bucket.
    monkeypatch.setattr(mod.time, "time", lambda: 60.0)  # minute=1
    store = InMemoryRateLimitStore()
    await store.hit("alice", 60)
    await store.hit("bob", 60)
    assert len(store._buckets) == 2

    # Minute 10: any hit should evict the two stale buckets.
    monkeypatch.setattr(mod.time, "time", lambda: 600.0)  # minute=10
    await store.hit("carol", 60)
    # Only carol's bucket should remain.
    assert len(store._buckets) == 1
    assert ("carol", 10) in store._buckets


@pytest.mark.asyncio
async def test_store_distinct_keys_dont_share_quota(monkeypatch):
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 60.0)
    store = InMemoryRateLimitStore()
    limit = 1

    assert (await store.hit("alice", limit))[0] is True
    # alice exhausted, but bob is fresh.
    assert (await store.hit("alice", limit))[0] is False
    assert (await store.hit("bob", limit))[0] is True


# =============================================================================
# Middleware integration
# =============================================================================


def _build_app(*, enabled: bool = True, limit: int = 60) -> FastAPI:
    """Stand up a minimal FastAPI app with the rate-limit middleware.

    Uses ``Settings(...)`` directly rather than the global ``settings``
    so each test gets a fresh, isolated configuration.
    """
    app = FastAPI()
    cfg = Settings(rate_limit_enabled=enabled, rate_limit_per_minute=limit)
    app.add_middleware(
        RateLimitMiddleware,
        store=InMemoryRateLimitStore(),
        settings=cfg,
    )

    @app.post("/api/echo")
    async def echo_post():
        return {"ok": True}

    @app.get("/api/echo")
    async def echo_get():
        return {"ok": True}

    @app.patch("/api/echo")
    async def echo_patch():
        return {"ok": True}

    return app


def test_middleware_allows_n_posts_then_returns_429(monkeypatch):
    """The first ``limit`` POSTs succeed; the next gets a 429."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=3)
    client = TestClient(app)

    for _ in range(3):
        r = client.post("/api/echo")
        assert r.status_code == 200

    r = client.post("/api/echo")
    assert r.status_code == 429


def test_middleware_get_requests_are_never_throttled(monkeypatch):
    """100 GETs at limit=2 — all 200."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=2)
    client = TestClient(app)

    for _ in range(20):
        r = client.get("/api/echo")
        assert r.status_code == 200


def test_middleware_patch_is_throttled(monkeypatch):
    """PATCH is a write method — bucket applies."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=1)
    client = TestClient(app)

    assert client.patch("/api/echo").status_code == 200
    assert client.patch("/api/echo").status_code == 429


def test_middleware_disabled_settings_bypass(monkeypatch):
    """``rate_limit_enabled=False`` → no enforcement, no matter the volume."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(enabled=False, limit=1)
    client = TestClient(app)

    for _ in range(10):
        assert client.post("/api/echo").status_code == 200


def test_middleware_429_body_and_retry_after(monkeypatch):
    """The 429 response body + ``Retry-After`` header are the documented shape."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=0)  # block immediately
    client = TestClient(app)

    r = client.post("/api/echo")
    assert r.status_code == 429
    assert r.json() == {
        "error": "rate limit exceeded",
        "retry_after_seconds": 60,
    }
    assert r.headers["Retry-After"] == "60"


def test_middleware_increments_metrics_counter_on_throttle(monkeypatch):
    """When a metrics registry is attached, every 429 bumps the throttle counter."""
    import app.middleware.rate_limit as mod
    from app.services.metrics import MetricsRegistry

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=0)
    app.state.metrics = MetricsRegistry()
    client = TestClient(app)

    client.post("/api/echo")
    client.post("/api/echo")

    counter = app.state.metrics.get_counter(
        "rate_limit_throttled_total",
        labels={"path": "/api/echo", "method": "POST"},
    )
    assert counter == 2


def test_middleware_distinct_ips_dont_share_quota(monkeypatch):
    """Two different X-Forwarded-For sources get independent buckets."""
    import app.middleware.rate_limit as mod

    monkeypatch.setattr(mod.time, "time", lambda: 1234.0)
    app = _build_app(limit=1)
    client = TestClient(app)

    r1 = client.post("/api/echo", headers={"X-Forwarded-For": "10.0.0.1"})
    assert r1.status_code == 200
    r2 = client.post("/api/echo", headers={"X-Forwarded-For": "10.0.0.2"})
    assert r2.status_code == 200
    # 10.0.0.1 is exhausted now.
    r3 = client.post("/api/echo", headers={"X-Forwarded-For": "10.0.0.1"})
    assert r3.status_code == 429
