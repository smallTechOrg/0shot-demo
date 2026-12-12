"""JSON envelope helpers, `ApiError`, and exception handlers for every route."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from animstudio.observability.logging import log_event

logger = logging.getLogger("animstudio.api")

HTTP_STATUS_CODES: dict[int, str] = {
    404: "not_found",
    405: "method_not_allowed",
}


class ApiError(Exception):
    """Raise from routes; rendered as the error envelope with `status`."""

    def __init__(
        self, code: str, message: str, hint: str | None = None, status: int = 400
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.status = status


def ok(data: Any) -> dict[str, Any]:
    """Success envelope. Pydantic models are dumped in JSON mode (timestamps end in Z)."""
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    return {"ok": True, "data": jsonable_encoder(data)}


def error_body(code: str, message: str, hint: str | None = None) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "hint": hint}}


def error_response(code: str, message: str, hint: str | None, status: int) -> JSONResponse:
    return JSONResponse(error_body(code, message, hint), status_code=status)


def _field_path(loc: tuple[Any, ...] | list[Any]) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "header")]
    return ".".join(parts) or "request"


async def _api_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.code, exc.message, exc.hint, exc.status)


async def _validation_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    if errors:
        first = errors[0]
        message = f"{_field_path(first.get('loc', ()))}: {first.get('msg', 'invalid value')}"
    else:
        message = "The request is invalid."
    return error_response("validation_error", message, None, 422)


async def _http_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = HTTP_STATUS_CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    if exc.status_code == 404:
        message = "Not found."
    response = error_response(code, message, None, exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    log_event(
        logger,
        "unhandled_error",
        f"Unhandled error on {request.method} {request.url.path}",
        level=logging.ERROR,
        exc_info=(type(exc), exc, exc.__traceback__),
        path=request.url.path,
        error=f"{type(exc).__name__}: {exc}"[:500],
    )
    return error_response(
        "internal_error",
        "Something went wrong on the server.",
        "Try again; if it keeps happening, check the server log.",
        500,
    )


def install_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
