"""Shared test harness.

- Points the app at an isolated SQLite test DB (ANIMSTUDIO_TEST_DATABASE_URL) BEFORE any
  app module reads settings, migrates it to head, and deletes it afterwards.
- Fails the session (never skips) when `live` tests are collected but LLM_KEY /
  LLM_ENDPOINT are absent. Presence is checked as booleans only.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = REPO_ROOT / ".env"

TEST_DATABASE_URL = os.environ.get(
    "ANIMSTUDIO_TEST_DATABASE_URL", "sqlite:///data/animstudio_test.db"
)
# Must happen before app modules build Settings / the engine.
os.environ["ANIMSTUDIO_DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("ANIMSTUDIO_LOG_FILE", "data/logs/test.log")

LIVE_KEYS_MISSING_MESSAGE = "LLM_KEY / LLM_ENDPOINT missing from .env — live gate cannot run"


def _env_has(*names: str) -> bool:
    """True if any of `names` has a non-empty value in the process env or .env (bool only)."""
    from dotenv import dotenv_values  # dependency of pydantic-settings

    file_values = dotenv_values(ENV_FILE) if ENV_FILE.exists() else {}
    for name in names:
        if (os.environ.get(name) or "").strip() or (file_values.get(name) or "").strip():
            return True
    return False


def live_keys_present() -> bool:
    return _env_has("LLM_KEY", "ANIMSTUDIO_LLM_KEY") and _env_has(
        "LLM_ENDPOINT", "ANIMSTUDIO_LLM_ENDPOINT"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if any(item.get_closest_marker("live") for item in items) and not live_keys_present():
        raise pytest.UsageError(LIVE_KEYS_MISSING_MESSAGE)


def _db_files(url: str) -> list[Path]:
    from animstudio.config import resolve_sqlite_url, sqlite_path

    path = sqlite_path(resolve_sqlite_url(url))
    if path is None:
        return []
    return [path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")]


def _delete_db_files(url: str) -> None:
    for file in _db_files(url):
        file.unlink(missing_ok=True)


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[str]:
    """Fresh, migrated test DB for the whole session; deleted at the end."""
    from alembic import command
    from alembic.config import Config

    from animstudio.config import reset_settings
    from animstudio.db.engine import reset_engine

    os.environ["ANIMSTUDIO_DATABASE_URL"] = TEST_DATABASE_URL
    reset_settings()
    reset_engine()
    _delete_db_files(TEST_DATABASE_URL)

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")

    reset_settings()
    reset_engine()
    yield TEST_DATABASE_URL

    reset_engine()
    _delete_db_files(TEST_DATABASE_URL)


@pytest.fixture
def clean_db() -> Iterator[None]:
    """Empty every table before (and after) a DB test."""
    from sqlalchemy import delete

    from animstudio.db.engine import get_session
    from animstudio.db.models import Base

    def _truncate() -> None:
        with get_session() as session:
            for table in reversed(Base.metadata.sorted_tables):
                session.execute(delete(table))

    _truncate()
    yield
    _truncate()


@pytest.fixture
def app_client() -> Iterator[object]:
    """TestClient around a real app (runs the lifespan)."""
    from fastapi.testclient import TestClient

    from animstudio.app import create_app

    with TestClient(create_app()) as client:
        yield client
