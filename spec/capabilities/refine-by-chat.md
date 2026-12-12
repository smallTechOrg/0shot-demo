# Capability: Refine by Chat (Phase 2)

## What It Does
Lets the user send plain-language change requests ("make it faster, more purple") for the
picked variation. Each request produces a new render-checked version that streams in live,
and the agent remembers earlier requests in the same thread.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| variation id | identifier of the picked draft | Studio | yes |
| instruction | text, 2–500 chars after trimming | Refine chat box | yes |

## Outputs
| Output | Type | Destination |
|---|---|---|
| refinement id | identifier | Studio (opens the refinement event stream) |
| step updates: refining, render_checking, fixing, ready/failed (with attempt) | live events | picked card + chat thread |
| new version (number, based-on number, instruction, render report, flagged, usage) | structured data | draft store, version history, player |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| LLM (coder model) | one call: storyboard + current version's full document + prior instructions + new instruction → full updated document | `refinement.failed` with a readable message. No version is created and the current version is unchanged. |
| Render check + fix loop | the same loop as [render-check-autofix](render-check-autofix.md) | the version is created with `flagged = true` |

## Business Rules
- A refinement always builds on the draft's **current** version (which may be a restored
  earlier version). The new version gets the next number, `based_on` = the current number,
  and becomes current.
- Conversation memory: the refine call includes all prior instructions on this draft in
  order (up to the 10 most recent) so relative requests ("even faster") work.
- Only one refinement per draft can run at a time (`refinement_in_progress`, 409).
- A draft that was saved can keep being refined. Its new versions are persisted only when
  the user clicks "Update gallery item" (see [version-history](version-history.md)).
- The storyboard is unchanged by refinement. Only the document changes.
> **Assumed:** refinement does not re-plan or rewrite the storyboard. One coder call per instruction keeps latency near a single coding pass.
> **Assumed:** refinement is available in the Studio on the picked draft only. Re-opening a saved gallery item for refinement is out of scope.

## Success Criteria
- [ ] Sending an instruction to a Ready draft returns a refinement id. Its stream ends with
      `refinement.completed` carrying version 2, `based_on = 1`, and the instruction text.
- [ ] A second instruction produces version 3 with `based_on = 2`. The LLM messages for that
      call contain the first instruction's text (multi-turn memory).
- [ ] A refinement on an unknown draft returns 404 `draft_not_found`. A second refinement
      while one runs returns 409 `refinement_in_progress`.
- [ ] An instruction that is empty after trimming returns 422 `validation_error`.
- [ ] Each new version's document passes the same validation as generated documents
      (`<html` … `</html>`, ≤ 200 KB) and carries a render report.
