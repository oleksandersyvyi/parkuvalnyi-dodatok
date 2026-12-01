from httpx import AsyncClient
from sqlalchemy import text

from tests.conftest import DEFAULT_PASSWORD, DbHandles, Factory, bearer, login_client


async def test_health(api: AsyncClient) -> None:
    response = await api.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "gate_controller": "simulated"}


async def test_login_returns_tokens_and_profile_works(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] > 0

    response = await api.get("/api/v1/me", headers=bearer(tokens))
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(client.id)
    assert body["phone"] == client.phone
    assert body["has_active_subscription"] is False


async def test_login_accepts_local_phone_format(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client(phone="+380991234500")
    response = await api.post(
        "/api/v1/auth/login",
        json={"phone": "099 123 45 00", "password": DEFAULT_PASSWORD, "device": {"device_uid": "D1"}},
    )
    assert response.status_code == 200, response.text
    assert client.phone == "+380991234500"


async def test_login_wrong_password(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    response = await api.post(
        "/api/v1/auth/login",
        json={"phone": client.phone, "password": "wrong-password1", "device": {"device_uid": "D1"}},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


async def test_login_unknown_phone(api: AsyncClient) -> None:
    response = await api.post(
        "/api/v1/auth/login",
        json={"phone": "+380990000001", "password": "whatever123", "device": {"device_uid": "D1"}},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


async def test_login_blocked_and_pending_clients_rejected(api: AsyncClient, factory: Factory) -> None:
    blocked = await factory.client(status="blocked")
    pending = await factory.client(status="pending")
    for client in (blocked, pending):
        response = await api.post(
            "/api/v1/auth/login",
            json={"phone": client.phone, "password": DEFAULT_PASSWORD, "device": {"device_uid": "D1"}},
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "account_inactive"


async def test_account_locks_after_repeated_failures(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    payload = {"phone": client.phone, "password": "wrong-password1", "device": {"device_uid": "D1"}}
    for _ in range(5):
        response = await api.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401
    payload["password"] = DEFAULT_PASSWORD
    response = await api.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 423
    assert response.json()["detail"] == "account_locked"


async def test_refresh_rotates_token(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 200, response.text
    rotated = response.json()
    assert rotated["refresh_token"] != tokens["refresh_token"]

    me = await api.get("/api/v1/me", headers=bearer(rotated))
    assert me.status_code == 200


async def test_lost_refresh_response_is_recovered_within_grace(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    original = await login_client(api, client)

    lost = await api.post("/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]})
    assert lost.status_code == 200

    retried = await api.post("/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]})
    assert retried.status_code == 200, retried.text
    recovered = retried.json()

    orphaned = await api.post("/api/v1/auth/refresh", json={"refresh_token": lost.json()["refresh_token"]})
    assert orphaned.status_code == 401

    following = await api.post("/api/v1/auth/refresh", json={"refresh_token": recovered["refresh_token"]})
    assert following.status_code == 200


async def test_old_refresh_token_rejected_after_grace(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client = await factory.client()
    original = await login_client(api, client)
    rotated = await api.post("/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]})
    assert rotated.status_code == 200

    await db.clients.execute(text("RESET ROLE"))
    await db.clients.execute(
        text("UPDATE client_sessions SET rotated_at = rotated_at - interval '2 minutes' WHERE client_id = :id"),
        {"id": client.id},
    )
    await db.clients.commit()

    reused = await api.post("/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]})
    assert reused.status_code == 401
    assert reused.json()["detail"] == "invalid_refresh_token"


async def test_logout_revokes_session(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)

    response = await api.post("/api/v1/auth/logout", headers=bearer(tokens))
    assert response.status_code == 204

    me = await api.get("/api/v1/me", headers=bearer(tokens))
    assert me.status_code == 401
    refresh = await api.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401


async def test_relogin_on_same_device_revokes_previous_session(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    first = await login_client(api, client, device_uid="SAME")
    second = await login_client(api, client, device_uid="SAME")

    assert (await api.get("/api/v1/me", headers=bearer(first))).status_code == 401
    assert (await api.get("/api/v1/me", headers=bearer(second))).status_code == 200


async def test_sessions_on_different_devices_coexist(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    phone = await login_client(api, client, device_uid="PHONE")
    tablet = await login_client(api, client, device_uid="TABLET")

    assert (await api.get("/api/v1/me", headers=bearer(phone))).status_code == 200
    assert (await api.get("/api/v1/me", headers=bearer(tablet))).status_code == 200


async def test_push_token_moves_to_new_account(api: AsyncClient, factory: Factory) -> None:
    first = await factory.client()
    second = await factory.client()
    await login_client(api, first, device_uid="SHARED-PHONE", push_token="apns-token-1")
    await login_client(api, second, device_uid="SHARED-PHONE", push_token="apns-token-1")


async def test_blocked_client_loses_access_immediately(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    client = await factory.client()
    tokens = await login_client(api, client)
    await db.clients.execute(text("RESET ROLE"))
    client.status = "blocked"
    await db.clients.commit()

    assert (await api.get("/api/v1/me", headers=bearer(tokens))).status_code == 401
    refresh = await api.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401


async def test_requests_without_or_with_bad_token(api: AsyncClient) -> None:
    assert (await api.get("/api/v1/me")).status_code == 401
    response = await api.get("/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_token"


async def test_change_password_revokes_other_sessions(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    current = await login_client(api, client, device_uid="CURRENT")
    other = await login_client(api, client, device_uid="OTHER")

    wrong = await api.post(
        "/api/v1/me/password",
        headers=bearer(current),
        json={"current_password": "not-it-123", "new_password": "NewPassw0rd"},
    )
    assert wrong.status_code == 403

    weak = await api.post(
        "/api/v1/me/password",
        headers=bearer(current),
        json={"current_password": DEFAULT_PASSWORD, "new_password": "onlyletters"},
    )
    assert weak.status_code == 422

    response = await api.post(
        "/api/v1/me/password",
        headers=bearer(current),
        json={"current_password": DEFAULT_PASSWORD, "new_password": "NewPassw0rd"},
    )
    assert response.status_code == 204
    assert (await api.get("/api/v1/me", headers=bearer(current))).status_code == 200
    assert (await api.get("/api/v1/me", headers=bearer(other))).status_code == 401
    await login_client(api, client, password="NewPassw0rd", device_uid="NEW")
