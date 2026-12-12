"""Live LLM checks against the real endpoint (keys from .env)."""

from __future__ import annotations

import json
import uuid

import pytest

from animstudio.config import get_settings, load_settings
from animstudio.llm.client import (
    CallContext,
    ChatMessage,
    LLMAuthError,
    LLMModelError,
)
from animstudio.llm.openai_compat import OpenAICompatClient
from animstudio.observability.logging import configure_logging

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def json_file_logging() -> None:
    """llm_call lines go to the test log file regardless of test order."""
    configure_logging(get_settings())


PROMPT = [ChatMessage(role="user", content="Reply with exactly: OK")]


def ctx() -> CallContext:
    return CallContext(run_id=f"test-{uuid.uuid4().hex}", run_kind="check", purpose="check")


@pytest.mark.parametrize("which", ["planner_model", "coder_model"])
async def test_each_configured_model_answers_with_text_and_token_usage(which: str) -> None:
    settings = get_settings()
    model = getattr(settings, which)
    client = OpenAICompatClient(settings)
    try:
        resp = await client.complete(messages=PROMPT, model=model, max_tokens=10, temperature=0.0,
                                     ctx=ctx())
    finally:
        await client.aclose()
    assert resp.text.strip(), "model returned empty text"
    assert "OK" in resp.text.upper()
    assert resp.prompt_tokens > 0
    assert resp.completion_tokens > 0
    assert resp.latency_ms > 0
    assert resp.model


async def test_a_bogus_model_slug_raises_llm_model_error_without_retrying() -> None:
    settings = get_settings()
    client = OpenAICompatClient(settings)
    call_ctx = ctx()
    try:
        with pytest.raises(LLMModelError) as info:
            await client.complete(messages=PROMPT, model="no-such-model-animstudio-test",
                                  max_tokens=10, temperature=0.0, ctx=call_ctx)
    finally:
        await client.aclose()
    assert info.value.code == "llm_model_error"
    assert info.value.hint and "MODEL" in info.value.hint
    assert "no-such-model-animstudio-test" in info.value.message
    # Exactly one attempt was logged for this run (model errors are not retried).
    lines = [json.loads(line) for line in settings.log_file.read_text(encoding="utf-8").splitlines()
             if call_ctx.run_id in line]
    assert [line["attempt"] for line in lines if line.get("event") == "llm_call"] == [1]


async def test_a_rejected_key_raises_llm_auth_error_and_never_echoes_the_key() -> None:
    real = get_settings()
    bad_key = "animstudio-test-invalid-key-" + uuid.uuid4().hex
    settings = load_settings(llm_key=bad_key)
    client = OpenAICompatClient(settings)
    try:
        with pytest.raises(LLMAuthError) as info:
            await client.complete(messages=PROMPT, model=real.planner_model, max_tokens=10,
                                  temperature=0.0, ctx=ctx())
    finally:
        await client.aclose()
    assert info.value.code == "llm_auth_error"
    assert info.value.hint == "Check LLM_KEY in .env"
    assert bad_key not in info.value.message
    assert real.llm_key.get_secret_value() not in info.value.message


async def test_successful_call_logs_an_llm_call_line_with_summaries_and_no_secret() -> None:
    settings = get_settings()
    client = OpenAICompatClient(settings)
    call_ctx = ctx()
    try:
        await client.complete(messages=PROMPT, model=settings.planner_model, max_tokens=10,
                              temperature=0.0, ctx=call_ctx)
    finally:
        await client.aclose()
    text = settings.log_file.read_text(encoding="utf-8")
    assert settings.llm_key.get_secret_value() not in text
    lines = [json.loads(line) for line in text.splitlines() if call_ctx.run_id in line]
    calls = [line for line in lines if line.get("event") == "llm_call"]
    assert len(calls) == 1
    entry = calls[0]
    assert entry["purpose"] == "check" and entry["run_kind"] == "check"
    assert entry["model"] == settings.planner_model
    assert entry["prompt_tokens"] > 0
    assert entry["input_summary"] == "Reply with exactly: OK"
    assert entry["output_summary"]
    assert entry["error"] is None
