"""LLM abstraction: `LLMClient` protocol and the OpenAI-compatible adapter."""

from animstudio.llm.client import (
    CallContext,
    ChatMessage,
    LLMAuthError,
    LLMClient,
    LLMError,
    LLMModelError,
    LLMResponse,
    LLMUnavailableError,
)

__all__ = [
    "CallContext",
    "ChatMessage",
    "LLMAuthError",
    "LLMClient",
    "LLMError",
    "LLMModelError",
    "LLMResponse",
    "LLMUnavailableError",
]
