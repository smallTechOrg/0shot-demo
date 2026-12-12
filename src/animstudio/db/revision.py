"""Alembic revision introspection used by startup and /api/health."""

from __future__ import annotations

from pathlib import Path

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from animstudio.db.engine import get_engine

MIGRATIONS_DIR: Path = Path(__file__).resolve().parent / "migrations"


def head_revision() -> str | None:
    return ScriptDirectory(str(MIGRATIONS_DIR)).get_current_head()


def current_revision(engine: Engine | None = None) -> str | None:
    engine = engine or get_engine()
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def is_at_head(engine: Engine | None = None) -> bool:
    head = head_revision()
    return head is not None and current_revision(engine) == head
