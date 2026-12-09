import asyncio
import base64
import json
from collections.abc import Iterator

import cv2
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.backend import BackendClient, reason_text
from app.barriers import BarrierBoard, caption_for, format_plate
from app.camera import CameraWorker
from app.config import Settings
from app.recognizer import Reading, snapshot_jpeg
from app.service import JOURNAL_SIZE, PlateService
from app.voting import PlateVoter
from tests.fakes import ENTRY_KEY, EXIT_KEY, FakeServer, make_client

JPEG = b"\xff\xd8" + bytes(64) + b"\xff\xd9"
CLEAR = Reading("AA1234BC", 0.97, (10, 10, 120, 40))
BLURRY = Reading("", 0.0, (10, 10, 120, 40), readable=False)


class Clock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def call_backend(handler, action):
    async def scenario():
        client = BackendClient("http://backend.test", transport=httpx.MockTransport(handler))
        try:
            return await action(client)
        finally:
            await client.close()

    return asyncio.run(scenario())


def opened(event_id: str, **extra) -> dict:
    return {
        "id": event_id,
        "source": "app",
        "opened_at": "2026-12-09T10:00:00+00:00",
        "gate_direction": "entry",
        "driver": "Олександр С.",
        "plate_number": "AA1234BC",
        "guest": False,
        "guest_name": None,
    } | extra


def test_send_plate_attaches_photo_as_base64() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(201, json={"id": "e1", "decision": "opened", "reason": None})

    result = call_backend(handler, lambda client: client.send_plate(ENTRY_KEY, "AA1234BC", 0.97, JPEG))
    assert result["decision"] == "opened"
    assert bodies[0]["plate"] == "AA1234BC"
    assert base64.b64decode(bodies[0]["photo_jpeg_base64"], validate=True) == JPEG


@pytest.mark.parametrize("photo", [None, b"", b"\x89PNG\r\n\x1a\n", b"\xff\xd8" + bytes(512 * 1024)])
def test_send_plate_skips_missing_or_invalid_photo(photo: bytes | None) -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(201, json={"id": "e1", "decision": "denied", "reason": "unknown_plate"})

    call_backend(handler, lambda client: client.send_plate(ENTRY_KEY, "XX0000XX", 0.9, photo))
    assert bodies == [{"plate": "XX0000XX", "confidence": 0.9}]


def test_send_plate_retries_without_photo_when_backend_rejects_it() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if "photo_jpeg_base64" in body:
            return httpx.Response(422, json={"detail": "invalid_photo"})
        return httpx.Response(201, json={"id": "e1", "decision": "opened", "reason": None})

    result = call_backend(handler, lambda client: client.send_plate(ENTRY_KEY, "AA1234BC", 0.97, JPEG))
    assert result["decision"] == "opened"
    assert len(bodies) == 2
    assert "photo_jpeg_base64" not in bodies[1]


def test_gate_events_returns_valid_events_with_short_timeout() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"server_time": "2026-12-09T10:00:05+00:00", "events": [opened("a"), {"source": "app"}, "junk"]},
        )

    events = call_backend(handler, lambda client: client.gate_events(EXIT_KEY))
    assert events == [opened("a")]
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/device/api/v1/gate-events"
    assert seen[0].headers["X-Device-Key"] == EXIT_KEY
    assert seen[0].extensions["timeout"]["read"] == 3.0


@pytest.mark.parametrize(
    "reply",
    [
        lambda request: httpx.Response(401, json={"detail": "invalid_device_key"}),
        lambda request: httpx.Response(500, text="boom"),
        lambda request: httpx.Response(200, text="not json"),
        lambda request: httpx.Response(200, json={"events": "nope"}),
        lambda request: httpx.Response(200, json=["not", "an", "object"]),
    ],
)
def test_gate_events_returns_none_on_bad_answers(reply) -> None:
    assert call_backend(reply, lambda client: client.gate_events(ENTRY_KEY)) is None


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_gate_events_returns_none_when_backend_is_unreachable(error) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("down", request=request)

    assert call_backend(handler, lambda client: client.gate_events(ENTRY_KEY)) is None


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (
            201,
            {"id": "g1", "status": "opened", "source": "operator", "gate_direction": "entry"},
            {"id": "g1", "status": "opened", "reason": None, "gate_direction": "entry"},
        ),
        (
            201,
            {"id": "g2", "status": "failed", "source": "operator", "gate_direction": "exit"},
            {"id": "g2", "status": "failed", "reason": "controller_failed", "gate_direction": "exit"},
        ),
        (409, {"detail": "gate_unavailable"}, {"id": None, "status": "error", "reason": "gate_unavailable", "gate_direction": None}),
        (401, {"detail": "invalid_device_key"}, {"id": None, "status": "error", "reason": "invalid_device_key", "gate_direction": None}),
        (500, {"detail": "oops"}, {"id": None, "status": "error", "reason": "server_error", "gate_direction": None}),
    ],
)
def test_manual_open_maps_backend_answers(status: int, body: dict, expected: dict) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    assert call_backend(handler, lambda client: client.manual_open(ENTRY_KEY)) == expected
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/device/api/v1/gate/open"
    assert seen[0].headers["X-Device-Key"] == ENTRY_KEY
    assert seen[0].content == b""


def test_manual_open_reports_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    result = call_backend(handler, lambda client: client.manual_open(ENTRY_KEY))
    assert result == {"id": None, "status": "error", "reason": "network_error", "gate_direction": None}


def test_new_denial_reasons_have_texts() -> None:
    assert reason_text("denied", "blacklisted") == "Номер у чорному списку"
    assert reason_text("denied", "already_inside") == "Авто вже на парковці"


@pytest.mark.parametrize(
    ("event", "caption"),
    [
        ({"source": "app", "driver": "Олександр С.", "plate_number": None}, "Додаток · Олександр С."),
        ({"source": "app", "driver": "Олександр С.", "plate_number": "AA1234BC"}, "Додаток · Олександр С. · AA 1234 BC"),
        ({"source": "camera", "driver": "Олександр С.", "plate_number": "AA1234BC"}, "Камера · AA 1234 BC"),
        ({"source": "camera", "driver": "Олександр С.", "plate_number": "KA7777AI", "guest": True}, "Гість · KA 7777 AI"),
        ({"source": "camera", "plate_number": "B123XYZ"}, "Камера · B123XYZ"),
        ({"source": "admin", "driver": "Олександр С.", "plate_number": "AA1234BC"}, "Адміністратор"),
        ({"source": "operator", "driver": None, "plate_number": None}, "Оператор (вручну)"),
    ],
)
def test_captions(event: dict, caption: str) -> None:
    assert caption_for(event) == caption


def test_format_plate_only_touches_ukrainian_plates() -> None:
    assert format_plate("AA1234BC") == "AA 1234 BC"
    assert format_plate("AB12345") == "AB12345"
    assert format_plate("AA1234BCD") == "AA1234BCD"
    assert format_plate(None) == ""


def test_first_poll_is_ignored_and_new_events_open_once() -> None:
    board = BarrierBoard(5.0, clock=Clock())
    backlog = opened("old")
    assert board.absorb("entry", [backlog]) == []
    assert board.snapshot()["entry"]["open"] is False
    fresh = opened("new")
    assert board.absorb("entry", [backlog, fresh]) == [fresh]
    assert board.absorb("entry", [backlog, fresh]) == []
    entry = board.snapshot()["entry"]
    assert entry["open"] is True
    assert entry["openings"] == 1
    assert entry["event_id"] == "new"
    assert entry["caption"] == "Додаток · Олександр С. · AA 1234 BC"
    assert board.snapshot()["exit"]["open"] is False


def test_priming_happens_on_first_successful_poll_per_gate() -> None:
    board = BarrierBoard(5.0, clock=Clock())
    board.absorb("entry", [])
    board.mark_offline("exit")
    assert board.snapshot()["exit"]["online"] is False
    assert board.absorb("exit", [opened("before-restart")]) == []
    assert board.snapshot()["exit"]["online"] is True
    assert board.absorb("entry", [opened("live")]) == [opened("live")]
    assert board.absorb("exit", [opened("before-restart"), opened("after")]) == [opened("after")]


def test_seen_ids_memory_is_bounded() -> None:
    board = BarrierBoard(5.0, clock=Clock(), seen_limit=8)
    board.absorb("entry", [])
    for batch in range(20):
        board.absorb("entry", [opened(f"id-{batch}-{index}") for index in range(5)])
    assert board.seen_count() <= 8
    assert board.snapshot()["entry"]["openings"] == 100


def test_barrier_opens_extends_and_closes() -> None:
    clock = Clock(100.0)
    board = BarrierBoard(5.0, clock=clock)
    board.absorb("exit", [])
    board.absorb("exit", [opened("first", source="admin")])
    exit_barrier = board.snapshot()["exit"]
    assert exit_barrier["open"] is True
    assert exit_barrier["closes_in"] == 5.0
    assert exit_barrier["opened_at"] == "2026-12-09T10:00:00+00:00"
    assert exit_barrier["caption"] == "Адміністратор"
    clock.now = 103.0
    assert board.snapshot()["exit"]["closes_in"] == 2.0
    board.absorb("exit", [opened("first", source="admin"), opened("second", source="operator")])
    exit_barrier = board.snapshot()["exit"]
    assert exit_barrier["closes_in"] == 5.0
    assert exit_barrier["openings"] == 2
    assert exit_barrier["caption"] == "Оператор (вручну)"
    clock.now = 107.9
    assert board.snapshot()["exit"]["open"] is True
    clock.now = 108.0
    exit_barrier = board.snapshot()["exit"]
    assert exit_barrier["open"] is False
    assert exit_barrier["closes_in"] == 0.0
    assert exit_barrier["event_id"] == "second"


def test_open_now_is_not_repeated_by_the_poller() -> None:
    board = BarrierBoard(5.0, clock=Clock())
    board.absorb("entry", [])
    assert board.open_now("entry", {"id": "r1", "source": "operator"}) is True
    assert board.open_now("entry", {"id": "r1", "source": "operator"}) is False
    assert board.open_now("entry", {"source": "operator"}) is False
    assert board.absorb("entry", [opened("r1", source="operator")]) == []
    assert board.snapshot()["entry"]["openings"] == 1


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(server: FakeServer, clock: Clock) -> Iterator[TestClient]:
    server.gate_events[EXIT_KEY] = [opened("backlog", gate_direction="exit")]
    with make_client([CLEAR], server, clock=clock) as test_client:
        yield test_client


def poll(client: TestClient) -> None:
    client.portal.call(client.app.state.service.poll_gate_events_once)


def test_state_has_both_barriers_closed_at_start(client: TestClient, server: FakeServer) -> None:
    barriers = client.get("/api/state").json()["barriers"]
    assert set(barriers) == {"entry", "exit"}
    for barrier in barriers.values():
        assert barrier["open"] is False
        assert barrier["closes_in"] == 0.0
        assert barrier["online"] is True
        assert {"opened_at", "caption", "event_id", "openings", "open_seconds"} <= set(barrier)
    assert set(server.polls) == {ENTRY_KEY, EXIT_KEY}


def test_poller_raises_matching_barrier_for_new_events(client: TestClient, server: FakeServer, clock: Clock) -> None:
    server.gate_events[EXIT_KEY].append(opened("fresh", gate_direction="exit", source="app"))
    poll(client)
    barriers = client.get("/api/state").json()["barriers"]
    assert barriers["exit"]["open"] is True
    assert barriers["exit"]["event_id"] == "fresh"
    assert barriers["exit"]["caption"] == "Додаток · Олександр С. · AA 1234 BC"
    assert barriers["entry"]["open"] is False
    poll(client)
    assert client.get("/api/state").json()["barriers"]["exit"]["openings"] == 1
    clock.now += 5.0
    assert client.get("/api/state").json()["barriers"]["exit"]["open"] is False


def test_poller_survives_backend_outage(client: TestClient, server: FakeServer) -> None:
    server.offline = True
    poll(client)
    state = client.get("/api/state").json()
    assert state["barriers"]["entry"]["online"] is False
    assert state["barriers"]["exit"]["online"] is False
    server.offline = False
    server.gate_events[ENTRY_KEY].append(opened("after-outage"))
    poll(client)
    assert client.get("/api/state").json()["barriers"]["entry"]["open"] is True


def test_backlog_is_ignored_when_backend_comes_up_after_start(server: FakeServer) -> None:
    server.offline = True
    with make_client([], server) as late_client:
        assert late_client.get("/api/state").json()["barriers"]["entry"]["online"] is False
        server.offline = False
        server.gate_events[ENTRY_KEY] = [opened("while-down")]
        poll(late_client)
        assert late_client.get("/api/state").json()["barriers"]["entry"]["open"] is False
        server.gate_events[ENTRY_KEY].append(opened("live"))
        poll(late_client)
        assert late_client.get("/api/state").json()["barriers"]["entry"]["event_id"] == "live"


def test_follow_gate_events_keeps_running_after_unexpected_errors() -> None:
    class FlakyBackend:
        def __init__(self) -> None:
            self.calls = 0

        async def gate_events(self, api_key: str) -> list[dict]:
            self.calls += 1
            if self.calls <= 3:
                raise RuntimeError("unexpected")
            return []

    settings = Settings(
        _env_file=None,
        entry_camera_key=ENTRY_KEY,
        exit_camera_key=EXIT_KEY,
        camera_enabled=False,
        gate_poll_seconds=0.01,
    )
    backend = FlakyBackend()
    service = PlateService(settings, recognizer=None, backend=backend)

    async def scenario() -> bool:
        task = asyncio.create_task(service.follow_gate_events())
        await asyncio.sleep(0.25)
        alive = not task.done()
        task.cancel()
        return alive

    assert asyncio.run(scenario()) is True
    assert backend.calls >= 6
    assert service.barriers.snapshot()["entry"]["online"] is True


def test_manual_open_endpoint_raises_barrier_once(client: TestClient, server: FakeServer, clock: Clock) -> None:
    response = client.post("/api/gates/exit/open")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["message"] == "Ворота відкрито"
    assert server.opens == [EXIT_KEY]
    exit_barrier = client.get("/api/state").json()["barriers"]["exit"]
    assert exit_barrier["open"] is True
    assert exit_barrier["caption"] == "Оператор (вручну)"
    server.gate_events[EXIT_KEY].append(opened(body["id"], source="operator", driver=None, plate_number=None))
    poll(client)
    assert client.get("/api/state").json()["barriers"]["exit"]["openings"] == 1
    clock.now += 5.0
    assert client.get("/api/state").json()["barriers"]["exit"]["open"] is False


def test_manual_open_endpoint_uses_entry_key(client: TestClient, server: FakeServer) -> None:
    assert client.post("/api/gates/entry/open").json()["ok"] is True
    assert server.opens == [ENTRY_KEY]


def test_manual_open_endpoint_reports_failures(client: TestClient, server: FakeServer) -> None:
    server.maintenance = True
    body = client.post("/api/gates/entry/open").json()
    assert body["ok"] is False
    assert body["reason"] == "gate_unavailable"
    assert body["message"] == "Ворота на обслуговуванні"
    assert client.get("/api/state").json()["barriers"]["entry"]["open"] is False
    server.offline = True
    body = client.post("/api/gates/entry/open").json()
    assert body["ok"] is False
    assert body["message"] == "Немає зв’язку з сервером"


def test_manual_open_endpoint_rejects_unknown_gate_and_other_sites(client: TestClient, server: FakeServer) -> None:
    assert client.post("/api/gates/side/open").status_code == 404
    foreign = client.post("/api/gates/entry/open", headers={"Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert foreign.status_code == 403
    rebound = client.post(
        "/api/gates/entry/open",
        headers={"Host": "evil.example:8020", "Origin": "http://evil.example:8020", "Sec-Fetch-Site": "same-origin"},
    )
    assert rebound.status_code == 400
    assert server.opens == []


def test_camera_opening_raises_barrier_without_waiting_for_poll(client: TestClient, server: FakeServer) -> None:
    event = client.post("/api/manual", json={"plate": "AA1234BC"}).json()
    assert event["decision"] == "opened"
    entry = client.get("/api/state").json()["barriers"]["entry"]
    assert entry["open"] is True
    assert entry["caption"] == "Камера · AA 1234 BC"
    assert entry["event_id"] == "request-1"
    server.gate_events[ENTRY_KEY].append(opened("request-1", source="camera"))
    poll(client)
    assert client.get("/api/state").json()["barriers"]["entry"]["openings"] == 1
    client.post("/api/manual", json={"plate": "XX0000XX"})
    assert client.get("/api/state").json()["barriers"]["entry"]["openings"] == 1


def test_photo_event_keeps_thumbnail_for_journal(client: TestClient, server: FakeServer) -> None:
    image = np.full((720, 1280, 3), 190, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    event = client.post("/api/photo", files={"file": ("car.jpg", encoded.tobytes(), "image/jpeg")}).json()["event"]
    assert event["photo"] == f"/api/events/{event['id']}/photo"
    photo = client.get(event["photo"])
    assert photo.status_code == 200
    assert photo.headers["content-type"] == "image/jpeg"
    assert photo.content == base64.b64decode(server.requests[-1][2]["photo_jpeg_base64"])
    thumbnail = cv2.imdecode(np.frombuffer(photo.content, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert thumbnail.shape[:2] == (360, 640)
    assert client.get("/api/state").json()["events"][0]["photo"] == event["photo"]
    manual = client.post("/api/manual", json={"plate": "XX0000XX"}).json()
    assert manual["photo"] is None
    assert client.get("/api/events/unknown/photo").status_code == 404


def test_journal_keeps_a_bounded_number_of_photos() -> None:
    settings = Settings(_env_file=None, entry_camera_key=ENTRY_KEY, exit_camera_key=EXIT_KEY, camera_enabled=False)
    server = FakeServer()
    backend = BackendClient("http://backend.test", transport=httpx.MockTransport(server))
    service = PlateService(settings, recognizer=None, backend=backend)

    async def scenario() -> None:
        for _ in range(JOURNAL_SIZE + 5):
            await service.submit("XX0000XX", 0.9, "camera", JPEG)
        await backend.close()

    asyncio.run(scenario())
    assert len(service.photos) == JOURNAL_SIZE
    shown = service.state()["events"]
    assert len(shown) == JOURNAL_SIZE
    assert all(service.photo(event["id"]) == JPEG for event in shown)


def test_snapshot_is_downscaled_jpeg() -> None:
    big = snapshot_jpeg(np.full((1080, 1920, 3), 120, dtype=np.uint8))
    assert big.startswith(b"\xff\xd8")
    assert cv2.imdecode(np.frombuffer(big, dtype=np.uint8), cv2.IMREAD_COLOR).shape[:2] == (360, 640)
    small = snapshot_jpeg(np.full((240, 320, 3), 120, dtype=np.uint8))
    assert cv2.imdecode(np.frombuffer(small, dtype=np.uint8), cv2.IMREAD_COLOR).shape[:2] == (240, 320)
    assert snapshot_jpeg(None) == b""
    assert snapshot_jpeg(np.zeros((0, 0, 3), dtype=np.uint8)) == b""


def test_camera_hands_frame_snapshot_to_service() -> None:
    photos: dict[str, bytes] = {}
    worker = CameraWorker(
        recognizer=None,
        voter=PlateVoter(window_seconds=2.0, min_votes=3, resend_after_seconds=15.0),
        index=0,
        width=640,
        height=480,
        recognize_every_seconds=0.1,
        unreadable_after_seconds=2.0,
        on_decision=lambda decision, photo: photos.setdefault(decision.text, photo),
        on_unreadable=lambda now, photo: photos.setdefault("?", photo),
    )
    frame = np.full((480, 640, 3), 90, dtype=np.uint8)
    for step in range(5):
        worker.process(step * 0.1, [CLEAR], frame)
    for step in range(40):
        worker.process(10.0 + step * 0.1, [BLURRY], frame)
    assert photos["AA1234BC"].startswith(b"\xff\xd8")
    assert photos["?"].startswith(b"\xff\xd8")
