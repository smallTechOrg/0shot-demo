"""Fast-path creation: one LLM call per variation (storyboard + HTML), save to gallery, list.

The full plan -> code -> render-check pipeline (spec/agent.md) replaces `generate` later;
this endpoint gives a working create-animation flow now.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from animstudio.db.engine import get_session
from animstudio.db.models import Animation, AnimationVersion
from animstudio.llm.client import CallContext, ChatMessage, LLMError
from animstudio.llm.openai_compat import OpenAICompatClient

router = APIRouter(tags=["create"])

STYLES = {
    "a": "Bold & playful: saturated colors, bouncy easing, chunky shapes.",
    "b": "Minimal & elegant: limited palette, smooth easing, refined geometry, lots of negative space.",
}
TECHNIQUES = ("css", "canvas", "svg", "threejs")

SYSTEM = """You are an expert motion designer and front-end animator.
Given a prompt and a style direction, design and write ONE seamlessly looping animation.

Output EXACTLY two parts and nothing else:
1. A single line of JSON: {"title": "<max 6 words>", "technique": "css|canvas|svg|threejs", "storyboard": "<2-4 sentences: elements, palette, motion, loop duration>"}
2. A ```html fenced block containing ONE complete, self-contained HTML document.

Rules for the HTML:
- Loops forever seamlessly; starts animating immediately; no user interaction needed.
- Fills the whole viewport responsively (html,body 100% size, no scrollbars, overflow hidden); handle resize.
- No external assets except, if technique is threejs, import three from
  https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js via <script type="module">.
- Never use alert/prompt/confirm, localStorage, cookies, or network requests.
- Keep it under ~250 lines. Make it genuinely beautiful."""


class GenerateIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=500)
    style: str = Field(default="a", pattern="^[ab]$")


class SaveIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)
    title: str = Field(min_length=1, max_length=60)
    technique: str
    style: str
    storyboard: str
    html: str = Field(min_length=20)


def _parse(text: str) -> dict:
    m = re.search(r"```html\s*(.*?)```", text, re.S)
    html = (m.group(1) if m else text[text.find("<!DOCTYPE") if "<!DOCTYPE" in text else 0 :]).strip()
    meta: dict = {}
    jm = re.search(r"\{.*?\"storyboard\".*?\}", text, re.S)
    if jm:
        try:
            meta = json.loads(jm.group(0))
        except json.JSONDecodeError:
            meta = {}
    if "<html" not in html.lower() and "<body" not in html.lower() and "<script" not in html.lower():
        raise ValueError("model did not return an HTML document")
    tech = str(meta.get("technique", "css")).lower()
    return {
        "title": str(meta.get("title") or "Untitled loop")[:60],
        "technique": tech if tech in TECHNIQUES else "css",
        "storyboard": str(meta.get("storyboard") or ""),
        "html": html,
    }


@router.post("/animations/generate")
async def generate(body: GenerateIn, request: Request) -> dict:
    settings = request.app.state.settings
    client = OpenAICompatClient(settings)
    ctx = CallContext(run_id=uuid.uuid4().hex[:12], run_kind="generation", purpose="code")
    user = f"Prompt: {body.prompt}\nStyle direction: {STYLES[body.style]}"
    try:
        resp = await client.complete(
            messages=[ChatMessage(role="system", content=SYSTEM), ChatMessage(role="user", content=user)],
            model=settings.coder_model,
            max_tokens=settings.coder_max_tokens,
            temperature=0.7,
            ctx=ctx,
        )
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"{exc.code}: {exc.message}") from exc
    finally:
        await client.aclose()
    try:
        out = _parse(resp.text)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    out.update(style=STYLES[body.style], prompt=body.prompt,
               tokens={"in": resp.prompt_tokens, "out": resp.completion_tokens},
               latency_ms=resp.latency_ms)
    return {"ok": True, "data": out}


@router.post("/animations")
def save(body: SaveIn) -> dict:
    now = datetime.now(UTC)
    anim_id = uuid.uuid4().hex
    tech = body.technique if body.technique in TECHNIQUES else "css"
    with get_session() as s:
        s.add(Animation(
            id=anim_id, source_variation_id=uuid.uuid4().hex, title=body.title[:60],
            prompt=body.prompt[:500], technique=tech, style_direction=body.style[:200],
            storyboard_json=json.dumps({"storyboard": body.storyboard}), current_version=1,
            created_at=now, updated_at=now,
        ))
        s.flush()
        s.add(AnimationVersion(
            animation_id=anim_id, number=1, html=body.html, render_ok=True,
            render_report_json="{}", attempts=1, created_at=now,
        ))
    return {"ok": True, "data": {"id": anim_id}}


@router.get("/animations")
def list_animations() -> dict:
    with get_session() as s:
        rows = s.scalars(select(Animation).order_by(Animation.created_at.desc())).all()
        items = []
        for a in rows:
            v = next((v for v in a.versions if v.number == a.current_version), a.versions[-1])
            items.append({"id": a.id, "title": a.title, "prompt": a.prompt, "technique": a.technique,
                          "created_at": a.created_at.isoformat(), "html": v.html})
    return {"ok": True, "data": items}
