# Capability: Save to Gallery + Live Gallery

## What It Does
Persists the variation the user picked into a personal, shop-style gallery where every
saved animation plays live and isolated in a grid, with a larger detail view on click.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| variation id | identifier of a Ready draft | Studio "Save to gallery" | yes |
| animation id | identifier | Gallery card click / play frame | yes (detail, play) |

## Outputs
| Output | Type | Destination |
|---|---|---|
| saved animation (id, title, prompt, technique, style direction, storyboard, current version, versions, render status, dates, play URL) | structured data | Studio confirmation, Gallery |
| gallery list, newest first | list of summaries | Gallery grid |
| isolated playback document | HTML with sandbox policy | iframes in Studio (drafts) and Gallery (saved) |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| Database | insert animation + version 1; list; get | a readable `internal_error` envelope. The Studio keeps the draft so the user can retry Save. |

## Business Rules
- Only an explicit Save persists anything. Saving needs a Ready draft. A Failed variation
  cannot be saved (`variation_not_ready`).
- Saving is idempotent per variation. Saving the same variation again returns the existing
  gallery item (200) and never creates a duplicate.
- Title = storyboard title. Date = save time (UTC, shown in local time).
- Flagged variations can be saved. The gallery card then shows a small "issues detected"
  marker.
- A draft that is no longer in memory (for example after a server restart) cannot be saved
  (`draft_not_found`, with a "Regenerate to try again" hint).
- All playback is isolated. Drafts play from inline content and saved items from a
  dedicated play route. Both are sandboxed with scripts allowed and no same-origin access.
  The play route also sends a sandbox content-security policy, so the document is isolated
  even when opened directly.
- The gallery shows title, prompt (truncated to 2 lines), date and technique sticker, and
  plays every card live. Cards outside the viewport are not loaded until scrolled into view.
- The empty gallery explains itself and links to the Studio.

## Success Criteria
- [ ] Saving a Ready variation returns 201 with an id, the storyboard title as `title`, the
      prompt, `current_version = 1`, and exactly one version.
- [ ] Saving the same variation again returns 200 with the same id. The gallery count is
      unchanged.
- [ ] Saving an unknown variation id returns 404 `draft_not_found`. Saving a failed variation
      returns 409 `variation_not_ready`.
- [ ] The gallery list returns saved items newest first. Each has a `play_url` of
      `/play/animations/{id}`.
- [ ] The play route returns the saved HTML (`text/html`) with header
      `Content-Security-Policy: sandbox allow-scripts`. An unknown id returns 404.
- [ ] After the app is recreated against the same database, previously saved items are
      still listed and playable (state survives restart).
- [ ] Every iframe in the Studio and Gallery has `sandbox="allow-scripts"` and never
      `allow-same-origin`.
- [ ] The Gallery page with zero items shows the empty-state copy and a link to the Studio.
