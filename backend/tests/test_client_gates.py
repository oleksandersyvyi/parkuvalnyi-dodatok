import uuid

from httpx import AsyncClient

from tests.conftest import Factory, bearer, login_client


async def _ready_client(api: AsyncClient, factory: Factory):
    client = await factory.client()
    await factory.parking(client, await factory.vehicle(client))
    tokens = await login_client(api, client)
    return client, tokens


async def test_gate_list_hides_disabled(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    active = await factory.gate()
    disabled = await factory.gate(status="disabled")
    tokens = await login_client(api, client)

    response = await api.get("/api/v1/gates", headers=bearer(tokens))
    assert response.status_code == 200
    ids = {gate["id"] for gate in response.json()}
    assert str(active.id) in ids
    assert str(disabled.id) not in ids


async def test_open_gate_for_car_on_parking_spot(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    vehicle = await factory.vehicle(client)
    await factory.parking(client, vehicle)
    tokens = await login_client(api, client)
    gate = await factory.gate()

    response = await api.post(
        f"/api/v1/gates/{gate.id}/open",
        headers=bearer(tokens),
        json={"vehicle_id": str(vehicle.id), "latitude": "50.450010", "longitude": "30.520020", "location_accuracy_m": 8.5},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "opened"
    assert body["denial_reason"] is None
    assert body["vehicle_id"] == str(vehicle.id)
    assert body["resolved_at"] is not None

    detail = await api.get(f"/api/v1/gate-requests/{body['id']}", headers=bearer(tokens))
    assert detail.status_code == 200
    assert detail.json()["status"] == "opened"


async def test_open_gate_without_body_uses_car_on_spot(api: AsyncClient, factory: Factory) -> None:
    client, tokens = await _ready_client(api, factory)
    spot_vehicle_id = (await api.get("/api/v1/me", headers=bearer(tokens))).json()["parking_spots"][0]["vehicle_id"]
    gate = await factory.gate()
    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "opened"
    assert response.json()["vehicle_id"] == spot_vehicle_id


async def test_open_gate_denied_without_apartment(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.vehicle(client)
    gate = await factory.gate()
    tokens = await login_client(api, client)

    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "denied"
    assert body["denial_reason"] == "no_parking_spot"


async def test_open_gate_denied_when_spot_has_no_car(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    apartment = await factory.apartment()
    await factory.spot(apartment=apartment)
    await factory.link(client, apartment)
    gate = await factory.gate()
    tokens = await login_client(api, client)

    me = (await api.get("/api/v1/me", headers=bearer(tokens))).json()
    assert me["apartment_number"] == apartment.number
    assert len(me["parking_spots"]) == 2
    assert all(spot["vehicle_id"] is None for spot in me["parking_spots"])

    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert response.json()["denial_reason"] == "no_parking_spot"


async def test_both_cars_on_spots_get_in_but_third_does_not(api: AsyncClient, factory: Factory) -> None:
    client, tokens = await _ready_client(api, factory)
    second = await factory.vehicle(client)
    third = await factory.vehicle(client)
    me = (await api.get("/api/v1/me", headers=bearer(tokens))).json()
    assert str(second.id) in {spot["vehicle_id"] for spot in me["parking_spots"]}

    allowed = await api.post(
        f"/api/v1/gates/{(await factory.gate()).id}/open", headers=bearer(tokens), json={"vehicle_id": str(second.id)}
    )
    assert allowed.json()["status"] == "opened", allowed.text

    denied = await api.post(
        f"/api/v1/gates/{(await factory.gate()).id}/open", headers=bearer(tokens), json={"vehicle_id": str(third.id)}
    )
    assert denied.status_code == 201
    assert denied.json()["denial_reason"] == "no_parking_spot"


async def test_app_picks_the_spot_car_that_is_still_outside(api: AsyncClient, factory: Factory) -> None:
    client, tokens = await _ready_client(api, factory)
    await factory.vehicle(client)
    spots = (await api.get("/api/v1/me", headers=bearer(tokens))).json()["parking_spots"]
    first, second = (spot["vehicle_id"] for spot in spots)

    opened = []
    for _ in range(3):
        gate = await factory.gate(direction="entry")
        opened.append((await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))).json())
    assert [(item["status"], item["vehicle_id"]) for item in opened[:2]] == [("opened", first), ("opened", second)]
    assert (opened[2]["denial_reason"], opened[2]["vehicle_id"]) == ("already_inside", first)


async def test_neighbour_in_same_apartment_opens_for_car_on_spot(api: AsyncClient, factory: Factory) -> None:
    owner = await factory.client()
    spot = await factory.parking(owner, await factory.vehicle(owner))
    neighbour = await factory.client()
    await factory.link(neighbour, await factory.apartment_of(owner))
    tokens = await login_client(api, neighbour)
    gate = await factory.gate()

    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "opened"
    assert response.json()["vehicle_id"] is None
    assert spot.vehicle_id is not None

    borrowed = await api.post(
        f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens), json={"vehicle_id": str(spot.vehicle_id)}
    )
    assert borrowed.status_code == 404
    assert borrowed.json()["detail"] == "vehicle_not_found"


async def test_open_gate_in_maintenance_is_denied(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    gate = await factory.gate(status="maintenance")
    response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert response.json()["denial_reason"] == "gate_unavailable"


async def test_open_unknown_or_disabled_gate_returns_404(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    disabled = await factory.gate(status="disabled")
    for gate_id in (uuid.uuid4(), disabled.id):
        response = await api.post(f"/api/v1/gates/{gate_id}/open", headers=bearer(tokens))
        assert response.status_code == 404
        assert response.json()["detail"] == "gate_not_found"


async def test_cannot_use_foreign_vehicle(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    stranger = await factory.client()
    foreign_vehicle = await factory.vehicle(stranger)
    gate = await factory.gate()

    response = await api.post(
        f"/api/v1/gates/{gate.id}/open",
        headers=bearer(tokens),
        json={"vehicle_id": str(foreign_vehicle.id)},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "vehicle_not_found"


async def test_second_tap_within_cooldown_is_rate_limited(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    gate = await factory.gate()

    first = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    second = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert first.json()["status"] == "opened"
    assert second.json()["status"] == "denied"
    assert second.json()["denial_reason"] == "rate_limited"


async def test_idempotency_key_returns_same_request(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    gate = await factory.gate()
    other_gate = await factory.gate()
    key = str(uuid.uuid4())
    headers = {**bearer(tokens), "Idempotency-Key": key}

    first = await api.post(f"/api/v1/gates/{gate.id}/open", headers=headers)
    retry = await api.post(f"/api/v1/gates/{gate.id}/open", headers=headers)
    assert first.status_code == 201
    assert retry.status_code == 201
    assert retry.json()["id"] == first.json()["id"]
    assert retry.json()["status"] == "opened"

    reused = await api.post(f"/api/v1/gates/{other_gate.id}/open", headers=headers)
    assert reused.status_code == 409
    assert reused.json()["detail"] == "idempotency_key_reused"


async def test_location_requires_both_coordinates(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    gate = await factory.gate()
    invalid_payloads = [
        {"latitude": "91.0", "longitude": "30.5"},
        {"latitude": "50.45"},
        {"location_accuracy_m": 5},
    ]
    for payload in invalid_payloads:
        response = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens), json=payload)
        assert response.status_code == 422, payload


async def test_history_only_shows_own_requests(api: AsyncClient, factory: Factory) -> None:
    _, tokens = await _ready_client(api, factory)
    _, other_tokens = await _ready_client(api, factory)
    gate = await factory.gate()

    mine = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    theirs = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(other_tokens))

    history = await api.get("/api/v1/gate-requests", headers=bearer(tokens))
    ids = [item["id"] for item in history.json()]
    assert ids == [mine.json()["id"]]

    foreign = await api.get(f"/api/v1/gate-requests/{theirs.json()['id']}", headers=bearer(tokens))
    assert foreign.status_code == 404
