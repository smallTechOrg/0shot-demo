# Architecture

## System overview

One local Python process serves everything on a single origin (`http://127.0.0.1:8765`):

```
Browser (vanilla JS pages)                    animstudio server (one process)
┌──────────────────────────┐   POST /api/generations    ┌──────────────────────────────┐
│ Studio  /                │ ─────────────────────────▶ │ api/generations              │
│  EventSource (SSE)       │ ◀── SSE events ─────────── │ services/generation_runner   │──┐ asyncio task
│  iframe sandbox srcdoc   │                            │   (event log, replay, cancel)│  │
│ Gallery /gallery         │   /api/animations, /play   │ services/draft_store (memory)│  ▼
│  iframe sandbox src=/play│ ◀────────────────────────▶ │ api/animations, api/play     │ agent/orchestrator.run_generation
└──────────────────────────┘                            │ services/animations_repo ──▶ SQLite (data/animstudio.db)
                                                        └──────────────────────────────┘  │
                                                                 llm/ (OpenAI-compatible) ◀┤ planner / coder / fixer
                                                                 render/ (Playwright Chromium) ◀┘ render check
```

### Components
| Component | Responsibility |
|---|---|
| `config` | Typed settings from env + `.env`, validated at startup. Secrets are never printable. |
| `contracts` | Frozen pydantic models for every cross-slice shape (`api.md`). |
| `llm` | `LLMClient` protocol + OpenAI-compatible adapter: retries, error mapping, per-call structured logging. Phase 2 adds the `MeteredLLMClient` wrapper. |
| `agent` | Plan → code → render-check/fix pipeline (`agent.md`). Pure orchestration, with no HTTP and no DB. |
| `render` | Headless Chromium render checker (Phase 3 adds the GIF exporter). |
| `services` | In-memory draft store, generation/refinement runners (event logs, SSE replay, cancellation), DB repositories, pricing. |
| `api` | HTTP routes, envelope, exception handlers, SSE endpoints, play route. |
| `db` | SQLAlchemy engine/session, ORM models, Alembic migrations, revision check. |
| `observability` | JSON log formatter, request-id contextvar, request logging middleware. |
| `frontend/` | Zero-build static pages + ES-module JS + CSS served at `/` , `/gallery`, `/static/*`. |

### Data flow (Phase 1 generation)
1. `POST /api/generations` validates the prompt and calls
   `GenerationRunner.start(prompt) -> GenerationHandle`. That cancels any running
   generation, creates ids, registers 2 pending drafts, and spawns an asyncio task running
   `run_generation(...)` with an `emit` that appends to the generation's event log. The
   endpoint returns 202.
2. The browser opens `EventSource(events_url)`. `GenerationRunner.subscribe(id, after_seq)`
   yields replayed and then live events. The route serialises them as SSE.
3. The orchestrator plans (one call), then runs both variations concurrently. Each one is
   code → `render_fix_loop` → emit `variation.ready`. The runner intercepts `variation.ready`
   and `variation.failed` to update the `DraftStore`.
4. `POST /api/animations {variation_id}` reads the draft and calls
   `AnimationsRepo.save_draft(draft) -> (AnimationDetail, created)`.
5. The Gallery fetches `/api/animations` and frames each item at `/play/animations/{id}`.

### Playback isolation
- Drafts: `<iframe sandbox="allow-scripts" srcdoc=…>`. The frontend sets the `srcdoc`
  property from JS (never via innerHTML string building), so the HTML is not re-parsed.
- Saved items: `<iframe sandbox="allow-scripts" src="/play/animations/{id}">`, and the
  response carries `Content-Security-Policy: sandbox allow-scripts`. Without
  `allow-same-origin`, the document gets an opaque origin, so it cannot reach the app's
  cookies, storage, DOM or API with credentials. CDN scripts still load.

## Stack

| Choice | Rationale |
|---|---|
| **Python 3.12** (pinned via `.python-version`), **uv** project-local venv | The only toolchain on the machine (no Node). uv gives one-command install/run (`uv sync`, `uv run …`). |
| **FastAPI** (≥ 0.115) + **uvicorn[standard]** | Async-native, which fits concurrent LLM calls, a Playwright async browser and SSE in one process. Pydantic models double as the contract layer. |
| **sse-starlette** (`EventSourceResponse`) | Correct SSE framing, pings and disconnect handling, so we don't hand-roll it. SSE (not WebSockets) because traffic is one-directional server→browser and `EventSource` gives native reconnect + `Last-Event-ID` replay. |
| **httpx** (async) | Calls the OpenAI-compatible `/chat/completions` directly. No provider SDK is needed for one endpoint, and the adapter stays swappable. |
| **pydantic v2 + pydantic-settings** | Typed settings with `.env` support. Contracts are validated at every boundary. |
| **SQLite** + **SQLAlchemy 2.x** (sync ORM, stdlib `sqlite3` driver) + **Alembic** | Local single-user app. SQLite is the production engine, so tests use SQLite too (a separate file). Sync ORM calls run inside FastAPI `def` routes (threadpool). Data volume is tiny, so async DB adds nothing. Alembic covers the migration/verify gate. |
| **Playwright (Python, async API) + Chromium** | A real browser is the only faithful render check for CSS/Canvas/SVG/WebGL output. Its async API shares the event loop. It is installed via `uv run playwright install chromium`. It is a main dependency because it is used at runtime. |
| **Pillow** | Frame statistics (blank/static detection) and GIF assembly (Phase 3). |
| **Vanilla HTML/CSS/ES-module JS, no build** | No Node is available, and the UI is two pages with modest state. Zero-build static is served single-origin by FastAPI. |
| **stdlib `logging` + custom JSON formatter** | Structured JSON lines without an extra dependency. No framework-native tracing exists for a plain asyncio pipeline. |
| **pytest + pytest-asyncio + pytest-timeout** (dev group) | Test harness. Live LLM/browser tests run in the gate. |

> **Assumed:** the stack is Python/FastAPI/SQLite/vanilla-JS/Playwright. The user had no preference ("whatever gets the work and phases fastest"). Node is unavailable, Playwright is required for the render check, and Python covers server, agent and browser automation in one runtime.
> **Assumed:** no agent framework (LangGraph etc.). The pipeline is a fixed plan → code → bounded check/fix loop, so plain `asyncio` is simpler and easier to test. See `agent.md`.
> **Assumed:** models are `claude-haiku-5-5` for planning (`ANIMSTUDIO_PLANNER_MODEL`) and `claude-sonnet-5-5` for coding, fixing and refining (`ANIMSTUDIO_CODER_MODEL`). Both slugs were validated at intake and are re-validated by the scaffold gate.
> **Assumed:** dev port 8765 (`ANIMSTUDIO_PORT`) and host 127.0.0.1 (`ANIMSTUDIO_HOST`). The E2E live server uses port 8766.
> **Assumed:** the Three.js CDN import is pinned to `three@0.170.0` from `cdn.jsdelivr.net` (ESM + importmap). Coders are told to use exactly that version.

### Dependencies (`pyproject.toml`)
Main: `fastapi>=0.115,<1`, `uvicorn[standard]>=0.30`, `sse-starlette>=2.1`, `httpx>=0.27`,
`pydantic>=2.7`, `pydantic-settings>=2.3`, `sqlalchemy>=2.0.30`, `alembic>=1.13`,
`playwright>=1.47`, `pillow>=10.4`.
Dev group (`[dependency-groups] dev`): `pytest>=8.2`, `pytest-asyncio>=0.24`,
`pytest-timeout>=2.3`.
Build: `hatchling`, `[tool.hatch.build.targets.wheel] packages = ["src/animstudio"]`.
`requires-python = ">=3.12,<3.13"`. Commit `uv.lock`.

## Layout

```
.python-version                 # 3.12
pyproject.toml                  # deps, pytest config, hatch build
uv.lock
alembic.ini                     # script_location = src/animstudio/db/migrations
.env.example                    # every env var (below); .env is gitignored, never read by tools
.gitignore                      # .env, .venv/, data/, __pycache__/, .pytest_cache/, *.gif
README.md
spec/                           # this spec
data/                           # runtime only (gitignored): animstudio.db, *_test.db, logs/
src/animstudio/
  __init__.py                   # __version__ = "0.1.0"
  __main__.py                   # uvicorn.run("animstudio.app:create_app", factory=True, host, port)
  app.py                        # create_app(): logging, middleware, exception handlers, api_router, /play router, static mount, pages, lifespan
  config.py                     # Settings, get_settings() (lru_cache) + reset_settings()
  contracts.py                  # ALL shared models from api.md (frozen)
  observability/
    logging.py                  # JsonFormatter, configure_logging(settings), request_id contextvar, log_event(...)
    middleware.py               # RequestLoggingMiddleware
  llm/
    client.py                   # LLMClient Protocol, ChatMessage, LLMResponse, CallContext, LLMError hierarchy
    openai_compat.py            # OpenAICompatClient (httpx, retries, logging)
    check.py                    # `python -m animstudio.llm.check`: 1 minimal call per configured model
    metered.py                  # (P2) MeteredLLMClient
  prompts/                      # prompt files (markdown, {placeholders} via str.format_map)
    planner.system.md  planner.user.md  coder.system.md  coder.user.md  fixer.user.md
    refiner.user.md             # (P2)
  agent/
    prompt_loader.py            # load_prompt(name) -> str (cached, reads package files)
    style_seeds.py              # STYLE_SEEDS, pick_style_seeds(rng) -> tuple[str, str]
    planner.py                  # plan_storyboards(...)
    html_extract.py             # extract_html(text) -> str | None
    coder.py                    # write_html(...), fix_html(...)
    fix_loop.py                 # render_fix_loop(...)
    orchestrator.py             # run_generation(...)
    refiner.py                  # (P2) run_refinement(...)
  render/
    frame_stats.py              # pure: frame_stdev(img), changed_ratio(a, b)
    checker.py                  # PlaywrightRenderChecker
    gif_exporter.py             # (P3) GifExporter
  db/
    engine.py                   # get_engine(), get_session() ctx manager, reset_engine(); sqlite pragmas
    models.py                   # Animation, AnimationVersion (+ LlmUsage in P2)
    revision.py                 # current_revision(), head_revision(), is_at_head()
    migrations/ env.py  script.py.mako  versions/0001_initial.py  (0002_llm_usage.py in P2)
  services/
    draft_store.py              # DraftStore (in-memory, LRU of 20 generations)
    generation_runner.py        # GenerationRunner
    animations_repo.py          # AnimationsRepo
    refinement_runner.py        # (P2)
    pricing.py  usage_repo.py   # (P2)
  api/
    __init__.py                 # api_router = APIRouter(prefix="/api"); includes sub-routers
    errors.py                   # envelope helpers, ApiError, exception handlers
    health.py  generations.py  animations.py  play.py
    drafts.py  usage.py         # (P2)
    exports.py                  # (P3)
frontend/
  index.html  gallery.html
  css/ base.css  studio.css  gallery.css
  js/  api.js  studio.js  gallery.js  refine.js (P2)
tests/
  conftest.py                   # env isolation, test DB migrate/teardown, live-key guard, fixtures
  fixtures/html/*.html          # render-check fixtures
  unit/  integration/  e2e/
```

### Settings (`config.py`, env prefix `ANIMSTUDIO_`, `.env` at repo root resolved absolutely)
| Env var | Field | Default |
|---|---|---|
| `LLM_KEY` (or `ANIMSTUDIO_LLM_KEY`) | `llm_key: SecretStr` | required |
| `LLM_ENDPOINT` (or `ANIMSTUDIO_LLM_ENDPOINT`) | `llm_endpoint: str` (base URL ending `/v1`, trailing `/` stripped) | required |
| `ANIMSTUDIO_HOST` | `host` | `127.0.0.1` |
| `ANIMSTUDIO_PORT` | `port` | `8765` |
| `ANIMSTUDIO_DATABASE_URL` | `database_url` | `sqlite:///data/animstudio.db` (relative paths resolved against repo root) |
| `ANIMSTUDIO_TEST_DATABASE_URL` | read only by `tests/conftest.py` | `sqlite:///data/animstudio_test.db` |
| `ANIMSTUDIO_PLANNER_MODEL` | `planner_model` | `claude-haiku-5-5` |
| `ANIMSTUDIO_CODER_MODEL` | `coder_model` | `claude-sonnet-5-5` |
| `ANIMSTUDIO_PLANNER_MAX_TOKENS` | | `2000` |
| `ANIMSTUDIO_CODER_MAX_TOKENS` | | `12000` |
| `ANIMSTUDIO_PLANNER_TEMPERATURE` / `ANIMSTUDIO_CODER_TEMPERATURE` | | `0.9` / `0.4` |
| `ANIMSTUDIO_LLM_TIMEOUT_SECONDS` | | `180` |
| `ANIMSTUDIO_LLM_MAX_RETRIES` | | `3` |
| `ANIMSTUDIO_MAX_FIX_ATTEMPTS` | `max_fix_attempts` (0–5) | `2` |
| `ANIMSTUDIO_RENDER_TIMEOUT_SECONDS` | | `20` |
| `ANIMSTUDIO_RENDER_FRAME_TIMES` | two floats, `"1.2,2.0"` | `1.2,2.0` |
| `ANIMSTUDIO_RENDER_CONCURRENCY` | | `2` |
| `ANIMSTUDIO_DRAFT_RETENTION` | generations kept in memory | `20` |
| `ANIMSTUDIO_LOG_LEVEL` | | `INFO` |
| `ANIMSTUDIO_LOG_FILE` | JSON lines file (also stdout) | `data/logs/animstudio.log` |
| `ANIMSTUDIO_PRICING` (P2) | JSON `{"model": [in_per_M, out_per_M]}` | `{"claude-sonnet-5-5":[3.0,15.0],"claude-haiku-5-5":[1.0,5.0]}` |
| `ANIMSTUDIO_GIF_WIDTH` / `_GIF_FPS` / `_GIF_MAX_SECONDS` (P3) | | `480` / `12` / `6` |

The scaffold's `config.py` declares **every** field in this table, including the P2/P3
fields, so later slices never edit `config.py`. Settings use `extra="ignore"`. `LLM_KEY`/`LLM_ENDPOINT` are read via
`validation_alias=AliasChoices("ANIMSTUDIO_LLM_KEY","LLM_KEY")`. Every enum-like and
JSON value is read through a resolved property that strips inline `# comments` and
whitespace. Missing `LLM_KEY` or `LLM_ENDPOINT` fails startup with a message naming the var
and pointing at `.env` (and never echoes values). `get_settings()` is `lru_cache`d.
`reset_settings()` clears it for tests. `data/` and `data/logs/` are created on startup.

## Interface contracts (cross-slice; signatures are binding)

```python
# llm/client.py  (scaffold)
class ChatMessage(BaseModel): role: Literal["system","user","assistant"]; content: str
class CallContext(BaseModel):
    run_id: str; run_kind: Literal["generation","refinement","check"]
    variation_id: str | None = None; purpose: Literal["plan","code","fix","refine","check"]
class LLMResponse(BaseModel):
    text: str; model: str; prompt_tokens: int; completion_tokens: int; latency_ms: int
class LLMError(Exception): code: str; message: str; hint: str | None   # base
class LLMAuthError(LLMError)      # 401/403 → code "llm_auth_error", hint "Check LLM_KEY in .env"
class LLMModelError(LLMError)     # 404 / model-not-found 400 → "llm_model_error"
class LLMUnavailableError(LLMError)  # timeouts, 429/5xx after retries → "llm_unavailable"
class LLMClient(Protocol):
    async def complete(self, *, messages: list[ChatMessage], model: str, max_tokens: int,
                       temperature: float, ctx: CallContext) -> LLMResponse: ...
    async def aclose(self) -> None: ...

# llm/openai_compat.py  (scaffold)
class OpenAICompatClient:  # implements LLMClient
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None): ...
    # POST {llm_endpoint}/chat/completions, Bearer llm_key, body {model, messages, max_tokens, temperature}
    # retries 429/5xx/timeouts with exponential backoff 1s,2s,4s (max ANIMSTUDIO_LLM_MAX_RETRIES)
    # missing usage → tokens 0; logs one `llm_call` line per attempt outcome

# contracts.py (scaffold) — also defines:
class RenderChecker(Protocol):
    async def check(self, html: str) -> RenderReport: ...
EventSink = Callable[[StudioEvent], Awaitable[None]]       # StudioEvent = discriminated union on "type"

# render/checker.py  (P1-A)
class PlaywrightRenderChecker:  # implements RenderChecker
    def __init__(self, settings: Settings): ...
    async def start(self) -> None   # launch chromium once; args ["--use-angle=swiftshader","--enable-unsafe-swiftshader","--ignore-gpu-blocklist"]
    async def check(self, html: str) -> RenderReport   # new context per check, viewport 640x360, semaphore(render_concurrency)
    async def close(self) -> None
# render/frame_stats.py (P1-A, pure): frame_stdev(img: Image.Image) -> float; changed_ratio(a, b, threshold=8) -> float

# agent (P1-B)
def pick_style_seeds(rng: random.Random) -> tuple[str, str]
async def plan_storyboards(prompt: str, seeds: tuple[str, str], *, llm: LLMClient,
                           settings: Settings, ctx: CallContext) -> tuple[Storyboard, Storyboard]  # raises PlanError
def extract_html(text: str) -> str | None
async def write_html(prompt: str, storyboard: Storyboard, *, llm, settings, ctx) -> str   # raw model text
async def fix_html(storyboard: Storyboard, current: str, issues: list[RenderIssue], *, llm, settings, ctx) -> str
StatusCallback = Callable[[Literal["coding","render_checking","fixing","refining"], int], Awaitable[None]]  # (step, attempt)
async def render_fix_loop(raw_text: str, storyboard: Storyboard, *, llm: LLMClient, checker: RenderChecker,
                          settings: Settings, ctx: CallContext, on_status: StatusCallback,
                          start_attempt: int = 1) -> FixLoopResult   # FixLoopResult(html, report, attempts, flagged)
async def run_generation(prompt: str, *, generation_id: str, variation_ids: tuple[str, str],
                         llm: LLMClient, checker: RenderChecker, settings: Settings, emit: EventSink,
                         rng: random.Random | None = None,
                         clock: Callable[[], datetime] = utc_now) -> GenerationOutcome
#   never raises for LLM/render failures; always emits generation.completed last;
#   on asyncio.CancelledError: emits generation.completed(status="cancelled") then re-raises.

# services (P1-C)
class DraftStore:
    def register_generation(self, generation_id, prompt, variation_ids) -> None
    def mark_ready(self, generation_id, view: VariationView) -> None
    def mark_failed(self, generation_id, variation_id) -> None
    def get(self, variation_id) -> DraftVariation | None
class GenerationRunner:
    def __init__(self, *, llm, checker, settings, drafts: DraftStore): ...
    async def start(self, prompt: str) -> GenerationHandle        # (generation_id, variation_ids); cancels running one
    def subscribe(self, generation_id: str, after_seq: int = 0) -> AsyncIterator[tuple[int, StudioEvent]]  # KeyError → 404
    async def shutdown(self) -> None
class AnimationsRepo:
    def save_draft(self, draft: DraftVariation) -> tuple[AnimationDetail, bool]   # bool = created
    def list(self) -> list[AnimationSummary]
    def get(self, animation_id: str) -> AnimationDetail | None
    def get_html(self, animation_id: str, version: int | None = None) -> str | None

# (P2-A) agent/refiner.py
async def run_refinement(*, refinement_id: str, draft: DraftVariation, instruction: str, llm: LLMClient,
                         checker: RenderChecker, settings: Settings, emit: EventSink,
                         clock=utc_now) -> RefinementOutcome   # outcome.version: DraftVersion | None
# (P2-B) llm/metered.py, services/pricing.py, services/usage_repo.py
class MeteredLLMClient:  # implements LLMClient; wraps inner client; records one LlmUsage row per successful call
    def __init__(self, inner: LLMClient, usage: UsageRepo, pricing: Pricing): ...
class Pricing: def cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> tuple[float, bool]  # (usd, unpriced)
class UsageRepo:
    def record(self, ctx: CallContext, resp: LLMResponse, cost_usd: float, unpriced: bool) -> None
    def totals_for_run(self, run_id: str, variation_id: str | None = None) -> UsageTotals
    def summary(self) -> UsageSummary
# (P3-A) render/gif_exporter.py
class GifExporter:
    def __init__(self, settings: Settings): ...
    async def export(self, html: str, loop_seconds: float) -> bytes   # raises ExportError
```

App wiring (lifespan in `app.py`). Phase 1: create `OpenAICompatClient`, start
`PlaywrightRenderChecker`, create `DraftStore` and `GenerationRunner`, and store them on
`app.state`. The DB revision check fails startup unless `is_at_head()`. Shutdown closes
everything. Phase 2 wraps the client in `MeteredLLMClient` and adds `RefinementRunner`.
Phase 3 adds `GifExporter`. Routes obtain these via small dependency functions in
`api/__init__.py` (`get_runner`, `get_drafts`, `get_repo`, …).

## Observability

Every log line is one JSON object on stdout and in `ANIMSTUDIO_LOG_FILE`, with fields
`ts`, `level`, `logger`, `event`, `message`, `request_id` (from the contextvar, if any),
plus the event-specific fields below. Secrets and full documents are never logged.

| `event` | Emitted by | Fields |
|---|---|---|
| `http_request` | middleware (every request except `/static/*` at DEBUG) | `method`, `path`, `status`, `latency_ms`, `error` (exception class/message or null) |
| `llm_call` | `OpenAICompatClient` | `run_id`, `run_kind`, `variation_id`, `purpose`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `attempt`, `input_summary` (first 120 chars of last user message), `output_summary` (first 120 chars of reply), `error` |
| `agent_step` | orchestrator/fix loop/refiner | `generation_id`/`refinement_id`, `variation_id`, `step`, `attempt`, `issues` (count), `latency_ms` |
| `render_check` | checker | `ok`, `issue_kinds`, `stdev`, `changed_ratio`, `duration_ms` |
| `generation_done` | runner | `generation_id`, `status`, `ready_count`, `failed_count`, `latency_ms` |

The request id is generated per request (uuid4 hex) and returned as `X-Request-ID`.

## Conventions

- **Python style:** typed everywhere (`from __future__ import annotations`), snake_case
  modules and functions, PascalCase classes, `UPPER_SNAKE` constants for every threshold
  (thresholds that users may tune come from settings). One responsibility per module.
  There is no `print` in app code (except `llm/check.py` CLI output).
- **Boundaries:** cross-module inputs and outputs are pydantic models from `contracts.py`
  or the dataclasses/models named above. Never use raw dicts across a module boundary.
- **Async:** agent, llm, render and runners are `async`. DB repos are sync, called from
  `def` routes or via `anyio.to_thread.run_sync` from async code. Never block the event
  loop with sync DB or Pillow work inside the orchestrator. Run Pillow frame stats through
  `asyncio.to_thread`.
- **Errors:** routes raise `ApiError(code, message, hint, status)`. Handlers in
  `api/errors.py` render the envelope. `RequestValidationError` → `validation_error` 422
  with the first error's field path in the message. Unhandled exceptions → `internal_error`
  500 (logged with traceback, never returned). Pipeline failures travel as events, never as
  route exceptions (see `code.md`: pipeline errors render readable, retryable errors).
- **Prompts:** only in `src/animstudio/prompts/*.md`, loaded by `prompt_loader.load_prompt`.
  Placeholders use `{name}` with `str.format_map`. Literal braces in prompt files are
  doubled `{{ }}`. There are no prompt string literals in Python.
- **DB:** sessions come from `get_session()` (context manager, commit or rollback).
  Queries are parameterised ORM only. SQLite pragmas `foreign_keys=ON`, `journal_mode=WAL`
  are set on connect. Alembic uses `render_as_batch=True` and explicit revision ids `0001`,
  `0002`. The URL comes from `get_settings().database_url`.
- **Singletons:** `get_settings`, `get_engine` expose `reset_*()` for tests.
- **Frontend:** ES modules (`<script type="module">`), no framework, no build, no CDN for
  app UI. DOM built with `document.createElement` / `textContent`. Never use `innerHTML`
  with model output. `data-testid` attributes exactly as in `ui.md`. Fetch helpers unwrap
  the envelope and throw `ApiError {code, message, hint}`.
- **Tests:**
  - Layout `tests/unit` (deterministic: no network, no browser; may use a tiny in-file
    `FakeLLM` implementing `LLMClient` with node-tagged outputs; inject `rng`/`clock`),
    `tests/integration` (real LLM via `.env`, real Chromium, SQLite test DB), `tests/e2e`
    (live server subprocess + Playwright).
  - Markers (registered, `--strict-markers`): `live` (real LLM), `browser` (real Chromium),
    `e2e`. **The gate runs all of them.** `tests/conftest.py` fails the session (it does not
    skip) if `live` tests are collected and `LLM_KEY`/`LLM_ENDPOINT` are absent, with the
    message "LLM_KEY / LLM_ENDPOINT missing from .env — live gate cannot run". Presence is
    checked as a bool only.
  - `pyproject` pytest config: `testpaths=["tests"]`, `asyncio_mode="auto"`,
    `asyncio_default_fixture_loop_scope="session"`, `timeout=900`, `addopts="-ra --strict-markers"`.
  - Test DB: session-scoped autouse fixture sets `ANIMSTUDIO_DATABASE_URL` to
    `ANIMSTUDIO_TEST_DATABASE_URL` (default `sqlite:///data/animstudio_test.db`) **before**
    importing app modules, deletes any stale file, runs `alembic.command.upgrade(cfg, "head")`,
    calls `reset_settings()`/`reset_engine()`, and deletes the file at the end. A function
    fixture `clean_db` truncates tables between DB tests.
  - `app_client` fixture: `with TestClient(create_app()) as c` (runs lifespan → real checker).
  - E2E: tests use **`playwright.async_api`** in async tests. The sync API raises inside
    pytest-asyncio's running loop. The `live_server` fixture (`tests/e2e/conftest.py`)
    deletes and migrates `data/animstudio_e2e.db` via `subprocess.run(["uv","run","alembic","upgrade","head"], env=…)`,
    then spawns `["uv","run","python","-m","animstudio"]` from the repo root with
    `ANIMSTUDIO_PORT=8766`, `ANIMSTUDIO_DATABASE_URL=sqlite:///data/animstudio_e2e.db` and
    `ANIMSTUDIO_LOG_FILE=data/logs/e2e.log` (log file truncated first). It polls
    `/api/health` for up to 30 s, yields `http://127.0.0.1:8766`, then terminates (SIGTERM,
    then kill after 10 s).
  - Integration and E2E assertions are structural and invariant-based, never exact prose.
    Test names read as sentences.
- **README:** the first line states "All commands run from the repo root". Every command
  uses `uv run` and is followed by its verify command.

## Scaffold slice — exact definition of done

1. `uv sync` installs all deps. `uv run playwright install chromium` installs the browser.
2. `uv run python -m animstudio` boots on `127.0.0.1:8765` with no error. `GET /api/health`
   returns the envelope with `db_revision "0001"`, `db_at_head true` and
   `llm_configured true`. `GET /` serves the placeholder Studio page containing "Animation
   Studio" and linking `/static/css/base.css` (200, non-empty, contains `--c-pink`).
   `GET /gallery` serves the placeholder gallery.
3. `uv run alembic upgrade head` then `uv run alembic current` prints `0001 (head)`. The
   migration creates `animations` and `animation_versions` exactly as in `data.md`.
4. `uv run python -m animstudio.llm.check` makes one minimal real call per configured model
   (`messages=[{"role":"user","content":"Reply with exactly: OK"}]`, `max_tokens=10`). For
   each it prints `LLM OK model=<model> latency_ms=<n> prompt_tokens=<n> completion_tokens=<n>`.
   It exits non-zero with a readable `LLM FAIL model=… code=… hint=…` otherwise. It never
   prints the key.
5. `uv run pytest -q` passes: `tests/unit/test_config.py` (comment-stripping, defaults,
   missing-key error message), `tests/unit/test_contracts.py` (round-trip of every event
   type and validation bounds of Storyboard), `tests/integration/test_health.py` (envelope +
   revision), and `tests/integration/test_llm_live.py` (`live`: both models answer, text
   non-empty, `prompt_tokens > 0`, and a bogus model slug raises `LLMModelError`).
6. `.env.example` lists every var in the Settings table with placeholder values
   (`LLM_KEY=`, `LLM_ENDPOINT=https://your-endpoint.example/v1`).
7. Request logging middleware and JSON logging are active. Booting and hitting
   `/api/health` writes an `http_request` line to `data/logs/animstudio.log`.
