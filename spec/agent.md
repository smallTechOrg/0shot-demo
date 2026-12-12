# Agent Design (AI-native lens)

**Conclusion: AI capabilities are core.** The product exists to turn a prompt into working
animation code. Every Studio result is produced by the agent below. The gallery,
persistence and playback are conventional.

## Patterns chosen (citing `support/patterns/agentic-ai.md`)

| # | Pattern | Where | Why |
|---|---|---|---|
| 6 | **Planning** | Planner step writes a structured storyboard before any code | A storyboard fixes style, technique, palette and loop timing up front. That gives the coder a concrete brief, makes the two variations genuinely different, and is shown to the user as the "storyboard". |
| 1 | **Prompt chaining** | plan → code → (fix)* | The steps are ordered, and each consumes the previous output (storyboard → document → issues → document). |
| 3 | **Parallelization (sectioning)** | the two variations run concurrently after one shared planning call | The variations are independent, so concurrency halves latency and each streams the moment it is done. Planning both in one call makes the contrast explicit, because the planner sees both directions at once. |
| 5 + 4 | **Tool use + reflection with an external evaluator** (evaluator-optimizer) | render check (headless browser) → fix call fed with the concrete issues, bounded loop | The model cannot see its own output. A real browser run gives objective signals (errors, blank, static), and feeding them back is the single biggest quality lever for generated front-end code. |
| 12 | **Exception handling and recovery** | provider-boundary retries, per-variation isolation, plan retry, degrade-to-flagged | One variation's failure never kills the other. After the fixes run out, the result is still shown, flagged. |
| 18 | **Guardrails** | storyboard schema validation; HTML extraction and size limits; CDN allow-list in the prompt; sandboxed playback | Model output is untrusted code. It is validated structurally and only ever runs in an opaque-origin sandbox. |
| 13 | **Human-in-the-loop** | user picks, saves, and (P2) steers by chat | Taste is the user's call. Nothing persists without an explicit Save. |
| 16 | **Resource-aware optimization** | cheaper/faster planner model, strong coder model; (P2) per-call cost ledger | Planning is short structured JSON, while coding needs the strongest model. |
| 8 | **Memory (short-term, P2)** | refinement thread carries prior instructions for the draft | So that "even faster" and "undo the purple" make sense. It is persisted with versions on save. |
| 19 | **Evaluation and monitoring** | `llm_call` / `agent_step` / `render_check` structured logs, live gate tests | Every call and step is observable, and the gate exercises the real model and browser. |

### Why not a free-form ReAct loop (the default floor)
The only tool is the render check, and it must run after **every** code attempt.
Letting the model decide when to call it adds tokens and the risk that it skips the check,
with no upside. A deterministic, bounded evaluator-optimizer loop is strictly more reliable
here and keeps latency predictable (about 1 min budget). This is a deliberate step from
"LLM chooses tools" to "the orchestrator always runs the tool". It still meets the floor's
intent (act → observe → revise).

### Considered and rejected
- **Routing (#2):** one pipeline handles every prompt. Technique choice is part of the storyboard.
- **Multi-agent collaboration (#7) / A2A (#15):** planner and coder are steps with different
  prompts, not separate agents. Coordination overhead would add nothing.
- **Vision-model judging:** ruled out by the user. The render check is mechanical.
- **RAG (#14):** no corpus. Technique knowledge fits in the system prompt.
- **MCP (#10):** a single in-process tool (the browser) needs no protocol.
- **Learning and adaptation (#9):** learning style preferences from saves could help later.
  Deferred, because nothing in the brief asks for it.
- **Goal setting (#11) / Prioritization (#20):** the bounded loop with an `ok` stop
  condition is the goal check. There is no task backlog.
- **Exploration (#21):** the two contrasting variations are bounded exploration. Open-ended
  search is unnecessary.
- **Reasoning techniques (#17):** the storyboard is the explicit intermediate reasoning
  artifact. No hidden CoT scaffolding is needed.
- **LLM-generated code execution (#22, data analysis):** not applicable, since there is no
  dataset Q&A. Generated code is executed only for rendering, inside the sandbox.
- **Self-critique pass without the browser:** rejected. An extra round trip with no
  objective signal.

## State

```python
# contracts.py / agent internals
class GenerationState:            # per run_generation call (in-memory, not persisted)
    generation_id: str
    prompt: str
    seeds: tuple[str, str]        # from style_seeds.pick_style_seeds(rng)
    storyboards: tuple[Storyboard, Storyboard] | None
    variations: dict[int, VariationState]   # slot -> state

class VariationState:
    variation_id: str; slot: int
    step: Literal["planning","coding","render_checking","fixing","ready","failed"]
    attempt: int                  # 0 planning, 1 first code+check, n = fix try n
    raw_text: str | None          # last model reply
    html: str | None              # last extracted document
    report: RenderReport | None
    flagged: bool
    error: ErrorInfo | None
```

## Nodes / steps

| Node | Input → Output | Model / tool | Prompt files |
|---|---|---|---|
| `pick_style_seeds` | rng → 2 distinct seeds from `STYLE_SEEDS` | pure | — |
| `plan_storyboards` | prompt, seeds → 2 Storyboards | planner model (`claude-haiku-5-5`), temp 0.9, max 2000 tokens | `planner.system.md`, `planner.user.md` |
| `write_html` | prompt, storyboard → raw text containing one full document | coder model (`claude-sonnet-5-5`), temp 0.4, max 12000 | `coder.system.md`, `coder.user.md` |
| `extract_html` | raw text → document or None | pure | — |
| `render_check` | document → RenderReport | `PlaywrightRenderChecker` | — |
| `fix_html` | storyboard, current document (or raw text if invalid), issues → raw text | coder model | `coder.system.md`, `fixer.user.md` |
| `refine_html` (P2) | storyboard, current document, prior instructions (≤10), new instruction → raw text | coder model | `coder.system.md`, `refiner.user.md` |

`STYLE_SEEDS` (fixed list of 12): "flat geometric minimalism", "neon synthwave glow",
"soft pastel claymation feel", "hand-drawn sketchy ink lines", "retro pixel art",
"isometric low-poly 3D", "watercolor bleeds on paper texture", "bold Memphis pop pattern",
"glassmorphism with blurred gradients", "Bauhaus primary shapes", "cosmic particle field",
"layered paper cut-out".

### Prompt content requirements (the prompt files must encode these)
- **planner.system.md:** You are an animation art director. Return ONLY JSON
  `{"storyboards":[S1,S2]}` matching the Storyboard schema (list fields, limits and allowed
  techniques, verbatim from `api.md`). Storyboard 1 follows seed 1 and storyboard 2 follows
  seed 2. Their style directions must be clearly different. Prefer different techniques
  unless the prompt demands one. Honour any style the user names while still contrasting
  composition or technique. Choose `threejs` only for genuinely 3D subjects. `loop_seconds`
  must allow a seamless loop.
- **coder.system.md:** You write ONE complete, self-contained HTML document
  (`<!DOCTYPE html>` … `</html>`) inside a single ```html fenced block, and nothing else.
  Hard rules:
  - `html, body {margin:0; width:100%; height:100%; overflow:hidden}`. Fill the viewport at
    any size and aspect, using `vw/vh/%` or resizing canvas/WebGL on `resize` with
    `devicePixelRatio`. The design is composed for 16:9 but must look intentional at any
    ratio.
  - Start immediately with no interaction. Loop seamlessly forever with period
    `loop_seconds`, deriving time from `performance.now()` modulo the period for JS, or
    matching keyframe durations for CSS.
  - Load no external resources except `<script>` from `cdn.jsdelivr.net`, `unpkg.com` or
    `cdnjs.cloudflare.com`. For Three.js, use exactly
    `<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js"}}</script>`
    and `<script type="module">import * as THREE from 'three'; …</script>`.
  - No `fetch`/XHR, `localStorage`/`sessionStorage`/cookies (the sandbox throws), `alert`,
    `prompt`, or forms. No external images or fonts, because everything is drawn in code.
  - Use the storyboard's palette. Keep the document under 150 KB.
- **coder.user.md:** user prompt + storyboard JSON.
- **fixer.user.md:** storyboard JSON, the current document (or the invalid raw reply), and
  the numbered issue list (`kind: message`). Instruction: return the FULL corrected
  document, fix every listed issue, keep the visual intent, and follow the same hard rules.
  Notes per kind: `blank` = "nothing visible was drawn", `static` = "no visible motion
  between t=1.2s and t=2.0s".
- **refiner.user.md (P2):** storyboard, current document, "Earlier requests in this
  thread:" with a numbered list, and "New request:". Return the FULL updated document
  applying the new request cumulatively, under the same hard rules.

## Edges and control flow

```
start ─▶ emit generation.started ─▶ emit status(planning, attempt 0) ×2
      ─▶ plan_storyboards ──(PlanError after 1 retry)──▶ emit variation.failed ×2 (plan_failed) ─▶ completed
      ─▶ emit variation.storyboard ×2
      ─▶ gather( variation(0), variation(1) )            # concurrent; each publishes independently
variation(slot):
      emit status(coding, 1) ─▶ write_html ──(LLMError)──▶ emit status(failed) + variation.failed(code_failed / llm_*)
      ─▶ render_fix_loop(raw, start_attempt=1):
            attempt=1; html=extract_html(raw)
            report = check(html) if html else RenderReport(ok=False, issues=[invalid_html])   # status(render_checking, 1)
            while not report.ok and attempt < 1 + max_fix_attempts:
                attempt += 1; status(fixing, attempt)
                raw = fix_html(storyboard, html or raw, report.issues)   # LLMError → break (keep last)
                html2 = extract_html(raw); report = check(html2) if html2 else invalid_html report  # status(render_checking, attempt)
                html = html2 or html
      ─▶ if html is None (never extracted) ─▶ variation.failed(code_failed, "model never returned a complete HTML document")
      ─▶ status(ready, attempt, label "Ready" | "Ready — issues detected") ─▶ variation.ready(VariationView flagged = not report.ok)
after gather ─▶ emit generation.completed(status="completed", ready_count, failed_count, usage)
```

- **Plan retry:** if the planner reply is not valid JSON or fails Storyboard validation
  (including identical style directions), call once more with the validation error appended
  as a user message. A second failure raises `PlanError`. JSON parsing takes the first `{`
  through the last `}` of the reply (it tolerates fences and prose). Out-of-range
  `loop_seconds` is clamped to [2, 20] and titles are truncated to 60 characters before
  validation (lenient normalisation, strict validation).
- **extract_html:** take the first ```html (or bare ```) fenced block if present, otherwise
  the slice from `<!DOCTYPE` / `<html` to the last `</html>`. It returns None unless the
  result contains both `<html` and `</html>` and is ≤ 200 KB.

## Error handler

| Failure | Handling | User sees |
|---|---|---|
| 429 / 5xx / timeout | adapter retries (1s, 2s, 4s; max 3) → `LLMUnavailableError` | that variation Failed: "The AI service is unavailable right now — try Regenerate." |
| 401/403 | `LLMAuthError`, no retry | Failed + hint "Check LLM_KEY in .env" |
| model not found | `LLMModelError`, no retry | Failed + hint "Check ANIMSTUDIO_CODER_MODEL / ANIMSTUDIO_PLANNER_MODEL" |
| invalid planner JSON ×2 | `PlanError` | both Failed: "Couldn't plan this animation — try rephrasing or Regenerate." |
| render issues after all fixes | not an error | Ready + "Issues detected (n)" |
| browser crash / timeout | checker returns a `timeout` issue (never raises) | goes through the fix loop |
| cancellation (new generation) | `CancelledError` propagates into tasks. The orchestrator emits `generation.completed(status="cancelled")` | old stream ends quietly |

## Finalize
The run returns `GenerationOutcome(generation_id, variations: list[VariationView], failed: list[str])`.
The runner has already stored ready variations in `DraftStore` from the events.
`generation.completed` is always the last event. Phase 2 enriches it with usage from the
ledger before publishing.

## Concurrency
- Two variation coroutines per generation via `asyncio.gather(..., return_exceptions=True)`.
  Unexpected exceptions become `variation.failed(internal_error)`.
- Browser checks are limited by `asyncio.Semaphore(ANIMSTUDIO_RENDER_CONCURRENCY=2)`, with
  one shared browser and a fresh context per check.
- One running generation at a time. Starting a new one cancels the old task. One
  refinement per draft at a time (P2).

## Assembly (pseudocode for `run_generation`)

```python
async def run_generation(prompt, *, generation_id, variation_ids, llm, checker, settings, emit,
                         rng=None, clock=utc_now):
    rng = rng or random.Random()
    await emit(GenerationStarted(generation_id=..., prompt=prompt, variation_ids=list(variation_ids), ts=clock()))
    for slot, vid in enumerate(variation_ids):
        await emit(status(vid, slot, "planning", 0))
    ctx = CallContext(run_id=generation_id, run_kind="generation", purpose="plan")
    try:
        sb = await plan_storyboards(prompt, pick_style_seeds(rng), llm=llm, settings=settings, ctx=ctx)
    except (PlanError, LLMError) as e:
        for slot, vid in enumerate(variation_ids):
            await emit(status(vid, slot, "failed", 0)); await emit(VariationFailed(..., error=to_error(e)))
        await emit(GenerationCompleted(status="completed", ready_count=0, failed_count=2, usage=None)); return outcome
    for slot, vid in enumerate(variation_ids):
        await emit(VariationStoryboard(..., storyboard=sb[slot]))
    try:
        results = await asyncio.gather(*(run_variation(slot, vid, sb[slot]) for slot, vid in enumerate(variation_ids)),
                                       return_exceptions=True)
    except asyncio.CancelledError:
        await emit(GenerationCompleted(status="cancelled", ...)); raise
    await emit(GenerationCompleted(status="completed", ready_count=..., failed_count=..., usage=None))
    return outcome
```
`run_variation` follows the flow above and uses `render_fix_loop` with an `on_status` that
emits `variation.status`. The Phase 2 refiner reuses `render_fix_loop` unchanged, with
`on_status` mapped to `refinement.status`.

## Phase mapping
- **Phase 1:** everything above except the refiner and metering. Wired, real and tested live.
- **Phase 2:** `run_refinement` (memory of prior instructions) + `MeteredLLMClient` (cost ledger).
- **Phase 3:** no agent change. The GIF exporter is a rendering utility.
