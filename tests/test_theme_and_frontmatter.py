"""Tests for Gruvbox Dark/Light theme switcher, compact mobile topbar, and YAML frontmatter rendering."""

import re
import tomllib
from pathlib import Path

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


def test_preview_includes_gruvbox_palettes_and_theme_switcher(tmp_path):
    """Covers: SPEC-002 AC-1"""
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("theme.md", b"# Hello Gruvbox\n", "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    html = preview.text
    html_lower = html.lower()

    # Gruvbox Dark tokens
    for token in (
        "#282828",
        "#32302f",
        "#504945",
        "#ebdbb2",
        "#a89984",
        "#fabd2f",
        "#83a598",
        "#b8bb26",
        "#d3869b",
        "#fe8019",
        "#fb4934",
    ):
        assert token in html_lower, f"Missing Gruvbox Dark token {token}"

    # Gruvbox Light tokens
    for token in (
        "#fbf1c7",
        "#f2e5bc",
        "#d5c4a1",
        "#3c3836",
        "#665c54",
        "#b57614",
        "#076678",
        "#79740e",
        "#8f3f71",
        "#af3a03",
        "#9d0006",
    ):
        assert token in html_lower, f"Missing Gruvbox Light token {token}"

    # Theme selectors, media queries, mobile scroll invariant, and switcher wiring
    assert '[data-theme="dark"]' in html
    assert '[data-theme="light"]' in html
    assert "prefers-color-scheme: dark" in html
    assert "prefers-color-scheme: light" in html
    assert "overflow-x: auto" in html
    assert 'id="theme-toggle"' in html
    assert "dataset.theme" in html or "data-theme" in html
    assert "localStorage" in html
    assert "chopper-theme" in html


def test_topbar_uses_icon_only_controls_and_mobile_compaction(tmp_path):
    """Covers: SPEC-002 AC-2"""
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("compact.md", b"# Compact Topbar\n", "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    html = preview.text

    # Theme toggle button is icon-only SVG with aria-label and title
    toggle_match = re.search(
        r'<button\b[^>]*\bid="theme-toggle"[^>]*>(.*?)</button>',
        html,
        re.DOTALL,
    )
    assert toggle_match is not None, "Missing #theme-toggle button"
    toggle_open_tag = html[toggle_match.start() : toggle_match.start(1)]
    toggle_inner = toggle_match.group(1)
    assert "aria-label=" in toggle_open_tag
    assert "title=" in toggle_open_tag
    assert "<svg" in toggle_inner
    toggle_text = re.sub(r"<svg\b.*?</svg>", "", toggle_inner, flags=re.DOTALL).strip()
    assert toggle_text == "", f"Theme toggle should be icon-only, found text: {toggle_text!r}"

    # Raw link is icon-only SVG with aria-label and title
    raw_url = f"/api/specs/{spec_id}/raw"
    raw_match = re.search(
        rf'<a\b[^>]*\bhref="{re.escape(raw_url)}"[^>]*>(.*?)</a>',
        html,
        re.DOTALL,
    )
    assert raw_match is not None, f"Missing raw link for {raw_url}"
    raw_open_tag = html[raw_match.start() : raw_match.start(1)]
    raw_inner = raw_match.group(1)
    assert "aria-label=" in raw_open_tag
    assert "title=" in raw_open_tag
    assert "<svg" in raw_inner
    raw_text = re.sub(r"<svg\b.*?</svg>", "", raw_inner, flags=re.DOTALL).strip()
    assert raw_text == "", f"Raw link should be icon-only, found text: {raw_text!r}"

    # Mobile compaction hides .topbar-title and .topbar-expires at max-width: 640px
    assert 'class="topbar-expires"' in html
    mobile_rule = re.search(
        r"@media\s*\(\s*max-width\s*:\s*640px\s*\)\s*\{(.*?)\n\s*\}",
        html,
        re.DOTALL,
    )
    assert mobile_rule is not None, "Missing @media (max-width: 640px) block"
    mobile_css = mobile_rule.group(1)
    assert ".topbar-title" in mobile_css
    assert ".topbar-expires" in mobile_css
    assert "display: none" in mobile_css


def test_extract_frontmatter_unit_cases():
    """Covers: SPEC-002 AC-3, AC-5, AC-6"""
    from app.renderer import extract_frontmatter

    # Valid frontmatter with scalars, lists, empty list, and null
    valid_md = (
        "---\n"
        "id: SPEC-001\n"
        "status: completed\n"
        "depends_on: []\n"
        "supersedes: null\n"
        "test_files:\n"
        "  - tests/a.py\n"
        "  - tests/b.py\n"
        "---\n"
        "# Heading\n\nBody content.\n"
    )
    meta, body = extract_frontmatter(valid_md)
    assert meta == {
        "id": "SPEC-001",
        "status": "completed",
        "depends_on": [],
        "supersedes": None,
        "test_files": ["tests/a.py", "tests/b.py"],
    }
    assert body.lstrip() == "# Heading\n\nBody content.\n"

    # No frontmatter
    plain_md = "# Just Markdown\n\n---\n\nSecond section.\n"
    assert extract_frontmatter(plain_md) == (None, plain_md)

    # Malformed YAML
    malformed_md = "---\nfoo: [unclosed\n---\n# Title\n"
    assert extract_frontmatter(malformed_md) == (None, malformed_md)

    # Non-dict YAML (list and scalar)
    list_md = "---\n- item1\n- item2\n---\n# Title\n"
    assert extract_frontmatter(list_md) == (None, list_md)

    scalar_md = "---\njust a string\n---\n# Title\n"
    assert extract_frontmatter(scalar_md) == (None, scalar_md)


def test_preview_renders_yaml_frontmatter_card_and_strips_raw_block(tmp_path):
    """Covers: SPEC-002 AC-3"""
    # Also verify pyyaml is declared as a runtime dependency in pyproject.toml
    pyproject_path = Path(__file__).resolve().parent.parent / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    runtime_deps = [dep.lower() for dep in pyproject["project"]["dependencies"]]
    assert any(dep.startswith("pyyaml") for dep in runtime_deps), "pyyaml must be a runtime dependency"

    sample_md = (
        "---\n"
        "id: SPEC-001\n"
        "title: \"Markdown Spec Sharing Portal MVP\"\n"
        "status: completed\n"
        "depends_on: []\n"
        "completed_at: 2026-11-20\n"
        "test_files:\n"
        "  - tests/test_upload_and_raw.py\n"
        "  - tests/test_preview_rendering.py\n"
        "---\n\n"
        "# SPEC-001 Heading\n\n"
        "Paragraph content here.\n"
    )
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("SPEC-001.md", sample_md.encode("utf-8"), "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    html = preview.text

    assert '<section class="frontmatter">' in html
    assert "SPEC-001" in html
    assert "completed" in html
    assert "tests/test_upload_and_raw.py" in html
    assert "tests/test_preview_rendering.py" in html
    assert "<h1>SPEC-001 Heading</h1>" in html
    assert "<p>Paragraph content here.</p>" in html

    # Frontmatter must NOT be rendered as <hr> + raw paragraph text in the markdown body
    body_match = re.search(r'<main class="markdown-body">(.*?)</main>', html, re.DOTALL)
    assert body_match is not None
    main_html = body_match.group(1)
    # Remove the frontmatter section before checking the rendered markdown body
    body_without_fm = re.sub(
        r'<section class="frontmatter">.*?</section>',
        "",
        main_html,
        flags=re.DOTALL,
    )
    assert "<hr" not in body_without_fm
    assert "id: SPEC-001" not in body_without_fm


def test_raw_endpoint_preserves_untouched_yaml_frontmatter(tmp_path):
    """Covers: SPEC-002 AC-4"""
    sample_md = (
        "---\n"
        "id: SPEC-002\n"
        "status: approved\n"
        "---\n\n"
        "# Raw Integrity Check\n"
    )
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("SPEC-002.md", sample_md.encode("utf-8"), "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        raw = client.get(f"/api/specs/{spec_id}/raw")

    assert raw.status_code == 200
    assert raw.text == sample_md


def test_preview_omits_frontmatter_section_when_absent(tmp_path):
    """Covers: SPEC-002 AC-5"""
    sample_md = "# No Frontmatter\n\nIntro text.\n\n---\n\nAfter horizontal rule.\n"
    client = _make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/specs",
            files={"file": ("plain.md", sample_md.encode("utf-8"), "text/markdown")},
        )
        assert upload.status_code == 201
        spec_id = upload.json()["id"]

        preview = client.get(f"/s/{spec_id}")

    assert preview.status_code == 200
    html = preview.text
    assert '<section class="frontmatter">' not in html
    assert "<h1>No Frontmatter</h1>" in html
    assert "<hr" in html


def test_preview_handles_malformed_frontmatter_and_escapes_xss(tmp_path):
    """Covers: SPEC-002 AC-6"""
    malformed_md = "---\nfoo: [unclosed\n---\n\n# Malformed Fallback\n"
    non_dict_md = "---\n- item1\n- item2\n---\n\n# Non-Dict Fallback\n"
    xss_md = (
        "---\n"
        "title: \"<script>alert('fm')</script>\"\n"
        "tags:\n"
        "  - \"<img src=x onerror=alert(1)>\"\n"
        "---\n\n"
        "# Safe Body\n"
    )

    client = _make_client(tmp_path)
    with client:
        # Malformed YAML
        r1 = client.post(
            "/api/specs",
            files={"file": ("bad.md", malformed_md.encode("utf-8"), "text/markdown")},
        )
        assert r1.status_code == 201
        p1 = client.get(f"/s/{r1.json()['id']}")
        assert p1.status_code == 200
        assert '<section class="frontmatter">' not in p1.text
        assert "Malformed Fallback" in p1.text

        # Non-dict YAML
        r2 = client.post(
            "/api/specs",
            files={"file": ("list.md", non_dict_md.encode("utf-8"), "text/markdown")},
        )
        assert r2.status_code == 201
        p2 = client.get(f"/s/{r2.json()['id']}")
        assert p2.status_code == 200
        assert '<section class="frontmatter">' not in p2.text

        # XSS in frontmatter
        r3 = client.post(
            "/api/specs",
            files={"file": ("xss_fm.md", xss_md.encode("utf-8"), "text/markdown")},
        )
        assert r3.status_code == 201
        p3 = client.get(f"/s/{r3.json()['id']}")
        assert p3.status_code == 200
        assert '<section class="frontmatter">' in p3.text
        assert "<script>alert" not in p3.text
        assert "onerror=" not in p3.text.lower() or "&lt;img" in p3.text
        assert "&lt;script&gt;alert" in p3.text
