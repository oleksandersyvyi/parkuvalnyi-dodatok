import json
from collections.abc import Iterator

import cv2
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.backend import BackendClient
from app.config import Settings
from app.main import create_app
from app.recognizer import Reading
from app.service import PlateService

ENTRY_KEY = "entry-camera-key-0123456789"
EXIT_KEY = "exit-camera-key-01234567890"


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

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("offline", request=request)
        key = request.headers.get("X-Device-Key")
        gates = {ENTRY_KEY: ("Головний в’їзд", "entry"), EXIT_KEY: ("Головний виїзд", "exit")}
        if key not in gates:
            return httpx.Response(401, json={"detail": "invalid_device_key"})
        gate_name, direction = gates[key]
        if request.url.path == "/device/api/v1/me":
            return httpx.Response(200, json={"gate_name": gate_name, "gate_direction": direction})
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
            },
        )


def make_client(readings: list[Reading], server: FakeServer) -> TestClient:
    settings = Settings(_env_file=None, entry_camera_key=ENTRY_KEY, exit_camera_key=EXIT_KEY, camera_enabled=False)

    def factory() -> PlateService:
        backend = BackendClient("http://backend.test", transport=httpx.MockTransport(server))
        return PlateService(settings, FakeRecognizer(readings), backend)

    return TestClient(create_app(service_factory=factory, start_camera=False))


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def client(server: FakeServer) -> Iterator[TestClient]:
    with make_client([Reading("AA1234BC", 0.97, (40, 40, 260, 100))], server) as test_client:
        yield test_client


def test_state_reports_registered_gates(client: TestClient) -> None:
    state = client.get("/api/state").json()
    assert state["direction"] == "entry"
    assert state["gates"] == {"entry": "Головний в’їзд", "exit": "Головний виїзд"}
    assert state["registered"] == {"entry": True, "exit": True}
    assert state["camera"]["status"] == "off"


def test_manual_plate_opens_and_is_logged(client: TestClient, server: FakeServer) -> None:
    response = client.post("/api/manual", json={"plate": "аа 1234-вс"})
    assert response.status_code == 200
    event = response.json()
    assert event["decision"] == "opened"
    assert event["message"] == "Ворота відкрито"
    assert event["driver"] == "Сашко С."
    assert event["source"] == "manual"
    assert server.requests[-1] == ("/device/api/v1/plate-events", ENTRY_KEY, {"plate": "AA1234BC", "confidence": 0.99})
    assert client.get("/api/state").json()["events"][0]["id"] == event["id"]


def test_switching_gate_uses_exit_camera_key(client: TestClient, server: FakeServer) -> None:
    client.post("/api/gate", json={"direction": "exit"})
    event = client.post("/api/manual", json={"plate": "XX0000XX"}).json()
    assert server.requests[-1][1] == EXIT_KEY
    assert event["decision"] == "denied"
    assert event["message"] == "Номера немає в базі"
    assert event["gate_name"] == "Головний виїзд"


def test_manual_plate_validation(client: TestClient) -> None:
    assert client.post("/api/manual", json={"plate": "!"}).status_code == 422
    assert client.post("/api/manual", json={"plate": "##"}).status_code == 422


def test_photo_is_recognized_and_sent(client: TestClient, server: FakeServer) -> None:
    image = np.full((120, 300, 3), 200, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    response = client.post("/api/photo", files={"file": ("car.jpg", encoded.tobytes(), "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert body["found"] == [{"text": "AA1234BC", "confidence": 0.97}]
    assert body["event"]["source"] == "photo"
    assert body["image"].startswith("data:image/jpeg;base64,")
    assert server.requests[-1][2]["plate"] == "AA1234BC"


def test_photo_rejects_non_images(client: TestClient) -> None:
    response = client.post("/api/photo", files={"file": ("notes.txt", b"not an image", "text/plain")})
    assert response.status_code == 400
    assert response.json()["detail"] == "Не вдалося відкрити зображення"


def test_photo_without_plate_sends_nothing(server: FakeServer) -> None:
    with make_client([], server) as empty_client:
        image = np.zeros((50, 50, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".png", image)
        assert ok
        body = empty_client.post("/api/photo", files={"file": ("empty.png", encoded.tobytes(), "image/png")}).json()
    assert body["event"] is None and body["found"] == []
    assert server.requests == []


def test_backend_offline_shows_friendly_error(client: TestClient, server: FakeServer) -> None:
    server.offline = True
    event = client.post("/api/manual", json={"plate": "AA1234BC"}).json()
    assert event["decision"] == "error"
    assert event["message"] == "Немає зв’язку з сервером"


def test_cross_site_posts_are_rejected(client: TestClient, server: FakeServer) -> None:
    from_other_site = client.post(
        "/api/manual",
        json={"plate": "AA1234BC"},
        headers={"Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert from_other_site.status_code == 403
    assert from_other_site.json()["detail"] == "Запит з чужого сайту відхилено"

    image = np.full((60, 60, 3), 200, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    sneaky_photo = client.post(
        "/api/photo",
        files={"file": ("car.jpg", encoded.tobytes(), "image/jpeg")},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert sneaky_photo.status_code == 403
    assert server.requests == []

    same_site = client.post(
        "/api/manual",
        json={"plate": "AA1234BC"},
        headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
    )
    assert same_site.status_code == 200


def test_voter_reset_while_adding_is_safe() -> None:
    import threading

    from app.voting import PlateVoter

    voter = PlateVoter(window_seconds=5.0, min_votes=1000, resend_after_seconds=10)
    errors: list[BaseException] = []

    def keep_adding() -> None:
        try:
            for step in range(4000):
                voter.add(step * 0.001, [("AA1234BC", 0.9), ("KA7777AI", 0.8)])
        except BaseException as error:
            errors.append(error)

    worker = threading.Thread(target=keep_adding)
    worker.start()
    for _ in range(2000):
        voter.reset()
    worker.join()
    assert errors == []


def test_pages_are_served(client: TestClient) -> None:
    assert "Брама" in client.get("/").text
    assert "Номери для тесту камери" in client.get("/print").text


def test_unreadable_plate_on_photo_shows_driver_hint(server: FakeServer) -> None:
    blurry = [Reading("A?", 0.31, (40, 40, 260, 100), readable=False)]
    with make_client(blurry, server) as blurry_client:
        image = np.full((120, 300, 3), 180, dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", image)
        assert ok
        body = blurry_client.post("/api/photo", files={"file": ("snow.jpg", encoded.tobytes(), "image/jpeg")}).json()
    assert body["unreadable"] is True
    assert body["found"] == []
    assert body["event"]["reason"] == "unreadable_plate"
    assert body["event"]["message"] == "Протріть номерний знак або відкрийте ворота в додатку «Брама»"
    assert server.requests[-1][2] == {"plate": "?", "confidence": 0.0}


def test_state_reports_driver_hint_flag(client: TestClient) -> None:
    state = client.get("/api/state").json()
    assert state["unreadable"] is False
    assert state["unreadable_message"] == "Протріть номерний знак або відкрийте ворота в додатку «Брама»"
