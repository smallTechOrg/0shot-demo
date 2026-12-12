"""Provider-neutral LLM interface: message/response models, call context, error hierarchy."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class CallContext(BaseModel):
    run_id: str
    run_kind: Literal["generation", "refinement", "check"]
    variation_id: str | None = None
    purpose: Literal["plan", "code", "fix", "refine", "check"]


class LLMResponse(BaseModel):
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


class LLMError(Exception):
    """Base LLM failure. `message` is human-readable and never contains secrets."""

    default_code = "llm_error"
    default_hint: str | None = None

    def __init__(self, message: str, *, code: str | None = None, hint: str | None = None) -> None:
        super().__init__(message)
        self.code: str = code or self.default_code
        self.message: str = message
        self.hint: str | None = hint if hint is not None else self.default_hint


class LLMAuthError(LLMError):
    """401/403: the key was rejected. Not retried."""

    default_code = "llm_auth_error"
    default_hint = "Check LLM_KEY in .env"


class LLMModelError(LLMError):
    """404 or a 400/422 that names the model: the model slug is not available. Not retried."""

    default_code = "llm_model_error"
    default_hint = "Check ANIMSTUDIO_CODER_MODEL / ANIMSTUDIO_PLANNER_MODEL"


class LLMUnavailableError(LLMError):
    """Timeouts, connection errors, 429 and 5xx after all retries."""

    default_code = "llm_unavailable"
    default_hint = "The AI service is unavailable right now — try Regenerate."


class LLMClient(Protocol):
    async def complete(
        self,
        *,
        messages: list[ChatMessage],
        model: str,
        max_tokens: int,
        temperature: float,
        ctx: CallContext,
    ) -> LLMResponse: ...

    async def aclose(self) -> None: ...
