"""FastAPI application factory and entrypoint."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.auth import LoginRateLimiter
from app.cleanup import periodic_cleanup_loop
from app.config import Settings
from app.routes.api import router as api_router
from app.routes.auth import router as auth_router
from app.routes.web import router as web_router
from app.storage import SpecStorage
from app.telegram import TelegramNotifier


def create_app(
    settings: Settings | None = None,
    clock: Callable[[], float] | None = None,
    telegram_client: TelegramNotifier | None = None,
) -> FastAPI:
    app_settings = settings or Settings()
    storage = SpecStorage(
        storage_dir=app_settings.storage_path,
        ttl_seconds=app_settings.spec_ttl_seconds,
    )
    telegram_notifier = telegram_client or TelegramNotifier(
        bot_token=app_settings.telegram_bot_token,
        chat_id=app_settings.telegram_chat_id,
        timeout_seconds=app_settings.telegram_timeout_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        storage.ensure_dir()
        task = asyncio.create_task(
            periodic_cleanup_loop(
                storage,
                app_settings.cleanup_interval_seconds,
                telegram_notifier=telegram_notifier,
            )
        )
        app.state.cleanup_task = task
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="Chopper",
        description="Self-hosted Markdown spec sharing portal",
        lifespan=lifespan,
        docs_url="/docs" if app_settings.enable_docs else None,
        redoc_url="/redoc" if app_settings.enable_docs else None,
        openapi_url="/openapi.json" if app_settings.enable_docs else None,
    )
    app.state.settings = app_settings
    app.state.storage = storage
    app.state.telegram_notifier = telegram_notifier
    app.state.cleanup_task = None
    app.state.login_rate_limiter = LoginRateLimiter(
        max_attempts=app_settings.login_rate_limit_max_attempts,
        window_seconds=app_settings.login_rate_limit_window_seconds,
        clock=clock,
    )
    app.include_router(auth_router)
    app.include_router(api_router)
    app.include_router(web_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


_DEFAULT_APP: FastAPI | None = None


def __getattr__(name: str):
    global _DEFAULT_APP
    if name == "app":
        if _DEFAULT_APP is None:
            _DEFAULT_APP = create_app()
        return _DEFAULT_APP
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
