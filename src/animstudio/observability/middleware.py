"""Pure-ASGI request logging middleware (safe for streaming/SSE responses).

Assigns a request id (uuid4 hex), exposes it via `request_id_var` and the
`X-Request-ID` response header, and logs one `http_request` line per request.
"""

from __future__ import annotations

import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from animstudio.observability.logging import log_event, request_id_var

logger = logging.getLogger("animstudio.http")

STATIC_PREFIX = "/static/"


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_holder: dict[str, int] = {"status": 500}
        error: str | None = None

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = int(message["status"])
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:500]
            status_holder["status"] = 500
            raise
        finally:
            path = scope.get("path", "")
            level = logging.DEBUG if path.startswith(STATIC_PREFIX) else logging.INFO
            if error is not None or status_holder["status"] >= 500:
                level = logging.ERROR
            log_event(
                logger,
                "http_request",
                f"{scope.get('method', '')} {path} {status_holder['status']}",
                level=level,
                method=scope.get("method", ""),
                path=path,
                status=status_holder["status"],
                latency_ms=int((time.perf_counter() - started) * 1000),
                error=error,
            )
            request_id_var.reset(token)
