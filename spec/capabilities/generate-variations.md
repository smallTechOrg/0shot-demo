# Capability: Generate Variations

## What It Does
Turns one text prompt into two looping animations in deliberately different styles. Each
is planned as a storyboard first, then written as one self-contained web document, and
both stream into the Studio live as they progress.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| prompt | text, 3–500 chars after trimming | Studio prompt box | yes |
| regenerate | the same prompt submitted again | Regenerate button | no |

## Outputs
| Output | Type | Destination |
|---|---|---|
| generation id + 2 variation ids | identifiers | Studio (opens the live event stream) |
| per-variation step updates (planning, coding, render_checking, fixing, ready, failed) with a human label and attempt number | live events | Studio variation cards |
| storyboard per variation (title, style direction, technique, elements, palette, loop seconds, motion notes) | structured data | Studio variation card |
| finished variation (document, storyboard, render report, attempts, flagged) | structured data | Studio player + in-memory draft store |
| completion summary (ready count, failed count, status) | live event | Studio |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| LLM (planner model) | one call returning both storyboards | retry once with the validation error appended, then mark both variations Failed (`plan_failed`) with a readable message |
| LLM (coder model) | one call per variation returning the complete document | transient errors retried at the provider boundary. If it still fails, that variation alone is Failed (`code_failed`) and the other continues. |
| Render check | see [render-check-autofix](render-check-autofix.md) | n/a |

## Business Rules
- Exactly 2 variations per generation, in slots A (0) and B (1).
- The two storyboards are produced together in one planning step. Their style directions
  must differ, compared case-insensitively. Each is steered by a different style seed drawn
  from a fixed list. If the user's prompt names a style, both honour it but differ in
  technique or composition.
- Allowed techniques: `css` (keyframes), `canvas` (2D), `svg` (animated SVG), `threejs`
  (WebGL via an allow-listed CDN).
- Each document must be complete and self-contained: it fills whatever frame it is shown in
  (16:9 by default, but any size), loops seamlessly forever with the planned loop length,
  starts on its own, needs no user input, and loads nothing except scripts from the CDN
  allow-list (`cdn.jsdelivr.net`, `unpkg.com`, `cdnjs.cloudflare.com`). It must not use
  storage, cookies, network requests, alerts or dialogs.
- Both variations are worked on concurrently after planning. Each variation's result is
  published the moment it is finished.
- Starting a new generation (including Regenerate) cancels any generation still in
  progress (single user). A cancelled stream ends with status `cancelled`.
- Drafts are ephemeral. They are kept in server memory (the most recent 20 generations)
  until saved or until the server restarts.
> **Assumed:** drafts live in server memory (the last 20 generations), and starting a new generation cancels the running one. This is a single-user app, and cancelling saves tokens on abandoned runs.
> **Assumed:** max fix attempts defaults to 2 (`ANIMSTUDIO_MAX_FIX_ATTEMPTS`), so at most 3 code attempts per variation. This fits the roughly 1-minute budget, with quality over speed.
- One complete document is produced per LLM call. Content is never produced line by line
  or in a loop of small calls.

## Success Criteria
- [ ] Submitting a valid prompt returns a generation id and exactly 2 distinct variation ids.
- [ ] The event stream for that generation emits, for each variation, `planning` before its
      storyboard, the storyboard before `coding`, `coding` before `render_checking`, and ends
      in exactly one of `ready` or `failed`. The final event is `generation.completed`.
- [ ] The two storyboards' `style_direction` values differ, compared case-insensitively.
- [ ] Every storyboard validates: technique in the allowed set, 3–6 `#rrggbb` palette
      colours, 2–8 elements, `loop_seconds` within 2–20, and a title of 1–60 characters.
- [ ] Every ready variation's document contains `<html` and `</html>` and is ≤ 200 KB.
- [ ] A prompt with emoji and accents (`🌊 vagues calmes au coucher du soleil, très lent`)
      produces 2 ready variations.
- [ ] An empty or 2-character prompt is rejected with a `validation_error` and a readable
      message. No generation starts.
- [ ] Starting a second generation while the first is running ends the first stream with
      `generation.completed` status `cancelled`.
- [ ] If one variation's coding call fails, the other variation still reaches `ready`.
