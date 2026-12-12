# Data

Two kinds of data exist. **Persistent** data lives in the database: saved animations, their
versions, and (Phase 2) LLM usage numbers. **Ephemeral** data lives in server memory:
generations, drafts and draft versions. It disappears on restart, which is intended because
drafts are not saved unless the user clicks Save.

## Persistent entities

### Animation (table `animations`, revision 0001)
| Field | Type | Notes |
|---|---|---|
| id | text (UUID4 hex, 32 chars) | primary key |
| source_variation_id | text, unique | the draft variation it was saved from. Makes Save idempotent. |
| title | text ≤ 60 | storyboard title |
| prompt | text ≤ 500 | the user's prompt |
| technique | text | `css` \| `canvas` \| `svg` \| `threejs` |
| style_direction | text ≤ 200 | |
| storyboard_json | text (JSON) | full storyboard (shape in `api.md` → Storyboard) |
| current_version | integer ≥ 1 | number of the version that plays by default |
| created_at | timestamp (UTC) | save time |
| updated_at | timestamp (UTC) | last save/update |

### AnimationVersion (table `animation_versions`, revision 0001)
| Field | Type | Notes |
|---|---|---|
| id | integer | primary key, autoincrement |
| animation_id | text | FK → animations.id, ON DELETE CASCADE |
| number | integer ≥ 1 | unique together with animation_id |
| based_on | integer, nullable | null for v1 |
| instruction | text ≤ 500, nullable | the refine instruction that produced it (null for v1) |
| html | text | the full document (≤ 200 KB) |
| render_ok | boolean | |
| render_report_json | text (JSON) | RenderReport (shape in `api.md`) |
| attempts | integer ≥ 1 | |
| created_at | timestamp (UTC) | when the version was created (draft time, not save time) |

Phase 1 always writes exactly one version (number 1). The table already supports Phase 2
histories, so Phase 2 needs no schema change for versions.

### LlmUsage (table `llm_usage`, revision 0002, Phase 2)
| Field | Type | Notes |
|---|---|---|
| id | integer | primary key |
| run_id | text | the generation id or refinement id |
| run_kind | text | `generation` \| `refinement` |
| variation_id | text, nullable | null for the shared planning call |
| purpose | text | `plan` \| `code` \| `fix` \| `refine` |
| model | text | |
| prompt_tokens | integer | |
| completion_tokens | integer | |
| cost_usd | real | computed when recorded, from the price table |
| unpriced | boolean | model missing from the price table |
| latency_ms | integer | |
| created_at | timestamp (UTC) | |

Indexes: `ix_llm_usage_run_id` on `run_id`. No prompt text or documents are stored.
> **Assumed:** the usage ledger (numbers and ids only) is persisted even for unsaved drafts. A running total that survives restarts needs it, and it stores none of the content that "nothing saved unless Save" protects.

## Ephemeral (in memory, per server process)

### Generation
`generation_id`, `prompt`, `variation_ids[2]`, status (`running` \| `completed` \|
`cancelled`), the ordered event log (for stream replay), and a created timestamp.
At most one generation is `running`. The most recent 20 generations are retained (LRU).

### DraftVariation
`variation_id`, `generation_id`, `slot` (0/1), `prompt`, `storyboard`, state (`pending` \|
`ready` \| `failed`), `versions` (list of DraftVersion), `current_version`,
`saved_animation_id` (nullable), `persisted_version_numbers` (set),
`persisted_current_version` (nullable), and `refining` (bool, Phase 2).

### DraftVersion
`number`, `based_on`, `instruction`, `html`, `render_report`, `attempts`, `flagged`,
`usage` (nullable), `created_at`.

## Lifecycle

1. **Generate:** a Generation and 2 pending DraftVariations are created in memory. When each
   becomes ready it gets DraftVersion 1. If it fails it becomes `failed` with no versions.
2. **Refine (P2):** a new DraftVersion is appended and becomes current.
3. **Restore (P2):** `current_version` changes. Nothing is deleted.
4. **Save:** if `saved_animation_id` is null, an Animation is inserted with all versions.
   Otherwise the versions not yet persisted are inserted and `current_version`/`updated_at`
   are updated. The draft records what has been persisted.
5. **Restart:** all ephemeral data is gone. Animations, versions and usage remain.
6. **Usage (P2):** every LLM call inserts one LlmUsage row, regardless of save.
