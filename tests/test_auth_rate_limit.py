"""Tests for login brute-force sliding-window rate limiting."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _make_app(tmp_path, clock: FakeClock, **overrides):
    params = {
        "base_url": "https://chopper.example.com",
        "storage_dir": str(tmp_path / "specs"),
        "auth_username": "admin",
        "auth_password": "correct-password",
        "agent_api_key": "agent-key-rate-limit",
        "session_secret": "0123456789abcdef0123456789abcdef",
        "cookie_secure": False,
        "login_rate_limit_max_attempts": 3,
        "login_rate_limit_window_seconds": 60,
        "trust_proxy_headers": False,
    }
    params.update(overrides)
    settings = Settings(_env_file=None, **params)
    return create_app(settings, clock=clock)


def test_login_rate_limit_blocks_after_max_attempts_and_recovers_after_window(tmp_path):
    """Covers: SPEC-003 AC-8"""
    clock = FakeClock()
    app = _make_app(tmp_path, clock=clock)

    with TestClient(app, follow_redirects=False) as client:
        for _ in range(3):
            resp = client.post(
                "/login",
                data={"username": "admin", "password": "wrong-password"},
            )
            assert resp.status_code == 401

        # 4th attempt is blocked even with valid credentials
        blocked = client.post(
            "/login",
            data={"username": "admin", "password": "correct-password"},
        )
        assert blocked.status_code == 429
        assert "retry-after" in blocked.headers
        retry_after = int(blocked.headers["retry-after"])
        assert retry_after >= 1
        assert "chopper_session=" not in blocked.headers.get("set-cookie", "")
        assert "too many" in blocked.text.lower()

        # After sliding window elapses, valid login succeeds
        clock.advance(61)
        recovered = client.post(
            "/login",
            data={"username": "admin", "password": "correct-password"},
        )
        assert recovered.status_code == 303
        assert "chopper_session=" in recovered.headers.get("set-cookie", "")


def test_successful_login_resets_failed_attempt_counter(tmp_path):
    """Covers: SPEC-003 AC-8"""
    clock = FakeClock()
    app = _make_app(tmp_path, clock=clock)

    with TestClient(app, follow_redirects=False) as client:
        # 2 failed attempts (below limit of 3)
        for _ in range(2):
            assert (
                client.post(
                    "/login",
                    data={"username": "admin", "password": "wrong"},
                ).status_code
                == 401
            )

        # Valid login resets counter
        assert (
            client.post(
                "/login",
                data={"username": "admin", "password": "correct-password"},
            ).status_code
            == 303
        )

        # Another 2 failed attempts should still be 401, not 429
        for _ in range(2):
            assert (
                client.post(
                    "/login",
                    data={"username": "admin", "password": "wrong"},
                ).status_code
                == 401
            )


def test_rate_limiter_respects_trust_proxy_headers_setting(tmp_path):
    """Covers: SPEC-003 AC-8"""
    clock = FakeClock()
    trusted_app = _make_app(tmp_path / "trusted", clock=clock, trust_proxy_headers=True)

    with TestClient(trusted_app, follow_redirects=False) as client:
        for _ in range(3):
            resp = client.post(
                "/login",
                headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"},
                data={"username": "admin", "password": "wrong"},
            )
            assert resp.status_code == 401

        # Same forwarded IP is blocked
        assert (
            client.post(
                "/login",
                headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.2"},
                data={"username": "admin", "password": "correct-password"},
            ).status_code
            == 429
        )

        # Different forwarded IP is NOT blocked
        assert (
            client.post(
                "/login",
                headers={"X-Forwarded-For": "198.51.100.25"},
                data={"username": "admin", "password": "correct-password"},
            ).status_code
            == 303
        )

    # When TRUST_PROXY_HEADERS=False, spoofing X-Forwarded-For cannot bypass rate limiting
    untrusted_app = _make_app(tmp_path / "untrusted", clock=clock, trust_proxy_headers=False)
    with TestClient(untrusted_app, follow_redirects=False) as client:
        for i in range(3):
            resp = client.post(
                "/login",
                headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
                data={"username": "admin", "password": "wrong"},
            )
            assert resp.status_code == 401

        blocked = client.post(
            "/login",
            headers={"X-Forwarded-For": "198.51.100.99"},
            data={"username": "admin", "password": "correct-password"},
        )
        assert blocked.status_code == 429
