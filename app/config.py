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

    @field_validator("base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_dir)
