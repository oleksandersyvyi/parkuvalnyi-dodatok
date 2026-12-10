import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select, text

from app.config import get_settings
from app.models.clients import Gate, GateDevice, GateOpenRequest, PlateRecognition
from app.plate_text import plate_candidates, registered_plate
from app.services.gates import get_gate_controller
from app.services.plates import read_plate
from tests.conftest import DbHandles, Factory, bearer, login_client


class BrokenController:
    def __init__(self, raises: bool) -> None:
        self.raises = raises

    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool:
        if self.raises:
            raise TimeoutError("controller did not answer")
        return False


def camera_headers(api_key: str) -> dict[str, str]:
    return {"X-Device-Key": api_key}


async def send_plate(api: AsyncClient, api_key: str, plate: str, confidence: float = 0.93) -> dict:
    response = await api.post(
        "/device/api/v1/plate-events",
        headers=camera_headers(api_key),
        json={"plate": plate, "confidence": confidence},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("AA1234BC", "AA1234BC"),
        ("aa 1234-bc", "AA1234BC"),
        ("АА1234ВС", "AA1234BC"),
        ("AA12З4BC", None),
        ("AAI234BC", "AA1234BC"),
        ("AA12O4BC", "AA1204BC"),
        ("4A1234B8", "AA1234BB"),
        ("KA7777AI", "KA7777AI"),
        ("K47777AI", "KA7777AI"),
        ("B01234AA", "BO1234AA"),
        ("AA1T34BC", "AA1T34BC"),
        ("0A12S4B8", "0A12S4B8"),
        ("AB1234", "AB1234"),
        ("!!", None),
        ("", None),
    ],
)
def test_read_plate(raw: str, expected: str | None) -> None:
    assert read_plate(raw) == expected


def test_candidates_keep_exact_text_first() -> None:
    assert plate_candidates("B01234AA") == ["B01234AA", "BO1234AA"]
    assert plate_candidates("AA1234BC") == ["AA1234BC"]
    assert plate_candidates("@@") == []


def test_registration_uses_same_canonical_form() -> None:
    assert registered_plate("b0 1234-aa") == "BO1234AA"
    assert registered_plate("АА 1234 ВС") == "AA1234BC"
    assert registered_plate("AA1T34BC") == "AA1T34BC"
    assert registered_plate("БУ!") is None


async def test_device_requires_valid_key(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate, active=False)

    missing = await api.post("/device/api/v1/plate-events", json={"plate": "AA1234BC", "confidence": 0.9})
    assert missing.status_code == 401
    assert missing.json()["detail"] == "device_key_required"

    wrong = await api.post(
        "/device/api/v1/plate-events",
        headers=camera_headers("not-a-real-key"),
        json={"plate": "AA1234BC", "confidence": 0.9},
    )
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "invalid_device_key"

    inactive = await api.get("/device/api/v1/me", headers=camera_headers(api_key))
    assert inactive.status_code == 401


async def test_device_info(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    device, api_key = await factory.camera(gate)
    response = await api.get("/device/api/v1/me", headers=camera_headers(api_key))
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(device.id)
    assert body["gate_code"] == gate.code


async def test_plate_of_car_on_spot_opens(
    api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    device, api_key = await factory.camera(gate)

    result = await send_plate(api, api_key, vehicle.plate_number.lower())
    assert result["decision"] == "opened"
    assert result["reason"] is None
    assert result["plate_number"] == vehicle.plate_number
    assert result["driver"] == "Тест К."
    assert result["gate_request_id"] is not None

    await db.clients.execute(text("RESET ROLE"))
    request = await db.clients.get(GateOpenRequest, uuid.UUID(result["gate_request_id"]))
    assert request is not None
    assert request.source == "camera"
    assert request.status == "opened"
    assert request.vehicle_id == vehicle.id
    refreshed = await db.clients.get(GateDevice, device.id, populate_existing=True)
    assert refreshed is not None and refreshed.last_seen_at is not None

    tokens = await login_client(api, client)
    history = await api.get("/api/v1/gate-requests", headers=bearer(tokens))
    assert [(item["source"], item["status"]) for item in history.json()] == [("camera", "opened")]


async def test_only_cars_on_spots_are_let_in(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    on_spot = await factory.vehicle(client)
    await factory.parking(client, on_spot)
    await factory.vehicle(client)
    third = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    denied = await send_plate(api, api_key, third.plate_number)
    assert (denied["decision"], denied["reason"]) == ("denied", "no_parking_spot")
    assert denied["driver"] == "Тест К."
    assert (await send_plate(api, api_key, on_spot.plate_number))["decision"] == "opened"


async def test_ocr_confusions_are_fixed_before_lookup(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    await factory.vehicle(client, plate_number="KA1234IB")
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    result = await send_plate(api, api_key, "K4I234IB")
    assert result["plate_number"] == "KA1234IB"
    assert result["decision"] == "opened"


async def test_unknown_plate_is_denied_and_logged(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    result = await send_plate(api, api_key, "XX0000XX")
    assert result["decision"] == "denied"
    assert result["reason"] == "unknown_plate"
    assert result["gate_request_id"] is None
    assert result["driver"] is None

    await db.clients.execute(text("RESET ROLE"))
    stored = await db.clients.get(PlateRecognition, uuid.UUID(result["id"]))
    assert stored is not None
    assert stored.client_id is None and stored.vehicle_id is None


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        ("no_spot", "no_parking_spot"),
        ("blocked_client", "client_inactive"),
        ("gate_maintenance", "gate_unavailable"),
    ],
)
async def test_known_plate_denied_for_reason(api: AsyncClient, factory: Factory, setup: str, reason: str) -> None:
    client = await factory.client(status="blocked" if setup == "blocked_client" else "active")
    if setup != "no_spot":
        await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate(status="maintenance" if setup == "gate_maintenance" else "active")
    _, api_key = await factory.camera(gate)

    result = await send_plate(api, api_key, vehicle.plate_number)
    assert result["decision"] == "denied"
    assert result["reason"] == reason
    assert result["gate_request_id"] is not None


async def test_low_confidence_and_unreadable_are_ignored(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    low = await send_plate(api, api_key, vehicle.plate_number, confidence=0.2)
    assert (low["decision"], low["reason"]) == ("ignored", "low_confidence")
    assert low["gate_request_id"] is None

    unreadable = await send_plate(api, api_key, "@#$")
    assert (unreadable["decision"], unreadable["reason"]) == ("ignored", "unreadable_plate")
    assert unreadable["plate_number"] is None


async def test_same_plate_twice_is_duplicate(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    other_gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    _, other_key = await factory.camera(other_gate)

    first = await send_plate(api, api_key, vehicle.plate_number)
    second = await send_plate(api, api_key, vehicle.plate_number)
    elsewhere = await send_plate(api, other_key, vehicle.plate_number)
    assert first["decision"] == "opened"
    assert (second["decision"], second["reason"]) == ("ignored", "duplicate")
    assert elsewhere["decision"] == "opened"


async def test_camera_opening_blocks_app_double_open(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    tokens = await login_client(api, client)

    await send_plate(api, api_key, vehicle.plate_number)
    tap = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert tap.json()["denial_reason"] == "rate_limited"


async def test_plate_event_validation(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    for payload in (
        {"plate": "AA1234BC", "confidence": 1.5},
        {"plate": "", "confidence": 0.9},
        {"plate": "A" * 40, "confidence": 0.9},
        {"plate": "AA1234BC"},
    ):
        response = await api.post("/device/api/v1/plate-events", headers=camera_headers(api_key), json=payload)
        assert response.status_code == 422, payload


async def test_camera_role_sees_only_needed_client_columns(db: DbHandles) -> None:
    await db.clients.execute(text("SET ROLE devices_api"))
    allowed = await db.clients.execute(text("SELECT id, status, first_name, last_name FROM clients LIMIT 1"))
    assert isinstance(allowed.all(), list)
    with pytest.raises(Exception, match="permission denied"):
        await db.clients.execute(text("SELECT phone, password_hash FROM clients LIMIT 1"))
    await db.clients.rollback()


async def test_registration_and_camera_agree_on_zero_versus_o(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    tokens = await login_client(api, client)

    added = await api.post("/api/v1/vehicles", headers=bearer(tokens), json={"plate_number": "B0 1234 AA"})
    assert added.status_code == 201, added.text
    assert added.json()["plate_number"] == "BO1234AA"

    result = await send_plate(api, api_key, "B01234AA")
    assert result["decision"] == "opened"
    assert result["plate_number"] == "BO1234AA"


@pytest.mark.parametrize("raises", [False, True])
async def test_controller_failure_is_logged_not_crashing(
    app: FastAPI, api: AsyncClient, factory: Factory, db: DbHandles, raises: bool
) -> None:
    app.dependency_overrides[get_gate_controller] = lambda: BrokenController(raises)
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    first = await send_plate(api, api_key, vehicle.plate_number)
    assert (first["decision"], first["reason"]) == ("denied", "controller_failed")
    await db.clients.execute(text("RESET ROLE"))
    request = await db.clients.get(GateOpenRequest, uuid.UUID(first["gate_request_id"]))
    assert request is not None and request.status == "failed"

    retry = await send_plate(api, api_key, vehicle.plate_number)
    assert retry["reason"] == "controller_failed"


async def test_denied_repeats_are_deduplicated(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    results = [await send_plate(api, api_key, vehicle.plate_number) for _ in range(4)]
    assert results[0]["reason"] == "no_parking_spot"
    assert [(item["decision"], item["reason"]) for item in results[1:]] == [("ignored", "duplicate")] * 3
    assert all(item["gate_request_id"] is None for item in results[1:])

    tokens = await login_client(api, client)
    history = await api.get("/api/v1/gate-requests", headers=bearer(tokens))
    assert len(history.json()) == 1

    unknown = [await send_plate(api, api_key, "XX0000XX") for _ in range(2)]
    assert unknown[0]["reason"] == "unknown_plate"
    assert unknown[1]["reason"] == "duplicate"


async def test_window_expiry_allows_new_decision(app: FastAPI, api: AsyncClient, factory: Factory) -> None:
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update={"plate_repeat_seconds": 0})
    client = await factory.client()
    await factory.parking(client)
    vehicle = await factory.vehicle(client)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)

    first = await send_plate(api, api_key, vehicle.plate_number)
    second = await send_plate(api, api_key, vehicle.plate_number)
    assert first["decision"] == "opened"
    assert second["decision"] == "opened"
    assert first["gate_request_id"] != second["gate_request_id"]


async def test_pending_client_and_disabled_gate(api: AsyncClient, factory: Factory) -> None:
    pending = await factory.client(status="pending", password=None)
    await factory.parking(pending)
    pending_car = await factory.vehicle(pending)
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    assert (await send_plate(api, api_key, pending_car.plate_number))["reason"] == "client_inactive"

    active = await factory.client()
    await factory.parking(active)
    car = await factory.vehicle(active)
    disabled_gate = await factory.gate(status="disabled")
    _, disabled_key = await factory.camera(disabled_gate)
    assert (await send_plate(api, disabled_key, car.plate_number))["reason"] == "gate_unavailable"


async def test_rejects_control_characters_and_wrong_clock(api: AsyncClient, factory: Factory) -> None:
    gate = await factory.gate()
    _, api_key = await factory.camera(gate)
    surrogate = await api.post(
        "/device/api/v1/plate-events",
        headers={**camera_headers(api_key), "Content-Type": "application/json"},
        content=b'{"plate": "AA1234BC\\ud800", "confidence": 0.9}',
    )
    assert surrogate.status_code == 422
    bad_payloads = [
        {"plate": "AA1234BC\u0000", "confidence": 0.9},
        {"plate": "AA1234BC", "confidence": 0.9, "captured_at": "0001-01-01T00:00:00Z"},
        {"plate": "AA1234BC", "confidence": 0.9, "captured_at": "2026-01-01T12:00:00"},
        {"plate": "AA1234BC", "confidence": 0.9, "captured_at": (datetime.now(UTC) + timedelta(days=3)).isoformat()},
    ]
    for payload in bad_payloads:
        response = await api.post("/device/api/v1/plate-events", headers=camera_headers(api_key), json=payload)
        assert response.status_code == 422, payload

    fresh = await api.post(
        "/device/api/v1/plate-events",
        headers=camera_headers(api_key),
        json={"plate": "XX0000XX", "confidence": 0.9, "captured_at": datetime.now(UTC).isoformat()},
    )
    assert fresh.status_code == 201


async def test_camera_role_cannot_touch_device_secrets(db: DbHandles) -> None:
    await db.clients.execute(text("SET ROLE devices_api"))
    with pytest.raises(Exception, match="permission denied"):
        await db.clients.execute(text("UPDATE gate_devices SET is_active = false"))
    await db.clients.rollback()
    await db.clients.execute(text("SET ROLE devices_api"))
    with pytest.raises(Exception, match="permission denied"):
        await db.clients.execute(text("SELECT client_latitude FROM gate_open_requests LIMIT 1"))
    await db.clients.rollback()
    await db.clients.execute(text("RESET ROLE"))
    assert await db.clients.scalar(select(func.count()).select_from(PlateRecognition)) is not None
