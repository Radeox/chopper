"""Tests for fail-closed auth configuration, .env.example documentation, and OpenAPI docs toggle."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent

VALID_AUTH_KWARGS = {
    "auth_username": "admin",
    "auth_password": "secret-password",
    "agent_api_key": "agent-key-123",
    "session_secret": "a" * 32,
}


def _clear_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "AUTH_USERNAME",
        "AUTH_PASSWORD",
        "AGENT_API_KEY",
        "SESSION_SECRET",
        "SESSION_TTL_SECONDS",
        "COOKIE_SECURE",
        "LOGIN_RATE_LIMIT_MAX_ATTEMPTS",
        "LOGIN_RATE_LIMIT_WINDOW_SECONDS",
        "TRUST_PROXY_HEADERS",
        "ENABLE_DOCS",
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.mark.parametrize(
    "missing_field",
    ["auth_username", "auth_password", "agent_api_key", "session_secret"],
)
def test_settings_require_mandatory_auth_fields(monkeypatch, missing_field):
    """Covers: SPEC-003 AC-1"""
    _clear_auth_env(monkeypatch)
    kwargs = dict(VALID_AUTH_KWARGS)
    kwargs.pop(missing_field)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **kwargs)


@pytest.mark.parametrize(
    "override",
    [
        {"auth_username": ""},
        {"auth_username": "   "},
        {"auth_password": ""},
        {"agent_api_key": ""},
        {"session_secret": "short-secret-under-32-chars"},
        {"session_ttl_seconds": 0},
        {"session_ttl_seconds": -1},
        {"login_rate_limit_max_attempts": 0},
        {"login_rate_limit_max_attempts": -5},
        {"login_rate_limit_window_seconds": 0},
        {"login_rate_limit_window_seconds": -10},
    ],
)
def test_settings_reject_invalid_auth_and_security_values(monkeypatch, override):
    """Covers: SPEC-003 AC-1"""
    _clear_auth_env(monkeypatch)
    kwargs = {**VALID_AUTH_KWARGS, **override}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **kwargs)


def test_settings_auth_defaults(monkeypatch):
    """Covers: SPEC-003 AC-1"""
    _clear_auth_env(monkeypatch)
    settings = Settings(_env_file=None, **VALID_AUTH_KWARGS)
    assert settings.session_ttl_seconds == 2592000
    assert settings.cookie_secure is True
    assert settings.login_rate_limit_max_attempts == 5
    assert settings.login_rate_limit_window_seconds == 60
    assert settings.trust_proxy_headers is False
    assert settings.enable_docs is False


def test_env_example_documents_all_auth_variables():
    """Covers: SPEC-003 AC-1"""
    env_example = REPO_ROOT / ".env.example"
    content = env_example.read_text(encoding="utf-8")
    for var in (
        "AUTH_USERNAME",
        "AUTH_PASSWORD",
        "AGENT_API_KEY",
        "SESSION_SECRET",
        "SESSION_TTL_SECONDS",
        "COOKIE_SECURE",
        "LOGIN_RATE_LIMIT_MAX_ATTEMPTS",
        "LOGIN_RATE_LIMIT_WINDOW_SECONDS",
        "TRUST_PROXY_HEADERS",
        "ENABLE_DOCS",
    ):
        assert f"{var}=" in content, f"Missing {var} in .env.example"


def test_openapi_docs_disabled_by_default_and_configurable(tmp_path):
    """Covers: SPEC-003 AC-10"""
    default_settings = Settings(
        _env_file=None,
        storage_dir=str(tmp_path / "specs_default"),
        **VALID_AUTH_KWARGS,
    )
    with TestClient(create_app(default_settings)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404

    enabled_settings = Settings(
        _env_file=None,
        storage_dir=str(tmp_path / "specs_enabled"),
        enable_docs=True,
        **VALID_AUTH_KWARGS,
    )
    with TestClient(create_app(enabled_settings)) as client:
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200
