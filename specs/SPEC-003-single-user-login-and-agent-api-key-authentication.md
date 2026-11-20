---
id: SPEC-003
title: "Single-User Login and Agent API Key Authentication"
status: completed
depends_on:
  - SPEC-001
  - SPEC-002
supersedes: null
refs: []
created_at: 2026-11-20
completed_at: 2026-11-20
test_files:
  - tests/test_auth_api_key.py
  - tests/test_auth_config_and_docs.py
  - tests/test_auth_login_and_sessions.py
  - tests/test_auth_rate_limit.py
---



# SPEC-003: Single-User Login and Agent API Key Authentication

## 1. Context & Motivation (Why)

Chopper was originally built (`SPEC-001`) to run inside a private NetBird mesh network with no application-level authentication. Migrating Chopper to a public VPS exposed to the internet requires locking down all spec endpoints so unauthorized visitors cannot upload, modify, or read specs.

Because Chopper is a lightweight, zero-database, single-user portal used by one human (reading specs on mobile/desktop) and multiple coding agents (uploading/updating specs via HTTP), authentication must be split cleanly into:
1. **Single-user cookie-based login** for browser access (`GET /s/{spec_id}`, `GET /api/specs/{spec_id}/raw`), configured via `.env`.
2. **Shared Bearer API key** for coding agents (`POST /api/specs`, `PUT /api/specs/{spec_id}`, and optionally `GET /api/specs/{spec_id}/raw`), also configured via `.env`.

## 2. Requirements & Behavior (What)

### 2.1 Functional Requirements

- **REQ-1 (Fail-Closed Auth Configuration)**: Extend `Settings` in `app/config.py` (and document all variables in `.env.example`) with mandatory authentication and security settings loaded from environment variables / `.env`:
  - `AUTH_USERNAME`, `AUTH_PASSWORD`, `AGENT_API_KEY`, and `SESSION_SECRET` MUST be required (fail-closed) with strict validation so the application cannot start unconfigured on a public server.
  - `SESSION_TTL_SECONDS`, `COOKIE_SECURE`, `LOGIN_RATE_LIMIT_MAX_ATTEMPTS`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, `TRUST_PROXY_HEADERS`, and `ENABLE_DOCS` MUST have secure defaults suitable for public HTTPS deployment behind a reverse proxy.
- **REQ-2 (Agent API Key Authentication)**:
  - `POST /api/specs` and `PUT /api/specs/{spec_id}` MUST require an `Authorization: Bearer <AGENT_API_KEY>` header.
  - Key verification MUST use constant-time comparison (`hmac.compare_digest`).
  - Missing, malformed, or invalid credentials MUST return HTTP `401 Unauthorized` with JSON `{"detail": "Invalid or missing API key."}` and header `WWW-Authenticate: Bearer`.
- **REQ-3 (Stateless Signed Session Cookie & Login/Logout Flow)**:
  - Sessions MUST use a stateless HMAC-SHA256 signed token stored in an HTTP cookie named `chopper_session`, containing the authenticated username (`sub`) and expiration timestamp (`exp = now_utc + SESSION_TTL_SECONDS`).
  - The cookie MUST be set with `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=SESSION_TTL_SECONDS`, and `Secure` whenever `COOKIE_SECURE=True`.
  - `GET /login` MUST return HTTP `200 OK` (`text/html; charset=utf-8`) rendering a mobile-friendly Gruvbox-themed login page (consistent with `SPEC-002` palette and light/dark theme support) containing a `POST /login` form with `username`, `password`, and hidden `next` inputs. If the caller already holds a valid session cookie and `next` is a safe relative path, redirect (`302 Found`) to `next`; otherwise display an authenticated status card with a `POST /logout` button.
  - `POST /login` MUST accept `application/x-www-form-urlencoded` (`username`, `password`, optional `next`) and compare both `username` and `password` against `AUTH_USERNAME` and `AUTH_PASSWORD` using constant-time comparison (`hmac.compare_digest`):
    - On valid credentials: reset failed login attempts for the client IP, set the `chopper_session` cookie, and return `303 See Other` redirecting to sanitized `next` (if safe and not `/login`), or `/login` otherwise.
    - On invalid credentials: record a failed attempt for the client IP and return HTTP `401 Unauthorized` re-rendering the login page with the generic error `"Invalid username or password."` while preserving `next`.
  - `POST /logout` MUST expire/clear the `chopper_session` cookie and return `303 See Other` redirecting to `/login`.
- **REQ-4 (Protected Web & Raw Endpoints, Public Health Check)**:
  - `GET /s/{spec_id}` MUST require a valid, non-expired `chopper_session` cookie whose `sub` matches `AUTH_USERNAME`. If unauthenticated, it MUST return `302 Found` redirecting to `/login?next=/s/{spec_id}` (properly URL-encoded).
  - `GET /api/specs/{spec_id}/raw` MUST accept **either** a valid `chopper_session` cookie **or** a valid `Authorization: Bearer <AGENT_API_KEY>` header. If neither is valid, it MUST return HTTP `401 Unauthorized` with JSON `{"detail": "Authentication required."}` and `WWW-Authenticate: Bearer`.
  - Authentication checks on all protected routes MUST run **before** checking whether `{spec_id}` exists or is expired (preventing unauthenticated existence probing).
  - `GET /health` MUST remain unauthenticated and return HTTP `200 OK` with `{"status": "ok"}`.
- **REQ-5 (Login Brute-Force Rate Limiting)**:
  - Maintain an in-memory per-IP sliding-window tracker for failed `POST /login` attempts.
  - Client IP MUST be derived from `request.client.host` by default; when `TRUST_PROXY_HEADERS=True`, use the first IP in `X-Forwarded-For` if present, falling back to `request.client.host`.
  - Once an IP accumulates `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` failed attempts within `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, subsequent `POST /login` requests from that IP MUST be rejected immediately with HTTP `429 Too Many Requests`, a `Retry-After` header (integer seconds `>= 1`), and an error message in the rendered login page, without validating credentials.
- **REQ-6 (Preview Topbar Logout Button)**:
  - Add a compact icon-only Logout button inside a `<form method="post" action="/logout">` in `.topbar-meta` of `app/templates/preview.html`, styled with `.icon-btn` matching the existing theme-toggle and raw-Markdown icon buttons, with `aria-label="Log out"` and `title="Log out"`.
- **REQ-7 (Disable Public OpenAPI Docs by Default)**:
  - When `ENABLE_DOCS=False` (default), FastAPI MUST disable `/docs`, `/redoc`, and `/openapi.json` so all three return HTTP `404 Not Found`. When `ENABLE_DOCS=True`, they remain enabled.

### 2.2 Data Models, Schemas & Contracts

#### Environment Configuration (`.env`)
| Variable | Type | Default | Constraints |
|---|---|---|---|
| `AUTH_USERNAME` | `str` | *(required)* | Non-empty after `.strip()` |
| `AUTH_PASSWORD` | `str` | *(required)* | Non-empty |
| `AGENT_API_KEY` | `str` | *(required)* | Non-empty |
| `SESSION_SECRET` | `str` | *(required)* | Minimum length `32` characters |
| `SESSION_TTL_SECONDS` | `int` | `2592000` (30 days) | Must be `> 0` |
| `COOKIE_SECURE` | `bool` | `true` | `true` for HTTPS/VPS, `false` for local HTTP dev |
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | `int` | `5` | Must be `> 0` |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `int` | `60` | Must be `> 0` |
| `TRUST_PROXY_HEADERS` | `bool` | `false` | Set `true` only behind a trusted reverse proxy |
| `ENABLE_DOCS` | `bool` | `false` | Controls `/docs`, `/redoc`, `/openapi.json` |

#### Session Token Format
- Cookie name: `chopper_session`
- Value format: `<payload_b64url>.<signature_b64url>`
  - `payload_b64url`: URL-safe Base64 (no padding or standard urlsafe) encoding of compact UTF-8 JSON `{"sub": "<username>", "exp": <unix_epoch_int>}`.
  - `signature_b64url`: URL-safe Base64 encoding of `HMAC-SHA256(key=SESSION_SECRET.encode("utf-8"), msg=payload_b64url.encode("ascii"))`.

#### Endpoint Auth Matrix
| Endpoint | Accepted Auth | Unauthenticated Behavior |
|---|---|---|
| `GET /health` | None (public) | `200 OK` |
| `GET /login`, `POST /login` | None (public; rate-limited on `POST`) | `200 OK` / `401` / `429` |
| `POST /logout` | None (clears cookie) | `303 See Other` -> `/login` |
| `POST /api/specs` | `Bearer <AGENT_API_KEY>` | `401 Unauthorized` |
| `PUT /api/specs/{spec_id}` | `Bearer <AGENT_API_KEY>` | `401 Unauthorized` |
| `GET /api/specs/{spec_id}/raw` | `chopper_session` cookie OR `Bearer <AGENT_API_KEY>` | `401 Unauthorized` |
| `GET /s/{spec_id}` | `chopper_session` cookie | `302 Found` -> `/login?next=/s/{spec_id}` |

### 2.3 Edge Cases & Error Handling

- **Missing or weak auth config**: Missing `AUTH_USERNAME`, `AUTH_PASSWORD`, `AGENT_API_KEY`, or `SESSION_SECRET`; whitespace-only `AUTH_USERNAME`; `SESSION_SECRET` shorter than 32 characters; or non-positive `SESSION_TTL_SECONDS`, `LOGIN_RATE_LIMIT_MAX_ATTEMPTS`, or `LOGIN_RATE_LIMIT_WINDOW_SECONDS` MUST raise Pydantic `ValidationError`.
- **Tampered, malformed, expired, or rotated session cookie**: Any cookie with invalid base64, invalid JSON, bad HMAC signature, `exp <= now_utc`, or `sub != AUTH_USERNAME` MUST be treated as unauthenticated.
- **Open-redirect prevention on `next`**: Any `next` value that does not start with a single `/` (e.g., `https://evil.com`, `http://evil.com`, `//evil.com`, `/\evil.com`, `javascript:alert(1)`) MUST be discarded and treated as absent.
- **Malformed `Authorization` header**: Headers without the `Bearer ` prefix (e.g., `Basic ...`, raw key without `Bearer`, empty `Bearer `) MUST be rejected with `401 Unauthorized`.
- **Auth before 404**: Unauthenticated requests to `GET /s/nonexistent`, `GET /api/specs/nonexistent/raw`, or `PUT /api/specs/nonexistent` MUST return `302` (for `/s/...`) or `401` (for `/api/...`), never `404`.
- **Rate-limit window expiration**: Once `LOGIN_RATE_LIMIT_WINDOW_SECONDS` have elapsed since earlier failed attempts, those attempts expire from the window and the client IP may attempt login again.

## 3. Non-Goals & Boundaries (What NOT to do)

- **No multi-user database or user registration**: Strictly a single user configured in `.env`; do NOT introduce SQLite, PostgreSQL, Redis, or user management endpoints.
- **No TLS/HTTPS termination inside FastAPI**: HTTPS is terminated by the VPS reverse proxy (e.g., Caddy/Nginx/Traefik).
- **No OAuth, OIDC, or passkeys/WebAuthn**: Standard username/password form login only.
- **No spec listing page (`GET /`)**: Preserves `SPEC-001` non-goal; specs remain accessible only via their UUID URLs.
- **No per-agent key rotation UI or multiple API keys**: Single shared `AGENT_API_KEY` in `.env`.

## 4. Acceptance Criteria

- **AC-1** (covers REQ-1): Given missing `AUTH_USERNAME`, `AUTH_PASSWORD`, `AGENT_API_KEY`, or `SESSION_SECRET`, a `SESSION_SECRET` shorter than 32 characters, or non-positive `SESSION_TTL_SECONDS` / `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` / `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, when `Settings` is instantiated, then a Pydantic `ValidationError` is raised; and `.env.example` documents all new auth/security variables.
- **AC-2** (covers REQ-2): Given a configured `AGENT_API_KEY`, when `POST /api/specs` or `PUT /api/specs/{id}` is called without an `Authorization` header, with a non-`Bearer` header, or with an incorrect token, then the API returns `401 Unauthorized` with `WWW-Authenticate: Bearer` and writes no files to `STORAGE_DIR`; when called with `Authorization: Bearer <AGENT_API_KEY>`, then upload (`201`) and update (`200`) succeed.
- **AC-3** (covers REQ-3): Given valid credentials on `POST /login` (with optional safe `next=/s/<uuid>`), when submitted, then the server returns `303 See Other` to `next` (or `/login` if omitted) and sets `chopper_session` with `HttpOnly`, `SameSite=Lax`, `Max-Age=SESSION_TTL_SECONDS`, and `Secure` matching `COOKIE_SECURE`; when `POST /login` receives invalid credentials, then it returns `401 Unauthorized` with `"Invalid username or password."` and sets no session cookie.
- **AC-4** (covers REQ-3): Given a logged-in browser session, when `POST /logout` is called, then the server clears `chopper_session` and redirects (`303 See Other`) to `/login`, and subsequent requests to `GET /s/{id}` redirect to `/login`.
- **AC-5** (covers REQ-3): Given malicious `next` query/form parameters (`https://evil.com`, `//evil.com`, `/\evil.com`, `javascript:alert(1)`), when `POST /login` succeeds or an authenticated user visits `GET /login?next=...`, then the server ignores the unsafe `next` value and does NOT redirect to an external host.
- **AC-6** (covers REQ-4): Given an unauthenticated request (or a tampered, expired, or wrong-user `chopper_session` cookie) to `GET /s/{id}` (whether `{id}` exists or not), then the server returns `302 Found` with `Location: /login?next=/s/{id}`; given a valid `chopper_session` cookie, `GET /s/{id}` returns `200 OK`.
- **AC-7** (covers REQ-4): Given a stored spec, when `GET /api/specs/{id}/raw` is called without auth, then it returns `401 Unauthorized`; when called with either a valid `chopper_session` cookie OR `Authorization: Bearer <AGENT_API_KEY>`, then it returns `200 OK` with the raw Markdown; and `GET /health` always returns `200 OK` without authentication.
- **AC-8** (covers REQ-5): Given `LOGIN_RATE_LIMIT_MAX_ATTEMPTS=3` and `LOGIN_RATE_LIMIT_WINDOW_SECONDS=60`, when 3 consecutive failed `POST /login` requests are made from the same IP, then the 4th `POST /login` (even with valid credentials) returns `429 Too Many Requests` with a `Retry-After` header; after the window elapses (via controllable clock), a valid login succeeds; and when `TRUST_PROXY_HEADERS=True`, rate limiting keys on the first `X-Forwarded-For` IP.
- **AC-9** (covers REQ-6): Given an authenticated `GET /s/{id}` response, then the HTML topbar contains a `<form method="post" action="/logout">` with an `.icon-btn` logout button having `aria-label="Log out"`, and `GET /login` renders a Gruvbox-themed mobile-friendly page with `<meta name="viewport" content="width=device-width, initial-scale=1.0">`.
- **AC-10** (covers REQ-7): Given `ENABLE_DOCS=False` (default), when `GET /docs`, `GET /redoc`, or `GET /openapi.json` is requested, then all return `404 Not Found`; when `ENABLE_DOCS=True`, `GET /openapi.json` returns `200 OK`.

## 5. Verification & Test Strategy

- **Test Levels**: Unit tests (auth settings validation, HMAC session token signing/verification/expiration, `next` URL sanitization, sliding-window rate limiter with injectable clock) and Integration tests (FastAPI endpoints via `TestClient` for Bearer auth, cookie login/logout, redirects, topbar logout button, OpenAPI docs toggle, and `.env.example` check).
- **Target Test Files**:
  - `tests/test_auth_config_and_docs.py` (covers AC-1, AC-10)
  - `tests/test_auth_api_key.py` (covers AC-2, AC-7)
  - `tests/test_auth_login_and_sessions.py` (covers AC-3, AC-4, AC-5, AC-6, AC-9)
  - `tests/test_auth_rate_limit.py` (covers AC-8)
  - Existing test files from `SPEC-001` / `SPEC-002` (`test_config_and_health.py`, `test_upload_and_raw.py`, `test_preview_rendering.py`, `test_ttl_cleanup.py`, `test_theme_and_frontmatter.py`) will be updated with test auth credentials/headers/cookies during implementation so the full suite passes with mandatory auth enabled.
- **Mocks / Fixtures Needed**: `pytest` `tmp_path` fixture for isolated `STORAGE_DIR`; `fastapi.testclient.TestClient` (with `follow_redirects=False` for redirect assertions); injectable `time` callable for deterministic token expiration and rate-limit window tests (no real `sleep`).
- **Test Runner Command**: `uv run pytest` (or `.venv/bin/pytest`)
