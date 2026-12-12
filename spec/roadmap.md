# Roadmap — Animation Studio

## What

Animation Studio is a local, single-user web app. You describe an animation in a sentence,
and an AI agent turns it into **two looping animations in clearly different styles**. Each
one is a self-contained web document. The agent plans each animation as a short
storyboard, writes it, plays it in a real browser to check that it renders, moves and has
no errors, and fixes it on its own when the check fails. You watch both variations arrive
live, pick the one you like, and save it to a colourful, shop-style **gallery** where
everything you saved keeps playing.

## Who

One person on their own machine, exploring ideas for animated visuals: loaders, hero
backgrounds, ambient loops, playful motion studies. There are no accounts and no sharing.
It runs only on localhost.

## Primary journey (Phase 1)

1. Open the Studio and type a prompt, for example "a jellyfish drifting through a neon reef".
2. Click **Generate**. Two variation cards appear immediately. Each card shows its live step
   (Planning… → Coding… → Render-checking… → Fixing (try 2)… → Ready) and, once planned,
   its storyboard: title, style direction, technique, palette, elements, loop length and
   motion notes.
3. Each variation starts playing in its card as soon as it is ready, without waiting for
   the other one.
4. **Pick** one and click **Save to gallery**. Only saved animations are kept. Everything
   else is an ephemeral draft.
5. Open the **Gallery**. The saved animation plays live in a grid card that shows its title,
   prompt and date. Click a card to see it larger along with its storyboard.
6. **Regenerate** reruns the same prompt and produces fresh variations.

## Success criteria (product level)

- [ ] A prompt produces exactly 2 variations with different style directions. A variation
      is either Ready or Failed (with a readable reason), and Phase 1 never shows a variation
      stuck in a step once its run has finished.
- [ ] Each variation's live step updates reach the UI while the work is happening, and the
      first finished variation becomes playable before the second one finishes.
- [ ] Every Ready variation either passed the render check (no script errors, no failed
      loads, not blank, visibly moving) or is shown with an "issues detected" flag that lists
      the concrete problems that were still present after the automatic fix attempts.
- [ ] Nothing reaches the gallery unless the user clicks Save. A saved animation still
      plays in the gallery after the server restarts.
- [ ] Animations always play isolated from the app. A generated document cannot read or
      change the app page, its storage or its API.
- [ ] A typical generation (both variations Ready) finishes within about 60–120 s. Quality
      matters more than speed.

## Out of scope (all phases unless noted)

- Accounts, auth, multi-user, sharing, publishing, cloud hosting.
- Image or vision-model judging of aesthetic quality. The user ruled this out. The render
  check is mechanical only.
- Uploading images or assets. Animations are code-only (plus allow-listed CDN libraries).
- Gallery search, filters, tags, favourites, folders, sorting options, or deleting items.
  > **Assumed:** gallery delete is out of scope. The brief says to keep the gallery simple, and its test DB is isolated so test runs do not pollute it.
- Video export (MP4/WebM). Only GIF, in Phase 3.
- Persisting drafts or a generation history. Drafts live only while the server runs.
- Editing generated code by hand in the app.

## Phases of Development

All commands run **from the repo root** (`/Users/sai/workspace/lab/0shot-demo`). Every gate
runs against the **real LLM** (keys loaded from `.env`), the **real headless Chromium**, and
the **production DB engine (SQLite)**, using an isolated test database file that the test
harness creates and deletes. A missing `LLM_KEY` or `LLM_ENDPOINT` fails the gate. It never
skips it.

**Dev server run command (all phases):** `uv run python -m animstudio`
→ Studio at `http://127.0.0.1:8765/`, Gallery at `http://127.0.0.1:8765/gallery`,
health at `http://127.0.0.1:8765/api/health` (port overridable with `ANIMSTUDIO_PORT`).
The root session launches it with the terminal tool's background mechanism and
health-checks in a follow-up call.

---

### Scaffold — minimal runnable skeleton (one slice, runs before Phase 1)

**Goal:** the layout in `architecture.md` → `## Layout` exists as a runnable skeleton:
dependencies install, the app boots on 8765, the health endpoint answers, the DB is
migrated to `0001`, the LLM key and both model slugs are proven live, the test harness is
green, and the frozen shared contracts exist so Phase 1 slices can build in parallel.

**Slice S — `scaffold`** (owns everything below; no dependencies)
- `pyproject.toml`, `uv.lock`, `.python-version` (`3.12`), `alembic.ini`, `.env.example`,
  `.gitignore`, `README.md`
- `src/animstudio/__init__.py`, `__main__.py`, `app.py`, `config.py`, `contracts.py`
  (written **verbatim to the shapes in `spec/api.md`**, all phases' types included and then
  frozen)
- `src/animstudio/observability/` (`logging.py`, `middleware.py`)
- `src/animstudio/llm/` (`client.py`, `openai_compat.py`, `check.py`). This is the complete
  LLM abstraction with retries, error mapping and per-call logging. Phase 1 uses it as is.
- `src/animstudio/db/` (`engine.py`, `models.py`, `revision.py`,
  `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial.py`).
  This is the full Phase 1 schema (`animations`, `animation_versions`).
- `src/animstudio/api/__init__.py` (`api_router`), `api/errors.py` (envelope + exception
  handlers), `api/health.py`
- `frontend/index.html`, `frontend/gallery.html` (placeholder pages that load
  `/static/css/base.css`), `frontend/css/base.css` (placeholder with the design tokens from
  `ui.md`)
- `tests/conftest.py` (test DB setup/teardown, live-key guard, `app_client` fixture),
  `tests/unit/test_config.py`, `tests/unit/test_contracts.py`,
  `tests/integration/test_health.py`, `tests/integration/test_llm_live.py`

**Gate (run in order; all must succeed):**
```bash
# cwd: repo root
uv sync
uv run playwright install chromium
uv run alembic upgrade head && uv run alembic current        # must print: 0001 (head)
uv run python -m animstudio.llm.check                         # must print 2 lines: "LLM OK model=claude-haiku-5-5 …" and "LLM OK model=claude-sonnet-5-5 …"
uv run pytest -q                                              # smoke + config + contracts + live LLM, all green
# boot check (root session, background launch): uv run python -m animstudio
curl -fsS http://127.0.0.1:8765/api/health                    # {"ok":true,"data":{"status":"ok","db_revision":"0001","db_at_head":true,"llm_configured":true,...}}
curl -fsS http://127.0.0.1:8765/ | grep -q 'Animation Studio'
```

**How the user tests it:** not user-facing. The root session verifies the gate.

---

### Phase 1 — "Prompt → Two Styles → Save to Gallery" (first win)

**Goal:** the full primary journey above, real on every step. Real LLM planning and coding,
a real headless-browser render check with automatic fixes, live streaming into the Studio,
Save to gallery, and a live-playing gallery. Regenerate works. The UI is visually complete,
with clearly labelled **non-functional stubs** for refine-by-chat, version history,
cost/running total ("Coming in Phase 2") and Export GIF ("Coming in Phase 3").

Capabilities: [generate-variations](capabilities/generate-variations.md),
[render-check-autofix](capabilities/render-check-autofix.md),
[save-and-gallery](capabilities/save-and-gallery.md).

Real vs stubbed surfaces in Phase 1:
| Surface | Phase 1 |
|---|---|
| Prompt, Generate, Regenerate, live step status, storyboard, sandboxed playback, render badge + issue list, Pick, Save to gallery, Gallery grid, Gallery detail modal | **REAL** |
| Refine-by-chat panel, Version history list | STUB: "Coming in Phase 2" |
| Cost of this generation, Running total pill | STUB: "Coming in Phase 2" |
| Export GIF button (Studio and Gallery detail) | STUB: "Coming in Phase 3" |

**Independent slices (all six start in parallel; each owns only the paths listed):**

| Slice | Owns (disjoint) | Build dependency | Gate-time dependency |
|---|---|---|---|
| **P1-A `render-check`** | `src/animstudio/render/` (`__init__.py`, `checker.py`, `frame_stats.py`); `tests/fixtures/html/` (`good_css.html`, `good_canvas.html`, `threejs_cdn.html`, `broken_js.html`, `blank.html`, `static.html`, `missing_cdn.html`); `tests/unit/test_frame_stats.py`; `tests/integration/test_render_checker.py` | Scaffold only | none |
| **P1-B `agent-pipeline`** | `src/animstudio/agent/` (`__init__.py`, `prompt_loader.py`, `style_seeds.py`, `planner.py`, `html_extract.py`, `coder.py`, `fix_loop.py`, `orchestrator.py`); `src/animstudio/prompts/` (`planner.system.md`, `planner.user.md`, `coder.system.md`, `coder.user.md`, `fixer.user.md`); `tests/unit/test_html_extract.py`, `tests/unit/test_planner_parse.py`, `tests/unit/test_style_seeds.py`, `tests/unit/test_orchestrator_flow.py`; `tests/integration/test_agent_live.py` | Scaffold only. It codes against the `RenderChecker` protocol in `contracts.py`. | P1-A (its live test uses the real `PlaywrightRenderChecker`) |
| **P1-C `api-persistence`** | `src/animstudio/services/` (`__init__.py`, `draft_store.py`, `generation_runner.py`, `animations_repo.py`); `src/animstudio/api/generations.py`, `api/animations.py`, `api/play.py`, **edits** to `api/__init__.py` and `app.py` (lifespan wiring), **edits** to `README.md` (Phase 1 usage section); `tests/unit/test_draft_store.py`, `tests/unit/test_generation_runner.py`; `tests/integration/test_api_animations.py`, `tests/integration/test_api_generation_live.py` | Scaffold only. It codes against `run_generation` and `PlaywrightRenderChecker` signatures in `architecture.md`. | P1-A, P1-B |
| **P1-D `studio-ui`** | `frontend/index.html`, `frontend/css/base.css` (replaces the placeholder), `frontend/css/studio.css`, `frontend/js/api.js`, `frontend/js/studio.js` | Scaffold only (contracts in `api.md` + `ui.md`) | P1-C |
| **P1-E `gallery-ui`** | `frontend/gallery.html`, `frontend/css/gallery.css`, `frontend/js/gallery.js` | Scaffold only. It uses only the `base.css` class contract in `ui.md`. | P1-C, P1-D |
| **P1-F `e2e-smoke`** | `tests/e2e/__init__.py`, `tests/e2e/conftest.py` (live-server subprocess fixture), `tests/e2e/test_studio_journey.py` | Scaffold only (test ids in `ui.md`, routes in `api.md`) | P1-A … P1-E |

No schema change in Phase 1 (the scaffold already created revision `0001`).

**Required Phase 1 gate cases (each must exist and pass; they derive from the capability
success criteria):**
- P1-A `test_render_checker.py` (`browser`): the good CSS, canvas and Three.js-CDN fixtures
  are `ok`. `broken_js` gives `page_error` containing `ReferenceError`. `blank` gives `blank`.
  `static` gives `static` and not `blank`. `missing_cdn` gives `request_failed`.
  `test_frame_stats.py` uses synthetic images: solid gives stdev < 2, and an identical pair
  gives changed_ratio 0.
- P1-B `test_agent_live.py` (`live`, `browser`): (1) a full `run_generation` on the hard
  prompt `🌊 vagues calmes au coucher du soleil, très lent`, asserting per-variation event
  order, 2 `variation.ready`, distinct style directions, valid storyboards,
  `<html`…`</html>` ≤ 200 KB, `flagged == (not render_report.ok)`, and
  `generation.completed` last. (2) A 3D prompt `a low-poly crystal slowly rotating with
  orbiting sparks` completes with ≥ 1 ready variation. (3) `fix_html` on
  `tests/fixtures/html/broken_js.html` with its real issues returns a document that passes
  the real checker. Unit tests: `extract_html` (fenced, unfenced with prose, truncated
  → None, > 200 KB → None); planner parsing (prose-wrapped JSON, clamped loop_seconds,
  identical style directions rejected); `pick_style_seeds` is deterministic with a seeded
  rng and returns distinct seeds; orchestrator flow with a node-tagged `FakeLLM` + fake
  checker (fix loop stops at `1 + max_fix_attempts`, one variation's LLM error does not stop
  the other, cancellation emits `status="cancelled"`).
- P1-C `test_api_generation_live.py` (`live`, `browser`): POST → SSE consumed to
  `generation.completed`, every event parses into `contracts.StudioEvent`, and replay with
  `Last-Event-ID: 2` resumes at seq 3. Save of a ready variation gives 201. Saving again gives
  200 with the same id. The list contains it, and `/play/animations/{id}` has the CSP sandbox
  header and the HTML. A second POST during a running generation ends the first stream with
  `cancelled`. `test_api_animations.py` (deterministic, DB): seeds `DraftStore` directly and
  checks save, idempotency, 404 `draft_not_found`, 409 `variation_not_ready`, 404
  `animation_not_found`, 422 envelope for a 2-char prompt, plus a restart-survival case that
  builds a fresh app on the same DB file and still lists and plays the item.
- P1-F `test_studio_journey.py` (`e2e`): as described under Gate. It also asserts the empty
  state copy, that each player iframe has `sandbox="allow-scripts"` and no
  `allow-same-origin`, that the four stub test ids are visible with "Coming in Phase"
  text, and that `/gallery` with an empty DB (fresh e2e DB, checked before saving) shows
  `gallery-empty`.

**Gate (run in order; all must succeed):**
```bash
# cwd: repo root
uv sync
uv run alembic upgrade head && uv run alembic current        # must print: 0001 (head)
uv run pytest -q                                              # unit + integration (real LLM, real Chromium, SQLite test DB) + e2e live-server Playwright journey
# boot check (root session, background launch): uv run python -m animstudio
curl -fsS http://127.0.0.1:8765/api/health
curl -fsS http://127.0.0.1:8765/ | grep -q 'data-testid="prompt-input"'
curl -fsS http://127.0.0.1:8765/gallery | grep -q 'data-testid="gallery-grid"'
curl -fsS http://127.0.0.1:8765/static/css/base.css | grep -q -- '--c-pink'
curl -fsS http://127.0.0.1:8765/static/js/studio.js | grep -q 'EventSource'
```
`uv run pytest -q` includes `tests/e2e/test_studio_journey.py`. That test boots the real
server via `uv run python -m animstudio` on port 8766 with an isolated SQLite file and a
dedicated log file. It walks prompt → 2 variations Ready (different style directions,
storyboard titles shown, iframes sandboxed with real HTML) → Pick → Save → Gallery shows the
card with the same title, playing from `/play/animations/{id}`. It then asserts that the
server log file contains `http_request` and `llm_call` JSON lines carrying the run's
`generation_id` (observability gate).

**How the user tests it:**
1. Run `uv run python -m animstudio` and open `http://127.0.0.1:8765/`. You see the empty
   state ("Describe a loop…") with example chips.
2. Type `a jellyfish drifting through a neon reef` and click **Generate**. Two cards
   (Variation A and Variation B) show Planning… and then their storyboards, with different
   style directions. Each card moves through Coding…, Render-checking… and sometimes
   Fixing (try 2)…, then starts playing when Ready. One may finish well before the other.
3. Check that each card shows a **Render check: passed** badge, or **Issues detected** with
   an expandable list.
4. Click **Pick this one** on either card, then **Save to gallery**. A "Saved to gallery"
   confirmation with a link appears.
5. Click **Regenerate**. Two fresh variations replace the old ones. The saved one is unaffected.
6. Open **Gallery**. Your saved animation plays in a card that shows its title, prompt and
   date. Click it to open the large view with its storyboard. Restart the server and it is
   still there.
7. Labelled stubs, which are not bugs: the **Refine by chat** panel, **Version history** and
   the **cost** pill say "Coming in Phase 2". **Export GIF** says "Coming in Phase 3".

---

### Phase 2 — "Refine by Chat + Version History + Cost Tracking"

**Goal:** after picking a variation, the user chats to refine it ("make it faster, more
purple"). Each instruction produces a new, render-checked version that streams in live. The
version history lists every version and any earlier one can be restored. Save to gallery
persists the whole history and can be clicked again later to update the saved item. Every
generation and refinement shows its cost, and the header shows the running total across
all LLM calls. The refine panel, version list and cost pill stubs become real. Export GIF
remains a stub.

Capabilities: [refine-by-chat](capabilities/refine-by-chat.md),
[version-history](capabilities/version-history.md),
[cost-tracking](capabilities/cost-tracking.md).

**Independent slices (all five start in parallel):**

| Slice | Owns (disjoint) | Build dependency | Gate-time dependency |
|---|---|---|---|
| **P2-A `refiner-agent`** | `src/animstudio/agent/refiner.py`, `src/animstudio/prompts/refiner.user.md`; `tests/unit/test_refiner_messages.py`; `tests/integration/test_refiner_live.py` | Phase 1 (imports `agent.fix_loop.render_fix_loop`, no edits) | none |
| **P2-B `usage-metering`** | `src/animstudio/llm/metered.py`; `src/animstudio/services/pricing.py`, `services/usage_repo.py`; `src/animstudio/api/usage.py`; **edits** to `src/animstudio/db/models.py`; `src/animstudio/db/migrations/versions/0002_llm_usage.py`; `tests/unit/test_pricing.py`; `tests/integration/test_usage_live.py` | Phase 1 | none |
| **P2-C `drafts-versions-api`** | **edits** to `services/draft_store.py`, `services/generation_runner.py`, `services/animations_repo.py`, `api/animations.py`, `api/play.py` (`?version=`), `api/__init__.py` (also includes P2-B's `api/usage.py` router), `app.py`, `README.md`; new `src/animstudio/api/drafts.py`, `services/refinement_runner.py`; `tests/unit/test_draft_versions.py`; `tests/integration/test_api_refine_live.py` | Phase 1; codes against the `run_refinement`, `MeteredLLMClient` and `UsageRepo` signatures in `architecture.md` | P2-A, P2-B |
| **P2-D `ui-refine-versions-cost`** | **edits** to `frontend/index.html`, `frontend/css/studio.css`, `frontend/js/studio.js`, `frontend/gallery.html`, `frontend/js/gallery.js`, `frontend/css/gallery.css` (live cost pill, gallery modal version list/selector); new `frontend/js/refine.js` | Phase 1 (contracts in `api.md`) | P2-C |
| **P2-E `e2e-refine`** | `tests/e2e/test_refine_journey.py` | Phase 1 harness | P2-A … P2-D |

Schema change: revision `0002` adds `llm_usage`.

**Gate (run in order; all must succeed):**
```bash
# cwd: repo root
uv sync
uv run alembic upgrade head && uv run alembic current        # must print: 0002 (head)
uv run pytest -q                                              # all tiers incl. tests/e2e/test_refine_journey.py (real LLM, real Chromium, SQLite)
# boot check (root session, background launch): uv run python -m animstudio
curl -fsS http://127.0.0.1:8765/api/health                    # db_revision "0002"
curl -fsS http://127.0.0.1:8765/api/usage/summary             # {"ok":true,"data":{"total_usd":…,"calls":…}}
curl -fsS http://127.0.0.1:8765/static/js/refine.js | grep -q 'refinements'
```
The refine e2e generates, picks, sends "make it twice as fast" and then "now make the
background deep purple" (a two-turn conversation). It asserts that version list items v1, v2
and v3 appear, restores v1 and asserts that the player shows v1's HTML, saves, and checks
that the gallery detail lists 3 versions. It asserts the generation cost text matches
`$\d+\.\d{4}` and that the running-total pill increased after a refinement.

**How the user tests it:**
1. Generate, then **Pick** a variation. The **Refine by chat** panel is now active.
2. Type `make it twice as fast` and send. The picked card shows Refining…, then
   Render-checking… and possibly Fixing…. A new version **v2** appears in **Version history**
   and plays.
3. Send `now make the background deep purple`. **v3** builds on v2 (the agent remembers the
   earlier instruction).
4. Click **Restore** on v1. The player switches back to v1. A further refinement builds on v1
   and becomes v4.
5. Click **Save to gallery**. After more refinements, the button reads **Update gallery item**.
6. Check the cost line ("This generation: $0.0xxx", and per refinement) and the header pill
   ("Total spent: $x.xxxx"). Both increase as you work.
7. Still a stub: **Export GIF** ("Coming in Phase 3").

---

### Phase 3 — "GIF Export"

> **Assumed:** Phase 3 stays a standalone, single-capability phase. The user named it
> explicitly in intake ("PHASE 3: GIF export"), and a separate human-test gate for export
> costs little. This intentionally overrides the ≥3-capabilities-per-phase heuristic. The
> orchestrator may fold it into Phase 2 only with user approval.

**Goal:** the user can export any Studio variation (its current version) or any gallery item
(any version) as a looping animated GIF download.

Capabilities: [gif-export](capabilities/gif-export.md).

**Independent slices (all four start in parallel):**

| Slice | Owns (disjoint) | Build dependency | Gate-time dependency |
|---|---|---|---|
| **P3-A `gif-exporter`** | `src/animstudio/render/gif_exporter.py`; `tests/unit/test_gif_assembly.py`; `tests/integration/test_gif_exporter.py` | Phase 2 | none |
| **P3-B `export-api`** | `src/animstudio/api/exports.py`; **edits** to `api/__init__.py`, `app.py`, `README.md`; `tests/integration/test_api_gif.py` | Phase 2; codes against `GifExporter` signature in `architecture.md` | P3-A |
| **P3-C `export-ui`** | **edits** to `frontend/js/studio.js`, `frontend/js/gallery.js`, `frontend/css/studio.css`, `frontend/css/gallery.css` | Phase 2 | P3-B |
| **P3-D `e2e-gif`** | `tests/e2e/test_gif_journey.py` | Phase 2 harness | P3-A … P3-C |

No schema change.

**Gate (run in order; all must succeed):**
```bash
# cwd: repo root
uv sync
uv run alembic upgrade head && uv run alembic current        # must print: 0002 (head)
uv run pytest -q                                              # all tiers incl. tests/e2e/test_gif_journey.py
# boot check (root session, background launch): uv run python -m animstudio
curl -fsS http://127.0.0.1:8765/api/health
```
The GIF e2e saves a variation, clicks **Export GIF** in the Studio and in the gallery
detail, captures both downloads, and asserts with Pillow that each file is a GIF of width
480, has ≥ 10 frames, has `loop == 0`, and that its first and middle frames differ.

**How the user tests it:**
1. Generate and pick a variation, then click **Export GIF**. A "Rendering GIF…" state
   appears and `animation-<title-slug>.gif` downloads within about 20 s. Open it: it loops
   and moves.
2. In the Gallery, open an item, choose a version, click **Export GIF**, and the same thing
   happens.
3. No stubs remain.
