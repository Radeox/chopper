# Chopper

A lightweight, self-hosted Markdown sharing portal built with FastAPI. Designed for sharing any `.md` file—notes, technical docs, reports, or AI agent outputs—whether on a public VPS behind an HTTPS reverse proxy or over a private network (such as NetBird or Tailscale), with a clean, mobile-friendly reading experience.

## Features

- **GitHub-Flavored Markdown (GFM)**: Renders tables (with horizontal mobile scrolling), task lists, strikethrough, fenced code blocks, and GitHub-style alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`).
- **Mermaid Diagrams**: Automatic client-side rendering of `` ```mermaid `` code blocks synced with the active color theme.
- **YAML Frontmatter Card**: Extracts leading `--- ... ---` YAML frontmatter and displays it as a styled metadata card above the document while keeping the `/raw` endpoint completely untouched.
- **Gruvbox Dark & Light Themes**: Follows system `prefers-color-scheme` by default with a client-side theme toggle persisted in `localStorage`, across both the document preview and login pages.
- **Mobile-First Compact Topbar**: Icon-only action buttons (theme toggle, raw Markdown link, and logout) with filename and expiration automatically hidden on narrow mobile viewports (`<= 640px`).
- **Single-User Login & API Key Auth**: Stateless HMAC-SHA256 signed `chopper_session` cookies for browser access (`/login`, `/logout`) and shared `Authorization: Bearer <AGENT_API_KEY>` authentication for CLI tools, scripts, and AI agents.
- **Hardened for Public Deployment**: Fail-closed required auth configuration, per-IP sliding-window login brute-force rate limiting, open-redirect protection, auth-before-404 checks, and OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) disabled by default.
- **XSS-Safe Rendering**: HTML output is sanitized with `nh3`, `javascript:` links are stripped, and frontmatter values are auto-escaped.
- **Ephemeral TTL Storage**: Zero-database filesystem storage with automatic background cleanup of expired files (default 7 days).
- **Optional Telegram Notifications & Auto-Cleanup**: Sends an inline Telegram notification with the spec ID, title, and an `"Open Spec"` button on upload; replaces the previous message on `PUT` updates and automatically deletes messages when specs expire (via both periodic sweeps and lazy on-access expiration).

## Quick Start

### Docker Compose (Recommended)

```bash
cp .env.example .env
# Edit .env (REQUIRED): set AUTH_USERNAME, AUTH_PASSWORD, AGENT_API_KEY, and SESSION_SECRET (32+ chars).
# For local HTTP testing, set COOKIE_SECURE=false. For public VPS behind HTTPS, set BASE_URL=https://... and COOKIE_SECURE=true.
docker compose up -d --build
```

Chopper will be available at `http://localhost:8000`.

### Local Development (with `uv`)

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
# Edit .env with your credentials and set COOKIE_SECURE=false for local HTTP development
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Usage

### Upload a Markdown file (API Key)

```bash
curl -H "Authorization: Bearer $AGENT_API_KEY" \
  -F "file=@document.md" \
  http://localhost:8000/api/specs
```

Response (`201 Created`):

```json
{
  "id": "d90b3d3e-1bed-4411-94e8-8f331ae97393",
  "filename": "document.md",
  "url": "http://localhost:8000/s/d90b3d3e-1bed-4411-94e8-8f331ae97393",
  "raw_url": "http://localhost:8000/api/specs/d90b3d3e-1bed-4411-94e8-8f331ae97393/raw",
  "created_at": "2026-11-20T14:18:02.671849Z",
  "updated_at": "2026-11-20T14:18:02.671849Z",
  "expires_at": "2026-11-27T14:18:02.671849Z"
}
```

### Update an existing document in place

```bash
curl -X PUT \
  -H "Authorization: Bearer $AGENT_API_KEY" \
  -F "file=@document.md" \
  http://localhost:8000/api/specs/<id>
```

### View or fetch raw Markdown

- **HTML Preview**: Open `http://localhost:8000/s/<id>` in a browser. Unauthenticated requests redirect to `/login?next=/s/<id>` and return to the document after signing in.
- **Raw Markdown**: Fetch `http://localhost:8000/api/specs/<id>/raw` using either an authenticated browser session cookie or `Authorization: Bearer <AGENT_API_KEY>`:

```bash
curl -H "Authorization: Bearer $AGENT_API_KEY" \
  http://localhost:8000/api/specs/<id>/raw
```

## API Reference

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | None | Health check (`{"status": "ok"}`) |
| `GET` | `/login` | None | Render the Gruvbox-themed single-user login page |
| `POST` | `/login` | None (rate-limited) | Authenticate with form credentials (`username`, `password`, optional `next`) and set `chopper_session` cookie |
| `POST` | `/logout` | None | Clear `chopper_session` cookie and redirect to `/login` |
| `POST` | `/api/specs` | `Bearer <AGENT_API_KEY>` | Upload a UTF-8 Markdown file (`multipart/form-data`, field `file`) |
| `PUT` | `/api/specs/{id}` | `Bearer <AGENT_API_KEY>` | Replace an existing Markdown file's content and refresh its TTL |
| `GET` | `/api/specs/{id}/raw` | Session cookie or `Bearer <AGENT_API_KEY>` | Download the exact original Markdown bytes (`text/markdown`) |
| `GET` | `/s/{id}` | Session cookie | Render the sanitized HTML preview with frontmatter card & Gruvbox theme (redirects to `/login` if unauthenticated) |

## Configuration

Settings are loaded from environment variables or a `.env` file (see [`.env.example`](.env.example)). Auth variables marked **Required** are fail-closed—Chopper will refuse to start if they are missing or invalid.

| Variable | Default | Description |
| --- | --- | --- |
| `BASE_URL` | `http://localhost:8000` | Public base URL used to construct `url` and `raw_url` in API responses |
| `SPEC_TTL_SECONDS` | `604800` (7 days) | Time-to-live for uploaded Markdown files before expiration |
| `CLEANUP_INTERVAL_SECONDS` | `3600` (1 hour) | Interval for the background task that purges expired files |
| `MAX_UPLOAD_BYTES` | `1048576` (1 MiB) | Maximum allowed upload size in bytes |
| `STORAGE_DIR` | `./data/specs` (`/data/specs` in Docker) | Directory where Markdown files and metadata are stored |
| `AUTH_USERNAME` | **Required** | Single-user login username (non-empty) |
| `AUTH_PASSWORD` | **Required** | Single-user login password (non-empty) |
| `AGENT_API_KEY` | **Required** | Shared Bearer API key for CLI tools, scripts, and agents (`Authorization: Bearer <AGENT_API_KEY>`) |
| `SESSION_SECRET` | **Required** | Secret key for signing HMAC-SHA256 session cookies (minimum 32 characters) |
| `SESSION_TTL_SECONDS` | `2592000` (30 days) | Session cookie lifetime in seconds |
| `COOKIE_SECURE` | `true` | Set `Secure` flag on session cookie (`true` behind HTTPS reverse proxy; `false` for local HTTP dev) |
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | `5` | Max failed `POST /login` attempts per IP within the rate-limit window |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `60` | Sliding window duration in seconds for login rate limiting |
| `TRUST_PROXY_HEADERS` | `false` | Set `true` only behind a trusted reverse proxy to read client IP from `X-Forwarded-For` |
| `ENABLE_DOCS` | `false` | Expose `/docs`, `/redoc`, and `/openapi.json` when `true` (disabled by default) |
| `TELEGRAM_BOT_TOKEN` | *(optional)* | Telegram Bot API token from `@BotFather` (both token and chat ID are required to enable notifications) |
| `TELEGRAM_CHAT_ID` | *(optional)* | Target Telegram chat ID for upload notifications and automatic expiration cleanup |
| `TELEGRAM_TIMEOUT_SECONDS` | `5.0` | HTTP timeout in seconds for best-effort Telegram Bot API calls |

## Development & Testing

Run the full test suite:

```bash
uv run pytest
```

Project specifications live in [`specs/`](specs/) and follow Spec-Driven Development (SDD).
