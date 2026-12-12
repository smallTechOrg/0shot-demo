"""`uv run python -m animstudio.llm.check` — one minimal real call per configured model.

Prints one line per model:
  LLM OK model=<model> latency_ms=<n> prompt_tokens=<n> completion_tokens=<n>
  LLM FAIL model=<model> code=<code> hint=<hint>
Exits non-zero on any failure. Never prints the key or the endpoint.
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from animstudio.config import ConfigError, Settings, get_settings
from animstudio.llm.client import CallContext, ChatMessage, LLMError
from animstudio.llm.openai_compat import OpenAICompatClient
from animstudio.observability.logging import configure_logging

CHECK_PROMPT = "Reply with exactly: OK"
CHECK_MAX_TOKENS = 10
CHECK_TEMPERATURE = 0.0


async def run_check(settings: Settings) -> bool:
    client = OpenAICompatClient(settings)
    all_ok = True
    try:
        for model in settings.configured_models:
            ctx = CallContext(run_id=f"check-{uuid.uuid4().hex[:8]}", run_kind="check",
                              purpose="check")
            try:
                resp = await client.complete(
                    messages=[ChatMessage(role="user", content=CHECK_PROMPT)],
                    model=model,
                    max_tokens=CHECK_MAX_TOKENS,
                    temperature=CHECK_TEMPERATURE,
                    ctx=ctx,
                )
            except LLMError as exc:
                all_ok = False
                print(f"LLM FAIL model={model} code={exc.code} hint={exc.hint} message={exc.message}")
                continue
            if not resp.text.strip():
                all_ok = False
                print(f"LLM FAIL model={model} code=llm_empty_reply hint=The model returned no text")
                continue
            print(
                f"LLM OK model={model} latency_ms={resp.latency_ms} "
                f"prompt_tokens={resp.prompt_tokens} completion_tokens={resp.completion_tokens}"
            )
    finally:
        await client.aclose()
    return all_ok


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        print(f"LLM FAIL model=- code=config_error hint={exc}")
        return 2
    configure_logging(settings, stream=False)
    ok = asyncio.run(run_check(settings))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
