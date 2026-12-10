import uuid

from httpx import AsyncClient

from tests.conftest import Factory, bearer, login_client


async def test_update_profile_lowercases_email(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.patch(
        "/api/v1/me",
        headers=bearer(tokens),
        json={"email": "New.Mail@Example.COM", "first_name": "  Марія  "},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == "new.mail@example.com"
    assert body["first_name"] == "Марія"


async def test_update_profile_rejects_taken_email(api: AsyncClient, factory: Factory) -> None:
    await factory.client(email="taken@example.com")
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.patch("/api/v1/me", headers=bearer(tokens), json={"email": "TAKEN@example.com"})
    assert response.status_code == 409
    assert response.json()["detail"] == "email_taken"


async def test_profile_cannot_change_status_or_phone(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.patch(
        "/api/v1/me",
        headers=bearer(tokens),
        json={"status": "blocked", "phone": "+380990000000"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["phone"] == client.phone


async def test_vehicle_lifecycle_with_plate_normalization(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)

    created = await api.post(
        "/api/v1/vehicles",
        headers=bearer(tokens),
        json={"plate_number": "ах 7310-ке", "brand": "Toyota"},
    )
    assert created.status_code == 201, created.text
    vehicle = created.json()
    assert vehicle["plate_number"] == "AX7310KE"

    listed = await api.get("/api/v1/vehicles", headers=bearer(tokens))
    assert [item["id"] for item in listed.json()] == [vehicle["id"]]

    deleted = await api.delete(f"/api/v1/vehicles/{vehicle['id']}", headers=bearer(tokens))
    assert deleted.status_code == 204
    assert (await api.get("/api/v1/vehicles", headers=bearer(tokens))).json() == []


async def test_vehicle_plate_conflict_and_validation(api: AsyncClient, factory: Factory) -> None:
    owner = await factory.client()
    await factory.vehicle(owner, plate_number="KA0001AA")
    client = await factory.client()
    tokens = await login_client(api, client)

    duplicate = await api.post("/api/v1/vehicles", headers=bearer(tokens), json={"plate_number": "ka 0001 aa"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "plate_taken"

    invalid = await api.post("/api/v1/vehicles", headers=bearer(tokens), json={"plate_number": "БУ!"})
    assert invalid.status_code == 422


async def test_cannot_delete_foreign_vehicle(api: AsyncClient, factory: Factory) -> None:
    stranger = await factory.client()
    foreign = await factory.vehicle(stranger)
    client = await factory.client()
    tokens = await login_client(api, client)

    for vehicle_id in (foreign.id, uuid.uuid4()):
        response = await api.delete(f"/api/v1/vehicles/{vehicle_id}", headers=bearer(tokens))
        assert response.status_code == 404


async def test_vehicle_limit(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    for _ in range(5):
        await factory.vehicle(client)
    tokens = await login_client(api, client)

    response = await api.post("/api/v1/vehicles", headers=bearer(tokens), json={"plate_number": "AI9999XX"})
    assert response.status_code == 409
    assert response.json()["detail"] == "vehicle_limit_reached"


async def test_profile_shows_apartment_spot_and_car(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    vehicle = await factory.vehicle(client, "AA0067AA")
    spot = await factory.parking(client, vehicle)
    apartment = await factory.apartment_of(client)
    tokens = await login_client(api, client)

    spots = await factory.spots_of(apartment)
    me = (await api.get("/api/v1/me", headers=bearer(tokens))).json()
    assert me["apartment_number"] == apartment.number
    assert me["parking_spots"] == [
        {"id": str(spot.id), "code": spot.code, "vehicle_id": str(vehicle.id), "plate_number": "AA0067AA"},
        {"id": str(spots[1].id), "code": spots[1].code, "vehicle_id": None, "plate_number": None},
    ]
    assert (await api.get("/api/v1/subscriptions", headers=bearer(tokens))).status_code == 404


async def test_resident_puts_another_own_car_on_spot(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    first = await factory.vehicle(client)
    spot = await factory.parking(client, first)
    second = await factory.vehicle(client)
    third = await factory.vehicle(client, "AA0068AA")
    tokens = await login_client(api, client)
    url = f"/api/v1/me/parking-spots/{spot.id}"

    response = await api.put(url, headers=bearer(tokens), json={"vehicle_id": str(third.id)})
    assert response.status_code == 200, response.text
    by_id = {item["id"]: item for item in response.json()["parking_spots"]}
    assert by_id[str(spot.id)]["vehicle_id"] == str(third.id)
    assert by_id[str(spot.id)]["plate_number"] == "AA0068AA"
    assert str(first.id) not in {item["vehicle_id"] for item in by_id.values()}

    again = await api.put(url, headers=bearer(tokens), json={"vehicle_id": str(third.id)})
    assert again.status_code == 200
    busy = await api.put(url, headers=bearer(tokens), json={"vehicle_id": str(second.id)})
    assert busy.status_code == 409
    assert busy.json()["detail"] == "vehicle_already_on_spot"


async def test_cannot_put_foreign_car_on_spot(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    await factory.parking(client)
    stranger = await factory.client()
    foreign = await factory.vehicle(stranger)
    tokens = await login_client(api, client)

    spot = (await api.get("/api/v1/me", headers=bearer(tokens))).json()["parking_spots"][0]
    response = await api.put(
        f"/api/v1/me/parking-spots/{spot['id']}", headers=bearer(tokens), json={"vehicle_id": str(foreign.id)}
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "vehicle_not_found"


async def test_cannot_use_spot_of_another_apartment(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    vehicle = await factory.vehicle(client)
    neighbour = await factory.client()
    foreign_spot = await factory.parking(neighbour)
    tokens = await login_client(api, client)

    response = await api.put(
        f"/api/v1/me/parking-spots/{foreign_spot.id}", headers=bearer(tokens), json={"vehicle_id": str(vehicle.id)}
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "spot_not_found"
