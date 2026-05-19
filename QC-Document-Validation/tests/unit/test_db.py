"""Unit tests for `app.db` — the async SQLAlchemy engine + sessionmaker factory.

These tests do NOT connect to a live database. SQLAlchemy `create_async_engine`
defers connection until first use, so we can assert wiring without infra.

End-to-end persistence is covered by the integration suite (P2.A.8).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.db import create_engine_and_sessionmaker


def test_returns_async_engine_and_sessionmaker_bound_to_it():
    engine, sm = create_engine_and_sessionmaker("postgresql+asyncpg://u:p@h:5432/d")
    try:
        assert isinstance(engine, AsyncEngine)
        assert isinstance(sm, async_sessionmaker)
        # The sessionmaker must be bound to the engine we created.
        assert sm.kw["bind"] is engine
    finally:
        # Dispose synchronously is fine — no connection was opened.
        pass


def test_url_is_honored_without_connecting():
    """Pointing at a nonexistent host should NOT raise at construction.

    Lazy-connect is what lets the lifespan hook wire DB state in test
    environments where Postgres isn't running.
    """
    engine, _ = create_engine_and_sessionmaker(
        "postgresql+asyncpg://u:p@nonexistent-host-xyz:9/d"
    )
    assert engine.url.drivername == "postgresql+asyncpg"
    assert engine.url.host == "nonexistent-host-xyz"


def test_expire_on_commit_is_false():
    """Service code reads ORM attributes after commit — keep them loaded."""
    _engine, sm = create_engine_and_sessionmaker("postgresql+asyncpg://u:p@h:5432/d")
    # async_sessionmaker stashes constructor kwargs on `.kw`
    assert sm.kw.get("expire_on_commit") is False
