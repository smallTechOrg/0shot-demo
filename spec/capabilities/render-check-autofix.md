# Capability: Render Check + Auto-Fix Loop

## What It Does
Plays each generated document in a real headless browser, detects concrete failures
(script errors, failed loads, blank output, no motion), and sends those exact failures
back to the coder for a corrected full document. It repeats this up to a configured number
of fix attempts.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| document | text (HTML) | coder / fixer / refiner output | yes |
| storyboard | structured data | planner | yes (for fixes) |
| max fix attempts | integer 0–5, default 2 | configuration | yes |

## Outputs
| Output | Type | Destination |
|---|---|---|
| render report: `ok`, list of issues `{kind, message}`, frame stats `{stdev, changed_ratio}`, duration | structured data | variation result, Studio badge |
| final document (the last attempt) | text | variation result |
| attempts used | integer | variation result |
| step updates `render_checking` / `fixing` with attempt number | live events | Studio |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| Headless browser | load the document at 640×360, collect errors, take 2 time-offset frames | a load over 20 s becomes a `timeout` issue. If the browser itself crashes, the check is retried once with a fresh context, then reported as a `timeout` issue. It never crashes the run. |
| LLM (coder model) | fix call: storyboard + current document + issue list → full corrected document | the loop stops early. The last document is kept and flagged. |

## Business Rules
- Issue kinds: `console_error` (console messages of type error), `page_error` (uncaught
  exceptions), `request_failed` (a failed request or HTTP status ≥ 400 for any sub-resource),
  `blank` (first frame grayscale standard deviation < 2.0, i.e. a solid colour), `static`
  (fewer than 0.2% of pixels change by more than 8/255 between the frame at 1.2 s and the
  frame at 2.0 s), `timeout`, `invalid_html` (no complete document could be extracted from
  the model's reply; no browser run).
- `ok` is true only when the issue list is empty.
- Attempt numbering: the first coding pass is attempt 1. Each fix increments it, so the first
  fix shows "Fixing (try 2)…". Total attempts never exceed `1 + max_fix_attempts`.
- After the attempts run out, the variation is still delivered as Ready with
  `flagged = true` and the remaining issues listed. It is never hidden. The only exception:
  if no attempt ever produced an extractable document (every reply was `invalid_html`),
  nothing exists to play, so the variation is Failed (`code_failed`, "The model never
  returned a complete HTML document — try Regenerate").
- Each issue message is trimmed to 500 characters and at most 15 issues are kept. Fix
  prompts include them verbatim.
- At most 2 browser checks run at the same time.
> **Assumed:** frame times 1.2 s / 2.0 s, a 0.2% changed-pixel threshold, stdev < 2.0 as "blank", a 640×360 viewport and a 20 s load timeout. These numbers tolerate fade-ins and slow motion while still catching dead output. All are configurable.

## Success Criteria
- [ ] A valid CSS keyframe document and a valid canvas document each produce `ok = true`.
- [ ] A Three.js document importing from the jsDelivr CDN renders with `ok = true` (WebGL
      works headless).
- [ ] A document that throws `ReferenceError` on load produces a `page_error` issue whose
      message contains `ReferenceError`.
- [ ] A solid single-colour document produces a `blank` issue.
- [ ] A document with visible but motionless content produces a `static` issue and no `blank`.
- [ ] A document referencing a non-existent CDN script produces a `request_failed` issue.
- [ ] Given a deliberately broken document and its issues, one real fix call returns a
      document that then passes the check.
- [ ] With max fix attempts = 2, a variation whose fixes keep failing ends Ready with
      `flagged = true`, `attempts = 3`, and a non-empty issue list.
