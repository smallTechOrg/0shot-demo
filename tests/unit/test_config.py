"""Settings: defaults, comment stripping, normalisation, and value-free error messages."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from animstudio.config import REPO_ROOT, ConfigError, Settings, get_settings, load_settings, reset_settings

FAKE_KEY = "unit-test-placeholder-key-value"
FAKE_ENDPOINT = "https://llm.example.test/v1"


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No ANIMSTUDIO_*/LLM_* vars from the outer env; .env is not read (_env_file=None)."""
    for name in list(os.environ):
        if name.startswith(("ANIMSTUDIO_", "LLM_")):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_KEY", FAKE_KEY)
    monkeypatch.setenv("LLM_ENDPOINT", FAKE_ENDPOINT)
    return monkeypatch


def build(**overrides: object) -> Settings:
    return load_settings(_env_file=None, **overrides)


def test_defaults_match_the_spec_settings_table(isolated_env: pytest.MonkeyPatch) -> None:
    s = build()
    assert s.host == "127.0.0.1"
    assert s.port == 8765
    assert s.database_url == f"sqlite:///{REPO_ROOT / 'data' / 'animstudio.db'}"
    assert s.planner_model == "claude-haiku-5-5"
    assert s.coder_model == "claude-sonnet-5-5"
    assert (s.planner_max_tokens, s.coder_max_tokens) == (2000, 12000)
    assert (s.planner_temperature, s.coder_temperature) == (0.9, 0.4)
    assert s.llm_timeout_seconds == 180
    assert s.llm_max_retries == 3
    assert s.max_fix_attempts == 2
    assert s.render_timeout_seconds == 20
    assert s.render_frame_times == (1.2, 2.0)
    assert s.render_concurrency == 2
    assert s.draft_retention == 20
    assert s.log_level == "INFO"
    assert s.log_file == REPO_ROOT / "data" / "logs" / "animstudio.log"
    assert s.pricing == {"claude-sonnet-5-5": (3.0, 15.0), "claude-haiku-5-5": (1.0, 5.0)}
    assert (s.gif_width, s.gif_fps, s.gif_max_seconds) == (480, 12, 6)
    assert s.llm_configured is True
    assert s.configured_models == ["claude-haiku-5-5", "claude-sonnet-5-5"]


def test_inline_comments_and_whitespace_are_stripped(isolated_env: pytest.MonkeyPatch) -> None:
    isolated_env.setenv("ANIMSTUDIO_PLANNER_MODEL", "  claude-haiku-5-5   # cheap planner ")
    isolated_env.setenv("ANIMSTUDIO_PORT", "9001 # dev port")
    isolated_env.setenv("ANIMSTUDIO_LOG_LEVEL", "debug  # verbose")
    isolated_env.setenv("ANIMSTUDIO_RENDER_FRAME_TIMES", " 1.0, 2.5  # seconds")
    isolated_env.setenv("ANIMSTUDIO_MAX_FIX_ATTEMPTS", "3\t# tries")
    isolated_env.setenv("ANIMSTUDIO_PRICING", '{"m": [1.5, 2.5]}  # usd per M')
    isolated_env.setenv("LLM_ENDPOINT", "https://llm.example.test/v1/  # trailing slash")
    s = build()
    assert s.planner_model == "claude-haiku-5-5"
    assert s.port == 9001
    assert s.log_level == "DEBUG"
    assert s.render_frame_times == (1.0, 2.5)
    assert s.max_fix_attempts == 3
    assert s.pricing == {"m": (1.5, 2.5)}
    assert s.llm_endpoint == "https://llm.example.test/v1"


def test_animstudio_prefixed_aliases_are_accepted(isolated_env: pytest.MonkeyPatch) -> None:
    isolated_env.delenv("LLM_KEY")
    isolated_env.delenv("LLM_ENDPOINT")
    isolated_env.setenv("ANIMSTUDIO_LLM_KEY", FAKE_KEY)
    isolated_env.setenv("ANIMSTUDIO_LLM_ENDPOINT", FAKE_ENDPOINT + "/")
    s = build()
    assert s.llm_key.get_secret_value() == FAKE_KEY
    assert s.llm_endpoint == FAKE_ENDPOINT


def test_relative_sqlite_url_resolves_against_repo_root_and_absolute_is_kept(
    isolated_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    isolated_env.setenv("ANIMSTUDIO_DATABASE_URL", "sqlite:///data/other.db")
    assert build().database_url == f"sqlite:///{REPO_ROOT / 'data' / 'other.db'}"
    absolute = f"sqlite:///{tmp_path / 'x.db'}"
    isolated_env.setenv("ANIMSTUDIO_DATABASE_URL", absolute)
    assert build().database_url == absolute


def test_secret_never_appears_in_repr_or_dump(isolated_env: pytest.MonkeyPatch) -> None:
    s = build()
    assert FAKE_KEY not in repr(s)
    assert FAKE_KEY not in str(s.model_dump())
    assert FAKE_KEY not in s.model_dump_json()


@pytest.mark.parametrize("missing", ["LLM_KEY", "LLM_ENDPOINT"])
def test_missing_llm_var_names_the_variable_and_points_at_env(
    isolated_env: pytest.MonkeyPatch, missing: str
) -> None:
    isolated_env.delenv(missing)
    with pytest.raises(ConfigError) as info:
        build()
    message = str(info.value)
    assert f"{missing} is missing" in message
    assert ".env" in message
    assert FAKE_KEY not in message and FAKE_ENDPOINT not in message


def test_blank_key_counts_as_invalid_without_echoing_values(isolated_env: pytest.MonkeyPatch) -> None:
    isolated_env.setenv("LLM_KEY", "   ")
    with pytest.raises(ConfigError) as info:
        build()
    assert "LLM_KEY" in str(info.value)
    assert FAKE_ENDPOINT not in str(info.value)


@pytest.mark.parametrize(
    ("var", "value"),
    [
        ("ANIMSTUDIO_MAX_FIX_ATTEMPTS", "6"),
        ("ANIMSTUDIO_PORT", "not-a-port"),
        ("ANIMSTUDIO_RENDER_FRAME_TIMES", "2.0,1.0"),
        ("ANIMSTUDIO_RENDER_FRAME_TIMES", "1.2"),
        ("ANIMSTUDIO_PRICING", "{not json"),
        ("ANIMSTUDIO_LOG_LEVEL", "LOUD"),
    ],
)
def test_invalid_values_raise_config_error_naming_the_variable(
    isolated_env: pytest.MonkeyPatch, var: str, value: str
) -> None:
    isolated_env.setenv(var, value)
    with pytest.raises(ConfigError) as info:
        build()
    assert var in str(info.value)
    assert FAKE_KEY not in str(info.value)


def test_get_settings_is_cached_until_reset(isolated_env: pytest.MonkeyPatch) -> None:
    reset_settings()
    try:
        first = get_settings()
        assert get_settings() is first
        reset_settings()
        assert get_settings() is not first
    finally:
        reset_settings()
