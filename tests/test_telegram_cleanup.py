"""Tests for automatic Telegram message deletion on periodic and lazy expiration."""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cleanup import purge_expired_specs_with_notifications
from app.config import Settings
from app.main import create_app
from app.storage import SpecStorage
from app.telegram import TelegramNotifier
from tests.conftest import AUTH_HEADER, TEST_AUTH_PASSWORD, TEST_AUTH_USERNAME

SECRET_TOKEN = "888888:CLEANUP-SECRET-TOKEN-ABC"
CHAT_ID = "987654321"


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        base_url="https://chopper.radeox.it",
        storage_dir=str(tmp_path),
        spec_ttl_seconds=3600,
        cleanup_interval_seconds=3600,
        auth_username=TEST_AUTH_USERNAME,
        auth_password=TEST_AUTH_PASSWORD,
        agent_api_key="test-agent-api-key-xyz",
        session_secret="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        telegram_bot_token=SECRET_TOKEN,
        telegram_chat_id=CHAT_ID,
    )


def _expire_spec_on_disk(storage_path: Path, spec_id: str) -> None:
    meta_path = storage_path / f"{spec_id}.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def test_periodic_purge_deletes_telegram_messages_for_expired_specs_only(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-6
    deleted_calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/deleteMessage"):
            deleted_calls.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": True})

    storage = SpecStorage(storage_dir=tmp_path, ttl_seconds=3600)
    expired_with_msg = storage.save_new("expired.md", b"# Expired\n")
    storage.set_telegram_message_id(expired_with_msg.id, 111)
    _expire_spec_on_disk(tmp_path, expired_with_msg.id)

    expired_without_msg = storage.save_new("no-msg.md", b"# No Msg\n")
    _expire_spec_on_disk(tmp_path, expired_without_msg.id)

    active_with_msg = storage.save_new("active.md", b"# Active\n")
    storage.set_telegram_message_id(active_with_msg.id, 222)

    # Corrupted meta file should also be purged safely
    corrupt_id = "11111111-2222-3333-4444-555555555555"
    (tmp_path / f"{corrupt_id}.md").write_text("# Corrupt", encoding="utf-8")
    (tmp_path / f"{corrupt_id}.meta.json").write_text("{not-json", encoding="utf-8")

    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )

    purged = asyncio.run(
        purge_expired_specs_with_notifications(storage, telegram_notifier=notifier)
    )

    assert purged == 3
    assert deleted_calls == [{"chat_id": CHAT_ID, "message_id": 111}]
    assert not (tmp_path / f"{expired_with_msg.id}.md").exists()
    assert not (tmp_path / f"{expired_without_msg.id}.md").exists()
    assert not (tmp_path / f"{corrupt_id}.meta.json").exists()
    assert (tmp_path / f"{active_with_msg.id}.md").is_file()
    assert (tmp_path / f"{active_with_msg.id}.meta.json").is_file()


def test_lifespan_periodic_cleanup_loop_deletes_expired_telegram_message(
    tmp_path: Path,
) -> None:
    # Covers: SPEC-004 AC-6
    deleted_calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/deleteMessage"):
            deleted_calls.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": True})

    storage = SpecStorage(storage_dir=tmp_path, ttl_seconds=3600)
    expired = storage.save_new("startup-expired.md", b"# Startup Expired\n")
    storage.set_telegram_message_id(expired.id, 333)
    _expire_spec_on_disk(tmp_path, expired.id)

    settings = _make_settings(tmp_path)
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert deleted_calls == [{"chat_id": CHAT_ID, "message_id": 333}]
    assert not (tmp_path / f"{expired.id}.md").exists()


@pytest.mark.parametrize("endpoint_kind", ["preview", "raw", "update"])
def test_lazy_expiration_deletes_telegram_message_and_returns_404(
    tmp_path: Path,
    endpoint_kind: str,
) -> None:
    # Covers: SPEC-004 AC-7
    send_calls: list[dict] = []
    delete_calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        payload = json.loads(request.content.decode("utf-8"))
        if url.endswith("/sendMessage"):
            send_calls.append(payload)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 202}})
        if url.endswith("/deleteMessage"):
            delete_calls.append(payload)
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404)

    settings = _make_settings(tmp_path)
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=settings, telegram_client=notifier)

    with TestClient(app) as client:
        client.post(
            "/login",
            data={"username": TEST_AUTH_USERNAME, "password": TEST_AUTH_PASSWORD},
        )
        upload = client.post(
            "/api/specs",
            headers=AUTH_HEADER,
            files={"file": ("lazy.md", b"# Lazy Expire\n", "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]
        assert len(send_calls) == 1
        assert delete_calls == []

        _expire_spec_on_disk(tmp_path, spec_id)

        if endpoint_kind == "preview":
            resp = client.get(f"/s/{spec_id}")
        elif endpoint_kind == "raw":
            resp = client.get(f"/api/specs/{spec_id}/raw", headers=AUTH_HEADER)
        else:
            resp = client.put(
                f"/api/specs/{spec_id}",
                headers=AUTH_HEADER,
                files={"file": ("too-late.md", b"# Too Late\n", "text/markdown")},
            )

    assert resp.status_code == 404
    assert not (tmp_path / f"{spec_id}.md").exists()
    assert not (tmp_path / f"{spec_id}.meta.json").exists()
    assert len(send_calls) == 1
    assert delete_calls == [{"chat_id": CHAT_ID, "message_id": 202}]


@pytest.mark.parametrize("failure_mode", ["timeout", "http_500", "ok_false"])
def test_telegram_delete_failures_during_cleanup_and_lazy_expiration_are_fail_open(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    failure_mode: str,
) -> None:
    # Covers: SPEC-004 AC-8
    def handler(request: httpx.Request) -> httpx.Response:
        if failure_mode == "timeout":
            raise httpx.ReadTimeout(f"Timeout calling {request.url}", request=request)
        if failure_mode == "http_500":
            return httpx.Response(500, text="Server Error")
        return httpx.Response(
            200,
            json={"ok": False, "description": "Bad Request: message to delete not found"},
        )

    storage = SpecStorage(storage_dir=tmp_path, ttl_seconds=3600)
    notifier = TelegramNotifier(
        bot_token=SECRET_TOKEN,
        chat_id=CHAT_ID,
        timeout_seconds=1.0,
        transport=httpx.MockTransport(handler),
    )

    # 1. Periodic cleanup failure is non-fatal
    expired1 = storage.save_new("exp1.md", b"# Exp1\n")
    storage.set_telegram_message_id(expired1.id, 401)
    _expire_spec_on_disk(tmp_path, expired1.id)

    with caplog.at_level(logging.WARNING):
        purged = asyncio.run(
            purge_expired_specs_with_notifications(storage, telegram_notifier=notifier)
        )
    assert purged == 1
    assert not (tmp_path / f"{expired1.id}.md").exists()

    # 2. Lazy expiration failure is non-fatal
    expired2 = storage.save_new("exp2.md", b"# Exp2\n")
    storage.set_telegram_message_id(expired2.id, 402)

    settings = _make_settings(tmp_path)
    app = create_app(settings=settings, telegram_client=notifier)

    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        client.post(
            "/login",
            data={"username": TEST_AUTH_USERNAME, "password": TEST_AUTH_PASSWORD},
        )
        # Expire after startup so periodic sweep doesn't catch it first
        _expire_spec_on_disk(tmp_path, expired2.id)
        resp = client.get(f"/s/{expired2.id}")

    assert resp.status_code == 404
    assert not (tmp_path / f"{expired2.id}.md").exists()
    assert any(rec.levelno == logging.WARNING for rec in caplog.records)
    assert SECRET_TOKEN not in caplog.text
