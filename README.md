# Chopper

A lightweight, self-hosted Markdown spec sharing portal built with FastAPI. Designed for sharing Spec-Driven Development (SDD) documents and technical specs from AI agents or CLI workflows over a private network (such as NetBird or Tailscale) with a clean, mobile-friendly reading experience.

## Features

- **GitHub-Flavored Markdown (GFM)**: Renders tables (with horizontal mobile scrolling), task lists, strikethrough, fenced code blocks, and GitHub-style alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`).
- **Mermaid Diagrams**: Automatic client-side rendering of `` ```mermaid `` code blocks synced with the active color theme.
- **YAML Frontmatter Card**: Extracts leading `--- ... ---` YAML frontmatter and displays it as a styled metadata card above the document while keeping the `/raw` endpoint completely untouched.
- **Gruvbox Dark & Light Themes**: Follows system `prefers-color-scheme` by default with a client-side theme toggle persisted in `localStorage`.
- **Mobile-First Compact Topbar**: Icon-only action buttons (theme toggle + raw Markdown link) with filename and expiration automatically hidden on narrow mobile viewports (`<= 640px`).
- **XSS-Safe Rendering**: HTML output is sanitized with `nh3`, `javascript:` links are stripped, and frontmatter values are auto-escaped.
- **Ephemeral TTL Storage**: Zero-database filesystem storage with automatic background cleanup of expired specs (default 7 days).

## Quick Start

### Docker Compose (Recommended)

```bash
cp .env.example .env
# Edit .env if needed (e.g., set BASE_URL to your NetBird/LAN address)
docker compose up -d --build
```

Chopper will be available at `http://localhost:8000`.

### Local Development (with `uv`)

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Usage

### Upload a Markdown file

```bash
curl -F "file=@specs/SPEC-001.md" http://localhost:8000/api/specs
```

Response (`201 Created`):

```json
{
  "id": "d90b3d3e-1bed-4411-94e8-8f331ae97393",
  "filename": "SPEC-001.md",
  "url": "http://localhost:8000/s/d90b3d3e-1bed-4411-94e8-8f331ae97393",
  "raw_url": "http://localhost:8000/api/specs/d90b3d3e-1bed-4411-94e8-8f331ae97393/raw",
  "created_at": "2026-11-20T14:18:02.671849Z",
  "updated_at": "2026-11-20T14:18:02.671849Z",
  "expires_at": "2026-11-27T14:18:02.671849Z"
}
```

### Update an existing spec in place

```bash
curl -X PUT -F "file=@specs/SPEC-001.md" http://localhost:8000/api/specs/<spec_id>
```

### View or fetch raw Markdown

- **HTML Preview**: `http://localhost:8000/s/<spec_id>`
- **Raw Markdown**: `http://localhost:8000/api/specs/<spec_id>/raw`

## API Reference

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check (`{"status": "ok"}`) |
| `POST` | `/api/specs` | Upload a UTF-8 Markdown file (`multipart/form-data`, field `file`) |
| `PUT` | `/api/specs/{id}` | Replace an existing spec's content and refresh its TTL |
| `GET` | `/api/specs/{id}/raw` | Download the exact original Markdown bytes (`text/markdown`) |
| `GET` | `/s/{id}` | Render the sanitized HTML preview with frontmatter card & Gruvbox theme |

## Configuration

Settings are loaded from environment variables or a `.env` file:

| Variable | Default | Description |
| --- | --- | --- |
| `BASE_URL` | `http://localhost:8000` | Public base URL used to construct `url` and `raw_url` in API responses |
| `SPEC_TTL_SECONDS` | `604800` (7 days) | Time-to-live for uploaded specs before expiration |
| `CLEANUP_INTERVAL_SECONDS` | `3600` (1 hour) | Interval for the background task that purges expired specs |
| `MAX_UPLOAD_BYTES` | `1048576` (1 MiB) | Maximum allowed upload size in bytes |
| `STORAGE_DIR` | `./data/specs` (`/data/specs` in Docker) | Directory where spec files and metadata are stored |

## Development & Testing

Run the full test suite:

```bash
uv run pytest
```

Project specifications live in [`specs/`](specs/) and follow Spec-Driven Development (SDD).
