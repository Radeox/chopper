"""Authentication and security helpers for Chopper."""

import base64
from collections import deque
from collections.abc import Callable
import hashlib
import hmac
import json
import math
import time

from fastapi import HTTPException, Request, status

from app.config import Settings

SESSION_COOKIE_NAME = "chopper_session"


class LoginRateLimiter:
    """In-memory per-IP sliding-window rate limiter for failed login attempts."""

    def __init__(
        self,
        max_attempts: int,
        window_seconds: int,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._clock = clock or time.monotonic
        self._failures: dict[str, deque[float]] = {}

    def _prune(self, ip: str, now: float) -> deque[float]:
        timestamps = self._failures.get(ip)
        if not timestamps:
            return deque()
        cutoff = now - self._window_seconds
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if not timestamps:
            self._failures.pop(ip, None)
            return deque()
        return timestamps

    def retry_after(self, ip: str) -> int | None:
        """Return Retry-After seconds (>= 1) if IP is currently rate-limited, else None."""
        now = self._clock()
        timestamps = self._prune(ip, now)
        if len(timestamps) < self._max_attempts:
            return None
        remaining = self._window_seconds - (now - timestamps[0])
        return max(1, math.ceil(remaining))

    def record_failure(self, ip: str) -> None:
        """Record a failed login attempt for the given IP."""
        now = self._clock()
        timestamps = self._prune(ip, now)
        timestamps.append(now)
        self._failures[ip] = timestamps

    def reset(self, ip: str) -> None:
        """Clear failed login attempts for the given IP after a successful login."""
        self._failures.pop(ip, None)


def get_client_ip(request: Request, settings: Settings) -> str:
    """Extract client IP, honoring X-Forwarded-For only when TRUST_PROXY_HEADERS is enabled."""
    if settings.trust_proxy_headers:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_ip = forwarded_for.split(",", 1)[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(
    username: str,
    secret: str,
    ttl_seconds: int,
    now: float | None = None,
) -> str:
    """Create a stateless HMAC-SHA256 signed session token."""
    current = int(time.time() if now is None else now)
    payload = json.dumps(
        {"sub": username, "exp": current + ttl_seconds},
        separators=(",", ":"),
    ).encode("utf-8")
    payload_b64 = _b64url_encode(payload)
    sig = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(
    token: str | None,
    expected_username: str,
    secret: str,
    now: float | None = None,
) -> bool:
    """Verify signature, expiration, and subject of a session token."""
    if not token or token.count(".") != 1:
        return False
    payload_b64, sig_b64 = token.split(".", 1)
    if not payload_b64 or not sig_b64:
        return False

    expected_sig = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    expected_sig_b64 = _b64url_encode(expected_sig)
    if not hmac.compare_digest(sig_b64.encode("ascii"), expected_sig_b64.encode("ascii")):
        return False

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False

    if not isinstance(payload, dict):
        return False
    sub = payload.get("sub")
    exp = payload.get("exp")
    if not isinstance(sub, str) or not isinstance(exp, int):
        return False

    current = int(time.time() if now is None else now)
    if exp <= current:
        return False
    return hmac.compare_digest(sub.encode("utf-8"), expected_username.encode("utf-8"))


def sanitize_next_url(next_url: str | None) -> str | None:
    """Allow only safe relative paths starting with a single '/' (prevent open redirects)."""
    if not next_url:
        return None
    if any(ch in next_url for ch in ("\r", "\n", "\x00")):
        return None
    if not next_url.startswith("/"):
        return None
    if next_url.startswith("//") or next_url.startswith("/\\"):
        return None
    return next_url


def verify_credentials(username: str, password: str, settings: Settings) -> bool:
    """Constant-time validation of single-user username and password."""
    user_ok = hmac.compare_digest(
        username.encode("utf-8"),
        settings.auth_username.encode("utf-8"),
    )
    pass_ok = hmac.compare_digest(
        password.encode("utf-8"),
        settings.auth_password.encode("utf-8"),
    )
    return user_ok and pass_ok


def extract_bearer_token(request: Request) -> str | None:
    """Return the Bearer token from the Authorization header, or None if absent/malformed."""
    auth_header = request.headers.get("authorization")
    if not auth_header:
        return None
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def is_valid_agent_api_key(request: Request, settings: Settings) -> bool:
    """Validate Authorization: Bearer <AGENT_API_KEY> using constant-time comparison."""
    token = extract_bearer_token(request)
    if token is None:
        return False
    return hmac.compare_digest(token.encode("utf-8"), settings.agent_api_key.encode("utf-8"))


def is_valid_session(request: Request, settings: Settings) -> bool:
    """Validate the chopper_session cookie on a request."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return verify_session_token(
        token=token,
        expected_username=settings.auth_username,
        secret=settings.session_secret,
    )


async def require_agent_api_key(request: Request) -> None:
    """FastAPI dependency enforcing Bearer API key authentication."""
    settings: Settings = request.app.state.settings
    if not is_valid_agent_api_key(request, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def require_session_or_api_key(request: Request) -> None:
    """FastAPI dependency accepting either a valid session cookie or Bearer API key."""
    settings: Settings = request.app.state.settings
    if is_valid_session(request, settings) or is_valid_agent_api_key(request, settings):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
