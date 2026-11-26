"""TTL expiration cleanup helpers and periodic background sweeper."""

import asyncio
from datetime import datetime

from app.storage import SpecStorage
from app.telegram import TelegramNotifier


def purge_expired_specs(storage: SpecStorage, now: datetime | None = None) -> int:
    """Scan storage and remove all specs whose expires_at has passed."""
    return storage.purge_expired(now=now)


async def purge_expired_specs_with_notifications(
    storage: SpecStorage,
    telegram_notifier: TelegramNotifier | None = None,
    now: datetime | None = None,
) -> int:
    """Purge expired specs and delete any associated Telegram messages."""
    purged, message_ids = storage.purge_expired_with_message_ids(now=now)
    if telegram_notifier is not None and telegram_notifier.enabled:
        for message_id in message_ids:
            await telegram_notifier.delete_message(message_id)
    return purged


async def periodic_cleanup_loop(
    storage: SpecStorage,
    interval_seconds: int,
    telegram_notifier: TelegramNotifier | None = None,
) -> None:
    """Periodically purge expired specs and clean up Telegram messages until cancelled."""
    while True:
        await purge_expired_specs_with_notifications(
            storage,
            telegram_notifier=telegram_notifier,
        )
        await asyncio.sleep(interval_seconds)
