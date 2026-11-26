"""Pydantic models for spec metadata and API responses."""

from datetime import datetime

from pydantic import BaseModel


class SpecMetadata(BaseModel):
    id: str
    filename: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    telegram_message_id: int | None = None


class SpecResponse(BaseModel):
    id: str
    filename: str
    url: str
    raw_url: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime

    @classmethod
    def from_metadata(cls, meta: SpecMetadata, base_url: str) -> "SpecResponse":
        return cls(
            id=meta.id,
            filename=meta.filename,
            url=f"{base_url}/s/{meta.id}",
            raw_url=f"{base_url}/api/specs/{meta.id}/raw",
            created_at=meta.created_at,
            updated_at=meta.updated_at,
            expires_at=meta.expires_at,
        )
