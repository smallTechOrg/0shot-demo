"""Application factory: logging, middleware, error handlers, routers, static pages, lifespan."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from animstudio import __version__
from animstudio.api import api_router
from animstudio.api.errors import install_exception_handlers
from animstudio.config import DATA_DIR, FRONTEND_DIR, Settings, get_settings
from animstudio.db.revision import current_revision, head_revision
from animstudio.observability.logging import configure_logging, log_event
from animstudio.observability.middleware import RequestLoggingMiddleware

logger = logging.getLogger("animstudio.app")


class DatabaseNotMigratedError(RuntimeError):
    """Startup refuses to serve a DB that is not at the Alembic head revision."""


def _check_db_revision() -> str:
    current = current_revision()
    head = head_revision()
    if current != head:
        raise DatabaseNotMigratedError(
            f"Database is not migrated (current revision {current or 'none'}, head {head}). "
            "Run `uv run alembic upgrade head` from the repo root."
        )
    return current or ""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    try:
        revision = _check_db_revision()
    except DatabaseNotMigratedError as exc:
        log_event(logger, "startup_failed", str(exc), level=logging.ERROR, code="db_not_migrated")
        raise
    log_event(
        logger,
        "startup",
        f"Animation Studio {__version__} ready on http://{settings.host}:{settings.port}/",
        version=__version__,
        db_revision=revision,
        llm_configured=settings.llm_configured,
    )
    try:
        yield
    finally:
        log_event(logger, "shutdown", "Animation Studio shutting down")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    configure_logging(settings)

    app = FastAPI(title="Animation Studio", version=__version__, lifespan=lifespan)
    app.state.settings = settings

    app.add_middleware(RequestLoggingMiddleware)
    install_exception_handlers(app)
    app.include_router(api_router)

    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def studio_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html")

    @app.get("/gallery", include_in_schema=False)
    def gallery_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "gallery.html", media_type="text/html")

    return app
