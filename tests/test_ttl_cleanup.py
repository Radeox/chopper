"""Tests for TTL-based lazy expiration and periodic background cleanup."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.cleanup import purge_expired_specs
from app.config import Settings
from app.main import create_app
from tests.conftest import AUTH_HEADER, TEST_AUTH_PASSWORD, TEST_AUTH_USERNAME


def _expire_spec_on_disk(storage_path, spec_id: str) -> None:
    meta_path = storage_path / f"{spec_id}.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    past = datetime.now(timezone.utc) - timedelta(seconds=10)
    meta["expires_at"] = past.isoformat()
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


@pytest.mark.parametrize("endpoint_kind", ["preview", "raw", "update"])
def test_expired_spec_returns_404_and_deletes_files_on_access(tmp_path, endpoint_kind):
    """Covers: SPEC-001 AC-5"""
    settings = Settings(
        storage_dir=str(tmp_path / "specs"),
        spec_ttl_seconds=3600,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        client.headers.update(AUTH_HEADER)
        client.post(
            "/login",
            data={"username": TEST_AUTH_USERNAME, "password": TEST_AUTH_PASSWORD},
        )
        upload = client.post(
            "/api/specs",
            files={"file": ("expiring.md", b"# Bye soon\n", "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        _expire_spec_on_disk(settings.storage_path, spec_id)

        if endpoint_kind == "preview":
            resp = client.get(f"/s/{spec_id}")
        elif endpoint_kind == "raw":
            resp = client.get(f"/api/specs/{spec_id}/raw")
        else:
            resp = client.put(
                f"/api/specs/{spec_id}",
                files={"file": ("new.md", b"# Too late\n", "text/markdown")},
            )

    assert resp.status_code == 404
    assert not (settings.storage_path / f"{spec_id}.md").exists()
    assert not (settings.storage_path / f"{spec_id}.meta.json").exists()


def test_cleanup_sweep_removes_expired_and_keeps_active_specs(tmp_path):
    """Covers: SPEC-001 AC-9"""
    settings = Settings(
        storage_dir=str(tmp_path / "specs"),
        spec_ttl_seconds=3600,
        cleanup_interval_seconds=3600,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        client.headers.update(AUTH_HEADER)
        assert app.state.cleanup_task is not None
        assert not app.state.cleanup_task.done()

        r1 = client.post("/api/specs", files={"file": ("old.md", b"# Old\n", "text/markdown")})
        r2 = client.post("/api/specs", files={"file": ("fresh.md", b"# Fresh\n", "text/markdown")})
        old_id = r1.json()["id"]
        fresh_id = r2.json()["id"]

        _expire_spec_on_disk(settings.storage_path, old_id)

        purged_count = purge_expired_specs(app.state.storage)
        assert purged_count == 1
        assert not (settings.storage_path / f"{old_id}.md").exists()
        assert not (settings.storage_path / f"{old_id}.meta.json").exists()
        assert (settings.storage_path / f"{fresh_id}.md").is_file()
        assert (settings.storage_path / f"{fresh_id}.meta.json").is_file()
