"""FastAPI application factory and entrypoint."""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.cleanup import periodic_cleanup_loop
from app.config import Settings
from app.routes.api import router as api_router
from app.routes.web import router as web_router
from app.storage import SpecStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings()
    storage = SpecStorage(
        storage_dir=app_settings.storage_path,
        ttl_seconds=app_settings.spec_ttl_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        storage.ensure_dir()
        task = asyncio.create_task(
            periodic_cleanup_loop(storage, app_settings.cleanup_interval_seconds)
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
    )
    app.state.settings = app_settings
    app.state.storage = storage
    app.state.cleanup_task = None
    app.include_router(api_router)
    app.include_router(web_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
