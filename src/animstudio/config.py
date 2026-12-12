"""Typed application settings loaded from the environment and the repo-root `.env`.

Secrets are wrapped in `SecretStr` and never appear in messages, reprs or logs.
`get_settings()` is cached; tests call `reset_settings()` after changing the env.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
ENV_FILE: Path = REPO_ROOT / ".env"
FRONTEND_DIR: Path = REPO_ROOT / "frontend"
DATA_DIR: Path = REPO_ROOT / "data"

SQLITE_PREFIX = "sqlite:///"
DEFAULT_PRICING: dict[str, list[float]] = {
    "claude-sonnet-5-5": [3.0, 15.0],
    "claude-haiku-5-5": [1.0, 5.0],
}

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# Fields whose env var name is not the default "ANIMSTUDIO_<FIELD>".
_ENV_NAMES: dict[str, str] = {
    "llm_key": "LLM_KEY",
    "llm_endpoint": "LLM_ENDPOINT",
}


class ConfigError(Exception):
    """Startup configuration problem. The message names the variable, never its value."""


def strip_inline_comment(value: Any) -> Any:
    """Strip a trailing ` # comment` and surrounding whitespace from a raw string value."""
    if not isinstance(value, str):
        return value
    text = value
    for marker in (" #", "\t#"):
        idx = text.find(marker)
        if idx != -1:
            text = text[:idx]
    return text.strip()


def resolve_sqlite_url(url: str) -> str:
    """Resolve a relative `sqlite:///relative/path.db` URL against the repo root."""
    if not url.startswith(SQLITE_PREFIX):
        return url
    path_part = url[len(SQLITE_PREFIX):]
    if path_part in ("", ":memory:") or path_part.startswith("/"):
        return url
    return f"{SQLITE_PREFIX}{(REPO_ROOT / path_part).resolve()}"


def sqlite_path(url: str) -> Path | None:
    """Return the filesystem path of a file-backed SQLite URL, else None."""
    if not url.startswith(SQLITE_PREFIX):
        return None
    path_part = url[len(SQLITE_PREFIX):]
    if path_part in ("", ":memory:"):
        return None
    return Path(path_part)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ANIMSTUDIO_",
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    llm_key: SecretStr = Field(validation_alias=AliasChoices("ANIMSTUDIO_LLM_KEY", "LLM_KEY"))
    llm_endpoint: str = Field(
        validation_alias=AliasChoices("ANIMSTUDIO_LLM_ENDPOINT", "LLM_ENDPOINT")
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    database_url: str = "sqlite:///data/animstudio.db"

    planner_model: str = "claude-haiku-5-5"
    coder_model: str = "claude-sonnet-5-5"
    planner_max_tokens: int = Field(default=2000, ge=1)
    coder_max_tokens: int = Field(default=12000, ge=1)
    planner_temperature: float = Field(default=0.9, ge=0.0, le=2.0)
    coder_temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    llm_timeout_seconds: float = Field(default=180.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=0, le=10)

    max_fix_attempts: int = Field(default=2, ge=0, le=5)
    render_timeout_seconds: float = Field(default=20.0, gt=0)
    render_frame_times: Annotated[tuple[float, float], NoDecode] = (1.2, 2.0)
    render_concurrency: int = Field(default=2, ge=1)
    draft_retention: int = Field(default=20, ge=1)

    log_level: LogLevel = "INFO"
    log_file: Path = Path("data/logs/animstudio.log")

    pricing: Annotated[dict[str, tuple[float, float]], NoDecode] = Field(
        default_factory=lambda: {k: (v[0], v[1]) for k, v in DEFAULT_PRICING.items()}
    )

    gif_width: int = Field(default=480, ge=16)
    gif_fps: int = Field(default=12, ge=1, le=50)
    gif_max_seconds: float = Field(default=6.0, gt=0)

    # ---- normalisation (lenient input, strict validation) ----

    @field_validator(
        "host", "port", "database_url", "planner_model", "coder_model", "planner_max_tokens",
        "coder_max_tokens", "planner_temperature", "coder_temperature", "llm_timeout_seconds",
        "llm_max_retries", "max_fix_attempts", "render_timeout_seconds", "render_concurrency",
        "draft_retention", "log_file", "gif_width", "gif_fps", "gif_max_seconds",
        mode="before",
    )
    @classmethod
    def _strip_comments(cls, value: Any) -> Any:
        return strip_inline_comment(value)

    @field_validator("llm_key", mode="before")
    @classmethod
    def _key_not_blank(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("is empty")
        return value

    @field_validator("llm_endpoint", mode="before")
    @classmethod
    def _normalise_endpoint(cls, value: Any) -> Any:
        value = strip_inline_comment(value)
        if isinstance(value, str):
            value = value.rstrip("/")
            if not value:
                raise ValueError("is empty")
            if not value.startswith(("http://", "https://")):
                raise ValueError("must start with http:// or https://")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: Any) -> Any:
        value = strip_inline_comment(value)
        return value.upper() if isinstance(value, str) else value

    @field_validator("render_frame_times", mode="before")
    @classmethod
    def _parse_frame_times(cls, value: Any) -> Any:
        value = strip_inline_comment(value)
        if isinstance(value, str):
            parts = [p.strip() for p in value.strip("()[]").split(",") if p.strip()]
            if len(parts) != 2:
                raise ValueError("must be two comma-separated seconds, e.g. 1.2,2.0")
            return (float(parts[0]), float(parts[1]))
        return value

    @field_validator("render_frame_times")
    @classmethod
    def _frame_times_ordered(cls, value: tuple[float, float]) -> tuple[float, float]:
        first, second = value
        if not (0 < first < second):
            raise ValueError("must satisfy 0 < first < second")
        return value

    @field_validator("pricing", mode="before")
    @classmethod
    def _parse_pricing(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip()
            # Drop anything after the closing brace (e.g. a trailing "# comment").
            if "}" in text:
                text = text[: text.rfind("}") + 1]
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError('must be JSON like {"model": [in_per_M, out_per_M]}') from exc
        return value

    @field_validator("database_url")
    @classmethod
    def _resolve_db_url(cls, value: str) -> str:
        return resolve_sqlite_url(value)

    @field_validator("log_file")
    @classmethod
    def _resolve_log_file(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    # ---- derived ----

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_key.get_secret_value()) and bool(self.llm_endpoint)

    @property
    def configured_models(self) -> list[str]:
        """Distinct models the app uses, planner first."""
        models = [self.planner_model]
        if self.coder_model != self.planner_model:
            models.append(self.coder_model)
        return models


def _describe_errors(exc: ValidationError) -> str:
    problems: list[str] = []
    for err in exc.errors():
        loc = err.get("loc") or ("?",)
        field = str(loc[0])
        env_name = _ENV_NAMES.get(field, f"ANIMSTUDIO_{field.upper()}")
        if field in ("LLM_KEY", "ANIMSTUDIO_LLM_KEY"):
            env_name = "LLM_KEY"
        elif field in ("LLM_ENDPOINT", "ANIMSTUDIO_LLM_ENDPOINT"):
            env_name = "LLM_ENDPOINT"
        if err.get("type") == "missing":
            problems.append(f"{env_name} is missing")
        else:
            problems.append(f"{env_name} is invalid ({err.get('msg', 'invalid value')})")
    return "; ".join(problems)


def load_settings(**overrides: Any) -> Settings:
    """Build Settings, converting validation errors into a value-free ConfigError."""
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        raise ConfigError(
            f"Configuration error: {_describe_errors(exc)}. "
            f"Set it in {ENV_FILE} (see .env.example)."
        ) from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def reset_settings() -> None:
    get_settings.cache_clear()
