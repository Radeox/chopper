"""Telegram Bot API notifications, metadata extraction, and HTML formatting."""

import html
import logging
import re
from urllib.parse import urlparse

import httpx

from app.renderer import extract_frontmatter

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*#*\s*$")
_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}
_TELEGRAM_API_BASE = "https://api.telegram.org"


def _clean_optional_value(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _extract_first_h1(markdown_body: str) -> str | None:
    """Return the first Markdown H1 heading outside fenced code blocks."""
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in markdown_body.splitlines():
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                in_fence = False
            continue

        if in_fence:
            continue

        h1_match = _H1_RE.match(line)
        if h1_match:
            heading = h1_match.group(1).strip()
            if heading:
                return heading

    return None


def extract_notification_metadata(markdown_text: str, filename: str) -> tuple[str | None, str]:
    """Extract (spec_code, title) from Markdown frontmatter, first H1, or filename."""
    frontmatter, body = extract_frontmatter(markdown_text)

    spec_code: str | None = None
    title: str | None = None
    if frontmatter is not None:
        spec_code = _clean_optional_value(frontmatter.get("id"))
        title = _clean_optional_value(frontmatter.get("title"))

    if title is None:
        title = _extract_first_h1(body)

    if title is None:
        title = _clean_optional_value(filename) or "spec.md"

    return spec_code, title


def format_notification_html(spec_code: str | None, title: str) -> str:
    """Format spec ID and title into HTML-escaped Telegram message text."""
    escaped_title = html.escape(title, quote=False)
    if spec_code:
        escaped_code = html.escape(spec_code, quote=False)
        return f"<b>{escaped_code}</b> — {escaped_title}"
    return f"<b>{escaped_title}</b>"


def is_public_telegram_url(url: str) -> bool:
    """Return True if URL is valid for Telegram inline keyboard URL buttons."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname in _LOCAL_HOSTNAMES:
        return False
    return True


class TelegramNotifier:
    """Best-effort async Telegram Bot API client for spec notifications and cleanup."""

    def __init__(
        self,
        bot_token: str | None,
        chat_id: str | None,
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | httpx.BaseTransport | None = None,
    ) -> None:
        self._bot_token = _clean_optional_value(bot_token)
        self._chat_id = _clean_optional_value(chat_id)
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def enabled(self) -> bool:
        return bool(self._bot_token and self._chat_id)

    def _redact(self, message: str) -> str:
        if self._bot_token:
            return message.replace(self._bot_token, "[REDACTED]")
        return message

    async def _post_api(self, method: str, payload: dict) -> dict | None:
        if not self.enabled:
            return None

        url = f"{_TELEGRAM_API_BASE}/bot{self._bot_token}/{method}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram %s request failed (%s): %s",
                method,
                type(exc).__name__,
                self._redact(str(exc)),
            )
            return None

        if response.status_code != 200:
            logger.warning(
                "Telegram %s returned HTTP %s.",
                method,
                response.status_code,
            )
            return None

        try:
            data = response.json()
        except ValueError:
            logger.warning("Telegram %s returned invalid JSON.", method)
            return None

        if not isinstance(data, dict) or not data.get("ok"):
            description = data.get("description", "unknown error") if isinstance(data, dict) else "invalid response"
            logger.warning(
                "Telegram %s failed: %s",
                method,
                self._redact(str(description)),
            )
            return None

        return data

    async def send_spec_notification(
        self,
        markdown_text: str,
        filename: str,
        preview_url: str,
    ) -> int | None:
        """Send an upload notification and return the Telegram message_id, or None on failure."""
        if not self.enabled:
            return None

        spec_code, title = extract_notification_metadata(markdown_text, filename)
        text = format_notification_html(spec_code, title)

        payload: dict = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if is_public_telegram_url(preview_url):
            payload["reply_markup"] = {
                "inline_keyboard": [[{"text": "Open Spec", "url": preview_url}]]
            }
        else:
            payload["text"] = f"{text}\n{html.escape(preview_url, quote=False)}"

        data = await self._post_api("sendMessage", payload)
        if data is None:
            return None

        result = data.get("result")
        if isinstance(result, dict) and isinstance(result.get("message_id"), int):
            return result["message_id"]

        logger.warning("Telegram sendMessage response missing integer message_id.")
        return None

    async def delete_message(self, message_id: int) -> bool:
        """Delete a previously sent Telegram message (best-effort)."""
        if not self.enabled:
            return False

        data = await self._post_api(
            "deleteMessage",
            {
                "chat_id": self._chat_id,
                "message_id": message_id,
            },
        )
        return data is not None
