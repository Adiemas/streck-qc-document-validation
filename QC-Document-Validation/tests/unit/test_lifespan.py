"""Lifespan-wiring tests for `app.main`.

These tests use ``TestClient(app)`` as a context manager, which triggers the
ASGI lifespan startup/shutdown protocol. Starlette >=0.30 reliably fires
lifespan inside the ``with`` block (older versions did not — hence the note
in ``tests/unit/test_routers.py``).

These tests assert wiring only: that the lifespan attaches the expected
state to ``app.state``. End-to-end persistence is covered by
``tests/integration/`` (P2.A.8).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.main import app
from app.workers.queue import InMemoryJobQueue, JobQueue


@pytest.fixture
def started_app():
    """Yield a TestClient with the lifespan hook fired."""
    with TestClient(app) as client:
        yield client


# ============================================================
# P2.A.1 — DB engine + sessionmaker
# ============================================================


def test_lifespan_attaches_async_engine(started_app: TestClient):
    engine = getattr(started_app.app.state, "engine", None)
    assert engine is not None, "lifespan did not attach app.state.engine"
    assert isinstance(engine, AsyncEngine)


def test_lifespan_attaches_session_maker(started_app: TestClient):
    sm = getattr(started_app.app.state, "session_maker", None)
    assert sm is not None, "lifespan did not attach app.state.session_maker"
    assert isinstance(sm, async_sessionmaker)


def test_session_maker_is_bound_to_engine(started_app: TestClient):
    """The sessionmaker on app.state must use the engine on app.state."""
    sm = started_app.app.state.session_maker
    engine = started_app.app.state.engine
    assert sm.kw["bind"] is engine


# ============================================================
# P2.B.1 — Job queue (in-memory default for dev)
# ============================================================


def test_lifespan_attaches_job_queue(started_app: TestClient):
    queue = getattr(started_app.app.state, "queue", None)
    assert queue is not None, "lifespan did not attach app.state.queue"
    assert isinstance(queue, JobQueue)


def test_default_queue_backend_is_in_memory(started_app: TestClient):
    """Single-process dev default. Production swaps to RedisJobQueue via config."""
    assert isinstance(started_app.app.state.queue, InMemoryJobQueue)
