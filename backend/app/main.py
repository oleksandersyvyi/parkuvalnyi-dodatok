from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.client import router as client_router
from app.config import get_settings
from app.db import create_databases


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    databases = create_databases(get_settings())
    app.state.databases = databases
    try:
        yield
    finally:
        await databases.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(client_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/admin/api/v1")

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
