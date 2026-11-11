from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from tests.admin_utils import ADMIN_API, admin_headers, audit_entries
from tests.conftest import DbHandles, Factory, bearer, login_client


async def test_create_subscription_snapshots_tariff(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    client = await factory.client()
    tariff = await factory.tariff(duration_days=90, price_cents=420000)
    spot = await factory.spot()
    starts_at = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)

    response = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={
            "client_id": str(client.id),
            "tariff_id": str(tariff.id),
            "parking_spot_id": str(spot.id),
            "starts_at": starts_at.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert datetime.fromisoformat(body["starts_at"]) == starts_at
    assert datetime.fromisoformat(body["ends_at"]) == starts_at + timedelta(days=90)
    assert body["price_cents"] == 420000
    assert body["currency"] == "UAH"
    assert body["status"] == "active"
    assert body["state"] == "expired"

    entries = await audit_entries(db, action="subscription.create", entity_id=body["id"])
    assert entries[0].details["price_cents"] == 420000


async def test_subscription_defaults_to_now_and_grants_access(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client()
    tariff = await factory.tariff()
    tokens = await login_client(api, client)
    assert (await api.get("/api/v1/me", headers=bearer(tokens))).json()["has_active_subscription"] is False

    response = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={"client_id": str(client.id), "tariff_id": str(tariff.id)},
    )
    assert response.status_code == 201, response.text
    assert response.json()["state"] == "active"
    assert (await api.get("/api/v1/me", headers=bearer(tokens))).json()["has_active_subscription"] is True


async def test_naive_start_rejected(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client()
    tariff = await factory.tariff()
    response = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={"client_id": str(client.id), "tariff_id": str(tariff.id), "starts_at": "2026-01-01T08:00:00"},
    )
    assert response.status_code == 422


async def test_spot_overlap_and_cancellation(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    first_client = await factory.client()
    second_client = await factory.client()
    tariff = await factory.tariff()
    spot = await factory.spot()

    first = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={"client_id": str(first_client.id), "tariff_id": str(tariff.id), "parking_spot_id": str(spot.id)},
    )
    assert first.status_code == 201, first.text

    payload = {"client_id": str(second_client.id), "tariff_id": str(tariff.id), "parking_spot_id": str(spot.id)}
    overlap = await api.post(f"{ADMIN_API}/subscriptions", headers=headers, json=payload)
    assert overlap.status_code == 409
    assert overlap.json()["detail"] == "spot_already_taken"

    cancelled = await api.patch(
        f"{ADMIN_API}/subscriptions/{first.json()['id']}",
        headers=headers,
        json={"status": "cancelled"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled"

    second = await api.post(f"{ADMIN_API}/subscriptions", headers=headers, json=payload)
    assert second.status_code == 201, second.text

    reactivate = await api.patch(
        f"{ADMIN_API}/subscriptions/{first.json()['id']}",
        headers=headers,
        json={"status": "active"},
    )
    assert reactivate.status_code == 409
    assert reactivate.json()["detail"] == "spot_already_taken"


async def test_inactive_tariff_and_spot_rejected(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory)
    client = await factory.client()
    tariff = await factory.tariff()
    spot = await factory.spot()

    await api.patch(f"{ADMIN_API}/parking-spots/{spot.id}", headers=headers, json={"is_active": False})
    inactive_spot = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={"client_id": str(client.id), "tariff_id": str(tariff.id), "parking_spot_id": str(spot.id)},
    )
    assert inactive_spot.status_code == 409
    assert inactive_spot.json()["detail"] == "spot_inactive"

    await api.patch(f"{ADMIN_API}/tariffs/{tariff.id}", headers=headers, json={"is_active": False})
    inactive_tariff = await api.post(
        f"{ADMIN_API}/subscriptions",
        headers=headers,
        json={"client_id": str(client.id), "tariff_id": str(tariff.id)},
    )
    assert inactive_tariff.status_code == 409
    assert inactive_tariff.json()["detail"] == "tariff_inactive"


async def test_list_filters_by_client_and_state(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    client = await factory.client()
    now = datetime.now(UTC)
    active = await factory.subscription(client)
    expired = await factory.subscription(client, starts_at=now - timedelta(days=60), ends_at=now - timedelta(days=30))
    upcoming = await factory.subscription(client, starts_at=now + timedelta(days=10))
    suspended = await factory.subscription(client, status="suspended")

    everything = await api.get(f"{ADMIN_API}/subscriptions", headers=headers, params={"client_id": str(client.id)})
    assert everything.status_code == 200, everything.text
    assert everything.json()["total"] == 4

    expected = {"active": active, "expired": expired, "upcoming": upcoming, "suspended": suspended}
    for state, subscription in expected.items():
        response = await api.get(
            f"{ADMIN_API}/subscriptions",
            headers=headers,
            params={"client_id": str(client.id), "state": state},
        )
        items = response.json()["items"]
        assert [item["id"] for item in items] == [str(subscription.id)], state
        assert items[0]["state"] == state
