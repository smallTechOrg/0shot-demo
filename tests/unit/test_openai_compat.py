"""Deterministic adapter behaviour (retries, error mapping, parsing) via httpx.MockTransport."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from animstudio.config import Settings, load_settings
from animstudio.llm.client import (
    CallContext,
    ChatMessage,
    LLMAuthError,
    LLMError,
    LLMModelError,
    LLMUnavailableError,
)
from animstudio.llm.openai_compat import OpenAICompatClient

FAKE_KEY = "unit-test-placeholder-key-value"
ENDPOINT = "https://llm.example.test/v1"
MESSAGES = [ChatMessage(role="system", content="sys"), ChatMessage(role="user", content="hi")]
CTX = CallContext(run_id="r1", run_kind="generation", purpose="plan")


def ok_body(text: object = "hello", usage: dict[str, int] | None = None) -> dict[str, object]:
    body: dict[str, object] = {
        "model": "m-served",
        "choices": [{"message": {"role": "assistant", "content": text}}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


@pytest.fixture
def settings() -> Settings:
    return load_settings(_env_file=None, llm_key=FAKE_KEY, llm_endpoint=ENDPOINT + "/",
                         llm_max_retries=3)


def make_client(settings: Settings, handler: Callable[[httpx.Request], httpx.Response],
                delays: list[float]) -> OpenAICompatClient:
    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatClient(settings, http, sleep=fake_sleep)


async def call(client: OpenAICompatClient) -> object:
    return await client.complete(messages=MESSAGES, model="m1", max_tokens=5, temperature=0.3,
                                 ctx=CTX)


async def test_sends_bearer_auth_and_the_openai_body_to_chat_completions(settings: Settings) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ok_body(usage={"prompt_tokens": 7, "completion_tokens": 2}))

    resp = await call(make_client(settings, handler, []))
    request = seen[0]
    assert str(request.url) == f"{ENDPOINT}/chat/completions"
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    assert json.loads(request.content) == {
        "model": "m1",
        "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
        "max_tokens": 5,
        "temperature": 0.3,
    }
    assert resp.text == "hello" and resp.model == "m-served"
    assert (resp.prompt_tokens, resp.completion_tokens) == (7, 2)


async def test_missing_usage_gives_zero_tokens_and_content_parts_are_joined(settings: Settings) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ok_body(text=[{"type": "text", "text": "a"},
                                                      {"type": "text", "text": "b"}]))

    resp = await call(make_client(settings, handler, []))
    assert resp.text == "ab"
    assert (resp.prompt_tokens, resp.completion_tokens) == (0, 0)


async def test_429_and_5xx_are_retried_with_1_2_4_backoff_then_succeed(settings: Settings) -> None:
    statuses = iter([429, 500, 503])
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        status = next(statuses, 200)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "busy"}})
        return httpx.Response(200, json=ok_body())

    delays: list[float] = []
    resp = await call(make_client(settings, handler, delays))
    assert resp.text == "hello"
    assert calls["n"] == 4
    assert delays == [1.0, 2.0, 4.0]


async def test_persistent_5xx_raises_unavailable_after_max_retries(settings: Settings) -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(502, text="bad gateway")

    with pytest.raises(LLMUnavailableError) as info:
        await call(make_client(settings, handler, []))
    assert calls["n"] == 4  # 1 + ANIMSTUDIO_LLM_MAX_RETRIES
    assert info.value.code == "llm_unavailable"


async def test_timeouts_are_retried_then_raise_unavailable(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    delays: list[float] = []
    with pytest.raises(LLMUnavailableError):
        await call(make_client(settings, handler, delays))
    assert delays == [1.0, 2.0, 4.0]


async def test_retry_after_header_extends_the_backoff(settings: Settings) -> None:
    responses = iter([httpx.Response(429, headers={"retry-after": "7"}), None])

    def handler(_: httpx.Request) -> httpx.Response:
        nxt = next(responses)
        return nxt if nxt is not None else httpx.Response(200, json=ok_body())

    delays: list[float] = []
    await call(make_client(settings, handler, delays))
    assert delays == [7.0]


@pytest.mark.parametrize(
    ("status", "body", "exc_type", "code"),
    [
        (401, {"error": {"code": "invalid_api_key", "message": "Invalid token"}}, LLMAuthError,
         "llm_auth_error"),
        (403, {"error": {"message": "forbidden"}}, LLMAuthError, "llm_auth_error"),
        (404, {"error": {"code": "model_not_found", "param": "model",
                         "message": "The model 'x' is not available"}}, LLMModelError,
         "llm_model_error"),
        (400, {"error": {"message": "Unknown model: x"}}, LLMModelError, "llm_model_error"),
        (422, {"error": {"param": "model", "message": "invalid"}}, LLMModelError, "llm_model_error"),
        (400, {"error": {"message": "max_tokens too large"}}, LLMError, "llm_request_error"),
    ],
)
async def test_non_retryable_statuses_map_to_typed_errors_without_retry(
    settings: Settings, status: int, body: dict[str, object], exc_type: type[LLMError], code: str
) -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(status, json=body)

    with pytest.raises(exc_type) as info:
        await call(make_client(settings, handler, []))
    assert info.value.code == code
    assert calls["n"] == 1
    assert FAKE_KEY not in info.value.message


async def test_malformed_success_body_is_retried_then_unavailable(settings: Settings) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(LLMUnavailableError):
        await call(make_client(settings, handler, []))


async def test_null_content_becomes_empty_text(settings: Settings) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ok_body(text=None))

    resp = await call(make_client(settings, handler, []))
    assert resp.text == ""
