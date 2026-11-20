"""Tests for GitHub-like mobile HTML preview rendering and XSS sanitization."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import AUTH_HEADER, TEST_AUTH_PASSWORD, TEST_AUTH_USERNAME


def _make_client(tmp_path) -> TestClient:
    settings = Settings(
        base_url="http://100.64.0.10:8000",
        spec_ttl_seconds=3600,
        storage_dir=str(tmp_path / "specs"),
    )
    client = TestClient(create_app(settings))
    client.headers.update(AUTH_HEADER)
    client.post(
        "/login",
        data={"username": TEST_AUTH_USERNAME, "password": TEST_AUTH_PASSWORD},
    )
    return client


def test_preview_renders_gfm_mermaid_alerts_and_mobile_styles(tmp_path):
    """Covers: SPEC-001 AC-3"""
    sample_md = """# Architecture Spec

> [!NOTE]
> Important architectural context.

## Endpoints

| Method | Path |
| --- | --- |
| POST | `/api/specs` |

- [x] Upload works
- [ ] HTTPS later

```python
def hello() -> str:
    return "world"
```

```mermaid
flowchart LR
    Agent --> Chopper --> Mobile
```
"""
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("arch.md", sample_md.encode("utf-8"), "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    assert "text/html" in preview.headers["content-type"].lower()

    html = preview.text
    assert '<meta name="viewport" content="width=device-width, initial-scale=1.0">' in html
    assert "<h1>Architecture Spec</h1>" in html
    assert "<table>" in html
    assert 'type="checkbox"' in html
    assert "language-python" in html
    assert 'class="mermaid"' in html
    assert "mermaid" in html.lower()
    assert "markdown-alert" in html
    assert "prefers-color-scheme" in html
    assert "overflow-x: auto" in html
    assert f"/api/specs/{spec_id}/raw" in html
    assert "arch.md" in html


def test_preview_sanitizes_xss_payloads(tmp_path):
    """Covers: SPEC-001 AC-8"""
    malicious_md = """# Safe Title

<script>alert('xss')</script>

<img src="x" onerror="alert(1)">

[click me](javascript:alert(2))

<iframe src="https://evil.example"></iframe>
"""
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("xss.md", malicious_md.encode("utf-8"), "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    html = preview.text
    assert "<script>alert" not in html
    assert "onerror=" not in html.lower()
    assert "javascript:alert" not in html.lower()
    assert "<iframe" not in html.lower()
    assert "<h1>Safe Title</h1>" in html
