---
id: SPEC-004
title: "Telegram Upload Notifications and Automatic Message Cleanup"
status: completed
depends_on:
  - SPEC-001
  - SPEC-002
supersedes: null
refs: []
created_at: 2026-11-26
completed_at: 2026-11-26
test_files:
  - tests/test_telegram_cleanup.py
  - tests/test_telegram_config_and_formatting.py
  - tests/test_telegram_notifications.py
---



# SPEC-004: Telegram Upload Notifications and Automatic Message Cleanup

## 1. Context & Motivation (Why)

When coding agents upload a draft specification to Chopper (`POST /api/specs` or `PUT /api/specs/{spec_id}`), the human reviewer currently has to copy or open the returned URL from the terminal to review it on mobile. Sending an automatic Telegram notification with the spec identifier, title, and a one-tap link button streamlines mobile review immediately after upload.

Because specs in Chopper are ephemeral and automatically expire after `SPEC_TTL_SECONDS`, leaving stale Telegram notifications in the chat creates clutter and dead links. Persisting each notification's Telegram `message_id` inside the spec's existing `.meta.json` file allows Chopper to automatically delete the corresponding Telegram message both when the spec expires (via the periodic background sweeper or lazy on-read expiration) and when a spec is updated in place (`PUT /api/specs/{spec_id}`).

## 2. Requirements & Behavior (What)

### 2.1 Functional Requirements

- **REQ-1 (Optional Telegram Configuration & Runtime Dependency)**:
  - Extend `Settings` in `app/config.py` and document the new variables in `.env.example`:
    - `TELEGRAM_BOT_TOKEN`: optional `str | None = None`
    - `TELEGRAM_CHAT_ID`: optional `str | None = None`
    - `TELEGRAM_TIMEOUT_SECONDS`: `float = 5.0` (must be `> 0`)
  - Leading/trailing whitespace on `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` MUST be stripped; empty or whitespace-only values normalize to `None`.
  - Expose a `telegram_enabled: bool` property on `Settings` that returns `True` if and only if both `telegram_bot_token` and `telegram_chat_id` are non-empty strings.
  - If only one of `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID` is provided, `telegram_enabled` MUST be `False` and application startup MUST succeed without error (logging a warning).
  - Promote `httpx>=0.27.0` from `[dependency-groups].dev` to `[project].dependencies` in `pyproject.toml`.

- **REQ-2 (Spec ID and Title Extraction & Message Formatting)**:
  - Extract notification display metadata from the uploaded Markdown text and sanitized filename using `extract_frontmatter` from `app/renderer.py`:
    - **Spec ID (`spec_code`)**: Leading YAML frontmatter `id` field converted to `str` and stripped, if present and non-empty; otherwise `None`.
    - **Title**: Extracted in strict priority order:
      1. Leading YAML frontmatter `title` field (converted to `str` and stripped, if present and non-empty).
      2. First Markdown H1 heading (`# Heading`) in the Markdown body outside fenced code blocks (stripped, trimming optional trailing `#` characters).
      3. Fallback to the sanitized `filename`.
  - Format the Telegram message with `parse_mode="HTML"` and HTML-escape (`html.escape`) all extracted strings:
    - When `spec_code` is present: `<b>{escaped_spec_code}</b> — {escaped_title}`
    - When `spec_code` is `None`: `<b>{escaped_title}</b>`

- **REQ-3 (Inline Telegram Notification on Upload `POST /api/specs`)**:
  - When `POST /api/specs` saves a new spec and `settings.telegram_enabled` is `True`, Chopper MUST send a Telegram message **inline** (awaited before returning `201 Created`) via `POST https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage` with timeout `TELEGRAM_TIMEOUT_SECONDS`.
  - Request JSON payload:
    - `chat_id`: `settings.telegram_chat_id`
    - `text`: formatted HTML message (per REQ-2)
    - `parse_mode`: `"HTML"`
    - Link presentation for `preview_url = f"{settings.base_url}/s/{meta.id}"`:
      - If `preview_url` uses `http` or `https` and its hostname is **not** `localhost`, `127.0.0.1`, or `::1`, include `reply_markup: {"inline_keyboard": [[{"text": "Open Spec", "url": preview_url}]]}`.
      - If the hostname **is** `localhost`, `127.0.0.1`, or `::1` (rejected by Telegram inline URL buttons), omit `reply_markup` and append `\n{html.escape(preview_url)}` to `text`.
  - If Telegram returns HTTP `200` with JSON `{"ok": true, "result": {"message_id": <int>}}`, persist `telegram_message_id` into the spec's `.meta.json` file.
  - When `settings.telegram_enabled` is `False`, no outbound HTTP request is made and `telegram_message_id` remains `None`.

- **REQ-4 (Replace Telegram Message on Update `PUT /api/specs/{spec_id}`)**:
  - When `PUT /api/specs/{spec_id}` updates an active spec and `settings.telegram_enabled` is `True`:
    - If the previous spec metadata had a non-null `telegram_message_id`, attempt to delete the previous message via `POST https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteMessage` with `{"chat_id": settings.telegram_chat_id, "message_id": old_message_id}`.
    - Send a new Telegram notification inline (using the updated Markdown content and filename per REQ-2 and REQ-3) and save the new `telegram_message_id` to `.meta.json` (or `None` if sending fails).
  - If `PUT /api/specs/{spec_id}` targets an expired spec, trigger expired-message deletion (per REQ-6) and return `404 Not Found` without sending a new notification.

- **REQ-5 (Backward-Compatible Metadata Storage)**:
  - Extend `SpecMetadata` in `app/schemas.py` with `telegram_message_id: int | None = None`.
  - Existing `.meta.json` files lacking `telegram_message_id` MUST continue to load with `telegram_message_id=None`.
  - `SpecResponse` fields (`id`, `filename`, `url`, `raw_url`, `created_at`, `updated_at`, `expires_at`) MUST remain unchanged; `telegram_message_id` MUST NOT be exposed in HTTP API responses.

- **REQ-6 (Automatic Telegram Message Deletion on Expiration)**:
  - Delete the associated Telegram message (`deleteMessage`) whenever an expired spec with a non-null `telegram_message_id` is purged and `settings.telegram_enabled` is `True`:
    1. **Periodic background sweeper**: `purge_expired_specs` / `periodic_cleanup_loop` in `app/cleanup.py` MUST delete the Telegram message for every expired spec that had a `telegram_message_id`.
    2. **Lazy on-access expiration**: Whenever `GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`, or `PUT /api/specs/{spec_id}` encounters an expired spec, the spec files are removed AND its `telegram_message_id` (if present) MUST be deleted via Telegram before returning `404 Not Found`.

- **REQ-7 (Fail-Open Resilience & Secret Redaction)**:
  - Every Telegram API call (`sendMessage`, `deleteMessage`) MUST be best-effort and non-fatal:
    - Network failures, timeouts (`httpx.HTTPError`), non-200 HTTP responses, malformed JSON, or Telegram responses with `"ok": false` MUST be caught and logged at `WARNING` level.
    - `TELEGRAM_BOT_TOKEN` MUST NOT appear in log messages or HTTP responses.
    - Telegram failures MUST NEVER cause `POST /api/specs`, `PUT /api/specs/{spec_id}`, `GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`, or `periodic_cleanup_loop` to fail or raise unhandled exceptions.

### 2.2 Data Models, Schemas & Contracts

#### Environment Configuration (`.env`)
| Variable | Type | Default | Constraints |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `str \| None` | `None` | Optional; stripped; empty becomes `None` |
| `TELEGRAM_CHAT_ID` | `str \| None` | `None` | Optional; stripped; empty becomes `None` |
| `TELEGRAM_TIMEOUT_SECONDS` | `float` | `5.0` | Must be `> 0` |

#### Extended `SpecMetadata` (`.meta.json`)
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "SPEC-004-telegram.md",
  "created_at": "2026-11-26T17:00:00+00:00",
  "updated_at": "2026-11-26T17:00:00+00:00",
  "expires_at": "2026-12-03T17:00:00+00:00",
  "telegram_message_id": 421
}
```

#### Telegram Bot API Payloads
- **Send (`POST /bot{token}/sendMessage`)**:
  ```json
  {
    "chat_id": "123456789",
    "text": "<b>SPEC-004</b> — Telegram Upload Notifications and Automatic Message Cleanup",
    "parse_mode": "HTML",
    "reply_markup": {
      "inline_keyboard": [
        [{"text": "Open Spec", "url": "https://chopper.radeox.it/s/<uuid>"}]
      ]
    }
  }
  ```
- **Delete (`POST /bot{token}/deleteMessage`)**:
  ```json
  {
    "chat_id": "123456789",
    "message_id": 421
  }
  ```

#### Dependency Injection Contract
- `create_app(settings=..., clock=..., telegram_client=...)` in `app/main.py` accepts an optional `telegram_client` (defaulting to a `TelegramNotifier` built from `app_settings` when `telegram_enabled` is `True`, or a no-op/disabled notifier when `False`) and attaches it to `app.state.telegram_notifier` for clean unit/integration testing without network calls.

### 2.3 Edge Cases & Error Handling

- **Partial Telegram config**: Setting `TELEGRAM_BOT_TOKEN` without `TELEGRAM_CHAT_ID` (or vice versa) MUST disable Telegram notifications (`telegram_enabled == False`) without crashing startup.
- **Invalid timeout**: `TELEGRAM_TIMEOUT_SECONDS <= 0` MUST raise Pydantic `ValidationError`.
- **HTML special characters in frontmatter/heading/filename**: Characters `<`, `>`, `&` in `id`, `title`, H1, or `filename` MUST be HTML-escaped so Telegram `parse_mode="HTML"` does not reject the message.
- **Fenced code block `#` comments**: A `# comment` inside a fenced code block (` ```bash\n# comment\n``` `) MUST NOT be mistaken for a Markdown H1 heading.
- **Non-string YAML frontmatter values**: Numeric or non-string `id` or `title` values (e.g., `id: 42`) MUST be safely converted via `str(...)` without raising `AttributeError`; `None` or whitespace-only values fall through to the next priority source.
- **Localhost `BASE_URL`**: When `BASE_URL` uses `localhost`, `127.0.0.1`, or `::1`, `reply_markup` MUST be omitted and the URL included in `text`.
- **Telegram `deleteMessage` already deleted / too old (`400 Bad Request`)**: Logged at `WARNING` and ignored; spec file deletion and `404` response proceed normally.
- **Telegram timeout / connection error on upload**: Logged at `WARNING` (without leaking `TELEGRAM_BOT_TOKEN`); `POST /api/specs` still returns `201 Created` and `telegram_message_id` is stored as `None`.
- **Corrupted `.meta.json` during periodic purge**: Files are still deleted as before without raising errors when inspecting `telegram_message_id`.
- **Test isolation from local `.env`**: `tests/conftest.py` MUST unset `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` by default so unrelated test suites never send real Telegram requests.

## 3. Non-Goals & Boundaries (What NOT to do)

- **No Telegram bot library dependency** (e.g., `python-telegram-bot`, `aiogram`): Use direct Telegram Bot HTTP API calls via `httpx.AsyncClient`.
- **No inbound Telegram webhooks or bot commands**: Outbound notifications (`sendMessage`) and cleanup (`deleteMessage`) only.
- **No multi-chat routing or per-spec recipients**: Single `TELEGRAM_CHAT_ID` configured via `.env`.
- **No database or persistent retry queue**: Best-effort inline delivery and cleanup only; do not introduce SQLite, Redis, or background task queues.
- **No changes to authentication rules (`SPEC-003`) or HTML preview rendering (`SPEC-002`)**: Auth checks still run before storage lookup and before any lazy expiration or Telegram cleanup.

## 4. Acceptance Criteria

- **AC-1** (covers REQ-1): Given unset or partial (`TELEGRAM_BOT_TOKEN` only or `TELEGRAM_CHAT_ID` only) Telegram environment variables, when `Settings` is instantiated, then `settings.telegram_enabled` is `False` and startup succeeds; given both set, `settings.telegram_enabled` is `True`; given `TELEGRAM_TIMEOUT_SECONDS=0` or `-1`, then Pydantic raises `ValidationError`; and `.env.example` documents all three variables while `pyproject.toml` lists `httpx` under runtime `dependencies`.
- **AC-2** (covers REQ-2): Given Markdown documents with (a) YAML frontmatter `id` and `title`, (b) no frontmatter `title` but an H1 heading after a fenced code block containing `# comment`, (c) neither frontmatter `title` nor H1 (fallback to filename), and (d) HTML special characters (`<`, `>`, `&`), when notification metadata and HTML message text are generated, then `spec_code` and `title` follow the exact priority order and special characters are HTML-escaped.
- **AC-3** (covers REQ-3, REQ-5): Given `telegram_enabled=True` and a public `BASE_URL` (e.g., `https://chopper.radeox.it`), when `POST /api/specs` uploads a valid Markdown file, then `sendMessage` is called inline with `chat_id`, formatted HTML `text`, and an `inline_keyboard` `"Open Spec"` URL button pointing to `{base_url}/s/{uuid}`, the returned `message_id` is persisted in `{uuid}.meta.json` as `telegram_message_id`, and the HTTP `201` JSON response does NOT include `telegram_message_id`.
- **AC-4** (covers REQ-3): Given `telegram_enabled=True` and a localhost `BASE_URL` (`http://localhost:8000`), when `POST /api/specs` uploads a spec, then `sendMessage` omits `reply_markup` and includes the preview URL in `text`; and when `telegram_enabled=False`, `POST /api/specs` makes zero outbound Telegram calls and stores `telegram_message_id=None`.
- **AC-5** (covers REQ-4, REQ-5): Given an active spec with a stored `telegram_message_id=101` and `telegram_enabled=True`, when `PUT /api/specs/{spec_id}` updates the spec, then `deleteMessage` is called for `message_id=101`, `sendMessage` is called with the updated title/spec ID, and `.meta.json` is updated with the new `telegram_message_id`; and legacy `.meta.json` files without `telegram_message_id` load cleanly with `telegram_message_id=None`.
- **AC-6** (covers REQ-6): Given expired specs with stored `telegram_message_id` values and `telegram_enabled=True`, when `purge_expired_specs` runs (periodic sweeper), then expired `.md`/`.meta.json` files are deleted AND `deleteMessage` is called for each expired spec's `telegram_message_id` (while active specs are untouched).
- **AC-7** (covers REQ-6, REQ-4): Given an expired spec with stored `telegram_message_id=202` and `telegram_enabled=True`, when an authenticated client calls `GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`, or `PUT /api/specs/{spec_id}` before the periodic sweeper runs, then the expired files are deleted, `deleteMessage` is called for `message_id=202`, no new `sendMessage` is sent, and the endpoint returns `404 Not Found`.
- **AC-8** (covers REQ-7): Given Telegram API failures (network timeout, HTTP `500`, or `{"ok": false, "description": "Bad Request"}`) during `POST /api/specs`, `PUT /api/specs/{spec_id}`, lazy expiration, or periodic cleanup, when those operations execute, then the HTTP endpoints and cleanup complete normally without raising errors, a warning is logged, and `TELEGRAM_BOT_TOKEN` does not appear in the log output.

## 5. Verification & Test Strategy

- **Test Levels**: Unit tests (config validation, metadata/title extraction, HTML formatting, `TelegramNotifier` HTTP payloads & error handling) and FastAPI integration tests (`TestClient` with injected mock/stub `TelegramNotifier` or `httpx.MockTransport`).
- **Target Test Files**:
  - `tests/test_telegram_config_and_formatting.py` (covers AC-1, AC-2)
  - `tests/test_telegram_notifications.py` (covers AC-3, AC-4, AC-5, AC-8)
  - `tests/test_telegram_cleanup.py` (covers AC-6, AC-7, AC-8)
- **Mocks / Fixtures Needed**:
  - `httpx.MockTransport` for testing `TelegramNotifier` HTTP requests, timeouts, and error handling without network access.
  - Spy/fake `TelegramNotifier` injected via `create_app(..., telegram_client=...)` for route and cleanup integration tests.
  - `monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)` and `monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)` in `tests/conftest.py`.
- **Test Runner Command**: `uv run pytest`
