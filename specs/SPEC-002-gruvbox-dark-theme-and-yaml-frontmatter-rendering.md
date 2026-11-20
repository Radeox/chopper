---
id: SPEC-002
title: "Gruvbox Theme Switcher, Compact Mobile Topbar, and YAML Frontmatter Rendering"
status: completed
depends_on:
  - SPEC-001
supersedes: null
refs: []
created_at: 2026-11-20
completed_at: 2026-11-20
test_files:
  - tests/test_theme_and_frontmatter.py
---



# SPEC-002: Gruvbox Theme Switcher, Compact Mobile Topbar, and YAML Frontmatter Rendering

## 1. Context & Motivation (Why)

The MVP previewer from `SPEC-001` uses a plain monochrome palette, displays verbose text in the topbar that crowds small mobile screens, and passes Markdown files directly to the Markdown parser without frontmatter awareness—causing SDD YAML frontmatter (`--- ... ---`) to render as broken horizontal rules and unformatted paragraphs.

This specification upgrades the HTML previewer to:
1. Support both **Gruvbox Dark** and **Gruvbox Light** color palettes with a client-side theme switcher.
2. Streamline the topbar with icon-only action buttons (theme switcher + raw link) and hide the filename and expiration timestamp on mobile viewports.
3. Parse leading YAML frontmatter and render it as a clean, styled GitHub-like metadata card.

## 2. Requirements & Behavior (What)

### 2.1 Functional Requirements

- **REQ-1 (Gruvbox Dark & Light Palettes with Theme Switcher)**: Update `app/templates/preview.html` to define both Gruvbox Dark and Gruvbox Light CSS custom property palettes:
  - **Gruvbox Dark** (`[data-theme="dark"]` and default `@media (prefers-color-scheme: dark)`): background `#282828`, surface `#32302f`, border `#504945`, text `#ebdbb2`, muted `#a89984`, accents `#fabd2f` (yellow), `#83a598` (aqua/blue), `#b8bb26` (green), `#d3869b` (purple), `#fe8019` (orange), `#fb4934` (red).
  - **Gruvbox Light** (`[data-theme="light"]` and default `@media (prefers-color-scheme: light)`): background `#fbf1c7`, surface `#f2e5bc`, border `#d5c4a1`, text `#3c3836`, muted `#665c54`, accents `#b57614` (yellow), `#076678` (aqua/blue), `#79740e` (green), `#8f3f71` (purple), `#af3a03` (orange), `#9d0006` (red).
  - Include a theme toggle button (`id="theme-toggle"`) adjacent to the Raw link in the topbar that switches `document.documentElement.dataset.theme` between `"dark"` and `"light"` and persists the selection in `localStorage` (`chopper-theme`).
  - Retain responsive mobile layout, `overflow-x: auto` on tables/code blocks, and `@media (prefers-color-scheme: dark)` CSS support so all `SPEC-001` invariants remain intact.
- **REQ-2 (Icon-Only Topbar Actions & Mobile Compaction)**:
  - Render both the theme toggle button (`#theme-toggle`) and the Raw link (`href="/api/specs/{id}/raw"`) as icon-only controls using inline `<svg>` icons with descriptive `aria-label` and `title` attributes (no visible button text).
  - On mobile viewports (`@media (max-width: 640px)`), hide the topbar filename (`.topbar-title`) and expiration timestamp (`.topbar-expires`) via CSS (`display: none`) so only the compact icon controls remain visible in the topbar.
- **REQ-3 (YAML Frontmatter Extraction & Styled Rendering)**: When a Markdown document begins with a YAML frontmatter block delimited by `---` on line 1 and a closing `---` line:
  - Strip the frontmatter block from the Markdown body before rendering the body HTML so it is NOT rendered as `<hr>` / paragraph text.
  - Parse the YAML safely with `yaml.safe_load`. If the parsed result is a non-empty `dict`, render it above the Markdown body inside `<section class="frontmatter">` as a styled key/value metadata card (rendering scalar values inline, lists as compact badges/items, and empty lists / `None` cleanly).
  - Move `pyyaml` to runtime dependencies in `pyproject.toml` so it is available in Docker builds.
- **REQ-4 (Safe Fallbacks & XSS Protection in Frontmatter)**:
  - All frontmatter keys and values MUST be HTML-escaped before insertion into the template (preventing XSS via frontmatter values such as `<script>alert(1)</script>`).
  - Documents without YAML frontmatter MUST NOT render `<section class="frontmatter">`.
  - Documents with malformed YAML or non-mapping YAML (e.g., a top-level list or scalar) inside `--- ... ---` MUST NOT raise HTTP `500`; they fall back cleanly to rendering the Markdown without a frontmatter card.

### 2.2 Data Models, Schemas & Contracts

- **Renderer API**:
  - `extract_frontmatter(markdown_text: str) -> tuple[dict[str, Any] | None, str]` returns `(metadata_dict, body_markdown)`.
  - `render_markdown(markdown_text: str) -> str` continues to return sanitized HTML for Markdown text.
- **Frontmatter HTML structure**:
  - Wrapped in `<section class="frontmatter">` containing key-value pairs in a responsive layout.
- **Topbar HTML controls**:
  - `<button id="theme-toggle" class="icon-btn" type="button" aria-label="Toggle color theme" title="Toggle color theme">...</button>`
  - `<a class="icon-btn" href="{{ raw_url }}" aria-label="View raw Markdown" title="View raw Markdown">...</a>`

### 2.3 Edge Cases & Error Handling

- **Malformed YAML frontmatter** (e.g., `---\nfoo: [unclosed\n---`): `yaml.YAMLError` is caught; returns `(None, original_markdown)` and renders with HTTP `200`.
- **Non-dict YAML frontmatter** (e.g., `---\n- item1\n- item2\n---`): ignored as frontmatter; returns `(None, original_markdown)`.
- **XSS in frontmatter** (e.g., `title: "<script>alert(1)</script>"`): escaped via Jinja2 autoescaping so `<script>` never executes.
- **Horizontal rules `---` later in the document**: MUST NOT be mistaken for frontmatter; only a `---` block starting at offset 0 of the document is treated as frontmatter.
- **Raw endpoint (`GET /api/specs/{spec_id}/raw`)**: MUST still return the exact original Markdown bytes including the untouched YAML frontmatter.

## 3. Non-Goals & Boundaries (What NOT to do)

- Do NOT modify the raw Markdown returned by `GET /api/specs/{spec_id}/raw`.
- Do NOT add server-side user preference storage or cookies for theme selection (client-side `localStorage` only).
- Do NOT break any existing `SPEC-001` tests in `tests/`.

## 4. Acceptance Criteria

- **AC-1** (covers REQ-1): Given a stored spec, when `GET /s/{id}` is requested, then the HTML response includes both Gruvbox Dark (`#282828`, `#ebdbb2`, `#fabd2f`, `#83a598`) and Gruvbox Light (`#fbf1c7`, `#3c3836`, `#076678`) CSS tokens, `prefers-color-scheme`, `overflow-x: auto`, and a `#theme-toggle` control wired to `data-theme` and `localStorage`.
- **AC-2** (covers REQ-2): Given a stored spec, when `GET /s/{id}` is requested, then both the `#theme-toggle` button and the `/api/specs/{id}/raw` link render inline `<svg>` icons with `aria-label` attributes, and the stylesheet includes a `@media (max-width: 640px)` rule hiding `.topbar-title` and `.topbar-expires`.
- **AC-3** (covers REQ-3): Given a stored spec with valid YAML frontmatter (including scalar fields like `id: SPEC-001`, `status: completed`, and a list field like `test_files`), when `GET /s/{id}` is requested, then the HTML contains `<section class="frontmatter">` displaying the keys and values, and does NOT render the frontmatter as `<hr>` + raw paragraph text (`id: SPEC-001 title:`).
- **AC-4** (covers REQ-3): Given a stored spec with YAML frontmatter, when `GET /api/specs/{id}/raw` is requested, then the response still contains the exact untouched YAML frontmatter.
- **AC-5** (covers REQ-4): Given a stored spec without YAML frontmatter, when `GET /s/{id}` is requested, then `<section class="frontmatter">` is not present in the HTML.
- **AC-6** (covers REQ-4): Given a stored spec with malformed YAML frontmatter (`---\nfoo: [unclosed\n---`) or XSS payload in a frontmatter value (`title: "<script>alert('fm')</script>"`), when `GET /s/{id}` is requested, then the server returns HTTP `200 OK` without crashing and without unescaped `<script>alert` in the HTML.

## 5. Verification & Test Strategy

- **Test Levels**: Unit tests (`extract_frontmatter`) and Integration tests (`GET /s/{id}`, `GET /api/specs/{id}/raw` via `TestClient`).
- **Target Test Files**:
  - `tests/test_theme_and_frontmatter.py` (covers AC-1 through AC-6)
- **Mocks / Fixtures Needed**: `pytest` `tmp_path` fixture + `fastapi.testclient.TestClient`.
- **Test Runner Command**: `uv run pytest`
