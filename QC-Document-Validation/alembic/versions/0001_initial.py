"""Baseline schema — mirrors migrations/0001_initial.sql.

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-19

This baseline migration sources its DDL from the hand-written
``migrations/0001_initial.sql`` file at the project root. Keeping a
single source of truth avoids drift between the psql script (used by
``docs/`` examples and ad-hoc `psql -f`) and what Alembic applies.

`downgrade()` is intentionally a no-op — this is a baseline, not a
forward step. Use a fresh database if you need to undo it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Path to the canonical DDL file. Resolved relative to this migration so
# it works regardless of cwd when `alembic upgrade head` is invoked.
_SQL_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "migrations"
    / "0001_initial.sql"
)


def upgrade() -> None:
    """Apply the baseline schema by executing the canonical SQL file."""
    sql = _SQL_PATH.read_text(encoding="utf-8")
    op.execute(sql)


def downgrade() -> None:
    """Baseline migrations are not reversible — start from a fresh DB."""
    raise NotImplementedError(
        "0001_initial is a baseline migration; downgrade is not supported. "
        "Drop and recreate the database instead."
    )
