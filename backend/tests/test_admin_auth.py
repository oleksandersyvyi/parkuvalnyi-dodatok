import uuid

from httpx import AsyncClient

from tests.admin_utils import ADMIN_API, admin_headers, assert_no_secrets, audit_entries, login_admin
from tests.conftest import DEFAULT_PASSWORD, DbHandles, Factory, bearer, login_client


async def test_login_and_me(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    admin = await factory.admin(role="superadmin")
    tokens = await login_admin(api, admin)
    assert tokens["token_type"] == "bearer"

    response = await api.get(f"{ADMIN_API}/auth/me", headers=bearer(tokens))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(admin.id)
    assert body["role"] == "superadmin"
    assert "admins.write" in body["permissions"]
    assert len(body["permissions"]) == 19
    assert "apartments.write" in body["permissions"]
    assert not any(code.startswith(("subscriptions.", "tariffs.")) for code in body["permissions"])

    entries = await audit_entries(db, action="auth.login", entity_id=str(admin.id))
    assert len(entries) == 1
    assert entries[0].admin_id == admin.id
    assert entries[0].target_db == "admins"
    assert_no_secrets(entries[0].details)


async def test_login_is_case_insensitive_for_email(api: AsyncClient, factory: Factory) -> None:
    admin = await factory.admin(email="mixed.case@test.local")
    response = await api.post(
        f"{ADMIN_API}/auth/login",
        json={"email": "  Mixed.Case@Test.Local ", "password": DEFAULT_PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert admin.email == "mixed.case@test.local"


async def test_login_failures(api: AsyncClient, factory: Factory) -> None:
    admin = await factory.admin()
    wrong = await api.post(f"{ADMIN_API}/auth/login", json={"email": admin.email, "password": "wrong-pass1"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "invalid_credentials"

    unknown = await api.post(f"{ADMIN_API}/auth/login", json={"email": "nobody@test.local", "password": "whatever1"})
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "invalid_credentials"


async def test_disabled_admin_cannot_login(api: AsyncClient, factory: Factory) -> None:
    admin = await factory.admin(status="disabled")
    response = await api.post(f"{ADMIN_API}/auth/login", json={"email": admin.email, "password": DEFAULT_PASSWORD})
    assert response.status_code == 403
    assert response.json()["detail"] == "account_inactive"


async def test_lockout_after_repeated_failures(api: AsyncClient, factory: Factory) -> None:
    admin = await factory.admin()
    for _ in range(5):
        response = await api.post(f"{ADMIN_API}/auth/login", json={"email": admin.email, "password": "wrong-pass1"})
        assert response.status_code == 401
    locked = await api.post(f"{ADMIN_API}/auth/login", json={"email": admin.email, "password": DEFAULT_PASSWORD})
    assert locked.status_code == 423
    assert locked.json()["detail"] == "account_locked"


async def test_refresh_rotates_and_rejects_reuse(api: AsyncClient, factory: Factory) -> None:
    admin = await factory.admin()
    tokens = await login_admin(api, admin)

    response = await api.post(f"{ADMIN_API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 200, response.text
    rotated = response.json()
    assert rotated["refresh_token"] != tokens["refresh_token"]

    reused = await api.post(f"{ADMIN_API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401
    assert (await api.get(f"{ADMIN_API}/auth/me", headers=bearer(rotated))).status_code == 200


async def test_logout_revokes_session(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    admin = await factory.admin()
    tokens = await login_admin(api, admin)

    response = await api.post(f"{ADMIN_API}/auth/logout", headers=bearer(tokens))
    assert response.status_code == 204
    assert (await api.get(f"{ADMIN_API}/auth/me", headers=bearer(tokens))).status_code == 401
    refresh = await api.post(f"{ADMIN_API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401
    assert len(await audit_entries(db, action="auth.logout", entity_id=str(admin.id))) == 1


async def test_tokens_are_not_interchangeable_between_apis(api: AsyncClient, factory: Factory) -> None:
    client = await factory.client()
    client_tokens = await login_client(api, client)
    response = await api.get(f"{ADMIN_API}/auth/me", headers=bearer(client_tokens))
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_token"

    admin = await factory.admin()
    admin_tokens = await login_admin(api, admin)
    assert (await api.get("/api/v1/me", headers=bearer(admin_tokens))).status_code == 401


async def test_unauthenticated_requests_rejected(api: AsyncClient) -> None:
    assert (await api.get(f"{ADMIN_API}/clients")).status_code == 401
    assert (await api.get(f"{ADMIN_API}/auth/me", headers={"Authorization": "Bearer junk"})).status_code == 401


async def test_operator_permissions(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="operator")
    assert (await api.get(f"{ADMIN_API}/clients", headers=headers)).status_code == 200
    assert (await api.get(f"{ADMIN_API}/gates", headers=headers)).status_code == 200
    assert (await api.get(f"{ADMIN_API}/gate-requests", headers=headers)).status_code == 200
    assert (await api.get(f"{ADMIN_API}/apartments", headers=headers)).status_code == 200

    denied = [
        await api.post(
            f"{ADMIN_API}/clients",
            headers=headers,
            json={"phone": "+380990001122", "first_name": "А", "last_name": "Б"},
        ),
        await api.post(
            f"{ADMIN_API}/apartments/{uuid.uuid4()}/parking-spots",
            headers=headers,
            json={"spot_id": str(uuid.uuid4())},
        ),
        await api.delete(f"{ADMIN_API}/apartments/{uuid.uuid4()}/parking-spots/{uuid.uuid4()}", headers=headers),
        await api.get(f"{ADMIN_API}/admins", headers=headers),
        await api.get(f"{ADMIN_API}/audit", headers=headers),
    ]
    for response in denied:
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == "permission_denied"


async def test_manager_permissions(api: AsyncClient, factory: Factory) -> None:
    _, headers = await admin_headers(api, factory, role="manager")
    created = await api.post(
        f"{ADMIN_API}/clients",
        headers=headers,
        json={"phone": "+380990001133", "first_name": "Марія", "last_name": "Тест"},
    )
    assert created.status_code == 201, created.text
    assert (await api.get(f"{ADMIN_API}/audit", headers=headers)).status_code == 200

    for response in (
        await api.get(f"{ADMIN_API}/admins", headers=headers),
        await api.get(f"{ADMIN_API}/roles", headers=headers),
        await api.post(
            f"{ADMIN_API}/admins",
            headers=headers,
            json={"email": "x@example.com", "full_name": "X", "role_code": "operator", "password": "Passw0rd1"},
        ),
        await api.post(f"{ADMIN_API}/gates", headers=headers, json={"code": "MGR", "name": "Ворота"}),
    ):
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == "permission_denied"
