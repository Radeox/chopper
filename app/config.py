"""Application configuration loaded from environment variables / .env."""

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_dir)
