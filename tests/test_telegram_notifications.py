"""Integration and unit tests for TelegramNotifier and inline upload/update notifications."""

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.storage import SpecStorage
from app.telegram import TelegramNotifier
from tests.conftest import AUTH_HEADER

SECRET_TOKEN = "999999:SUPER-SECRET-BOT-TOKEN-XYZ"
CHAT_ID = "123456789"


def _make_settings(
    tmp_path: Path,
    *,
    base_url: str = "https://chopper.radeox.it",
    bot_token: str | None = SECRET_TOKEN,
    chat_id: str | None = CHAT_ID,
) -> Settings:
    return Settings(
        _env_file=None,
        base_url=base_url,
        storage_dir=str(tmp_path),
        auth_username="admin",
        auth_password="test-password-123",
        agent_api_key="test-agent-api-key-xyz",
        session_secret="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        telegram_bot_token=bot_token,
        telegram_chat_id=chat_id,
    )


def test_upload_sends_inline_telegram_notification_and_persists_message_id(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-3
    captured: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((str(request.url), json.loads(request.content.decode("utf-8"))))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 421}})

    settings = _make_settings(tmp_path, base_url="https://chopper.radeox.it")
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    md_content = (
        "---\n"
        "id: SPEC-004\n"
        'title: "Telegram Test"\n'
        "---\n\n"
        "# Ignored H1\n"
    )

    with TestClient(app) as client:
        resp = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("SPEC-004-telegram.md", md_content.encode("utf-8"), "text/markdown")},
        )

    assert resp.status_code == 201
    body = resp.json()
    spec_id = body["id"]
    assert "telegram_message_id" not in body

    assert len(captured) == 1
    url, payload = captured[0]
    assert url == f"https://api.telegram.org/bot{SECRET_TOKEN}/sendMessage"
    assert payload["chat_id"] == CHAT_ID
    assert payload["parse_mode"] == "HTML"
    assert payload["text"] == "<b>SPEC-004</b> — Telegram Test"
    assert payload["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "Open Spec", "url": f"https://chopper.radeox.it/s/{spec_id}"}]
        ]
    }

    meta_raw = json.loads((tmp_path / f"{spec_id}.meta.json").read_text(encoding="utf-8"))
    assert meta_raw["telegram_message_id"] == 421


def test_upload_localhost_base_url_omits_inline_keyboard_and_appends_url(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-4
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    settings = _make_settings(tmp_path, base_url="http://localhost:8000")
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with TestClient(app) as client:
        resp = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("local.md", b"# Local Spec\n", "text/markdown")},
        )

    assert resp.status_code == 201
    spec_id = resp.json()["id"]
    assert len(captured) == 1
    payload = captured[0]
    assert "reply_markup" not in payload
    assert f"http://localhost:8000/s/{spec_id}" in payload["text"]


def test_upload_when_telegram_disabled_makes_no_calls_and_stores_none(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-4
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    settings = _make_settings(tmp_path, bot_token=None, chat_id=None)
    notifier = TelegramNotifier(
        bot_token=None,
        chat_id=None,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with TestClient(app) as client:
        resp = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("disabled.md", b"# No Telegram\n", "text/markdown")},
        )

    assert resp.status_code == 201
    spec_id = resp.json()["id"]
    assert calls == []
    meta_raw = json.loads((tmp_path / f"{spec_id}.meta.json").read_text(encoding="utf-8"))
    assert meta_raw["telegram_message_id"] is None


def test_update_replaces_previous_telegram_message_and_legacy_meta_loads(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-5
    captured: list[tuple[str, dict]] = []
    next_id = iter([101, 202])

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        payload = json.loads(request.content.decode("utf-8"))
        captured.append((url, payload))
        if url.endswith("/sendMessage"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": next(next_id)}})
        return httpx.Response(200, json={"ok": True, "result": True})

    settings = _make_settings(tmp_path, base_url="https://chopper.radeox.it")
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with TestClient(app) as client:
        create_resp = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("v1.md", b"# Version 1\n", "text/markdown")},
        )
        assert create_resp.status_code == 201
        spec_id = create_resp.json()["id"]

        update_resp = client.put(
            f"/api/specs/{spec_id}",
            headers=AUTH_HEADER,
            files={
                "file": (
                    "v2.md",
                    b"---\nid: SPEC-009\ntitle: Updated Title\n---\n",
                    "text/markdown",
                )
            },
        )
        assert update_resp.status_code == 200
        assert "telegram_message_id" not in update_resp.json()

    assert len(captured) == 3
    assert captured[0][0].endswith("/sendMessage")
    assert captured[1][0].endswith("/deleteMessage")
    assert captured[1][1] == {"chat_id": CHAT_ID, "message_id": 101}
    assert captured[2][0].endswith("/sendMessage")
    assert captured[2][1]["text"] == "<b>SPEC-009</b> — Updated Title"

    meta_raw = json.loads((tmp_path / f"{spec_id}.meta.json").read_text(encoding="utf-8"))
    assert meta_raw["telegram_message_id"] == 202

    # Legacy .meta.json without telegram_message_id loads cleanly
    legacy_id = "550e8400-e29b-41d4-a716-446655440000"
    now = datetime.now(timezone.utc)
    (tmp_path / f"{legacy_id}.md").write_text("# Legacy", encoding="utf-8")
    (tmp_path / f"{legacy_id}.meta.json").write_text(
        json.dumps(
            {
                "id": legacy_id,
                "filename": "legacy.md",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
                "expires_at": (now + timedelta(days=1)).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    storage = SpecStorage(storage_dir=tmp_path, ttl_seconds=3600)
    loaded = storage.get_spec(legacy_id)
    assert loaded is not None
    assert loaded[0].telegram_message_id is None


@pytest.mark.parametrize("failure_mode", ["timeout", "http_500", "ok_false"])
def test_telegram_errors_on_upload_and_update_are_fail_open_and_redact_token(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    failure_mode: str,
) -> None:
    # Covers: SPEC-004 AC-8
    def handler(request: httpx.Request) -> httpx.Response:
        if failure_mode == "timeout":
            raise httpx.ReadTimeout(f"Timed out calling {request.url}", request=request)
        if failure_mode == "http_500":
            return httpx.Response(500, text="Internal Server Error")
        return httpx.Response(200, json={"ok": False, "description": "Bad Request: chat not found"})

    settings = _make_settings(tmp_path, base_url="https://chopper.radeox.it")
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=1.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        create_resp = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("resilient.md", b"# Resilient\n", "text/markdown")},
        )
        assert create_resp.status_code == 201
        spec_id = create_resp.json()["id"]

        meta_raw = json.loads((tmp_path / f"{spec_id}.meta.json").read_text(encoding="utf-8"))
        assert meta_raw["telegram_message_id"] is None

        # Pre-seed a message_id to also exercise deleteMessage failure on PUT
        meta_raw["telegram_message_id"] = 555
        (tmp_path / f"{spec_id}.meta.json").write_text(json.dumps(meta_raw), encoding="utf-8")

        update_resp = client.put(
            f"/api/specs/{spec_id}",
            headers=AUTH_HEADER,
            files={"file": ("resilient2.md", b"# Resilient v2\n", "text/markdown")},
        )
        assert update_resp.status_code == 200

    assert any(rec.levelno == logging.WARNING for rec in caplog.records)
    assert SECRET_TOKEN not in caplog.text
