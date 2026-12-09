import json
from typing import Any

import httpx
import numpy as np
from fastapi.testclient import TestClient

from app.backend import BackendClient
from app.config import Settings
from app.main import create_app
from app.recognizer import Reading
from app.service import PlateService

ENTRY_KEY = "entry-camera-key-0123456789"
EXIT_KEY = "exit-camera-key-01234567890"
GATES = {ENTRY_KEY: ("Головний в’їзд", "entry"), EXIT_KEY: ("Головний виїзд", "exit")}


class FakeRecognizer:
    def __init__(self, readings: list[Reading]) -> None:
        self.readings = readings

    def warm_up(self) -> None:
        return None

    def recognize(self, frame: np.ndarray) -> list[Reading]:
        return self.readings


class FakeServer:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict]] = []
        self.offline = False
        self.gate_events: dict[str, list[dict[str, Any]]] = {ENTRY_KEY: [], EXIT_KEY: []}
        self.polls: list[str] = []
        self.opens: list[str] = []
        self.maintenance = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("offline", request=request)
        key = request.headers.get("X-Device-Key")
        if key not in GATES:
            return httpx.Response(401, json={"detail": "invalid_device_key"})
        gate_name, direction = GATES[key]
        if request.url.path == "/device/api/v1/me":
            return httpx.Response(200, json={"gate_name": gate_name, "gate_direction": direction})
        if request.url.path == "/device/api/v1/gate-events":
            self.polls.append(key)
            return httpx.Response(200, json={"server_time": "2026-12-09T10:00:00+00:00", "events": self.gate_events[key]})
        if request.url.path == "/device/api/v1/gate/open":
            self.opens.append(key)
            if self.maintenance:
                return httpx.Response(409, json={"detail": "gate_unavailable"})
            return httpx.Response(
                201,
                json={"id": f"open-{len(self.opens)}", "status": "opened", "source": "operator", "gate_direction": direction},
            )
        body = json.loads(request.content)
        self.requests.append((request.url.path, key, body))
        if body["plate"] == "?":
            return httpx.Response(
                201,
                json={
                    "id": f"event-{len(self.requests)}",
                    "decision": "ignored",
                    "reason": "unreadable_plate",
                    "plate_number": None,
                    "driver": None,
                    "gate_name": gate_name,
                },
            )
        known = body["plate"] == "AA1234BC"
        return httpx.Response(
            201,
            json={
                "id": f"event-{len(self.requests)}",
                "decision": "opened" if known else "denied",
                "reason": None if known else "unknown_plate",
                "plate_number": body["plate"],
                "driver": "Сашко С." if known else None,
                "gate_name": gate_name,
                "gate_direction": direction,
                "gate_request_id": f"request-{len(self.requests)}" if known else None,
                "guest": False,
                "guest_name": None,
            },
        )


def make_client(readings: list[Reading], server: FakeServer, clock=None) -> TestClient:
    settings = Settings(
        _env_file=None,
        entry_camera_key=ENTRY_KEY,
        exit_camera_key=EXIT_KEY,
        camera_enabled=False,
        gate_poll_seconds=3600,
    )

    def factory() -> PlateService:
        backend = BackendClient("http://backend.test", transport=httpx.MockTransport(server))
        if clock is None:
            return PlateService(settings, FakeRecognizer(readings), backend)
        return PlateService(settings, FakeRecognizer(readings), backend, clock=clock)

    return TestClient(create_app(service_factory=factory, start_camera=False), base_url="http://127.0.0.1:8020")
