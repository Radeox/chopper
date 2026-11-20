"""Tests for Agent Bearer API key authentication on spec upload and update endpoints."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path) -> tuple[TestClient, Settings]:
    settings = Settings(
        _env_file=None,
        base_url="https://chopper.example.com",
        storage_dir=str(tmp_path / "specs"),
        auth_username="admin",
        auth_password="secret-password",
        agent_api_key="correct-agent-key",
        session_secret="a" * 32,
        cookie_secure=False,
    )
    return TestClient(create_app(settings)), settings


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic YWRtaW46c2VjcmV0"},
        {"Authorization": "correct-agent-key"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer wrong-agent-key"},
    ],
)
def test_upload_rejects_missing_malformed_or_invalid_api_key(tmp_path, headers):
    """Covers: SPEC-003 AC-2"""
    client, settings = _make_client(tmp_path)
    with client:
        resp = client.post(
            "/api/specs",
            headers=headers,
            files={"file": ("SPEC-003.md", b"# Secret\n", "text/markdown")},
        )

    assert resp.status_code == 401
    assert resp.headers.get("www-authenticate") == "Bearer"
    assert resp.json() == {"detail": "Invalid or missing API key."}
    assert list(settings.storage_path.iterdir()) == []


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic YWRtaW46c2VjcmV0"},
        {"Authorization": "Bearer wrong-agent-key"},
    ],
)
def test_update_rejects_unauthorized_before_existence_check(tmp_path, headers):
    """Covers: SPEC-003 AC-2"""
    client, _ = _make_client(tmp_path)
    nonexistent_id = str(uuid.uuid4())
    with client:
        # Must return 401 even for a nonexistent spec_id (no existence probing)
        resp = client.put(
            f"/api/specs/{nonexistent_id}",
            headers=headers,
            files={"file": ("SPEC-003.md", b"# Updated\n", "text/markdown")},
        )

    assert resp.status_code == 401
    assert resp.headers.get("www-authenticate") == "Bearer"


def test_upload_and_update_succeed_with_valid_bearer_api_key(tmp_path):
    """Covers: SPEC-003 AC-2"""
    client, _ = _make_client(tmp_path)
    valid_headers = {"Authorization": "Bearer correct-agent-key"}

    with client:
        create_resp = client.post(
            "/api/specs",
            headers=valid_headers,
            files={"file": ("v1.md", b"# Version 1\n", "text/markdown")},
        )
        assert create_resp.status_code == 201
        spec_id = create_resp.json()["id"]

        update_resp = client.put(
            f"/api/specs/{spec_id}",
            headers=valid_headers,
            files={"file": ("v2.md", b"# Version 2\n", "text/markdown")},
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["filename"] == "v2.md"
