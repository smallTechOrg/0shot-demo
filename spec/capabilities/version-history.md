# Capability: Version History + Restore (Phase 2)

## What It Does
Keeps every version of the picked draft, lists them in the Studio, lets the user restore
any earlier version as current, and saves or updates the whole history to the gallery.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| variation id | identifier | Studio | yes |
| version number to restore | integer ≥ 1 | Version history "Restore" | for restore |
| save / update request | variation id | "Save to gallery" / "Update gallery item" | for save |

## Outputs
| Output | Type | Destination |
|---|---|---|
| draft view: versions (number, based_on, instruction, flagged, created_at), current version, saved animation id | structured data | Studio version history |
| saved animation with all versions and current version | structured data | Gallery detail |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| Database | upsert animation, insert versions not yet persisted, update current version | `internal_error` envelope. The draft is untouched and the save can be retried. |

## Business Rules
- Version 1 is the generated document. Versions are numbered contiguously per draft.
- Restore only moves the "current" pointer. It never deletes or rewrites versions. Restoring
  the current version is a no-op that succeeds.
- Saving a draft persists every version that is not yet persisted plus the current pointer.
  It is idempotent: saving again with no changes returns the same item unchanged (200).
- After a first save, the Studio button reads "Update gallery item" whenever the draft has
  unsaved versions or a changed current pointer, and "Saved ✓" otherwise.
- The gallery plays the saved current version. The gallery detail lists all versions and can
  play any version via the play route's version selector.

## Success Criteria
- [ ] After two refinements, the draft view lists versions 1, 2, 3 with `current_version = 3`.
- [ ] Restoring version 1 sets `current_version = 1`. The next refinement creates version 4
      with `based_on = 1`.
- [ ] Restoring a version that does not exist returns 404 `version_not_found`.
- [ ] Saving after these steps stores 4 versions with `current_version` matching the
      draft. Saving again returns 200 with the same id and still 4 versions.
- [ ] `/play/animations/{id}?version=2` returns version 2's HTML, and
      `/play/animations/{id}` returns the current version's HTML.
