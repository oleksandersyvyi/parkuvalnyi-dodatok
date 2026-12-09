import asyncio
import base64
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool

from app.backend import BackendClient
from app.config import get_settings
from app.barriers import DIRECTIONS
from app.recognizer import Recognizer, clean_text, decode_image, draw_readings, encode_jpeg, readable_only, snapshot_jpeg
from app.service import UNREADABLE_PLATE, PlateService

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_PHOTO_BYTES = 12 * 1024 * 1024
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
LOCAL_SITES = frozenset({"same-origin", "none"})
LOCAL_HOSTS = ("127.0.0.1", "localhost")


class GateChoice(BaseModel):
    direction: Literal["entry", "exit"]


class ManualPlate(BaseModel):
    plate: str = Field(min_length=2, max_length=16)


class CameraToggle(BaseModel):
    enabled: bool


def default_service() -> PlateService:
    settings = get_settings()
    recognizer = Recognizer(
        settings.detector_model,
        settings.ocr_model,
        settings.min_ocr_confidence,
        settings.min_plate_detection,
        settings.min_plate_length,
    )
    return PlateService(settings, recognizer, BackendClient(settings.api_url))


def create_app(
    service_factory: Callable[[], PlateService] = default_service,
    start_camera: bool | None = None,
    allowed_hosts: Sequence[str] = LOCAL_HOSTS,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        service = service_factory()
        service.loop = asyncio.get_running_loop()
        app.state.service = service
        await service.refresh_gates()
        await service.poll_gate_events_once()
        consumer = asyncio.create_task(service.consume())
        refresher = asyncio.create_task(service.keep_gates_fresh())
        poller = asyncio.create_task(service.follow_gate_events())
        should_start = service.settings.camera_enabled if start_camera is None else start_camera
        if should_start:
            service.camera.start()
        try:
            yield
        finally:
            consumer.cancel()
            refresher.cancel()
            poller.cancel()
            service.camera.stop()
            await service.backend.close()

    app = FastAPI(title="Брама · камера номерів", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        if request.method not in SAFE_METHODS:
            site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            host = request.headers.get("host", "")
            if (site is not None and site not in LOCAL_SITES) or (origin is not None and urlsplit(origin).netloc != host):
                return JSONResponse(status_code=403, content={"detail": "Запит з чужого сайту відхилено"})
        return await call_next(request)

    def service_of(request: Request) -> PlateService:
        return request.app.state.service

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/stream.mjpg", include_in_schema=False)
    async def stream(request: Request) -> StreamingResponse:
        service = service_of(request)

        async def frames() -> AsyncIterator[bytes]:
            while not await request.is_disconnected():
                jpeg = service.camera.jpeg
                if jpeg:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
                await asyncio.sleep(0.07)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.get("/api/state")
    async def state(request: Request) -> dict[str, Any]:
        return service_of(request).state()

    @app.post("/api/gate")
    async def choose_gate(payload: GateChoice, request: Request) -> dict[str, Any]:
        service = service_of(request)
        service.choose_direction(payload.direction)
        return service.state()

    @app.post("/api/gates/{direction}/open")
    async def open_gate(direction: str, request: Request) -> dict[str, Any]:
        if direction not in DIRECTIONS:
            raise HTTPException(status_code=404, detail="Таких воріт немає")
        return await service_of(request).open_manually(direction)

    @app.get("/api/events/{event_id}/photo", include_in_schema=False)
    async def event_photo(event_id: str, request: Request) -> Response:
        photo = service_of(request).photo(event_id)
        if photo is None:
            raise HTTPException(status_code=404, detail="Фото немає")
        return Response(content=photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/camera")
    async def toggle_camera(payload: CameraToggle, request: Request) -> dict[str, Any]:
        service = service_of(request)
        if payload.enabled:
            service.camera.start()
        else:
            await run_in_threadpool(service.camera.stop)
        return service.state()

    @app.post("/api/manual")
    async def manual_plate(payload: ManualPlate, request: Request) -> dict[str, Any]:
        plate = clean_text(payload.plate.translate(str.maketrans("АВЕІКМНОРСТХавеікмнорстх", "ABEIKMHOPCTXABEIKMHOPCTX")))
        if len(plate) < 2:
            raise HTTPException(status_code=422, detail="Введіть номер латиницею або кирилицею, наприклад AA1234BC")
        return await service_of(request).submit(plate, 0.99, "manual")

    @app.post("/api/photo")
    async def photo(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        service = service_of(request)
        data = await file.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(status_code=413, detail="Фото завелике, максимум 12 МБ")
        image = decode_image(data)
        if image is None:
            raise HTTPException(status_code=400, detail="Не вдалося відкрити зображення")
        readings = await run_in_threadpool(service.recognizer.recognize, image)
        readable = readable_only(readings)
        annotated = encode_jpeg(draw_readings(image, readings), quality=80)
        event = None
        if readings:
            snapshot = await run_in_threadpool(snapshot_jpeg, image)
            if readable:
                best = max(readable, key=lambda reading: reading.confidence)
                event = await service.submit(best.text, best.confidence, "photo", snapshot)
            else:
                event = await service.submit(UNREADABLE_PLATE, 0.0, "photo", snapshot)
        return {
            "event": event,
            "unreadable": bool(readings) and not readable,
            "found": [{"text": reading.text, "confidence": round(reading.confidence, 3)} for reading in readable],
            "image": "data:image/jpeg;base64," + base64.b64encode(annotated).decode("ascii"),
        }

    return app


app = create_app()
