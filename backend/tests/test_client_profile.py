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


async def test_subscriptions_list_includes_tariff_and_spot(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tariff = await factory.tariff()
    spot = await factory.spot()
    await factory.subscription(client, tariff=tariff, spot=spot)
    tokens = await login_client(api, client)

    response = await api.get("/api/v1/subscriptions", headers=bearer(tokens))
    assert response.status_code == 200
    [item] = response.json()
    assert item["state"] == "active"
    assert item["tariff_name"] == tariff.name
    assert item["parking_spot_code"] == spot.code

    me = await api.get("/api/v1/me", headers=bearer(tokens))
    assert me.json()["has_active_subscription"] is True
