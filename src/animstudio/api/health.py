"""GET /api/health — version, DB revision vs head, LLM configuration (presence only)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter
from sqlalchemy.exc import SQLAlchemyError

from animstudio import __version__
from animstudio.config import get_settings
from animstudio.contracts import HealthStatus
from animstudio.db.revision import current_revision, head_revision
from animstudio.api.errors import ok
from animstudio.observability.logging import log_event

logger = logging.getLogger("animstudio.api.health")

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    try:
        revision = current_revision()
    except SQLAlchemyError as exc:
        log_event(logger, "health_db_error", "health check could not read the DB revision",
                  level=logging.WARNING, error=type(exc).__name__)
        revision = None
    at_head = revision is not None and revision == head_revision()
    return ok(
        HealthStatus(
            status="ok" if at_head else "degraded",
            version=__version__,
            db_revision=revision,
            db_at_head=at_head,
            llm_configured=settings.llm_configured,
        )
    )
