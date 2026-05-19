"""Alembic migration environment — async-aware.

Reads ``settings.database_url`` from ``app.config`` so the connection
string has a single source of truth. Uses ``AsyncEngine`` +
``connection.run_sync(...)`` per the Alembic async-cookbook pattern.

Online mode is the production path. Offline mode is available for
generating SQL scripts without a live DB connection.
"""
from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# ── Project metadata ────────────────────────────────────────────────────
# Import the declarative Base AFTER alembic.context is set up so logging
# is configured first. `target_metadata` powers `--autogenerate`.
from app.config import settings
from app.models.db import Base

# Alembic Config object; provides access to alembic.ini.
config = context.config

# Set the URL from settings (overrides the placeholder in alembic.ini).
# Doing this here means env vars + .env flow through Pydantic Settings
# instead of being duplicated in alembic.ini.
config.set_main_option("sqlalchemy.url", settings.database_url)

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Configures the context with just a URL and no Engine, emitting SQL
    to the script output. Useful for generating migration scripts
    without a live DB.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Synchronous migration runner invoked inside ``connection.run_sync``."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an ``AsyncEngine`` and run migrations through ``run_sync``."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for 'online' (live DB) migrations."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
