import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.admin import router as admin_router
from app.api.client import router as client_router
from app.api.device import router as device_router
from app.config import get_settings
from app.db import create_databases
from app.services.gate_hardware import build_gate_controller


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    databases = create_databases(settings)
    app.state.databases = databases
    app.state.gate_controller = build_gate_controller(settings)
    threading.Thread(target=app.state.gate_controller.warm_up, daemon=True).start()
    try:
        yield
    finally:
        app.state.gate_controller.close()
        await databases.dispose()


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"type": error.get("type"), "loc": error.get("loc"), "msg": error.get("msg")} for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(client_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/admin/api/v1")
    app.include_router(device_router, prefix="/device/api/v1")

    @app.get("/health", tags=["system"])
    async def health(request: Request) -> dict[str, str]:
        controller = getattr(request.app.state, "gate_controller", None)
        description = await run_in_threadpool(controller.describe) if controller is not None else "simulated"
        return {"status": "ok", "gate_controller": description}

    return app


app = create_app()
