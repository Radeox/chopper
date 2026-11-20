"""Filesystem-backed storage for Markdown specs and TTL metadata."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.schemas import SpecMetadata


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sanitize_filename(filename: str | None) -> str:
    if not filename:
        return "spec.md"
    clean = Path(filename).name.strip()
    return clean or "spec.md"


def parse_valid_uuid(spec_id: str) -> str | None:
    """Validate that spec_id is a canonical UUID string to prevent path traversal."""
    try:
        parsed = uuid.UUID(spec_id)
    except (ValueError, AttributeError, TypeError):
        return None
    if str(parsed) != spec_id.lower():
        return None
    return str(parsed)


class SpecStorage:
    def __init__(self, storage_dir: Path, ttl_seconds: int) -> None:
        self.storage_dir = storage_dir
        self.ttl_seconds = ttl_seconds

    def ensure_dir(self) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def _md_path(self, canonical_id: str) -> Path:
        return self.storage_dir / f"{canonical_id}.md"

    def _meta_path(self, canonical_id: str) -> Path:
        return self.storage_dir / f"{canonical_id}.meta.json"

    def _write_metadata(self, meta: SpecMetadata) -> None:
        meta_path = self._meta_path(meta.id)
        meta_path.write_text(
            json.dumps(meta.model_dump(mode="json"), indent=2),
            encoding="utf-8",
        )

    def _read_metadata(self, canonical_id: str) -> SpecMetadata | None:
        meta_path = self._meta_path(canonical_id)
        if not meta_path.is_file():
            return None
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            return SpecMetadata.model_validate(raw)
        except (OSError, ValueError):
            return None

    def delete_files(self, canonical_id: str) -> None:
        for path in (self._md_path(canonical_id), self._meta_path(canonical_id)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _load_active_metadata(
        self, spec_id: str, now: datetime | None = None
    ) -> SpecMetadata | None:
        canonical_id = parse_valid_uuid(spec_id)
        if canonical_id is None:
            return None

        meta = self._read_metadata(canonical_id)
        md_path = self._md_path(canonical_id)
        if meta is None or not md_path.is_file():
            return None

        current_time = now or _utc_now()
        if current_time >= meta.expires_at:
            self.delete_files(canonical_id)
            return None
        return meta

    def save_new(
        self, filename: str | None, content: bytes, now: datetime | None = None
    ) -> SpecMetadata:
        self.ensure_dir()
        current_time = now or _utc_now()
        spec_id = str(uuid.uuid4())
        meta = SpecMetadata(
            id=spec_id,
            filename=_sanitize_filename(filename),
            created_at=current_time,
            updated_at=current_time,
            expires_at=current_time + timedelta(seconds=self.ttl_seconds),
        )
        self._md_path(spec_id).write_bytes(content)
        self._write_metadata(meta)
        return meta

    def update_existing(
        self,
        spec_id: str,
        filename: str | None,
        content: bytes,
        now: datetime | None = None,
    ) -> SpecMetadata | None:
        current_time = now or _utc_now()
        existing = self._load_active_metadata(spec_id, now=current_time)
        if existing is None:
            return None

        updated = SpecMetadata(
            id=existing.id,
            filename=_sanitize_filename(filename),
            created_at=existing.created_at,
            updated_at=current_time,
            expires_at=current_time + timedelta(seconds=self.ttl_seconds),
        )
        self._md_path(existing.id).write_bytes(content)
        self._write_metadata(updated)
        return updated

    def get_raw_bytes(
        self, spec_id: str, now: datetime | None = None
    ) -> tuple[SpecMetadata, bytes] | None:
        meta = self._load_active_metadata(spec_id, now=now)
        if meta is None:
            return None
        return meta, self._md_path(meta.id).read_bytes()

    def get_spec(
        self, spec_id: str, now: datetime | None = None
    ) -> tuple[SpecMetadata, str] | None:
        result = self.get_raw_bytes(spec_id, now=now)
        if result is None:
            return None
        meta, raw_bytes = result
        return meta, raw_bytes.decode("utf-8")

    def purge_expired(self, now: datetime | None = None) -> int:
        if not self.storage_dir.exists():
            return 0
        current_time = now or _utc_now()
        purged = 0
        for meta_path in list(self.storage_dir.glob("*.meta.json")):
            canonical_id = meta_path.name.removesuffix(".meta.json")
            if parse_valid_uuid(canonical_id) is None:
                continue
            meta = self._read_metadata(canonical_id)
            if meta is None or current_time >= meta.expires_at:
                self.delete_files(canonical_id)
                purged += 1
        return purged
