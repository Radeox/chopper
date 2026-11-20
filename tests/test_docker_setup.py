"""Tests for Docker, Docker Compose, and .env.example local development setup."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_dockerfile_exists_and_runs_uvicorn():
    """Covers: SPEC-001 AC-12"""
    dockerfile = REPO_ROOT / "Dockerfile"
    assert dockerfile.is_file()
    content = dockerfile.read_text(encoding="utf-8")
    assert "EXPOSE 8000" in content
    assert "uvicorn" in content
    assert "app.main:app" in content


def test_docker_compose_defines_service_port_volume_and_env():
    """Covers: SPEC-001 AC-12"""
    compose_path = REPO_ROOT / "docker-compose.yml"
    assert compose_path.is_file()
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert "services" in compose and len(compose["services"]) >= 1

    service = next(iter(compose["services"].values()))
    ports = [str(p) for p in service.get("ports", [])]
    assert any("8000" in p for p in ports)

    volumes = service.get("volumes", [])
    assert len(volumes) >= 1

    env_file = service.get("env_file")
    assert env_file is not None


def test_env_example_documents_all_required_variables():
    """Covers: SPEC-001 AC-12"""
    env_example = REPO_ROOT / ".env.example"
    assert env_example.is_file()
    content = env_example.read_text(encoding="utf-8")
    for var in (
        "BASE_URL",
        "SPEC_TTL_SECONDS",
        "CLEANUP_INTERVAL_SECONDS",
        "MAX_UPLOAD_BYTES",
        "STORAGE_DIR",
    ):
        assert f"{var}=" in content
