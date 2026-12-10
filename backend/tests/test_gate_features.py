import base64
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, text

from app.config import get_settings
from app.models.clients import (
    Client,
    Gate,
    GateOpenRequest,
    ParkingPresence,
    PlateBlacklistEntry,
    PlateRecognition,
    Vehicle,
)
from app.plate_text import display_plate
from app.services.gates import distance_m
from app.services.push import ExpoPushSender, PushMessage
from tests.admin_utils import ADMIN_API, admin_headers, audit_entries
from tests.conftest import DEFAULT_PASSWORD, DbHandles, Factory, RecordingPushSender, bearer, login_client, random_plate

JPEG = b"\xff\xd8" + bytes(range(256)) * 2 + b"\xff\xd9"


def tune(app: FastAPI, **changes: Any) -> None:
    current = app.dependency_overrides[get_settings]()
    updated = current.model_copy(update=changes)
    app.dependency_overrides[get_settings] = lambda: updated


async def ready_client(
    api: AsyncClient, factory: Factory, *, car: bool = False, **login: Any
) -> tuple[Client, dict[str, str]]:
    client = await factory.client()
    await factory.parking(client, await factory.vehicle(client) if car else None)
    tokens = await login_client(api, client, **login)
    return client, bearer(tokens)


async def put_on_spot_of(api: AsyncClient, headers: dict[str, str], current: Vehicle, replacement: Vehicle) -> None:
    spots = (await api.get("/api/v1/me", headers=headers)).json()["parking_spots"]
    spot_id = next(spot["id"] for spot in spots if spot["vehicle_id"] == str(current.id))
    moved = await api.put(
        f"/api/v1/me/parking-spots/{spot_id}", headers=headers, json={"vehicle_id": str(replacement.id)}
    )
    assert moved.status_code == 200, moved.text


async def open_by_app(api: AsyncClient, headers: dict[str, str], gate: Gate, **body: Any) -> dict[str, Any]:
    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def send_plate(api: AsyncClient, api_key: str, plate: str, **extra: Any) -> dict[str, Any]:
    response = await api.post(
        "/device/api/v1/plate-events",
        headers={"X-Device-Key": api_key},
        json={"plate": plate, "confidence": 0.95, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def kyiv_today(db: DbHandles) -> date:
    await db.clients.execute(text("RESET ROLE"))
    return await db.clients.scalar(text("SELECT (now() AT TIME ZONE 'Europe/Kyiv')::date"))


async def blacklist(db: DbHandles, plate: str) -> None:
    await db.clients.execute(text("RESET ROLE"))
    db.clients.add(PlateBlacklistEntry(plate_number=plate, reason="Тест"))
    await db.clients.commit()


async def presence_rows(db: DbHandles, client_id: uuid.UUID) -> list[ParkingPresence]:
    await db.clients.execute(text("RESET ROLE"))
    rows = list(
        await db.clients.scalars(
            select(ParkingPresence)
            .where(ParkingPresence.client_id == client_id)
            .order_by(ParkingPresence.entered_at, ParkingPresence.id)
            .execution_options(populate_existing=True)
        )
    )
    await db.clients.commit()
    return rows


async def push_tokens(db: DbHandles, client_id: uuid.UUID) -> list[str]:
    await db.clients.execute(text("RESET ROLE"))
    tokens = list(
        await db.clients.scalars(
            text("SELECT push_token FROM client_devices WHERE client_id = :id AND push_token IS NOT NULL ORDER BY 1"),
            {"id": client_id},
        )
    )
    await db.clients.commit()
    return tokens


def now_iso(shift: timedelta = timedelta()) -> str:
    return (datetime.now(UTC) + shift).isoformat()


def test_display_plate() -> None:
    assert display_plate("AA1234BC") == "AA 1234 BC"
    assert display_plate("AB1234") == "AB1234"


def test_distance_is_haversine() -> None:
    assert distance_m(50.45, 30.52, 50.45, 30.52) == 0
    assert 110_000 < distance_m(50.0, 30.0, 51.0, 30.0) < 112_000
    assert 60 < distance_m(50.450000, 30.520000, 50.450000, 30.520900) < 70


async def test_geofence_requires_location_and_distance(app: FastAPI, api: AsyncClient, factory: Factory) -> None:
    tune(app, gate_geofence_enabled=True, gate_open_cooldown_seconds=0)
    _, headers = await ready_client(api, factory, car=True)
    gate = await factory.gate()
    gates = (await api.get("/api/v1/gates", headers=headers)).json()
    assert next(item for item in gates if item["id"] == str(gate.id))["requires_location"] is True

    assert (await open_by_app(api, headers, gate))["denial_reason"] == "location_required"
    far = await open_by_app(
        api, headers, gate, latitude="50.460000", longitude="30.520000", location_accuracy_m=10, location_captured_at=now_iso()
    )
    assert far["status"] == "denied"
    assert far["denial_reason"] == "out_of_range"
    old = await open_by_app(
        api, headers, gate, latitude="50.450000", longitude="30.520000", location_captured_at=now_iso(-timedelta(minutes=10))
    )
    assert old["denial_reason"] == "location_required"
    future = await open_by_app(
        api, headers, gate, latitude="50.450000", longitude="30.520000", location_captured_at=now_iso(timedelta(minutes=10))
    )
    assert future["denial_reason"] == "location_required"
    undated = await open_by_app(api, headers, gate, latitude="50.450000", longitude="30.520000")
    assert undated["denial_reason"] == "location_required"
    naive = await api.post(
        f"/api/v1/gates/{gate.id}/open",
        headers=headers,
        json={"latitude": "50.450000", "longitude": "30.520000", "location_captured_at": "2026-12-09T10:00:00"},
    )
    assert naive.status_code == 422
    near = await open_by_app(
        api, headers, gate, latitude="50.450300", longitude="30.520000", location_accuracy_m=5, location_captured_at=now_iso()
    )
    assert near["status"] == "opened", near


async def test_geofence_accuracy_slack_is_capped(app: FastAPI, api: AsyncClient, factory: Factory) -> None:
    tune(app, gate_geofence_enabled=True, gate_open_cooldown_seconds=0, gate_location_accuracy_cap_m=100)
    _, headers = await ready_client(api, factory, car=True)
    gate = await factory.gate()
    within_slack = await open_by_app(
        api, headers, gate, latitude="50.451000", longitude="30.520000", location_accuracy_m=80, location_captured_at=now_iso()
    )
    assert within_slack["status"] == "opened"
    beyond_cap = await open_by_app(
        api, headers, gate, latitude="50.452000", longitude="30.520000", location_accuracy_m=5000, location_captured_at=now_iso()
    )
    assert beyond_cap["denial_reason"] == "out_of_range"


async def test_geofence_ignored_for_gates_without_coordinates(app: FastAPI, api: AsyncClient, factory: Factory) -> None:
    tune(app, gate_geofence_enabled=True)
    _, headers = await ready_client(api, factory, car=True)
    gate = await factory.gate(with_location=False)
    gates = (await api.get("/api/v1/gates", headers=headers)).json()
    assert next(item for item in gates if item["id"] == str(gate.id))["requires_location"] is False
    assert (await open_by_app(api, headers, gate))["status"] == "opened"


async def test_geofence_disabled_skips_location(api: AsyncClient, factory: Factory) -> None:
    _, headers = await ready_client(api, factory, car=True)
    gate = await factory.gate()
    gates = (await api.get("/api/v1/gates", headers=headers)).json()
    assert next(item for item in gates if item["id"] == str(gate.id))["requires_location"] is False
    assert (await open_by_app(api, headers, gate))["status"] == "opened"


async def test_app_open_denied_for_blacklisted_vehicle(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client, headers = await ready_client(api, factory)
    gate = await factory.gate()
    listed = await factory.vehicle(client)
    await factory.vehicle(client)
    clean = await factory.vehicle(client)
    await blacklist(db, listed.plate_number)

    assert (await open_by_app(api, headers, gate, vehicle_id=str(listed.id)))["denial_reason"] == "blacklisted"
    assert (await open_by_app(api, headers, gate))["denial_reason"] == "blacklisted"
    assert (await open_by_app(api, headers, gate, vehicle_id=str(clean.id)))["denial_reason"] == "no_parking_spot"
    await put_on_spot_of(api, headers, listed, clean)
    assert (await open_by_app(api, headers, gate))["status"] == "opened"


async def test_app_anti_passback(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    tune(app, gate_open_cooldown_seconds=0)
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")

    first = await open_by_app(api, headers, entry, vehicle_id=str(vehicle.id))
    assert first["status"] == "opened"
    again = await open_by_app(api, headers, entry, vehicle_id=str(vehicle.id))
    assert again["denial_reason"] == "already_inside"

    inside = (await api.get("/api/v1/presence", headers=headers)).json()
    assert [(item["subject"], item["plate_number"]) for item in inside] == [("vehicle", vehicle.plate_number)]

    left = await open_by_app(api, headers, exit_gate, vehicle_id=str(vehicle.id))
    assert left["status"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []
    rows = await presence_rows(db, client.id)
    assert rows[0].closed_by == "exit"
    assert str(rows[0].exit_request_id) == left["id"]

    assert (await open_by_app(api, headers, entry, vehicle_id=str(vehicle.id)))["status"] == "opened"


async def test_app_opening_tracks_car_on_spot(app: FastAPI, api: AsyncClient, factory: Factory) -> None:
    tune(app, gate_open_cooldown_seconds=0)
    _, headers = await ready_client(api, factory, car=True)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    both = await factory.gate()

    assert (await open_by_app(api, headers, entry))["status"] == "opened"
    assert (await open_by_app(api, headers, entry))["denial_reason"] == "already_inside"
    assert (await open_by_app(api, headers, both))["status"] == "opened"
    assert [item["subject"] for item in (await api.get("/api/v1/presence", headers=headers)).json()] == ["vehicle"]
    assert (await open_by_app(api, headers, exit_gate))["status"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []


async def test_camera_exit_closes_app_entry(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, exit_key = await factory.camera(exit_gate)

    assert (await open_by_app(api, headers, entry))["status"] == "opened"
    assert (await send_plate(api, exit_key, vehicle.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, client.id)
    assert [(row.subject, row.vehicle_id, row.closed_by) for row in rows] == [("vehicle", vehicle.id, "exit")]


async def test_guest_pass_lifecycle(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client, headers = await ready_client(api, factory)
    other, other_headers = await ready_client(api, factory, device_uid="TEST-DEVICE-2")
    today = await kyiv_today(db)
    plate = random_plate()

    created = await api.post(
        "/api/v1/guest-passes",
        headers=headers,
        json={"plate_number": f"{plate[:2]} {plate[2:6]} {plate[6:]}", "guest_name": "  Олена ", "valid_on": today.isoformat()},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["plate_number"] == plate
    assert body["guest_name"] == "Олена"
    assert body["state"] == "active"
    assert body["cancelled_at"] is None

    duplicate = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today.isoformat()}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "guest_pass_exists"

    tomorrow = await api.post(
        "/api/v1/guest-passes",
        headers=headers,
        json={"plate_number": plate, "valid_on": (today + timedelta(days=1)).isoformat()},
    )
    assert tomorrow.status_code == 201
    assert tomorrow.json()["state"] == "upcoming"

    listed = (await api.get("/api/v1/guest-passes", headers=headers)).json()
    assert [item["valid_on"] for item in listed] == [(today + timedelta(days=1)).isoformat(), today.isoformat()]
    assert (await api.get("/api/v1/guest-passes", headers=other_headers)).json() == []

    foreign = await api.delete(f"/api/v1/guest-passes/{body['id']}", headers=other_headers)
    assert foreign.status_code == 404
    assert foreign.json()["detail"] == "guest_pass_not_found"
    for _ in range(2):
        cancelled = await api.delete(f"/api/v1/guest-passes/{body['id']}", headers=headers)
        assert cancelled.status_code == 204
    states = {item["id"]: item["state"] for item in (await api.get("/api/v1/guest-passes", headers=headers)).json()}
    assert states[body["id"]] == "cancelled"

    again = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today.isoformat()}
    )
    assert again.status_code == 201
    assert other.id != client.id


@pytest.mark.parametrize("offset", [-1, 31])
async def test_guest_pass_date_window(api: AsyncClient, factory: Factory, db: DbHandles, offset: int) -> None:
    _, headers = await ready_client(api, factory)
    day = await kyiv_today(db) + timedelta(days=offset)
    response = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": random_plate(), "valid_on": day.isoformat()}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "guest_date_out_of_range"


async def test_guest_pass_rejects_registered_plate_and_limit(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, guest_pass_max_active=2)
    client, headers = await ready_client(api, factory)
    own = await factory.vehicle(client)
    foreign = await factory.vehicle(await factory.client())
    today = (await kyiv_today(db)).isoformat()

    registered = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": own.plate_number, "valid_on": today}
    )
    assert registered.status_code == 409
    assert registered.json()["detail"] == "plate_registered"

    other_car = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": foreign.plate_number, "valid_on": today}
    )
    assert other_car.status_code == 201

    await factory.vehicle(client)
    second_own = await factory.vehicle(client)
    ok = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": second_own.plate_number, "valid_on": today}
    )
    assert ok.status_code == 201, ok.text
    limited = await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": random_plate(), "valid_on": today})
    assert limited.status_code == 409
    assert limited.json()["detail"] == "guest_pass_limit_reached"
    bad_plate = await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": "!!", "valid_on": today})
    assert bad_plate.status_code == 422
    assert client.id is not None


async def test_camera_lets_guest_in_and_out(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles, push_sender: RecordingPushSender
) -> None:
    tune(app, plate_repeat_seconds=0)
    host, headers = await ready_client(api, factory, push_token="ExponentPushToken[host-device]")
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    created = await api.post(
        "/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "guest_name": "Олена", "valid_on": today}
    )
    guest_pass_id = created.json()["id"]

    entered = await send_plate(api, entry_key, plate)
    assert entered["decision"] == "opened"
    assert entered["guest"] is True
    assert entered["guest_name"] == "Олена"
    assert entered["driver"] == "Тест К."
    assert entered["plate_number"] == plate

    again = await send_plate(api, entry_key, plate)
    assert again["decision"] == "denied"
    assert again["reason"] == "already_inside"

    history = (await api.get("/api/v1/gate-requests", headers=headers)).json()
    assert {item["guest_pass_id"] for item in history} == {guest_pass_id}
    inside = (await api.get("/api/v1/presence", headers=headers)).json()
    assert [(item["subject"], item["guest_name"]) for item in inside] == [("guest", "Олена")]

    await api.delete(f"/api/v1/guest-passes/{guest_pass_id}", headers=headers)
    left = await send_plate(api, exit_key, plate)
    assert left["decision"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []

    bodies = [message.body for message in push_sender.sent]
    assert len(bodies) == 2
    assert bodies[0].startswith(f"Гість Олена ({display_plate(plate)}) заїхав на парковку о ")
    assert bodies[1].startswith(f"Гість Олена ({display_plate(plate)}) виїхав з парковки о ")
    assert {message.token for message in push_sender.sent} == {"ExponentPushToken[host-device]"}
    assert host.id is not None


async def test_camera_ignores_guest_pass_for_other_day(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await ready_client(api, factory)
    gate = await factory.gate(direction="entry")
    _, api_key = await factory.camera(gate)
    plate = random_plate()
    tomorrow = (await kyiv_today(db) + timedelta(days=1)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": tomorrow})
    result = await send_plate(api, api_key, plate)
    assert result["decision"] == "denied"
    assert result["reason"] == "unknown_plate"
    assert result["guest"] is False


async def test_camera_guest_needs_host_resident(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    host = await factory.client()
    headers = bearer(await login_client(api, host))
    gate = await factory.gate(direction="entry")
    _, api_key = await factory.camera(gate)
    plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today})
    result = await send_plate(api, api_key, plate)
    assert result["decision"] == "denied"
    assert result["reason"] == "no_parking_spot"
    assert result["guest"] is True


async def test_camera_blacklist(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    stranger = random_plate()
    gate = await factory.gate(direction="entry")
    _, api_key = await factory.camera(gate)
    await blacklist(db, vehicle.plate_number)
    await blacklist(db, stranger)

    known = await send_plate(api, api_key, vehicle.plate_number)
    assert known["decision"] == "denied"
    assert known["reason"] == "blacklisted"
    assert known["gate_request_id"] is not None

    unknown = await send_plate(api, api_key, stranger)
    assert unknown["decision"] == "denied"
    assert unknown["reason"] == "blacklisted"
    assert unknown["plate_number"] == stranger
    assert unknown["gate_request_id"] is None


async def test_camera_anti_passback_and_push(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles, push_sender: RecordingPushSender
) -> None:
    tune(app, plate_repeat_seconds=0)
    client, _ = await ready_client(api, factory, push_token="ExponentPushToken[owner]")
    await login_client(api, client, device_uid="TEST-DEVICE-OLD", push_token="not-an-expo-token")
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    _, api_key = await factory.camera(entry)

    assert (await send_plate(api, api_key, vehicle.plate_number))["decision"] == "opened"
    second = await send_plate(api, api_key, vehicle.plate_number)
    assert second["reason"] == "already_inside"
    rows = await presence_rows(db, client.id)
    assert [(row.subject, row.vehicle_id, row.exited_at) for row in rows] == [("vehicle", vehicle.id, None)]
    assert [message.token for message in push_sender.sent] == ["ExponentPushToken[owner]"]
    assert push_sender.sent[0].title == "Брама"
    assert push_sender.sent[0].body.startswith(f"Ваше авто {display_plate(vehicle.plate_number)} заїхало на парковку о ")


async def test_push_disabled_sends_nothing(
    app: FastAPI, api: AsyncClient, factory: Factory, push_sender: RecordingPushSender
) -> None:
    tune(app, push_notifications_enabled=False)
    client, _ = await ready_client(api, factory, push_token="ExponentPushToken[quiet]")
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    assert (await send_plate(api, api_key, vehicle.plate_number))["decision"] == "opened"
    assert push_sender.sent == []


async def test_push_token_endpoints_and_logout(
    api: AsyncClient, factory: Factory, db: DbHandles, push_sender: RecordingPushSender
) -> None:
    client = await factory.client()
    await factory.parking(client)
    tokens = await login_client(api, client)
    headers = bearer(tokens)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    assert (await api.put("/api/v1/me/push-token", headers=headers, json={"push_token": ""})).status_code == 422
    assert (await api.put("/api/v1/me/push-token", headers=headers, json={"push_token": "ExpoPushToken[x1]"})).status_code == 204
    await send_plate(api, api_key, vehicle.plate_number)
    assert [message.token for message in push_sender.sent] == ["ExpoPushToken[x1]"]

    assert (await api.delete("/api/v1/me/push-token", headers=headers)).status_code == 204
    await db.clients.execute(text("RESET ROLE"))
    tokens_left = await db.clients.scalar(
        text("SELECT count(push_token) FROM client_devices WHERE client_id = :id"), {"id": client.id}
    )
    await db.clients.commit()
    assert tokens_left == 0

    assert (await api.put("/api/v1/me/push-token", headers=headers, json={"push_token": "ExpoPushToken[x2]"})).status_code == 204
    assert (await api.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    await db.clients.execute(text("RESET ROLE"))
    tokens_left = await db.clients.scalar(
        text("SELECT count(push_token) FROM client_devices WHERE client_id = :id"), {"id": client.id}
    )
    await db.clients.commit()
    assert tokens_left == 0


async def test_photo_is_stored_and_served_to_admin(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    photo = base64.b64encode(JPEG).decode("ascii")
    event = await send_plate(api, api_key, random_plate(), photo_jpeg_base64=photo)
    unreadable = await send_plate(api, api_key, "#?!", photo_jpeg_base64=photo)
    plain = await send_plate(api, api_key, random_plate())

    _, headers = await admin_headers(api, factory)
    journal = await api.get(f"{ADMIN_API}/plate-recognitions", headers=headers, params={"gate_id": str(gate.id)})
    assert journal.status_code == 200, journal.text
    flags = {item["id"]: item["has_photo"] for item in journal.json()["items"]}
    assert flags == {event["id"]: True, unreadable["id"]: True, plain["id"]: False}

    image = await api.get(f"{ADMIN_API}/plate-recognitions/{event['id']}/photo", headers=headers)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content == JPEG
    missing = await api.get(f"{ADMIN_API}/plate-recognitions/{plain['id']}/photo", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "photo_not_found"

    denied = await api.get(f"{ADMIN_API}/plate-recognitions", headers={"Authorization": "Bearer nope"})
    assert denied.status_code == 401


@pytest.mark.parametrize(
    "photo",
    [
        "not base64!",
        base64.b64encode(b"\x89PNG" + bytes(200)).decode("ascii"),
        base64.b64encode(b"\xff\xd8" + bytes(10)).decode("ascii"),
        base64.b64encode(b"\xff\xd8" + bytes(512 * 1024)).decode("ascii"),
    ],
)
async def test_bad_photos_are_rejected(api: AsyncClient, factory: Factory, photo: str) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    response = await api.post(
        "/device/api/v1/plate-events",
        headers={"X-Device-Key": api_key},
        json={"plate": random_plate(), "confidence": 0.9, "photo_jpeg_base64": photo},
    )
    assert response.status_code == 422


async def test_journal_filters(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    plate = random_plate()
    await send_plate(api, api_key, plate)
    await send_plate(api, api_key, "#?!")
    _, headers = await admin_headers(api, factory, role="operator")
    by_plate = await api.get(
        f"{ADMIN_API}/plate-recognitions", headers=headers, params={"gate_id": str(gate.id), "plate": plate[2:6]}
    )
    assert [item["plate_number"] for item in by_plate.json()["items"]] == [plate]
    ignored = await api.get(
        f"{ADMIN_API}/plate-recognitions", headers=headers, params={"gate_id": str(gate.id), "decision": "ignored"}
    )
    assert ignored.json()["total"] == 1
    assert ignored.json()["items"][0]["reason"] == "unreadable_plate"


async def test_gate_events_show_every_source(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    other_gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    _, other_key = await factory.camera(other_gate)
    device_headers = {"X-Device-Key": api_key}

    by_app = await open_by_app(api, headers, gate, vehicle_id=str(vehicle.id))
    by_operator = await api.post("/device/api/v1/gate/open", headers=device_headers)
    assert by_operator.status_code == 201, by_operator.text
    assert by_operator.json()["status"] == "opened"
    assert by_operator.json()["source"] == "operator"
    _, admin = await admin_headers(api, factory)
    by_admin = await api.post(f"{ADMIN_API}/gates/{gate.id}/open", headers=admin)
    assert by_admin.status_code == 201, by_admin.text
    await open_by_app(api, headers, other_gate)

    response = await api.get("/device/api/v1/gate-events", headers=device_headers)
    assert response.status_code == 200, response.text
    events = response.json()["events"]
    assert [(event["id"], event["source"]) for event in events] == [
        (by_app["id"], "app"),
        (by_operator.json()["id"], "operator"),
        (by_admin.json()["id"], "admin"),
    ]
    assert events[0]["driver"] == "Тест К."
    assert events[0]["plate_number"] == vehicle.plate_number
    assert events[1]["driver"] is None
    assert events[1]["plate_number"] is None
    assert {event["guest"] for event in events} == {False}

    other = (await api.get("/device/api/v1/gate-events", headers={"X-Device-Key": other_key})).json()["events"]
    assert len(other) == 1
    assert (await api.get("/device/api/v1/gate-events")).status_code == 401

    await db.clients.execute(text("RESET ROLE"))
    stored = await db.clients.scalar(select(GateOpenRequest).where(GateOpenRequest.id == uuid.UUID(by_admin.json()["id"])))
    await db.clients.commit()
    assert stored.client_id is None
    assert stored.admin_id is not None
    assert stored.source == "admin"


async def test_gate_events_window(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    response = await api.post("/device/api/v1/gate/open", headers={"X-Device-Key": api_key})
    request_id = uuid.UUID(response.json()["id"])
    await db.clients.execute(text("RESET ROLE"))
    await db.clients.execute(
        text(
            "UPDATE gate_open_requests SET requested_at = requested_at - interval '1 minute',"
            " resolved_at = resolved_at - interval '1 minute' WHERE id = :id"
        ),
        {"id": request_id},
    )
    await db.clients.commit()
    events = (await api.get("/device/api/v1/gate-events", headers={"X-Device-Key": api_key})).json()["events"]
    assert events == []


async def test_manual_open_respects_gate_status(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate(status="maintenance")
    _, api_key = await factory.camera(gate)
    response = await api.post("/device/api/v1/gate/open", headers={"X-Device-Key": api_key})
    assert response.status_code == 409
    assert response.json()["detail"] == "gate_unavailable"
    _, admin = await admin_headers(api, factory)
    by_admin = await api.post(f"{ADMIN_API}/gates/{gate.id}/open", headers=admin)
    assert by_admin.status_code == 409
    missing = await api.post(f"{ADMIN_API}/gates/{uuid.uuid4()}/open", headers=admin)
    assert missing.status_code == 404


async def test_admin_manual_open_is_audited(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    gate = await factory.gate()
    _, headers = await admin_headers(api, factory, role="operator")
    response = await api.post(f"{ADMIN_API}/gates/{gate.id}/open", headers=headers)
    assert response.status_code == 201, response.text
    entries = await audit_entries(db, action="gate.open", entity_id=str(gate.id))
    assert len(entries) == 1
    assert entries[0].details["request_id"] == response.json()["id"]

    listed = await api.get(f"{ADMIN_API}/gate-requests", headers=headers, params={"gate_id": str(gate.id), "source": "admin"})
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [response.json()["id"]]
    assert listed.json()["items"][0]["client_id"] is None


async def test_admin_blacklist_crud(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    admin, headers = await admin_headers(api, factory)
    plate = random_plate()
    created = await api.post(
        f"{ADMIN_API}/blacklist",
        headers=headers,
        json={"plate_number": f"{plate[:2]}-{plate[2:6]}-{plate[6:]}", "reason": " Борг "},
    )
    assert created.status_code == 201, created.text
    entry = created.json()
    assert entry["plate_number"] == plate
    assert entry["reason"] == "Борг"
    assert entry["created_by"] == str(admin.id)

    duplicate = await api.post(f"{ADMIN_API}/blacklist", headers=headers, json={"plate_number": plate, "reason": "x"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "plate_already_blacklisted"

    found = await api.get(f"{ADMIN_API}/blacklist", headers=headers, params={"q": plate[2:6]})
    assert plate in [item["plate_number"] for item in found.json()["items"]]

    updated = await api.patch(f"{ADMIN_API}/blacklist/{entry['id']}", headers=headers, json={"reason": "Інше"})
    assert updated.status_code == 200
    assert updated.json()["reason"] == "Інше"

    _, operator = await admin_headers(api, factory, role="operator")
    assert (await api.get(f"{ADMIN_API}/blacklist", headers=operator)).status_code == 200
    forbidden = await api.delete(f"{ADMIN_API}/blacklist/{entry['id']}", headers=operator)
    assert forbidden.status_code == 403

    assert (await api.delete(f"{ADMIN_API}/blacklist/{entry['id']}", headers=headers)).status_code == 204
    assert (await api.delete(f"{ADMIN_API}/blacklist/{entry['id']}", headers=headers)).status_code == 404
    actions = [item.action for item in await audit_entries(db, entity_id=entry["id"])]
    assert actions == ["blacklist.add", "blacklist.update", "blacklist.remove"]


async def test_admin_presence_list_and_close(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    tune(app, gate_open_cooldown_seconds=0)
    client, client_headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    await open_by_app(api, client_headers, entry, vehicle_id=str(vehicle.id))

    _, operator = await admin_headers(api, factory, role="operator")
    listed = await api.get(f"{ADMIN_API}/presence", headers=operator, params={"client_id": str(client.id)})
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [(item["plate_number"], item["client_name"]) for item in items] == [(vehicle.plate_number, "Тест Клієнт")]
    assert (await api.post(f"{ADMIN_API}/presence/{items[0]['id']}/close", headers=operator)).status_code == 403

    _, manager = await admin_headers(api, factory, role="manager")
    closed = await api.post(f"{ADMIN_API}/presence/{items[0]['id']}/close", headers=manager)
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed_by"] == "admin"
    assert closed.json()["exited_at"] is not None
    again = await api.post(f"{ADMIN_API}/presence/{items[0]['id']}/close", headers=manager)
    assert again.status_code == 409
    assert again.json()["detail"] == "presence_already_closed"
    assert (await api.post(f"{ADMIN_API}/presence/{uuid.uuid4()}/close", headers=manager)).status_code == 404

    history = await api.get(
        f"{ADMIN_API}/presence", headers=manager, params={"client_id": str(client.id), "inside": "false"}
    )
    assert history.json()["total"] == 1
    assert (await open_by_app(api, client_headers, entry, vehicle_id=str(vehicle.id)))["status"] == "opened"


async def test_device_role_reads_only_event_columns(db: DbHandles) -> None:
    await db.clients.execute(text("SET ROLE devices_api"))
    try:
        with pytest.raises(Exception, match="permission denied"):
            await db.clients.execute(text("SELECT client_latitude FROM gate_open_requests LIMIT 1"))
    finally:
        await db.clients.rollback()
        await db.clients.execute(text("RESET ROLE"))


async def test_recognition_keeps_guest_link(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await ready_client(api, factory)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    guest_pass = (
        await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today})
    ).json()
    event = await send_plate(api, api_key, plate)
    await db.clients.execute(text("RESET ROLE"))
    stored = await db.clients.get(PlateRecognition, uuid.UUID(event["id"]))
    await db.clients.commit()
    assert str(stored.guest_pass_id) == guest_pass["id"]
    assert stored.vehicle_id is None


async def test_camera_read_after_app_opening_is_same_passage(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles, push_sender: RecordingPushSender
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory, push_token="ExpoPushToken[driver]")
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)

    opened = await open_by_app(api, headers, entry)
    seen = await send_plate(api, entry_key, vehicle.plate_number)
    assert seen["decision"] == "opened"
    assert seen["gate_request_id"] not in (None, opened["id"])
    assert push_sender.sent == []
    rows = await presence_rows(db, client.id)
    assert [(row.subject, row.vehicle_id, str(row.entry_request_id)) for row in rows] == [
        ("vehicle", vehicle.id, opened["id"])
    ]
    events = await api.get("/device/api/v1/gate-events", headers={"X-Device-Key": entry_key})
    assert {opened["id"], seen["gate_request_id"]} <= {item["id"] for item in events.json()["events"]}
    assert (await send_plate(api, entry_key, vehicle.plate_number))["reason"] == "already_inside"

    assert (await send_plate(api, exit_key, vehicle.plate_number))["decision"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []
    assert (await open_by_app(api, headers, entry))["status"] == "opened"


async def test_camera_exit_closes_entry_made_for_other_car(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    chosen = await factory.vehicle(client)
    driven = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)

    opened = await open_by_app(api, headers, entry, vehicle_id=str(chosen.id))
    assert (await send_plate(api, entry_key, driven.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, client.id)
    assert [(row.vehicle_id, row.plate_number) for row in rows] == [(driven.id, driven.plate_number)]
    assert (await send_plate(api, exit_key, driven.plate_number))["decision"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []
    later = await send_plate(api, entry_key, chosen.plate_number)
    assert later["decision"] == "opened"
    assert later["gate_request_id"] != opened["id"]


async def test_guest_cannot_reenter_on_new_pass_while_inside(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, plate_repeat_seconds=0)
    host, headers = await ready_client(api, factory)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    first = (await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today})).json()

    assert (await send_plate(api, entry_key, plate))["decision"] == "opened"
    await api.delete(f"/api/v1/guest-passes/{first['id']}", headers=headers)
    second = await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today})
    assert second.status_code == 201
    assert (await send_plate(api, entry_key, plate))["reason"] == "already_inside"

    assert (await send_plate(api, exit_key, plate))["decision"] == "opened"
    rows = await presence_rows(db, host.id)
    assert [(str(row.guest_pass_id), row.closed_by) for row in rows] == [(first["id"], "exit")]
    assert (await send_plate(api, entry_key, plate))["decision"] == "opened"


async def test_reregistered_vehicle_is_still_inside(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)

    assert (await send_plate(api, entry_key, vehicle.plate_number))["decision"] == "opened"
    assert (await api.delete(f"/api/v1/vehicles/{vehicle.id}", headers=headers)).status_code == 204
    added = await api.post("/api/v1/vehicles", headers=headers, json={"plate_number": vehicle.plate_number})
    assert added.status_code == 201, added.text

    assert (await send_plate(api, entry_key, vehicle.plate_number))["reason"] == "already_inside"
    assert (await send_plate(api, exit_key, vehicle.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, client.id)
    assert [(row.vehicle_id, row.closed_by) for row in rows] == [(None, "exit")]


async def test_cars_inside_can_always_leave(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    tune(app, plate_repeat_seconds=0)
    host, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(host)
    parked_elsewhere = await factory.vehicle(host)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    guest_plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": guest_plate, "valid_on": today})

    assert (await send_plate(api, entry_key, vehicle.plate_number))["decision"] == "opened"
    assert (await send_plate(api, entry_key, guest_plate))["decision"] == "opened"
    await blacklist(db, vehicle.plate_number)
    await blacklist(db, parked_elsewhere.plate_number)
    await db.clients.execute(text("UPDATE clients SET status = 'blocked' WHERE id = :id"), {"id": host.id})
    await db.clients.commit()

    assert (await send_plate(api, exit_key, vehicle.plate_number))["decision"] == "opened"
    assert (await send_plate(api, exit_key, guest_plate))["decision"] == "opened"
    stranger = await send_plate(api, exit_key, parked_elsewhere.plate_number)
    assert stranger["decision"] == "denied"
    assert stranger["reason"] == "client_inactive"
    assert all(row.exited_at is not None for row in await presence_rows(db, host.id))


async def test_app_exit_ignores_blacklist_for_car_inside(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0)
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")

    assert (await open_by_app(api, headers, entry, vehicle_id=str(vehicle.id)))["status"] == "opened"
    await blacklist(db, vehicle.plate_number)
    assert (await open_by_app(api, headers, exit_gate, vehicle_id=str(vehicle.id)))["status"] == "opened"
    assert (await open_by_app(api, headers, exit_gate, vehicle_id=str(vehicle.id)))["denial_reason"] == "blacklisted"


async def test_camera_openings_do_not_rate_limit_app(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=60, plate_repeat_seconds=0)
    _, headers = await ready_client(api, factory, car=True)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": plate, "valid_on": today})

    assert (await send_plate(api, api_key, plate))["decision"] == "opened"
    assert (await open_by_app(api, headers, gate))["status"] == "opened"
    assert (await open_by_app(api, headers, gate))["denial_reason"] == "rate_limited"


async def test_app_without_vehicle_blocked_while_car_inside(
    app: FastAPI, api: AsyncClient, factory: Factory
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    vehicle = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    _, api_key = await factory.camera(entry)

    assert (await send_plate(api, api_key, vehicle.plate_number))["decision"] == "opened"
    assert (await open_by_app(api, headers, entry))["denial_reason"] == "already_inside"


async def test_revoked_devices_lose_push_tokens(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client = await factory.client()
    current = await login_client(api, client, device_uid="CURRENT", push_token="ExpoPushToken[current]")
    await login_client(api, client, device_uid="LOST", push_token="ExpoPushToken[lost]")

    changed = await api.post(
        "/api/v1/me/password",
        headers=bearer(current),
        json={"current_password": DEFAULT_PASSWORD, "new_password": "NewPassw0rd"},
    )
    assert changed.status_code == 204
    assert await push_tokens(db, client.id) == ["ExpoPushToken[current]"]

    _, admin = await admin_headers(api, factory)
    reset = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=admin, json={"password": "OtherPassw0rd"})
    assert reset.status_code == 200, reset.text
    assert await push_tokens(db, client.id) == []


async def test_push_failure_never_breaks_plate_event(
    api: AsyncClient, factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> list[PushMessage]:
        raise RuntimeError("push storage is down")

    monkeypatch.setattr("app.api.device.plates.push_messages", broken)
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    assert (await send_plate(api, api_key, vehicle.plate_number))["decision"] == "opened"


async def test_expo_sender_survives_bad_url() -> None:
    await ExpoPushSender("not a url").send([PushMessage(token="ExpoPushToken[x]", title="Брама", body="Тест")])


async def test_camera_exit_fixes_app_exit_for_other_car(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    stays = await factory.vehicle(client)
    leaves = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    assert (await open_by_app(api, headers, entry))["status"] == "opened"
    assert (await send_plate(api, entry_key, leaves.plate_number))["decision"] == "opened"
    assert (await send_plate(api, entry_key, stays.plate_number))["decision"] == "opened"

    await open_by_app(api, headers, exit_gate, vehicle_id=str(stays.id))
    assert (await send_plate(api, exit_key, leaves.plate_number))["decision"] == "opened"
    inside = {(row.vehicle_id, row.exited_at is None) for row in await presence_rows(db, client.id)}
    assert {(vehicle_id, still) for vehicle_id, still in inside if still} == {(stays.id, True)}
    assert (leaves.id, False) in inside
    assert [item["plate_number"] for item in (await api.get("/api/v1/presence", headers=headers)).json()] == [
        stays.plate_number
    ]


async def test_blacklisted_car_after_app_opening_is_logged_as_denied(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    clean = await factory.vehicle(client)
    listed = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    _, entry_key = await factory.camera(entry)
    await blacklist(db, listed.plate_number)

    await open_by_app(api, headers, entry, vehicle_id=str(clean.id))
    seen = await send_plate(api, entry_key, listed.plate_number)
    assert seen["decision"] == "denied"
    assert seen["reason"] == "blacklisted"


async def test_guest_pass_for_someone_elses_car_wins_at_entry(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles, push_sender: RecordingPushSender
) -> None:
    tune(app, plate_repeat_seconds=0)
    host, headers = await ready_client(api, factory, push_token="ExpoPushToken[host]")
    owner = await factory.client()
    car = await factory.vehicle(owner)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": car.plate_number, "valid_on": today})

    entered = await send_plate(api, entry_key, car.plate_number)
    assert entered["decision"] == "opened"
    assert entered["guest"] is True
    left = await send_plate(api, exit_key, car.plate_number)
    assert left["decision"] == "opened"
    assert left["guest"] is True
    assert [message.token for message in push_sender.sent] == ["ExpoPushToken[host]", "ExpoPushToken[host]"]


async def test_guest_read_after_host_tap_takes_over_host_row(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    host, headers = await ready_client(api, factory)
    car = await factory.vehicle(host)
    entry = await factory.gate(direction="entry")
    _, entry_key = await factory.camera(entry)
    guest_plate = random_plate()
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=headers, json={"plate_number": guest_plate, "valid_on": today})

    await open_by_app(api, headers, entry, vehicle_id=str(car.id))
    assert (await send_plate(api, entry_key, guest_plate))["decision"] == "opened"
    assert (await send_plate(api, entry_key, car.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, host.id)
    assert sorted((row.subject, row.plate_number) for row in rows) == sorted(
        [("guest", guest_plate), ("vehicle", car.plate_number)]
    )


async def test_two_app_openings_match_the_cars_read(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    first = await factory.vehicle(client)
    second = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    _, entry_key = await factory.camera(entry)

    assert (await open_by_app(api, headers, entry, vehicle_id=str(first.id)))["status"] == "opened"
    assert (await open_by_app(api, headers, entry, vehicle_id=str(second.id)))["status"] == "opened"
    assert (await send_plate(api, entry_key, first.plate_number))["decision"] == "opened"
    assert (await send_plate(api, entry_key, second.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, client.id)
    assert sorted(row.vehicle_id for row in rows) == sorted([first.id, second.id])


async def test_app_exit_for_wrong_car_is_undone_for_untracked_car(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    tracked = await factory.vehicle(client)
    untracked = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    assert (await send_plate(api, entry_key, tracked.plate_number))["decision"] == "opened"

    await open_by_app(api, headers, exit_gate, vehicle_id=str(tracked.id))
    assert (await send_plate(api, exit_key, untracked.plate_number))["decision"] == "opened"
    rows = await presence_rows(db, client.id)
    assert [(row.vehicle_id, row.exited_at) for row in rows] == [(tracked.id, None)]


async def test_reopen_skips_rows_that_clash(app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    host, host_headers = await ready_client(api, factory)
    owner, owner_headers = await ready_client(api, factory)
    shared = await factory.vehicle(owner)
    other = await factory.vehicle(owner)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    today = (await kyiv_today(db)).isoformat()
    await api.post("/api/v1/guest-passes", headers=host_headers, json={"plate_number": shared.plate_number, "valid_on": today})

    assert (await send_plate(api, entry_key, shared.plate_number))["guest"] is True
    await open_by_app(api, owner_headers, exit_gate, vehicle_id=str(shared.id))
    assert (await send_plate(api, entry_key, shared.plate_number))["decision"] == "opened"
    assert (await send_plate(api, exit_key, other.plate_number))["decision"] == "opened"
    inside = [row for row in await presence_rows(db, host.id) if row.exited_at is None]
    assert len(inside) == 1


async def test_reread_at_exit_does_not_close_other_car(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    left = await factory.vehicle(client)
    await factory.vehicle(client)
    parked = await factory.vehicle(client)
    entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(entry)
    _, exit_key = await factory.camera(exit_gate)
    assert (await send_plate(api, entry_key, left.plate_number))["decision"] == "opened"
    await put_on_spot_of(api, headers, left, parked)
    assert (await open_by_app(api, headers, entry, vehicle_id=str(parked.id)))["status"] == "opened"

    assert (await send_plate(api, exit_key, left.plate_number))["decision"] == "opened"
    reread = await send_plate(api, exit_key, left.plate_number)
    assert (reread["decision"], reread["reason"]) == ("denied", "no_parking_spot")
    rows = {row.vehicle_id: row.exited_at for row in await presence_rows(db, client.id)}
    assert rows[parked.id] is None
    assert rows[left.id] is not None


async def test_guessed_row_is_not_reopened_after_exit(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0)
    client, headers = await ready_client(api, factory)
    remembered = await factory.vehicle(client)
    driven = await factory.vehicle(client)
    side_entry = await factory.gate(direction="entry")
    main_entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, main_key = await factory.camera(main_entry)
    _, exit_key = await factory.camera(exit_gate)

    await open_by_app(api, headers, side_entry, vehicle_id=str(remembered.id))
    await open_by_app(api, headers, exit_gate, vehicle_id=str(remembered.id))
    assert (await send_plate(api, exit_key, driven.plate_number))["decision"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []
    assert (await send_plate(api, main_key, remembered.plate_number))["decision"] == "opened"


async def test_quick_return_without_vehicle_still_closes_on_exit(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    tune(app, gate_open_cooldown_seconds=0, plate_repeat_seconds=0, gate_passage_window_seconds=0)
    client, headers = await ready_client(api, factory)
    car = await factory.vehicle(client)
    camera_entry = await factory.gate(direction="entry")
    side_entry = await factory.gate(direction="entry")
    exit_gate = await factory.gate(direction="exit")
    _, entry_key = await factory.camera(camera_entry)
    _, exit_key = await factory.camera(exit_gate)

    assert (await send_plate(api, entry_key, car.plate_number))["decision"] == "opened"
    assert (await send_plate(api, exit_key, car.plate_number))["decision"] == "opened"
    assert (await open_by_app(api, headers, side_entry))["status"] == "opened"
    assert (await send_plate(api, exit_key, car.plate_number))["decision"] == "opened"
    assert (await api.get("/api/v1/presence", headers=headers)).json() == []
    assert (await open_by_app(api, headers, side_entry))["status"] == "opened"
