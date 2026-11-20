"""Tests for configuration validation and health check endpoint."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app


def test_health_endpoint_returns_ok(tmp_path):
    """Covers: SPEC-001 AC-10"""
    settings = Settings(storage_dir=str(tmp_path / "specs"))
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_settings_defaults_and_base_url_normalization():
    """Covers: SPEC-001 AC-10"""
    settings = Settings(base_url="http://100.64.0.1:8000/")
    assert settings.base_url == "http://100.64.0.1:8000"
    assert settings.spec_ttl_seconds == 604800
    assert settings.cleanup_interval_seconds == 3600
    assert settings.max_upload_bytes == 1048576


@pytest.mark.parametrize(
    "kwargs",
    [
        {"spec_ttl_seconds": 0},
        {"spec_ttl_seconds": -10},
        {"cleanup_interval_seconds": 0},
        {"cleanup_interval_seconds": -1},
        {"max_upload_bytes": 0},
        {"max_upload_bytes": -100},
    ],
)
def test_settings_rejects_non_positive_numeric_config(kwargs):
    """Covers: SPEC-001 AC-11"""
    with pytest.raises(ValidationError):
        Settings(**kwargs)
