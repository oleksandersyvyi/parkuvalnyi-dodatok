from httpx import AsyncClient

from tests.admin_utils import ADMIN_API, admin_headers, assert_no_secrets, audit_entries, client_sessions
from tests.conftest import DbHandles, Factory, bearer, login_client


async def test_create_client_with_and_without_password(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory)

    active = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={
            "phone": "050 777 11 22",
            "email": "New.Client@Example.com",
            "first_name": " Ольга ",
            "last_name": "Іванова",
            "password": "Secr3tPass",
        },
    )
    assert active.status_code == 201, active.text
    body = active.json()
    assert body["status"] == "active"
    assert body["phone"] == "+380507771122"
    assert body["email"] == "new.client@example.com"
    assert body["first_name"] == "Ольга"

    pending = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={"phone": "+380507771123", "first_name": "Петро", "last_name": "Сидоренко"},
    )
    assert pending.status_code == 201, pending.text
    assert pending.json()["status"] == "pending"

    duplicate = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={"phone": "+380507771122", "first_name": "Дубль", "last_name": "Дубль"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "phone_taken"

    entries = await audit_entries(db, action="client.create", entity_id=body["id"])
    assert len(entries) == 1
    assert entries[0].details["phone"] == "+380507771122"
    assert_no_secrets(entries[0].details)

    login = await api.post(
        "/api/v1/auth/login",
        json={"phone": "+380507771122", "password": "Secr3tPass", "device": {"device_uid": "NEW"}},
    )
    assert login.status_code == 200, login.text


async def test_list_search_and_filter(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    blocked = await factory.client(status="blocked", phone="+380991112299")
    await factory.client(phone="+380991112288")

    by_phone = await api.get(f"{ADMIN_API}/clients", headers=headers, params={"q": "099 111 22 99"})
    assert by_phone.status_code == 200, by_phone.text
    assert [item["id"] for item in by_phone.json()["items"]] == [str(blocked.id)]

    by_status = await api.get(f"{ADMIN_API}/clients", headers=headers, params={"status": "blocked", "limit": 200})
    ids = {item["id"] for item in by_status.json()["items"]}
    assert str(blocked.id) in ids
    assert all(item["status"] == "blocked" for item in by_status.json()["items"])
    assert by_status.json()["total"] >= 1

    wildcard = await api.get(f"{ADMIN_API}/clients", headers=headers, params={"q": "%"})
    assert wildcard.status_code == 200
    assert wildcard.json()["total"] == 0


async def test_client_detail_includes_vehicles_apartment_and_spot(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    client = await factory.client()
    vehicle = await factory.vehicle(client)
    spot = await factory.parking(client, vehicle)
    apartment = await factory.apartment_of(client)

    response = await api.get(f"{ADMIN_API}/clients/{client.id}", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["id"] for item in body["vehicles"]] == [str(vehicle.id)]
    assert body["apartment_number"] == apartment.number
    assert len(body["parking_spots"]) == 2
    assert body["parking_spots"][0] == {
        "id": str(spot.id),
        "code": spot.code,
        "vehicle_id": str(vehicle.id),
        "plate_number": vehicle.plate_number,
    }
    assert body["parking_spots"][1]["vehicle_id"] is None

    missing = await api.get(f"{ADMIN_API}/clients/00000000-0000-0000-0000-000000000000", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "client_not_found"


async def test_update_client_fields_and_conflicts(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client(email="taken@example.com")
    other = await factory.client()

    response = await api.patch(
        f"{ADMIN_API}/clients/{other.id}",
        headers=headers,
        json={"first_name": "Нове", "email": "fresh@example.com"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["first_name"] == "Нове"
    assert response.json()["email"] == "fresh@example.com"

    taken = await api.patch(f"{ADMIN_API}/clients/{other.id}", headers=headers, json={"email": "taken@example.com"})
    assert taken.status_code == 409
    assert taken.json()["detail"] == "email_taken"

    cleared = await api.patch(f"{ADMIN_API}/clients/{other.id}", headers=headers, json={"email": None})
    assert cleared.status_code == 200
    assert cleared.json()["email"] is None

    phone_taken = await api.patch(f"{ADMIN_API}/clients/{other.id}", headers=headers, json={"phone": client.phone})
    assert phone_taken.status_code == 409
    assert phone_taken.json()["detail"] == "phone_taken"

    entries = await audit_entries(db, action="client.update", entity_id=str(other.id))
    assert entries[0].details == {"first_name": "Нове", "email": "fresh@example.com"}


async def test_activating_pending_client_requires_password(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    pending = await factory.client(status="pending", password=None)

    rejected = await api.patch(f"{ADMIN_API}/clients/{pending.id}", headers=headers, json={"status": "active"})
    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "password_required"

    activated = await api.patch(
        f"{ADMIN_API}/clients/{pending.id}",
        headers=headers,
        json={"status": "active", "password": "Activ8ted"},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    await login_client(api, pending, password="Activ8ted")


async def test_blocking_client_revokes_sessions(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client()
    tokens = await login_client(api, client)
    assert (await api.get("/api/v1/me", headers=bearer(tokens))).status_code == 200

    response = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=headers, json={"status": "blocked"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "blocked"

    assert (await api.get("/api/v1/me", headers=bearer(tokens))).status_code == 401
    sessions = await client_sessions(db, client.id)
    assert sessions and all(session.revoked_at is not None for session in sessions)


async def test_password_reset_by_admin_revokes_sessions_and_hides_secret(
    api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.patch(f"{ADMIN_API}/clients/{client.id}", headers=headers, json={"password": "Brand5New"})
    assert response.status_code == 200, response.text
    assert (await api.get("/api/v1/me", headers=bearer(tokens))).status_code == 401
    await login_client(api, client, password="Brand5New", device_uid="AFTER-RESET")

    entries = await audit_entries(db, action="client.update", entity_id=str(client.id))
    assert entries[-1].details == {"credentials_reset": True}
    assert_no_secrets(entries[-1].details)


async def test_delete_client(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    fresh = await factory.client()
    await factory.vehicle(fresh)
    response = await api.delete(f"{ADMIN_API}/clients/{fresh.id}", headers=headers)
    assert response.status_code == 204
    assert (await api.get(f"{ADMIN_API}/clients/{fresh.id}", headers=headers)).status_code == 404

    with_history = await factory.client()
    await factory.parking(with_history, await factory.vehicle(with_history))
    gate = await factory.gate(with_location=False)
    tokens = await login_client(api, with_history)
    opened = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert opened.json()["status"] == "opened", opened.text
    blocked = await api.delete(f"{ADMIN_API}/clients/{with_history.id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "client_has_history"


async def test_vehicles_add_and_remove(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()

    created = await api.post(
        f"{ADMIN_API}/clients/{client.id}/vehicles",
        headers=headers,
        json={"plate_number": "кх 1234 ве", "brand": "Skoda"},
    )
    assert created.status_code == 201, created.text
    vehicle = created.json()
    assert vehicle["plate_number"] == "KX1234BE"

    duplicate = await api.post(
        f"{ADMIN_API}/clients/{client.id}/vehicles",
        headers=headers,
        json={"plate_number": "KX1234BE"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "plate_taken"

    missing_client = await api.post(
        f"{ADMIN_API}/clients/00000000-0000-0000-0000-000000000000/vehicles",
        headers=headers,
        json={"plate_number": "AA0000AA"},
    )
    assert missing_client.status_code == 404

    removed = await api.delete(f"{ADMIN_API}/vehicles/{vehicle['id']}", headers=headers)
    assert removed.status_code == 204
    assert (await api.delete(f"{ADMIN_API}/vehicles/{vehicle['id']}", headers=headers)).status_code == 404
    assert len(await audit_entries(db, action="vehicle.delete", entity_id=vehicle["id"])) == 1
