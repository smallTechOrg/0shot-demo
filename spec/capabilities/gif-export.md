# Capability: GIF Export (Phase 3)

## What It Does
Renders a draft's current version, or any version of a saved animation, in a headless
browser, captures frames across one loop, and returns a looping animated GIF download.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| variation id | identifier (draft, current version) | Studio "Export GIF" | one of |
| animation id + optional version | identifier + integer | Gallery detail "Export GIF" | one of |

## Outputs
| Output | Type | Destination |
|---|---|---|
| GIF file `animation-<title-slug>.gif` | binary download | browser |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| Headless browser | load document at 480×270, capture frames for the loop duration | 502 `export_failed` envelope with the reason. The UI shows "Couldn't export GIF — try again". |

## Business Rules
- Capture length = min(storyboard `loop_seconds`, 6 s) at 12 fps, after a 1.0 s warm-up.
  Frame durations use the measured capture timestamps, so playback speed matches real time.
- Output: width 480, aspect 16:9, infinite loop, adaptive palette, ≤ 15 MB.
> **Assumed:** 480 px / 12 fps / 6 s cap. This keeps files small and export time around 10–20 s. All are configurable.
- Only one export runs at a time (exports queue).

## Success Criteria
- [ ] Exporting a Ready draft returns `image/gif` with `Content-Disposition: attachment`.
      The file opens with ≥ 10 frames, width 480, and `loop == 0`.
- [ ] The first frame and the middle frame differ (the GIF animates).
- [ ] Exporting a saved animation's version 1 works after the server restarts (it reads from
      the DB, not drafts).
- [ ] An unknown id returns 404 (`draft_not_found` / `animation_not_found`).
