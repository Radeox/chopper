"""Tests for spec upload, in-place update, raw retrieval, and input validation."""

import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import AUTH_HEADER, TEST_AUTH_PASSWORD, TEST_AUTH_USERNAME


def _make_client(tmp_path, **overrides) -> tuple[TestClient, Settings]:
    storage_dir = tmp_path / "specs"
    params = {
        "base_url": "http://100.64.0.10:8000",
        "spec_ttl_seconds": 3600,
        "max_upload_bytes": 1024,
        "storage_dir": str(storage_dir),
    }
    params.update(overrides)
    settings = Settings(**params)
    app = create_app(settings)
    client = TestClient(app)
    client.headers.update(AUTH_HEADER)
    return client, settings


def test_upload_markdown_spec_creates_files_and_returns_metadata(tmp_path):
    """Covers: SPEC-001 AC-1"""
    client, settings = _make_client(tmp_path)
    markdown = "# Spec Title\n\nHello from SDD!\n"

    with client:
        response = client.post(
            "/api/specs",
            files={"file": ("SPEC-001.md", markdown.encode("utf-8"), "text/markdown")},
        )

    assert response.status_code == 201
    data = response.json()

    parsed_uuid = uuid.UUID(data["id"])
    assert parsed_uuid.version == 4
    assert data["filename"] == "SPEC-001.md"
    assert data["url"] == f"http://100.64.0.10:8000/s/{data['id']}"
    assert data["raw_url"] == f"http://100.64.0.10:8000/api/specs/{data['id']}/raw"

    created_at = datetime.fromisoformat(data["created_at"])
    updated_at = datetime.fromisoformat(data["updated_at"])
    expires_at = datetime.fromisoformat(data["expires_at"])
    assert updated_at == created_at
    assert expires_at == created_at + timedelta(seconds=settings.spec_ttl_seconds)

    md_path = settings.storage_path / f"{data['id']}.md"
    meta_path = settings.storage_path / f"{data['id']}.meta.json"
    assert md_path.is_file()
    assert meta_path.is_file()
    assert md_path.read_text(encoding="utf-8") == markdown


def test_update_existing_spec_in_place(tmp_path):
    """Covers: SPEC-001 AC-2"""
    client, settings = _make_client(tmp_path)

    with client:
        create_resp = client.post(
            "/api/specs",
            files={"file": ("draft.md", b"# Version 1\n", "text/markdown")},
        )
        assert create_resp.status_code == 201
        spec_id = create_resp.json()["id"]

        # Deterministically backdate updated_at/expires_at (still non-expired)
        meta_path = settings.storage_path / f"{spec_id}.meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        earlier = datetime.now(timezone.utc) - timedelta(seconds=60)
        meta["updated_at"] = earlier.isoformat()
        meta["expires_at"] = (earlier + timedelta(seconds=settings.spec_ttl_seconds)).isoformat()
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

        update_resp = client.put(
            f"/api/specs/{spec_id}",
            files={"file": ("revised.md", b"# Version 2\nUpdated body.\n", "text/markdown")},
        )
        assert update_resp.status_code == 200
        updated = update_resp.json()
        assert updated["id"] == spec_id
        assert updated["filename"] == "revised.md"
        assert datetime.fromisoformat(updated["updated_at"]) > earlier
        assert datetime.fromisoformat(updated["expires_at"]) > datetime.fromisoformat(
            meta["expires_at"]
        )

        raw_resp = client.get(f"/api/specs/{spec_id}/raw")
        assert raw_resp.status_code == 200
        assert raw_resp.text == "# Version 2\nUpdated body.\n"


def test_get_raw_markdown_returns_exact_bytes(tmp_path):
    """Covers: SPEC-001 AC-4"""
    client, _ = _make_client(tmp_path)
    original = "# Raw Check\n\n- Item 1\n- Item 2 — café 🚀\n"

    with client:
        create_resp = client.post(
            "/api/specs",
            files={"file": ("raw.md", original.encode("utf-8"), "text/markdown")},
        )
        spec_id = create_resp.json()["id"]

        raw_resp = client.get(f"/api/specs/{spec_id}/raw")

    assert raw_resp.status_code == 200
    assert raw_resp.headers["content-type"].lower() == "text/markdown; charset=utf-8"
    assert raw_resp.content == original.encode("utf-8")


def test_upload_rejects_empty_oversized_and_non_utf8_files(tmp_path):
    """Covers: SPEC-001 AC-6"""
    client, settings = _make_client(tmp_path, max_upload_bytes=64)

    with client:
        empty_resp = client.post(
            "/api/specs",
            files={"file": ("empty.md", b"", "text/markdown")},
        )
        oversized_resp = client.post(
            "/api/specs",
            files={"file": ("big.md", b"a" * 65, "text/markdown")},
        )
        binary_resp = client.post(
            "/api/specs",
            files={"file": ("bin.md", b"\xff\xfe\x00\x80", "application/octet-stream")},
        )

    assert empty_resp.status_code == 400
    assert oversized_resp.status_code == 413
    assert binary_resp.status_code == 400
    assert list(settings.storage_path.iterdir()) == []


def test_nonexistent_and_malformed_spec_ids_return_404(tmp_path):
    """Covers: SPEC-001 AC-7"""
    client, _ = _make_client(tmp_path)
    missing_uuid = str(uuid.uuid4())
    invalid_ids = [missing_uuid, "not-a-valid-uuid", "..%2F..%2Fetc%2Fpasswd"]

    with client:
        client.post(
            "/login",
            data={"username": TEST_AUTH_USERNAME, "password": TEST_AUTH_PASSWORD},
        )
        for bad_id in invalid_ids:
            assert client.get(f"/api/specs/{bad_id}/raw").status_code == 404
            assert (
                client.put(
                    f"/api/specs/{bad_id}",
                    files={"file": ("x.md", b"# hi", "text/markdown")},
                ).status_code
                == 404
            )
            assert client.get(f"/s/{bad_id}").status_code == 404
