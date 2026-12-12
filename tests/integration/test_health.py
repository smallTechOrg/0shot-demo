"""Health envelope, DB revision, static pages, error envelope, and request logging."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from animstudio import __version__
from animstudio.config import get_settings, reset_settings
from animstudio.db.engine import reset_engine


def test_health_returns_the_envelope_with_revision_0001_at_head(app_client: TestClient) -> None:
    resp = app_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["data"] == {
        "status": "ok",
        "version": __version__,
        "db_revision": "0001",
        "db_at_head": True,
        "llm_configured": True,
    }
    assert len(resp.headers["x-request-id"]) == 32


def test_studio_and_gallery_pages_and_base_css_are_served(app_client: TestClient) -> None:
    studio = app_client.get("/")
    assert studio.status_code == 200
    assert "text/html" in studio.headers["content-type"]
    assert "Animation Studio" in studio.text
    assert "/static/css/base.css" in studio.text

    gallery = app_client.get("/gallery")
    assert gallery.status_code == 200
    assert "Gallery" in gallery.text
    assert "/static/css/base.css" in gallery.text

    css = app_client.get("/static/css/base.css")
    assert css.status_code == 200
    assert "--c-pink" in css.text and "--shadow-sticker" in css.text


def test_unknown_api_route_uses_the_error_envelope(app_client: TestClient) -> None:
    resp = app_client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.json() == {
        "ok": False,
        "error": {"code": "not_found", "message": "Not found.", "hint": None},
    }


def test_missing_static_file_is_404(app_client: TestClient) -> None:
    assert app_client.get("/static/css/nope.css").status_code == 404


def test_health_request_writes_an_http_request_json_log_line(app_client: TestClient) -> None:
    log_file: Path = get_settings().log_file
    resp = app_client.get("/api/health")
    request_id = resp.headers["x-request-id"]
    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line]
    matches = [
        line for line in lines
        if line.get("event") == "http_request" and line.get("request_id") == request_id
    ]
    assert len(matches) == 1
    entry = matches[0]
    assert entry["path"] == "/api/health"
    assert entry["method"] == "GET"
    assert entry["status"] == 200
    assert isinstance(entry["latency_ms"], int)
    assert entry["error"] is None
    assert {"ts", "level", "logger", "message"} <= entry.keys()


def test_app_refuses_to_start_on_an_unmigrated_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from animstudio.app import DatabaseNotMigratedError, create_app

    monkeypatch.setenv("ANIMSTUDIO_DATABASE_URL", f"sqlite:///{tmp_path / 'empty.db'}")
    reset_settings()
    reset_engine()
    try:
        with pytest.raises(DatabaseNotMigratedError) as info:
            with TestClient(create_app()):
                pass
        assert "uv run alembic upgrade head" in str(info.value)
    finally:
        monkeypatch.undo()
        reset_settings()
        reset_engine()
