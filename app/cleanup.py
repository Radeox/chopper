"""TTL expiration cleanup helpers and periodic background sweeper."""

import asyncio
from datetime import datetime

from app.storage import SpecStorage


def purge_expired_specs(storage: SpecStorage, now: datetime | None = None) -> int:
    """Scan storage and remove all specs whose expires_at has passed."""
    return storage.purge_expired(now=now)


async def periodic_cleanup_loop(storage: SpecStorage, interval_seconds: int) -> None:
    """Periodically purge expired specs until cancelled."""
    while True:
        purge_expired_specs(storage)
        await asyncio.sleep(interval_seconds)
