# API Contract

Single origin: `http://127.0.0.1:8765` (port from `ANIMSTUDIO_PORT`). There is no auth.

These shapes are the **frozen contract** between slices. The scaffold implements every
model below verbatim in `src/animstudio/contracts.py`, including the Phase 2/3 types, and
nobody changes them without a spec update. Field names are snake_case and timestamps are
ISO-8601 UTC strings with `Z`.

## Envelope (every `/api/*` JSON response)

Success: `{"ok": true, "data": <payload>}`
Error: `{"ok": false, "error": {"code": "<code>", "message": "<human sentence>", "hint": "<next step or null>"}}`

| code | HTTP | when |
|---|---|---|
| `validation_error` | 422 | bad body or params (message names the field) |
| `generation_not_found` | 404 | unknown generation id |
| `refinement_not_found` | 404 | unknown refinement id (P2) |
| `draft_not_found` | 404 | variation id not in memory. Hint: "Drafts are kept in memory until the server restarts — regenerate to try again." |
| `animation_not_found` | 404 | unknown animation id |
| `version_not_found` | 404 | unknown version number (P2) |
| `variation_not_ready` | 409 | Save/refine/export on a pending or failed variation |
| `refinement_in_progress` | 409 | P2 |
| `export_failed` | 502 | P3 |
| `db_not_migrated` | 503 | DB revision ≠ head. Hint: "Run `uv run alembic upgrade head`." |
| `internal_error` | 500 | anything unexpected. The message never includes a stack trace. |

LLM failures never surface as HTTP errors on the generation endpoints because they run
in the background. They arrive as `variation.failed` / `refinement.failed` events with codes
`plan_failed`, `code_failed`, `llm_auth_error` (hint: "Check LLM_KEY in .env"),
`llm_model_error` (hint: "Check ANIMSTUDIO_*_MODEL"), or `llm_unavailable`.

## Shared models

```jsonc
// Storyboard
{ "title": "Neon Reef Drift",                 // 1–60 chars
  "style_direction": "neon synthwave glow…",   // 1–200 chars
  "technique": "canvas",                        // "css" | "canvas" | "svg" | "threejs"
  "elements": ["jellyfish", "coral", "bubbles"],// 2–8 items, each 1–80 chars
  "palette": ["#0b0221", "#ff2bd6", "#00f0ff"], // 3–6, each ^#[0-9a-fA-F]{6}$
  "loop_seconds": 6.0,                          // 2.0–20.0
  "motion_notes": "bell pulses every 1.5s…" }  // 1–400 chars

// RenderIssue
{ "kind": "page_error", "message": "ReferenceError: foo is not defined" }
// kind: "console_error" | "page_error" | "request_failed" | "blank" | "static" | "timeout" | "invalid_html"

// RenderReport
{ "ok": false, "issues": [RenderIssue], "stats": {"stdev": 41.2, "changed_ratio": 0.083} | null, "duration_ms": 2710 }

// UsageTotals (P2; null in Phase 1)
{ "cost_usd": 0.0841, "prompt_tokens": 9123, "completion_tokens": 4410, "calls": 3, "unpriced": false }

// VariationView (a ready draft's current version, as streamed)
{ "variation_id": "…", "slot": 0, "storyboard": Storyboard, "html": "<!DOCTYPE html>…",
  "render_report": RenderReport, "attempts": 2, "flagged": false,
  "current_version": 1, "usage": UsageTotals | null }

// VersionSummary
{ "number": 2, "based_on": 1, "instruction": "make it faster", "flagged": false,
  "render_ok": true, "created_at": "2026-12-12T12:00:00Z" }

// DraftView (P2)
{ "variation_id": "…", "generation_id": "…", "slot": 0, "prompt": "…", "storyboard": Storyboard,
  "current_version": 2, "versions": [VersionSummary], "current_html": "<!DOCTYPE html>…",
  "current_render_report": RenderReport, "saved_animation_id": "…" | null,
  "has_unsaved_changes": true, "refining": false }

// AnimationSummary
{ "id": "…", "title": "…", "prompt": "…", "technique": "svg", "style_direction": "…",
  "created_at": "…", "updated_at": "…", "current_version": 1, "version_count": 1,
  "flagged": false, "play_url": "/play/animations/<id>" }

// AnimationDetail = AnimationSummary + 
{ "storyboard": Storyboard, "versions": [VersionSummary], "render_report": RenderReport /* current version's */ }

// UsageSummary (P2)
{ "total_usd": 1.2345, "prompt_tokens": 120000, "completion_tokens": 60000, "calls": 42 }
```

## Pages and static assets

| Method | Path | Response |
|---|---|---|
| GET | `/` | Studio page (`frontend/index.html`) |
| GET | `/gallery` | Gallery page (`frontend/gallery.html`) |
| GET | `/static/{path}` | files under `frontend/` (e.g. `/static/css/base.css`, `/static/js/studio.js`) |

## Phase 1 endpoints

| Method | Path | Body / Query | Success |
|---|---|---|---|
| GET | `/api/health` | — | 200 `{status:"ok", version:"0.1.0", db_revision:"0001", db_at_head:true, llm_configured:true}` |
| POST | `/api/generations` | `{"prompt": str}` (trimmed 3–500) | 202 `{generation_id, variation_ids:[str,str], events_url:"/api/generations/<id>/events"}` |
| GET | `/api/generations/{generation_id}/events` | header `Last-Event-ID` optional | 200 `text/event-stream` (below) |
| POST | `/api/animations` | `{"variation_id": str}` | 201 AnimationDetail (new) / 200 AnimationDetail (already saved, nothing new) |
| GET | `/api/animations` | — | 200 `{items:[AnimationSummary]}` newest `created_at` first |
| GET | `/api/animations/{animation_id}` | — | 200 AnimationDetail |
| GET | `/play/animations/{animation_id}` | `?version=N` optional (default current) | 200 `text/html; charset=utf-8`, the stored document as is. Headers: `Content-Security-Policy: sandbox allow-scripts`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`. 404 is a plain HTML page "Animation not found". |

### Server-sent events: `/api/generations/{id}/events`

Wire format per event:
```
id: <seq, 1-based integer>
event: <type>
data: <one-line JSON of the event object below>

```
The server sends a `: ping` comment every 15 s, replays all past events (or those after
`Last-Event-ID`), then streams live events. It closes the stream after
`generation.completed`. The client must call `EventSource.close()` when it receives
`generation.completed`, otherwise the browser reconnects.

```jsonc
{"type":"generation.started","generation_id":"…","prompt":"…","variation_ids":["…","…"],"ts":"…"}
{"type":"variation.status","generation_id":"…","variation_id":"…","slot":0,
 "step":"planning","attempt":0,"label":"Planning…","ts":"…"}
// step: "planning" | "coding" | "render_checking" | "fixing" | "ready" | "failed"
// labels (exact): "Planning…", "Coding…", "Render-checking…", "Fixing (try {attempt})…",
//                 "Ready", "Ready — issues detected", "Failed"
// attempt: 0 while planning, 1 for coding and the first check, n for fix try n and the check after it
{"type":"variation.storyboard","generation_id":"…","variation_id":"…","slot":0,"storyboard":Storyboard,"ts":"…"}
{"type":"variation.ready","generation_id":"…","variation_id":"…","slot":0,"variation":VariationView,"ts":"…"}
{"type":"variation.failed","generation_id":"…","variation_id":"…","slot":0,
 "error":{"code":"code_failed","message":"…","hint":null},"ts":"…"}
{"type":"generation.completed","generation_id":"…","status":"completed","ready_count":2,"failed_count":0,
 "usage":UsageTotals|null,"ts":"…"}   // status: "completed" | "cancelled"
```
Each variation emits `variation.status` with step `ready` (or `failed`) right before its
`variation.ready` (or `variation.failed`).

## Phase 2 endpoints

| Method | Path | Body | Success |
|---|---|---|---|
| GET | `/api/drafts/{variation_id}` | — | 200 DraftView |
| POST | `/api/drafts/{variation_id}/refinements` | `{"instruction": str}` (trimmed 2–500) | 202 `{refinement_id, events_url:"/api/refinements/<id>/events"}` |
| GET | `/api/refinements/{refinement_id}/events` | `Last-Event-ID` optional | 200 `text/event-stream` |
| POST | `/api/drafts/{variation_id}/restore` | `{"version": int}` | 200 DraftView |
| GET | `/api/usage/summary` | — | 200 UsageSummary |

`POST /api/animations` in Phase 2 persists every unsaved version and the current pointer.
It returns 201 on first save, and 200 on update or when there is nothing new.

Refinement stream events (same wire format, closed after `refinement.completed` or
`refinement.failed`):
```jsonc
{"type":"refinement.status","refinement_id":"…","variation_id":"…","step":"refining","attempt":1,"label":"Refining…","ts":"…"}
// step: "refining" | "render_checking" | "fixing" | "ready" | "failed"
{"type":"refinement.completed","refinement_id":"…","variation_id":"…","version":VersionSummary,
 "html":"<!DOCTYPE html>…","render_report":RenderReport,"draft":DraftView,"usage":UsageTotals|null,"ts":"…"}
{"type":"refinement.failed","refinement_id":"…","variation_id":"…","error":{"code":"…","message":"…","hint":null},"ts":"…"}
```
In Phase 2, `variation.ready.variation.usage` and `generation.completed.usage` are populated
(they are null in Phase 1).

## Phase 3 endpoints

| Method | Path | Query | Success |
|---|---|---|---|
| GET | `/api/drafts/{variation_id}/export.gif` | — | 200 `image/gif`, `Content-Disposition: attachment; filename="animation-<slug>.gif"` |
| GET | `/api/animations/{animation_id}/export.gif` | `?version=N` optional | same |

Errors on these routes use the JSON envelope (`draft_not_found`, `animation_not_found`,
`version_not_found`, `variation_not_ready`, `export_failed`).
