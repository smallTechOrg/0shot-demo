"""HTTP API. `api_router` (prefix /api) includes every sub-router.

Phase slices add their routers here and dependency helpers (`get_runner`, `get_drafts`,
`get_repo`, ...) that read shared objects from `request.app.state`.
"""

from __future__ import annotations

from fastapi import APIRouter

from animstudio.api import create, health

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(create.router)

__all__ = ["api_router"]
