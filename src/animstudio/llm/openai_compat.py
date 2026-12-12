"""OpenAI-compatible chat-completions adapter with retries, error mapping and call logging."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from animstudio.config import Settings
from animstudio.llm.client import (
    CallContext,
    ChatMessage,
    LLMAuthError,
    LLMError,
    LLMModelError,
    LLMResponse,
    LLMUnavailableError,
)
from animstudio.observability.logging import log_event

logger = logging.getLogger("animstudio.llm")

SUMMARY_CHARS = 120
PROVIDER_MESSAGE_CHARS = 300
CONNECT_TIMEOUT_SECONDS = 15.0
MAX_RETRY_AFTER_SECONDS = 30.0
RETRYABLE_STATUS = frozenset({408, 429})  # plus every 5xx


class _Retryable(Exception):
    """Internal: a transient failure worth another attempt."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


def _provider_message(response: httpx.Response) -> tuple[str, str]:
    """Return (lower-cased searchable blob, short human message) from an error body."""
    try:
        body: Any = response.json()
    except (json.JSONDecodeError, ValueError):
        text = response.text[:PROVIDER_MESSAGE_CHARS]
        return text.lower(), text
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        message = str(err.get("message") or "")[:PROVIDER_MESSAGE_CHARS]
        blob = " ".join(
            str(err.get(k) or "") for k in ("code", "type", "param", "message")
        ).lower()
        return blob, message
    if isinstance(err, str):
        return err.lower(), err[:PROVIDER_MESSAGE_CHARS]
    text = json.dumps(body)[:PROVIDER_MESSAGE_CHARS]
    return text.lower(), text


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return min(max(value, 0.0), MAX_RETRY_AFTER_SECONDS)


def _content_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # content-parts form
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return str(content)


def _last_user_message(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            return message.content
    return messages[-1].content if messages else ""


class OpenAICompatClient:
    """Implements `LLMClient` against `POST {llm_endpoint}/chat/completions`."""

    def __init__(
        self,
        settings: Settings,
        http: httpx.AsyncClient | None = None,
        *,
        backoff_base: float = 1.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS)
        )
        self._url = f"{settings.llm_endpoint}/chat/completions"
        self._backoff_base = backoff_base
        self._sleep = sleep

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    def _backoff(self, retry_index: int) -> float:
        """1s, 2s, 4s, ... (scaled by backoff_base)."""
        return self._backoff_base * (2**retry_index)

    async def complete(
        self,
        *,
        messages: list[ChatMessage],
        model: str,
        max_tokens: int,
        temperature: float,
        ctx: CallContext,
    ) -> LLMResponse:
        body = {
            "model": model,
            "messages": [m.model_dump() for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        input_summary = _last_user_message(messages)[:SUMMARY_CHARS]
        max_attempts = 1 + self._settings.llm_max_retries

        for attempt in range(1, max_attempts + 1):
            started = time.perf_counter()
            try:
                response = await self._attempt(body, model)
            except _Retryable as exc:
                self._log(ctx, model, attempt, started, input_summary, error=exc.message,
                          level=logging.WARNING)
                if attempt >= max_attempts:
                    raise LLMUnavailableError(
                        f"The AI service did not answer after {attempt} attempts ({exc.message})."
                    ) from None
                delay = self._backoff(attempt - 1)
                if exc.retry_after is not None:
                    delay = max(delay, exc.retry_after)
                await self._sleep(delay)
                continue
            except LLMError as exc:
                self._log(ctx, model, attempt, started, input_summary,
                          error=f"{exc.code}: {exc.message}", level=logging.ERROR)
                raise
            response = response.model_copy(
                update={"latency_ms": int((time.perf_counter() - started) * 1000)}
            )
            self._log(ctx, model, attempt, started, input_summary, response=response)
            return response

        raise LLMUnavailableError("The AI service did not answer.")  # pragma: no cover

    async def _attempt(self, body: dict[str, Any], model: str) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self._settings.llm_key.get_secret_value()}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._http.post(self._url, json=body, headers=headers)
        except httpx.TimeoutException:
            raise _Retryable("request timed out") from None
        except httpx.TransportError as exc:
            raise _Retryable(f"connection error: {type(exc).__name__}") from None

        status = response.status_code
        if status in (401, 403):
            _, message = _provider_message(response)
            raise LLMAuthError(f"The AI service rejected the API key (HTTP {status}). {message}".strip())
        if status == 404:
            _, message = _provider_message(response)
            raise LLMModelError(f"Model '{model}' is not available (HTTP 404). {message}".strip())
        if status in RETRYABLE_STATUS or status >= 500:
            _, message = _provider_message(response)
            raise _Retryable(f"HTTP {status} {message}".strip(), _retry_after(response))
        if status >= 400:
            blob, message = _provider_message(response)
            if status in (400, 422) and "model" in blob:
                raise LLMModelError(
                    f"Model '{model}' was rejected (HTTP {status}). {message}".strip()
                )
            raise LLMError(
                f"The AI service rejected the request (HTTP {status}). {message}".strip(),
                code="llm_request_error",
            )

        try:
            data = response.json()
            choice = data["choices"][0]
            text = _content_text(choice.get("message", {}).get("content"))
        except (json.JSONDecodeError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise _Retryable("malformed response from the AI service") from None

        usage = data.get("usage") or {}
        return LLMResponse(
            text=text,
            model=str(data.get("model") or model),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=0,
        )

    def _log(
        self,
        ctx: CallContext,
        model: str,
        attempt: int,
        started: float,
        input_summary: str,
        *,
        response: LLMResponse | None = None,
        error: str | None = None,
        level: int = logging.INFO,
    ) -> None:
        log_event(
            logger,
            "llm_call",
            f"llm {ctx.purpose} {model} attempt {attempt} {'ok' if error is None else 'error'}",
            level=level,
            run_id=ctx.run_id,
            run_kind=ctx.run_kind,
            variation_id=ctx.variation_id,
            purpose=ctx.purpose,
            model=model,
            prompt_tokens=response.prompt_tokens if response else 0,
            completion_tokens=response.completion_tokens if response else 0,
            latency_ms=int((time.perf_counter() - started) * 1000),
            attempt=attempt,
            input_summary=input_summary,
            output_summary=response.text[:SUMMARY_CHARS] if response else None,
            error=error,
        )
