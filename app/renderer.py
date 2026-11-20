"""GitHub-Flavored Markdown renderer with Mermaid support, alerts, and XSS sanitization."""

import re
from typing import Any

import nh3
import yaml
from markdown_it import MarkdownIt
from mdit_py_plugins.tasklists import tasklists_plugin

_FRONTMATTER_RE = re.compile(
    r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)

_MD = (
    MarkdownIt("commonmark", {"html": True, "linkify": True, "typographer": False})
    .enable("table")
    .enable("strikethrough")
    .use(tasklists_plugin, enabled=False)
)

_MERMAID_BLOCK_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>',
    re.DOTALL,
)

_ALERT_RE = re.compile(
    r"<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:<br\s*/?>|\s*\n)?(.*?)</p>(.*?)</blockquote>",
    re.DOTALL,
)

_TABLE_RE = re.compile(r"(<table>.*?</table>)", re.DOTALL)

_JS_LINK_RE = re.compile(r"\[([^\]]*)\]\(\s*javascript:[^)]*\)", re.IGNORECASE)

_ALLOWED_TAGS = {
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "dd",
    "del",
    "details",
    "div",
    "dl",
    "dt",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "img",
    "input",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "span",
    "strong",
    "sub",
    "summary",
    "sup",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
}

_ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title"},
    "code": {"class"},
    "div": {"class"},
    "img": {"src", "alt", "title"},
    "input": {"type", "checked", "disabled", "class"},
    "li": {"class"},
    "p": {"class"},
    "pre": {"class"},
    "span": {"class"},
    "td": {"align"},
    "th": {"align"},
    "ul": {"class"},
}

_URL_SCHEMES = {"http", "https", "mailto"}


def _replace_alert(match: re.Match[str]) -> str:
    kind = match.group(1)
    first_body = match.group(2).strip()
    rest = match.group(3).strip()
    css_kind = kind.lower()
    title = kind.capitalize()
    body_html = f"<p>{first_body}</p>" if first_body else ""
    return (
        f'<div class="markdown-alert markdown-alert-{css_kind}">'
        f'<p class="markdown-alert-title">{title}</p>'
        f"{body_html}{rest}"
        f"</div>"
    )


def extract_frontmatter(markdown_text: str) -> tuple[dict[str, Any] | None, str]:
    """Extract leading YAML frontmatter mapping if present, returning (metadata, body)."""
    match = _FRONTMATTER_RE.match(markdown_text)
    if match is None:
        return None, markdown_text

    try:
        parsed = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None, markdown_text

    if not isinstance(parsed, dict) or not parsed:
        return None, markdown_text

    return parsed, markdown_text[match.end() :]


def render_markdown(markdown_text: str) -> str:
    """Render GFM Markdown to sanitized HTML with GitHub alerts and Mermaid blocks."""
    cleaned_md = _JS_LINK_RE.sub(r"\1", markdown_text)
    raw_html = _MD.render(cleaned_md)

    # Transform GitHub-style alerts before sanitizing
    html_with_alerts = _ALERT_RE.sub(_replace_alert, raw_html)

    # Convert fenced mermaid blocks to <pre class="mermaid">
    html_with_mermaid = _MERMAID_BLOCK_RE.sub(
        r'<pre class="mermaid">\1</pre>',
        html_with_alerts,
    )

    # Wrap tables for horizontal mobile scrolling
    html_with_tables = _TABLE_RE.sub(
        r'<div class="table-wrapper">\1</div>',
        html_with_mermaid,
    )

    return nh3.clean(
        html_with_tables,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        url_schemes=_URL_SCHEMES,
        link_rel="noopener noreferrer",
    )
