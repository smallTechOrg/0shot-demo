"""JSON-lines logging: one object per line on stdout and in ANIMSTUDIO_LOG_FILE.

Use `log_event(logger, "event_name", message, **fields)` for structured events.
Never pass secrets or full documents as fields.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from animstudio.config import Settings

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_HANDLER_TAG = "_animstudio_handler"
_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "event",
    "fields",
    "color_message",  # uvicorn's ANSI-coloured duplicate of `message`
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", None) or "log",
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                if key not in payload:
                    payload[key] = value
        # Plain `extra={...}` keys from third-party loggers.
        for key, value in record.__dict__.items():
            if key not in _RESERVED and key not in payload and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = "".join(traceback.format_exception(*record.exc_info)).rstrip()
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(settings: Settings, *, stream: bool = True) -> None:
    """Install JSON handlers on the root logger (idempotent).

    stream=False logs only to the file (used by CLI tools whose stdout is their output).
    """
    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()

    formatter = JsonFormatter()
    handlers: list[logging.Handler] = [logging.FileHandler(settings.log_file, encoding="utf-8")]
    if stream:
        handlers.append(logging.StreamHandler(sys.stdout))
    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _HANDLER_TAG, True)
        root.addHandler(handler)

    level = logging.getLevelName(settings.log_level)
    root.setLevel(level)
    logging.getLogger("animstudio").setLevel(level)
    # Keep third-party transport chatter out of the JSON stream.
    for noisy in ("httpx", "httpcore", "asyncio", "multipart", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Our middleware logs requests; uvicorn's access log would duplicate them.
    logging.getLogger("uvicorn.access").disabled = True


def log_event(
    logger: logging.Logger,
    event: str,
    message: str = "",
    *,
    level: int = logging.INFO,
    exc_info: Any = None,
    **fields: Any,
) -> None:
    """Emit one structured event line."""
    logger.log(level, message or event, extra={"event": event, "fields": fields}, exc_info=exc_info)
