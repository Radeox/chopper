"""Tests for single-user login/logout, signed session cookies, route protection, and topbar logout."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import quote, unquote

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SESSION_SECRET = "0123456789abcdef0123456789abcdef"
AGENT_KEY = "test-agent-key-sessions"


def _make_app(tmp_path, **overrides):
    params = {
        "base_url": "https://chopper.example.com",
        "storage_dir": str(tmp_path / "specs"),
        "auth_username": "admin",
        "auth_password": "correct-password",
        "agent_api_key": AGENT_KEY,
        "session_secret": SESSION_SECRET,
        "session_ttl_seconds": 3600,
        "cookie_secure": False,
    }
    params.update(overrides)
    settings = Settings(_env_file=None, **params)
    return create_app(settings), settings


def _forge_token(sub: str, exp: int, secret: str = SESSION_SECRET) -> str:
    payload = json.dumps({"sub": sub, "exp": exp}, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{payload_b64}.{sig_b64}"


def _upload_sample(client: TestClient, body: bytes = b"# Hello\n") -> str:
    resp = client.post(
        "/api/specs",
        headers={"Authorization": f"Bearer {AGENT_KEY}"},
        files={"file": ("sample.md", body, "text/markdown")},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_login_success_sets_cookie_flags_and_redirects_to_next(tmp_path):
    """Covers: SPEC-003 AC-3"""
    app, _ = _make_app(tmp_path, cookie_secure=True, session_ttl_seconds=2592000)
    target = f"/s/{uuid.uuid4()}"

    with TestClient(app, follow_redirects=False) as client:
        resp = client.post(
            "/login",
            data={"username": "admin", "password": "correct-password", "next": target},
        )

    assert resp.status_code == 303
    assert resp.headers["location"] == target

    set_cookie = resp.headers.get("set-cookie", "")
    assert "chopper_session=" in set_cookie
    lower = set_cookie.lower()
    assert "httponly" in lower
    assert "samesite=lax" in lower
    assert "max-age=2592000" in lower
    assert "secure" in lower


def test_login_without_next_redirects_to_login_and_shows_signed_in_state(tmp_path):
    """Covers: SPEC-003 AC-3"""
    app, _ = _make_app(tmp_path, cookie_secure=False)

    with TestClient(app, follow_redirects=False) as client:
        resp = client.post(
            "/login",
            data={"username": "admin", "password": "correct-password"},
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == "/login"
        set_cookie = resp.headers.get("set-cookie", "").lower()
        assert "secure" not in set_cookie

        logged_in_page = client.get("/login")
        assert logged_in_page.status_code == 200
        assert 'action="/logout"' in logged_in_page.text


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("admin", "wrong-password"),
        ("wrong-user", "correct-password"),
        ("", ""),
    ],
)
def test_login_invalid_credentials_returns_401_and_no_cookie(tmp_path, username, password):
    """Covers: SPEC-003 AC-3"""
    app, _ = _make_app(tmp_path)

    with TestClient(app, follow_redirects=False) as client:
        resp = client.post(
            "/login",
            data={"username": username, "password": password, "next": "/s/abc"},
        )

    assert resp.status_code == 401
    assert "Invalid username or password." in resp.text
    assert "/s/abc" in resp.text
    assert "chopper_session=" not in resp.headers.get("set-cookie", "")


def test_logout_clears_cookie_and_revokes_access(tmp_path):
    """Covers: SPEC-003 AC-4"""
    app, _ = _make_app(tmp_path)

    with TestClient(app, follow_redirects=False) as client:
        spec_id = _upload_sample(client)

        login_resp = client.post(
            "/login",
            data={"username": "admin", "password": "correct-password"},
        )
        assert login_resp.status_code == 303
        assert client.get(f"/s/{spec_id}").status_code == 200

        logout_resp = client.post("/logout")
        assert logout_resp.status_code == 303
        assert logout_resp.headers["location"] == "/login"

        after_logout = client.get(f"/s/{spec_id}")
        assert after_logout.status_code == 302
        assert after_logout.headers["location"].startswith("/login?next=")


@pytest.mark.parametrize(
    "malicious_next",
    [
        "https://evil.com/phish",
        "http://evil.com/phish",
        "//evil.com/phish",
        "/\\evil.com/phish",
        "javascript:alert(1)",
    ],
)
def test_open_redirect_prevention_on_next_parameter(tmp_path, malicious_next):
    """Covers: SPEC-003 AC-5"""
    app, _ = _make_app(tmp_path)

    with TestClient(app, follow_redirects=False) as client:
        login_resp = client.post(
            "/login",
            data={
                "username": "admin",
                "password": "correct-password",
                "next": malicious_next,
            },
        )
        assert login_resp.status_code == 303
        assert login_resp.headers["location"] == "/login"
        assert "evil.com" not in login_resp.headers["location"]

        # Already authenticated GET /login?next=<malicious> must also not redirect externally
        get_resp = client.get("/login", params={"next": malicious_next})
        assert get_resp.status_code == 200
        assert "location" not in get_resp.headers


def test_preview_route_requires_valid_session_and_rejects_bad_cookies(tmp_path):
    """Covers: SPEC-003 AC-6"""
    app, _ = _make_app(tmp_path)

    with TestClient(app, follow_redirects=False) as client:
        spec_id = _upload_sample(client)
        nonexistent_id = str(uuid.uuid4())

        # Unauthenticated request to existing AND nonexistent spec redirects to /login?next=...
        for target_id in (spec_id, nonexistent_id):
            resp = client.get(f"/s/{target_id}")
            assert resp.status_code == 302
            expected_path = f"/s/{target_id}"
            loc = resp.headers["location"]
            assert loc == f"/login?next={quote(expected_path, safe='/')}" or unquote(loc) == f"/login?next={expected_path}"

        # Tampered, malformed, expired, and wrong-user cookies all redirect
        bad_tokens = [
            "not-a-valid-token",
            "abc.def.ghi",
            _forge_token("admin", int(time.time()) + 3600, secret="wrong-secret-" + "x" * 32),
            _forge_token("admin", int(time.time()) - 10),
            _forge_token("other-user", int(time.time()) + 3600),
        ]
        for token in bad_tokens:
            client.cookies.set("chopper_session", token)
            resp = client.get(f"/s/{spec_id}")
            assert resp.status_code == 302, f"Expected 302 for bad token {token!r}"

        # Valid session cookie succeeds
        client.cookies.clear()
        client.post("/login", data={"username": "admin", "password": "correct-password"})
        ok_resp = client.get(f"/s/{spec_id}")
        assert ok_resp.status_code == 200
        assert "<h1>Hello</h1>" in ok_resp.text


def test_raw_endpoint_accepts_cookie_or_bearer_and_health_stays_public(tmp_path):
    """Covers: SPEC-003 AC-7"""
    app, _ = _make_app(tmp_path)
    sample_md = b"# Raw Auth Test\n"

    with TestClient(app, follow_redirects=False) as client:
        # /health is always public
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        spec_id = _upload_sample(client, body=sample_md)

        # Unauthenticated raw access -> 401 (both existing and nonexistent)
        unauth_existing = client.get(f"/api/specs/{spec_id}/raw")
        assert unauth_existing.status_code == 401
        assert unauth_existing.headers.get("www-authenticate") == "Bearer"

        unauth_missing = client.get(f"/api/specs/{uuid.uuid4()}/raw")
        assert unauth_missing.status_code == 401

        # Bearer API key succeeds
        bearer_resp = client.get(
            f"/api/specs/{spec_id}/raw",
            headers={"Authorization": f"Bearer {AGENT_KEY}"},
        )
        assert bearer_resp.status_code == 200
        assert bearer_resp.content == sample_md

        # Session cookie succeeds
        client.post("/login", data={"username": "admin", "password": "correct-password"})
        cookie_resp = client.get(f"/api/specs/{spec_id}/raw")
        assert cookie_resp.status_code == 200
        assert cookie_resp.content == sample_md


def test_login_page_gruvbox_mobile_ui_and_preview_topbar_logout_button(tmp_path):
    """Covers: SPEC-003 AC-9"""
    app, _ = _make_app(tmp_path)

    with TestClient(app, follow_redirects=False) as client:
        login_page = client.get("/login")
        assert login_page.status_code == 200
        login_html = login_page.text
        assert '<meta name="viewport" content="width=device-width, initial-scale=1.0">' in login_html
        assert "#282828" in login_html.lower()
        assert "#fbf1c7" in login_html.lower()
        assert 'name="username"' in login_html
        assert 'name="password"' in login_html

        spec_id = _upload_sample(client)
        client.post("/login", data={"username": "admin", "password": "correct-password"})
        preview = client.get(f"/s/{spec_id}")
        assert preview.status_code == 200
        preview_html = preview.text
        assert 'action="/logout"' in preview_html
        assert 'method="post"' in preview_html.lower()
        assert 'aria-label="Log out"' in preview_html
        assert 'title="Log out"' in preview_html
        assert 'class="icon-btn"' in preview_html
