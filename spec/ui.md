# UI

Two pages share one header: **Studio** (`/`) and **Gallery** (`/gallery`). The look is
playful and colourful, like a toy or candy shop: a cream background, saturated accent
colours, chunky rounded cards with offset "sticker" shadows, and pill buttons. Everything
must meet `support/patterns/ui-ux.md`: four designed states per view, AA contrast, keyboard
reachable controls with visible focus rings, `prefers-reduced-motion` respected by the app's
own UI motion (the generated animations themselves always play), body text ≥ 16 px, and no
horizontal scroll from 360 px to 1600 px wide.

## Design tokens and shared component classes (contract between P1-D and P1-E)

`frontend/css/base.css` (owned by P1-D) defines these custom properties and classes. The
Gallery (P1-E) uses only these shared classes plus its own `gallery.css`.

Tokens: `--c-bg: #fff8ec`, `--c-ink: #1d1534`, `--c-pink: #ff4fa3`, `--c-yellow: #ffd23f`,
`--c-teal: #1fd1c1`, `--c-purple: #7b5cff`, `--c-orange: #ff8a3d`, `--c-muted: #6b6385`,
`--c-card: #ffffff`, `--radius: 18px`, `--shadow-sticker: 4px 4px 0 var(--c-ink)`,
`--space-1..6: 4/8/12/16/24/32px`, `--font: ui-rounded, "SF Pro Rounded", system-ui, sans-serif`.

Classes: `.app-header`, `.brand`, `.nav`, `.nav-link` (+ `.is-active`), `.container`,
`.card`, `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.chip`, `.badge`,
`.badge-ok`, `.badge-warn`, `.badge-stub`, `.stub` (dashed border, muted text, contains a
`.badge-stub` reading "Coming in Phase N"), `.player-frame` (16:9 wrapper whose child
`iframe` fills it absolutely, `border:0`), `.empty-state`, `.error-banner`, `.spinner`,
`.sr-only`, `.modal`, `.modal-backdrop`.

> **Assumed:** system rounded fonts only. No web-font CDN, so the app UI works fully offline apart from animation CDNs.

## Shared header
Brand "Animation Studio" with a small logo glyph, nav links **Studio** / **Gallery**
(active state), and a cost pill `data-testid="cost-pill"`. In Phase 1 it is a stub reading
"Total spent — Coming in Phase 2". In Phase 2 it reads "Total spent: $x.xxxx". The
Gallery page shows the same header. In Phase 1 the pill is a stub on both pages.

## Studio (`/`)

**Prompt area:** a textarea `data-testid="prompt-input"` (label "Describe a looping
animation", placeholder "a jellyfish drifting through a neon reef"), a primary button
**Generate** (`data-testid="generate-button"`) and a secondary button **Regenerate**
(`data-testid="regenerate-button"`). Regenerate is disabled until a generation has been
started, then it reruns the last submitted prompt. Three example chips
(`data-testid="example-chip"`) fill the textarea when clicked. Ctrl/Cmd+Enter submits.
Generate is disabled while the prompt is shorter than 3 characters after trimming.

**States:**
- *Empty* (no generation yet): `data-testid="studio-empty"` with "Describe a loop and get
  two takes in different styles." plus the example chips.
- *Loading / running*: two variation cards appear immediately with step "Queued" →
  live steps. Generate shows a spinner and the label "Generating…" and is disabled until
  `generation.completed`. Regenerate stays enabled and cancels and restarts.
- *Error*: request or stream errors show `data-testid="error-banner"` with the
  envelope `message` + `hint` and a "Try again" button. A failed variation shows its own
  readable error inside its card (never a stack trace).
- *Populated*: both cards are playing.

**Variation card** (`data-testid="variation-card"`, attributes `data-slot="0|1"`,
`data-step="<current step>"`, `data-variation-id`). One per slot, labelled "Variation A"
/ "Variation B".
- Step timeline `data-testid="variation-status"`. It shows the current label text exactly
  as received (e.g. "Fixing (try 2)…") and highlights completed steps (Planning, Coding,
  Render-check, Ready).
- Storyboard panel `data-testid="variation-storyboard"`, shown once received: title
  `data-testid="storyboard-title"`, style direction chip `data-testid="storyboard-style"`,
  technique chip, palette swatches, elements list, "Loops every N s", and motion notes.
- Player `.player-frame` containing `<iframe data-testid="variation-player"
  sandbox="allow-scripts" srcdoc="…" title="Variation A preview">`, shown only when Ready.
  Before that, a skeleton shimmer with the current label is shown.
- Render badge `data-testid="render-badge"`: "Render check: passed" (`.badge-ok`) or
  "Issues detected (n)" (`.badge-warn`), which expands to a list of `kind: message`.
  Also shows "attempts: n".
- **Pick this one** button `data-testid="pick-button"` (enabled when Ready). The picked
  card gets `data-picked="true"` and a thick coloured outline. The other card dims slightly.

**Picked panel** (`data-testid="picked-panel"`), below the cards, visible once a card is
picked:
- **Save to gallery** `data-testid="save-button"` (primary). After success it shows
  `data-testid="save-confirmation"`: "Saved to gallery ✓ — View in Gallery" with a link to
  `/gallery`. Saving again on the same pick is harmless (idempotent).
- Phase 1 stubs (each a `.stub` with "Coming in Phase N"; controls disabled with
  `aria-disabled="true"`):
  - Refine by chat `data-testid="stub-refine"`: a disabled input "Ask for changes, e.g.
    'make it faster, more purple'". Coming in Phase 2.
  - Version history `data-testid="stub-versions"`. Coming in Phase 2.
  - Generation cost `data-testid="stub-cost"` "This generation: — ". Coming in Phase 2.
  - Export GIF `data-testid="stub-gif"`. Coming in Phase 3.

**Phase 2 replacements** (same container positions):
- Refine chat `data-testid="refine-panel"`: a thread of user instructions and agent replies
  (`data-testid="refine-message"`, where agent replies are "Created v3 — render check passed"
  or a readable failure), an input `data-testid="refine-input"` and a button **Send**
  `data-testid="refine-send"`. While refining, the picked card's status shows the refinement
  labels and Send is disabled.
- Version history `data-testid="version-list"` with items `data-testid="version-item"`
  (`data-version="n"`, `data-current="true|false"`) showing "v2 · make it faster ·
  12:03", a flag marker, and a **Restore** button `data-testid="restore-button"` (hidden
  on the current version).
- Save button label: "Save to gallery" → "Saved ✓" (disabled) → "Update gallery item"
  when unsaved changes exist.
- Cost line `data-testid="generation-cost"`: "This generation: $0.0841". Each refinement
  message shows its own cost. The header pill shows the running total and refreshes after
  every completed generation or refinement.

**Phase 3:** **Export GIF** `data-testid="export-gif-button"` replaces the stub. While
rendering, it shows "Rendering GIF…" with a spinner and is disabled. On failure it shows an
inline error and allows a retry.

## Gallery (`/gallery`)

- Page title "Your Gallery" with a count ("3 animations").
- Grid `data-testid="gallery-grid"`: responsive cards (1 column on narrow screens up to 4
  on wide). Each card `data-testid="gallery-card"` (`data-animation-id`) has a live
  `.player-frame` with `<iframe data-testid="gallery-player" sandbox="allow-scripts"
  loading="lazy" src="/play/animations/<id>">`, title `data-testid="gallery-card-title"`,
  the prompt clamped to 2 lines, a friendly date ("Dec 12, 2026"), a technique "sticker"
  chip (rotated a few degrees, shop price-tag style), and an "issues detected" marker if
  flagged. Iframes are created only when the card scrolls into view.
- *Empty*: `data-testid="gallery-empty"` with "Nothing saved yet — make something in the
  Studio!" and a link to `/`.
- *Loading*: skeleton cards. *Error*: `data-testid="error-banner"` with a retry button.
- Clicking a card (or pressing Enter on it, since it is focusable) opens the detail modal
  `data-testid="gallery-modal"`: a large player, title, prompt, date, storyboard (same
  layout as Studio), and a Close button (Esc also closes, focus is trapped and returned).
  Phase 1: an Export GIF stub `data-testid="stub-gif"` ("Coming in Phase 3"). Phase 2: a
  version list (read-only) with a version selector `data-testid="gallery-version-select"`
  that switches the player to `?version=N`. Phase 3: **Export GIF**
  `data-testid="export-gif-button"` for the selected version.

## Copy rules
Action labels are verbs ("Generate", "Save to gallery", "Export GIF"). Errors use the
envelope `message` + `hint`. The app UI never shows raw JSON or a stack trace.
