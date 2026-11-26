"""Application configuration loaded from environment variables / .env."""

import logging
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    base_url: str = Field(default="http://localhost:8000")
    spec_ttl_seconds: int = Field(default=604800, gt=0)
    cleanup_interval_seconds: int = Field(default=3600, gt=0)
    max_upload_bytes: int = Field(default=1048576, gt=0)
    storage_dir: str = Field(default="./data/specs")

    # Authentication & security (fail-closed)
    auth_username: str = Field(..., min_length=1)
    auth_password: str = Field(..., min_length=1)
    agent_api_key: str = Field(..., min_length=1)
    session_secret: str = Field(..., min_length=32)
    session_ttl_seconds: int = Field(default=2592000, gt=0)
    cookie_secure: bool = Field(default=True)
    login_rate_limit_max_attempts: int = Field(default=5, gt=0)
    login_rate_limit_window_seconds: int = Field(default=60, gt=0)
    trust_proxy_headers: bool = Field(default=False)
    enable_docs: bool = Field(default=False)

    # Telegram notifications (optional)
    telegram_bot_token: str | None = Field(default=None)
    telegram_chat_id: str | None = Field(default=None)
    telegram_timeout_seconds: float = Field(default=5.0, gt=0)

    @field_validator("base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("auth_username")
    @classmethod
    def validate_auth_username(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("AUTH_USERNAME must not be empty or whitespace.")
        return stripped

    @field_validator("telegram_bot_token", "telegram_chat_id", mode="before")
    @classmethod
    def normalize_optional_str(cls, value: object) -> str | None:
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped or None

    @model_validator(mode="after")
    def warn_partial_telegram_config(self) -> "Settings":
        has_token = self.telegram_bot_token is not None
        has_chat_id = self.telegram_chat_id is not None
        if has_token != has_chat_id:
            logger.warning(
                "Partial Telegram configuration detected: both TELEGRAM_BOT_TOKEN "
                "and TELEGRAM_CHAT_ID must be set to enable Telegram notifications."
            )
        return self

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_dir)
