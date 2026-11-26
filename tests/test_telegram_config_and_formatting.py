"""Unit tests for Telegram configuration, dependencies, and message formatting."""

import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _base_settings_kwargs() -> dict:
    return {
        "_env_file": None,
        "auth_username": "admin",
        "auth_password": "secret",
        "agent_api_key": "agent-key",
        "session_secret": "0123456789abcdef0123456789abcdef",
    }


def test_telegram_config_disabled_when_unset() -> None:
    # Covers: SPEC-004 AC-1
    settings = Settings(**_base_settings_kwargs())
    assert settings.telegram_bot_token is None
    assert settings.telegram_chat_id is None
    assert settings.telegram_timeout_seconds == 5.0
    assert settings.telegram_enabled is False


@pytest.mark.parametrize(
    ("token", "chat_id"),
    [
        ("bot-token-only", None),
        (None, "123456789"),
        ("   ", "123456789"),
        ("bot-token", "   "),
        ("", ""),
    ],
)
def test_telegram_config_disabled_when_partial_or_blank(
    token: str | None,
    chat_id: str | None,
) -> None:
    # Covers: SPEC-004 AC-1
    settings = Settings(
        **_base_settings_kwargs(),
        telegram_bot_token=token,
        telegram_chat_id=chat_id,
    )
    assert settings.telegram_enabled is False


def test_telegram_config_enabled_when_both_set_and_stripped() -> None:
    # Covers: SPEC-004 AC-1
    settings = Settings(
        **_base_settings_kwargs(),
        telegram_bot_token="  123:ABC-token  ",
        telegram_chat_id="  -100987654  ",
        telegram_timeout_seconds=3.5,
    )
    assert settings.telegram_enabled is True
    assert settings.telegram_bot_token == "123:ABC-token"
    assert settings.telegram_chat_id == "-100987654"
    assert settings.telegram_timeout_seconds == 3.5


@pytest.mark.parametrize("bad_timeout", [0, 0.0, -1, -5.5])
def test_telegram_timeout_rejects_non_positive(bad_timeout: float) -> None:
    # Covers: SPEC-004 AC-1
    with pytest.raises(ValidationError):
        Settings(**_base_settings_kwargs(), telegram_timeout_seconds=bad_timeout)


def test_env_example_and_pyproject_document_telegram_and_httpx() -> None:
    # Covers: SPEC-004 AC-1
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    for var in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_TIMEOUT_SECONDS"):
        assert var in env_example

    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    runtime_deps: list[str] = pyproject["project"]["dependencies"]
    assert any(dep.lower().startswith("httpx") for dep in runtime_deps)


def test_extract_metadata_frontmatter_id_and_title() -> None:
    # Covers: SPEC-004 AC-2
    from app.telegram import extract_notification_metadata, format_notification_html

    md = (
        "---\n"
        "id: SPEC-004\n"
        'title: "Telegram Notifications"\n'
        "---\n\n"
        "# Different H1 Heading\n"
    )
    spec_code, title = extract_notification_metadata(md, "fallback.md")
    assert spec_code == "SPEC-004"
    assert title == "Telegram Notifications"
    assert format_notification_html(spec_code, title) == (
        "<b>SPEC-004</b> — Telegram Notifications"
    )


def test_extract_metadata_numeric_frontmatter_id_and_h1_ignoring_fenced_code() -> None:
    # Covers: SPEC-004 AC-2
    from app.telegram import extract_notification_metadata, format_notification_html

    md = (
        "---\n"
        "id: 42\n"
        "status: draft\n"
        "---\n\n"
        "```bash\n"
        "# This is a shell comment, not an H1\n"
        "echo hello\n"
        "```\n\n"
        "# Real Spec Heading ##\n\n"
        "Body text.\n"
    )
    spec_code, title = extract_notification_metadata(md, "fallback.md")
    assert spec_code == "42"
    assert title == "Real Spec Heading"
    assert format_notification_html(spec_code, title) == (
        "<b>42</b> — Real Spec Heading"
    )


def test_extract_metadata_fallback_to_filename_without_frontmatter_or_h1() -> None:
    # Covers: SPEC-004 AC-2
    from app.telegram import extract_notification_metadata, format_notification_html

    md = "Just a plain paragraph.\n\n## Second-level heading only\n"
    spec_code, title = extract_notification_metadata(md, "notes.md")
    assert spec_code is None
    assert title == "notes.md"
    assert format_notification_html(spec_code, title) == "<b>notes.md</b>"


def test_format_notification_html_escapes_special_characters() -> None:
    # Covers: SPEC-004 AC-2
    from app.telegram import extract_notification_metadata, format_notification_html

    md = (
        "---\n"
        'id: "SPEC-<4>&1"\n'
        'title: "A < B & C > D"\n'
        "---\n"
    )
    spec_code, title = extract_notification_metadata(md, "a&b.md")
    formatted = format_notification_html(spec_code, title)
    assert formatted == "<b>SPEC-&lt;4&gt;&amp;1</b> — A &lt; B &amp; C &gt; D"
