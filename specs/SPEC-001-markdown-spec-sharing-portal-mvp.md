---
id: SPEC-001
title: "Markdown Spec Sharing Portal MVP"
status: completed
depends_on: []
supersedes: null
refs: []
created_at: 2026-11-20
completed_at: 2026-11-20
test_files:
  - tests/test_config_and_health.py
  - tests/test_docker_setup.py
  - tests/test_preview_rendering.py
  - tests/test_ttl_cleanup.py
  - tests/test_upload_and_raw.py
---



# SPEC-001: Markdown Spec Sharing Portal MVP

## 1. Context & Motivation (Why)

When coding agents finish drafting a specification (`.md` file) in an SDD workflow, the file only exists on the agent's local filesystem and cannot be easily opened from mobile devices (e.g., via `herdr`) or other machines.

This specification defines the MVP for **Chopper**, a lightweight self-hosted Markdown sharing portal written in Python/FastAPI that runs on a home server inside a private NetBird mesh network. Agents upload Markdown files over HTTP and receive a random UUID link; the user opens that link on mobile or desktop to read a GitHub-like rendered preview, while expired files are automatically removed based on a configurable TTL.

## 2. Requirements & Behavior (What)

### 2.1 Functional Requirements

- **REQ-1 (Upload Markdown Spec)**: Expose `POST /api/specs` accepting a `multipart/form-data` upload (`file` field) without authentication. The server generates a random UUID v4 `id`, persists the Markdown content and metadata to `STORAGE_DIR`, sets `expires_at = created_at + SPEC_TTL_SECONDS`, and returns HTTP `201 Created` with a JSON payload containing `id`, `url`, `raw_url`, `filename`, `created_at`, and `expires_at`.
- **REQ-2 (In-Place Spec Update)**: Expose `PUT /api/specs/{spec_id}` accepting `multipart/form-data` (`file` field) without authentication. For an existing, non-expired `spec_id`, the server replaces the stored Markdown content, updates `filename` and `updated_at`, resets `expires_at = updated_at + SPEC_TTL_SECONDS`, and returns HTTP `200 OK` with the updated JSON metadata.
- **REQ-3 (GitHub-Like Mobile HTML Preview)**: Expose `GET /s/{spec_id}` returning HTTP `200 OK` (`text/html; charset=utf-8`) for a valid, non-expired spec. The page MUST:
  - Render GitHub Flavored Markdown (GFM): headings, tables, task lists, strikethrough, fenced code blocks with language classes, blockquotes, autolinks, and GitHub-style alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`).
  - Preserve `mermaid` fenced code blocks as `<div class="mermaid">...</div>` (or `<pre class="mermaid">...</pre>`) and include Mermaid.js initialization so diagrams render client-side.
  - Sanitize rendered HTML to prevent XSS (stripping `<script>`, `<iframe>`, `javascript:` URLs, and inline `on*` event handlers).
  - Include `<meta name="viewport" content="width=device-width, initial-scale=1.0">`, GitHub-like light/dark CSS (`prefers-color-scheme`), responsive horizontal scrolling (`overflow-x: auto`) for tables and code blocks, a compact header showing the document title/filename, expiration timestamp, and a link to the raw Markdown endpoint.
- **REQ-4 (Raw Markdown Retrieval)**: Expose `GET /api/specs/{spec_id}/raw` returning HTTP `200 OK` (`text/markdown; charset=utf-8`) with the exact raw UTF-8 Markdown content of a valid, non-expired spec.
- **REQ-5 (TTL-Based Expiration & Automatic Cleanup)**: All deletion is managed exclusively via `SPEC_TTL_SECONDS` configured in `.env`.
  - **Lazy expiration**: Any request to `GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`, or `PUT /api/specs/{spec_id}` where `now_utc >= expires_at` MUST delete the expired spec's files from disk and return HTTP `404 Not Found`.
  - **Background cleanup**: A periodic background sweep (running every `CLEANUP_INTERVAL_SECONDS`) and a callable cleanup function MUST scan `STORAGE_DIR` and delete all specs where `now_utc >= expires_at`.
- **REQ-6 (Configuration & Health Check)**: Load settings from environment variables / `.env` using Pydantic Settings (`BASE_URL`, `SPEC_TTL_SECONDS`, `CLEANUP_INTERVAL_SECONDS`, `MAX_UPLOAD_BYTES`, `STORAGE_DIR`) with strict validation. Expose `GET /health` returning HTTP `200 OK` with `{"status": "ok"}`.
- **REQ-7 (Local Development with Docker & Docker Compose)**: Provide `Dockerfile`, `docker-compose.yml`, and `.env.example` so the service can be built and run locally via Docker Compose on port `8000` with a mounted volume for `STORAGE_DIR` and `.env` support.

### 2.2 Data Models, Schemas & Contracts

#### Environment Configuration (`.env`)
| Variable | Type | Default | Constraints |
|---|---|---|---|
| `BASE_URL` | `str` | `http://localhost:8000` | Trailing slash stripped when building URLs |
| `SPEC_TTL_SECONDS` | `int` | `604800` (7 days) | Must be `> 0` |
| `CLEANUP_INTERVAL_SECONDS` | `int` | `3600` (1 hour) | Must be `> 0` |
| `MAX_UPLOAD_BYTES` | `int` | `1048576` (1 MiB) | Must be `> 0` |
| `STORAGE_DIR` | `str` | `./data/specs` | Directory created automatically on startup if absent |

#### Filesystem Storage Layout
- `<STORAGE_DIR>/<uuid>.md`: Raw UTF-8 Markdown file.
- `<STORAGE_DIR>/<uuid>.meta.json`: JSON metadata file:
  ```json
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "filename": "SPEC-001.md",
    "created_at": "2026-11-20T14:00:00+00:00",
    "updated_at": "2026-11-20T14:00:00+00:00",
    "expires_at": "2026-11-27T14:00:00+00:00"
  }
  ```

#### API Contracts
- **`POST /api/specs`**
  - Request: `multipart/form-data` with required field `file`.
  - Response `201 Created` (`application/json`):
    ```json
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "filename": "SPEC-001.md",
      "url": "http://localhost:8000/s/550e8400-e29b-41d4-a716-446655440000",
      "raw_url": "http://localhost:8000/api/specs/550e8400-e29b-41d4-a716-446655440000/raw",
      "created_at": "2026-11-20T14:00:00+00:00",
      "updated_at": "2026-11-20T14:00:00+00:00",
      "expires_at": "2026-11-27T14:00:00+00:00"
    }
    ```
- **`PUT /api/specs/{spec_id}`**
  - Request: `multipart/form-data` with required field `file`.
  - Response `200 OK` (`application/json`): Same schema as `POST /api/specs`.
- **`GET /s/{spec_id}`**
  - Response `200 OK` (`text/html; charset=utf-8`): Rendered HTML document.
- **`GET /api/specs/{spec_id}/raw`**
  - Response `200 OK` (`text/markdown; charset=utf-8`): Raw Markdown body.
- **`GET /health`**
  - Response `200 OK` (`application/json`): `{"status": "ok"}`.

### 2.3 Edge Cases & Error Handling

- **Empty upload (`0` bytes)**: `POST /api/specs` and `PUT /api/specs/{spec_id}` MUST reject with HTTP `400 Bad Request` (`{"detail": "Uploaded file is empty."}`).
- **Oversized upload (`> MAX_UPLOAD_BYTES`)**: `POST /api/specs` and `PUT /api/specs/{spec_id}` MUST reject with HTTP `413 Content Too Large` (`{"detail": "File exceeds maximum allowed size."}`).
- **Non-UTF-8 / binary payload**: `POST /api/specs` and `PUT /api/specs/{spec_id}` MUST reject with HTTP `400 Bad Request` (`{"detail": "Uploaded file must be valid UTF-8 text."}`).
- **Missing `file` form field**: FastAPI returns HTTP `422 Unprocessable Entity`.
- **Invalid or malformed `spec_id` (including path traversal such as `../secret`)**: MUST NOT touch the filesystem outside `STORAGE_DIR`; MUST return HTTP `404 Not Found` (`{"detail": "Spec not found."}`).
- **Non-existent or expired `spec_id`**: `GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`, and `PUT /api/specs/{spec_id}` MUST return HTTP `404 Not Found` (`{"detail": "Spec not found."}`).
- **XSS in Markdown**: Any `<script>`, `<iframe>`, `javascript:` href, or `on*` attributes in uploaded Markdown MUST be stripped/escaped before rendering in `GET /s/{spec_id}`.
- **Invalid environment configuration**: `SPEC_TTL_SECONDS <= 0`, `CLEANUP_INTERVAL_SECONDS <= 0`, or `MAX_UPLOAD_BYTES <= 0` MUST raise a Pydantic `ValidationError` on settings initialization.

## 3. Non-Goals & Boundaries (What NOT to do)

- **No authentication or authorization**: Access control is delegated to the NetBird private network; do NOT add login pages, sessions, or Bearer token checks in this spec.
- **No TLS / HTTPS termination in the application**: The FastAPI server serves plain HTTP only.
- **No manual `DELETE` endpoint or listing/index page (`GET /`)**: Deletion is strictly TTL-driven, and specs are only accessible by their unguessable UUID URL (no public directory listing of uploaded specs).
- **No external database**: Do NOT introduce PostgreSQL, Redis, or other external stateful services.
- **No comments, editing UI, or approval workflow in the web portal**: The web UI is strictly a read-only viewer for MVP.

## 4. Acceptance Criteria

- **AC-1** (covers REQ-1): Given a valid UTF-8 Markdown file, when `POST /api/specs` is called with `multipart/form-data`, then the API returns `201 Created` with a valid UUID v4 `id`, `url` starting with `BASE_URL`, `raw_url`, `filename`, `created_at`, `updated_at`, and `expires_at` equal to `created_at + SPEC_TTL_SECONDS`, and both `<id>.md` and `<id>.meta.json` exist in `STORAGE_DIR`.
- **AC-2** (covers REQ-2): Given an existing non-expired spec `id`, when `PUT /api/specs/{id}` is called with updated Markdown content, then the API returns `200 OK`, `updated_at` and `expires_at` advance, and subsequent `GET /api/specs/{id}/raw` returns the updated content.
- **AC-3** (covers REQ-3): Given a stored spec containing GFM elements (headings, table, task list, fenced Python code block, `mermaid` code block, and a `> [!NOTE]` alert), when `GET /s/{id}` is requested, then the API returns `200 OK` (`text/html`), containing `<meta name="viewport" content="width=device-width, initial-scale=1.0">`, rendered `<table>`, task list checkbox markup, `class="mermaid"` block with Mermaid script reference, alert markup, GitHub-like CSS with `prefers-color-scheme` and `overflow-x: auto`, and a link to `/api/specs/{id}/raw`.
- **AC-4** (covers REQ-4): Given a stored non-expired spec, when `GET /api/specs/{id}/raw` is requested, then the API returns `200 OK` with `Content-Type: text/markdown; charset=utf-8` and the exact original Markdown bytes.
- **AC-5** (covers REQ-5): Given a stored spec whose `expires_at` is in the past, when `GET /s/{id}`, `GET /api/specs/{id}/raw`, or `PUT /api/specs/{id}` is requested, then the API returns `404 Not Found` and the expired `<id>.md` and `<id>.meta.json` files are deleted from `STORAGE_DIR`.
- **AC-6** (covers REQ-1): Given invalid upload payloads—(a) empty `0`-byte file, (b) file larger than `MAX_UPLOAD_BYTES`, or (c) invalid non-UTF-8 bytes—when `POST /api/specs` is called, then the API rejects them with `400`, `413`, and `400` respectively and writes no files to `STORAGE_DIR`.
- **AC-7** (covers REQ-2, REQ-3, REQ-4): Given a non-existent UUID or a malformed/path-traversal `spec_id` (e.g., `../../etc/passwd`), when `GET /s/{id}`, `GET /api/specs/{id}/raw`, or `PUT /api/specs/{id}` is called, then the API returns `404 Not Found`.
- **AC-8** (covers REQ-3): Given a stored spec containing `<script>alert('xss')</script>` and `<img src="x" onerror="alert(1)">`, when `GET /s/{id}` is requested, then the response HTML does not contain executable `<script>alert` or `onerror=` attributes.
- **AC-9** (covers REQ-5): Given a `STORAGE_DIR` containing both expired and non-expired specs, when the cleanup sweep runs, then all expired spec files are deleted while all non-expired spec files remain intact.
- **AC-10** (covers REQ-6): Given a running application, when `GET /health` is called, then it returns `200 OK` with JSON `{"status": "ok"}`.
- **AC-11** (covers REQ-6): Given invalid configuration values (`SPEC_TTL_SECONDS=0`, `CLEANUP_INTERVAL_SECONDS=-1`, or `MAX_UPLOAD_BYTES=0`), when `Settings` is instantiated, then a Pydantic `ValidationError` is raised.
- **AC-12** (covers REQ-7): Given the repository root, `Dockerfile`, `docker-compose.yml`, and `.env.example` exist, `docker-compose.yml` defines a service exposing port `8000` with a volume for spec storage and `env_file` / `.env` configuration, and `.env.example` documents all 5 environment variables from Section 2.2.

## 5. Verification & Test Strategy

- **Test Levels**: Unit tests (config validation, storage/cleanup service, Markdown renderer/sanitizer, Docker config verification) and Integration tests (FastAPI endpoints via `httpx` / `TestClient`).
- **Target Test Files**:
  - `tests/test_config_and_health.py` (covers AC-10, AC-11)
  - `tests/test_upload_and_raw.py` (covers AC-1, AC-2, AC-4, AC-6, AC-7)
  - `tests/test_preview_rendering.py` (covers AC-3, AC-8)
  - `tests/test_ttl_cleanup.py` (covers AC-5, AC-9)
  - `tests/test_docker_setup.py` (covers AC-12)
- **Mocks / Fixtures Needed**: `pytest` `tmp_path` fixture for isolated `STORAGE_DIR` per test; `fastapi.testclient.TestClient` for HTTP integration tests; controllable clock or backdated `.meta.json` timestamps for deterministic TTL expiration tests (no real `sleep`).
- **Test Runner Command**: `pytest`
