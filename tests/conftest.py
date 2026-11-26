"""Shared pytest fixtures providing default test auth environment variables."""

import pytest

TEST_AUTH_USERNAME = "admin"
TEST_AUTH_PASSWORD = "test-password-123"
TEST_AGENT_API_KEY = "test-agent-api-key-xyz"
TEST_SESSION_SECRET = "0123456789abcdef0123456789abcdef"

AUTH_HEADER = {"Authorization": f"Bearer {TEST_AGENT_API_KEY}"}


@pytest.fixture(autouse=True)
def default_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide valid auth env defaults so legacy tests run isolated from local .env."""
    monkeypatch.setenv("AUTH_USERNAME", TEST_AUTH_USERNAME)
    monkeypatch.setenv("AUTH_PASSWORD", TEST_AUTH_PASSWORD)
    monkeypatch.setenv("AGENT_API_KEY", TEST_AGENT_API_KEY)
    monkeypatch.setenv("SESSION_SECRET", TEST_SESSION_SECRET)
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_TIMEOUT_SECONDS", raising=False)
