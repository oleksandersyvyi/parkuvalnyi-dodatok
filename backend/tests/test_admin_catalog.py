from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from tests.admin_utils import ADMIN_API, admin_headers, audit_entries
from tests.conftest import DbHandles, Factory, bearer, login_client


async def test_spot_crud(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    created = await api.post(
        f"{ADMIN_API}/parking-spots",
        headers=headers,
        json={"code": "z-99", "zone": "Рівень Z", "spot_type": "ev"},
    )
    assert created.status_code == 201, created.text
    spot = created.json()
    assert spot["code"] == "Z-99"

    duplicate = await api.post(f"{ADMIN_API}/parking-spots", headers=headers, json={"code": "Z-99"})
    assert duplicate.status_code == 409

    updated = await api.patch(
        f"{ADMIN_API}/parking-spots/{spot['id']}",
        headers=headers,
        json={"zone": None, "spot_type": "standard"},
    )
    assert updated.status_code == 200
    assert updated.json()["zone"] is None
    assert updated.json()["spot_type"] == "standard"

    assigned = await factory.parking(await factory.client())
    blocked = await api.delete(f"{ADMIN_API}/parking-spots/{assigned.id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "spot_assigned"
    deactivated = await api.patch(f"{ADMIN_API}/parking-spots/{assigned.id}", headers=headers, json={"is_active": False})
    assert deactivated.status_code == 409
    assert deactivated.json()["detail"] == "spot_assigned"
    renamed = await api.patch(f"{ADMIN_API}/parking-spots/{assigned.id}", headers=headers, json={"zone": "Підземний"})
    assert renamed.status_code == 200, renamed.text

    assert (await api.delete(f"{ADMIN_API}/parking-spots/{spot['id']}", headers=headers)).status_code == 204


async def test_gate_crud_and_location_rules(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    partial = await api.post(
        f"{ADMIN_API}/gates",
        headers=headers,
        json={"code": "north", "name": "Північні", "latitude": "50.1"},
    )
    assert partial.status_code == 422

    created = await api.post(
        f"{ADMIN_API}/gates",
        headers=headers,
        json={
            "code": "north",
            "name": "Північні",
            "direction": "entry",
            "latitude": "50.450100",
            "longitude": "30.523400",
            "geofence_radius_m": 40,
        },
    )
    assert created.status_code == 201, created.text
    gate = created.json()
    assert gate["code"] == "NORTH"

    broken = await api.patch(f"{ADMIN_API}/gates/{gate['id']}", headers=headers, json={"geofence_radius_m": None})
    assert broken.status_code == 422
    assert broken.json()["detail"] == "invalid_location"

    cleared = await api.patch(
        f"{ADMIN_API}/gates/{gate['id']}",
        headers=headers,
        json={"latitude": None, "longitude": None, "geofence_radius_m": None, "status": "maintenance"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["latitude"] is None
    assert cleared.json()["status"] == "maintenance"

    assert (await api.delete(f"{ADMIN_API}/gates/{gate['id']}", headers=headers)).status_code == 204


async def test_gate_with_requests_cannot_be_deleted_and_requests_are_listed(
    api: AsyncClient, factory: Factory
) -> None:
    _, headers = await admin_headers(api, factory, role="superadmin")
    client = await factory.client()
    await factory.parking(client, await factory.vehicle(client))
    gate = await factory.gate()
    tokens = await login_client(api, client)
    opened = await api.post(f"/api/v1/gates/{gate.id}/open", headers=bearer(tokens))
    assert opened.status_code == 201, opened.text

    blocked = await api.delete(f"{ADMIN_API}/gates/{gate.id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "gate_in_use"

    listed = await api.get(f"{ADMIN_API}/gate-requests", headers=headers, params={"gate_id": str(gate.id)})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["client_id"] == str(client.id)
    assert body["items"][0]["status"] == opened.json()["status"]

    filtered = await api.get(
        f"{ADMIN_API}/gate-requests",
        headers=headers,
        params={
            "client_id": str(client.id),
            "status": "denied",
            "date_from": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 0
