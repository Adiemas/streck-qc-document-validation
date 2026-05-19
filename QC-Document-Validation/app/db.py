"""Async SQLAlchemy engine + sessionmaker factory.

This is the single place we construct the database engine. The lifespan
hook in `app/main.py` calls `create_engine_and_sessionmaker` once at startup
and stashes both on `app.state`; `app/dependencies.py::get_session` yields
sessions from the stored sessionmaker.

The engine is lazy-connecting: construction does not open a pool connection,
so the lifespan can wire DB state in test environments where Postgres isn't
running.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine_and_sessionmaker(
    database_url: str,
    *,
    echo: bool = False,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Build an async engine + sessionmaker pair.

    Parameters
    ----------
    database_url
        SQLAlchemy URL, e.g. ``postgresql+asyncpg://user:pw@host:5432/db``.
    echo
        Forward to SQLAlchemy for SQL echoing during debugging.

    Returns
    -------
    (engine, sessionmaker)
        The engine is owned by the caller — call ``await engine.dispose()``
        on shutdown. The sessionmaker is bound to the engine.

    Notes
    -----
    ``expire_on_commit=False`` so service code can read ORM attributes
    after commit without triggering a refresh.
    """
    engine = create_async_engine(database_url, echo=echo, future=True)
    session_maker = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        class_=AsyncSession,
    )
    return engine, session_maker
