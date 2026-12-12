"""`uv run python -m animstudio` — serve the app on ANIMSTUDIO_HOST:ANIMSTUDIO_PORT."""

from __future__ import annotations

import sys

import uvicorn

from animstudio.config import ConfigError, get_settings


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2
    uvicorn.run(
        "animstudio.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        log_config=None,  # our JSON logging (configured in create_app) handles uvicorn's loggers
        access_log=False,  # RequestLoggingMiddleware writes http_request lines instead
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
