# Animation Studio

All commands run from the repo root (`/Users/sai/workspace/lab/0shot-demo`, i.e. the
directory containing `pyproject.toml`). Every command uses `uv run`, so no manual
virtualenv activation is needed.

Animation Studio is a local, single-user web app. You describe an animation in a sentence,
and an AI agent turns it into two looping animations in clearly different styles. You
pick one and save it to a colourful gallery. See `spec/roadmap.md` for the full plan.

**Current state: scaffold.** The server boots, the database is migrated, the LLM key is
verified live, and the Studio/Gallery pages are placeholders. Phase 1 adds generation.

## Requirements

- Python 3.12 (pinned in `.python-version`; uv downloads it if missing)
- [uv](https://docs.astral.sh/uv/)
- An OpenAI-compatible LLM endpoint and key

## Setup

```bash
# cwd: repo root
cp -n .env.example .env         # skip if .env exists; then set LLM_KEY and LLM_ENDPOINT (base URL ending in /v1)
uv sync                         # creates .venv and installs all dependencies
uv run playwright install chromium
uv run alembic upgrade head     # creates data/animstudio.db at revision 0001
```

Verify:

```bash
# cwd: repo root
uv run alembic current                  # prints: 0001 (head)
uv run python -m animstudio.llm.check   # prints one "LLM OK model=… latency_ms=… prompt_tokens=… completion_tokens=…" line per model
```

`.env` is gitignored. `.env.example` documents every setting (all optional except
`LLM_KEY` and `LLM_ENDPOINT`). Models default to `claude-haiku-5-5` (planner) and
`claude-sonnet-5-5` (coder).

## Run

```bash
# cwd: repo root
uv run python -m animstudio
```

Verify (in another terminal):

```bash
# cwd: repo root
curl -fsS http://127.0.0.1:8765/api/health
# {"ok":true,"data":{"status":"ok","version":"0.1.0","db_revision":"0001","db_at_head":true,"llm_configured":true}}
```

- Studio: http://127.0.0.1:8765/
- Gallery: http://127.0.0.1:8765/gallery
- Port/host: set `ANIMSTUDIO_PORT` / `ANIMSTUDIO_HOST` in `.env`.

The server refuses to start if the database is not at the latest revision; run
`uv run alembic upgrade head` first. Logs are JSON lines on stdout and in
`data/logs/animstudio.log` (one `http_request` line per request, one `llm_call` line per
LLM attempt).

## Test

```bash
# cwd: repo root
uv run pytest -q
```

Verify: the last line reads `N passed`. The suite calls the **real** LLM endpoint
(tests marked `live`) and fails immediately with
`LLM_KEY / LLM_ENDPOINT missing from .env — live gate cannot run` if the keys are absent.
It uses an isolated SQLite file (`data/animstudio_test.db`, override with
`ANIMSTUDIO_TEST_DATABASE_URL`) that is created, migrated and deleted per run; your
`data/animstudio.db` is never touched.

## Layout

```
src/animstudio/     app package (config, contracts, llm/, db/, api/, observability/)
frontend/           zero-build static pages served at /, /gallery and /static/*
tests/              unit/ (no network) and integration/ (real LLM, SQLite test DB)
alembic.ini         migrations live in src/animstudio/db/migrations
spec/               product and technical spec
```
