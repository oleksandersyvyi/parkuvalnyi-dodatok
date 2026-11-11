from httpx import AsyncClient

from tests.admin_utils import ADMIN_API, admin_headers, assert_no_secrets, audit_entries, login_admin
from tests.conftest import DEFAULT_PASSWORD, DbHandles, Factory, bearer


async def test_create_admin_and_login(api: AsyncClient, factory: Factory, db: DbHandles) -> None:
    root, headers = await admin_headers(api, factory)
    response = await api.post(
        f"{ADMIN_API}/admins",
        headers=headers,
        json={
            "email": "New.Manager@Example.com",
            "full_name": "Новий Менеджер",
            "role_code": "manager",
            "password": "Manag3rPass",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "new.manager@example.com"
    assert body["role"] == "manager"
    assert body["created_by"] == str(root.id)

    duplicate = await api.post(
        f"{ADMIN_API}/admins",
        headers=headers,
        json={"email": "new.manager@example.com", "full_name": "Дубль", "role_code": "manager", "password": "Manag3rPass"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "email_taken"

    unknown_role = await api.post(
        f"{ADMIN_API}/admins",
        headers=headers,
        json={"email": "x@example.com", "full_name": "X", "role_code": "wizard", "password": "Manag3rPass"},
    )
    assert unknown_role.status_code == 404
    assert unknown_role.json()["detail"] == "role_not_found"

    login = await api.post(
        f"{ADMIN_API}/auth/login",
        json={"email": "new.manager@example.com", "password": "Manag3rPass"},
    )
    assert login.status_code == 200, login.text
    me = await api.get(f"{ADMIN_API}/auth/me", headers=bearer(login.json()))
    assert me.json()["role"] == "manager"
    assert "admins.write" not in me.json()["permissions"]

    entries = await audit_entries(db, action="admin.create", entity_id=body["id"])
    assert entries[0].details == {"email": "new.manager@example.com", "full_name": "Новий Менеджер", "role": "manager"}
    assert_no_secrets(entries[0].details)


async def test_cannot_modify_self(api: AsyncClient, factory: Factory) -> None:
    root, headers = await admin_headers(api, factory)
    disable = await api.patch(f"{ADMIN_API}/admins/{root.id}", headers=headers, json={"status": "disabled"})
    assert disable.status_code == 409
    assert disable.json()["detail"] == "cannot_modify_self"

    demote = await api.patch(f"{ADMIN_API}/admins/{root.id}", headers=headers, json={"role_code": "operator"})
    assert demote.status_code == 409
    assert demote.json()["detail"] == "cannot_modify_self"

    rename = await api.patch(f"{ADMIN_API}/admins/{root.id}", headers=headers, json={"full_name": "Головний"})
    assert rename.status_code == 200
    assert rename.json()["full_name"] == "Головний"


async def test_own_password_change_keeps_current_session(api: AsyncClient, factory: Factory) -> None:
    root = await factory.admin()
    current = await login_admin(api, root)
    other = await login_admin(api, root)

    response = await api.patch(f"{ADMIN_API}/admins/{root.id}", headers=bearer(current), json={"password": "Fresh9Pass"})
    assert response.status_code == 200, response.text
    assert (await api.get(f"{ADMIN_API}/auth/me", headers=bearer(current))).status_code == 200
    assert (await api.get(f"{ADMIN_API}/auth/me", headers=bearer(other))).status_code == 401
    await login_admin(api, root, password="Fresh9Pass")


async def test_disabling_admin_revokes_sessions_and_role_change(
    api: AsyncClient, factory: Factory, db: DbHandles
) -> None:
    _, headers = await admin_headers(api, factory)
    operator = await factory.admin(role="operator")
    operator_tokens = await login_admin(api, operator)

    promoted = await api.patch(f"{ADMIN_API}/admins/{operator.id}", headers=headers, json={"role_code": "manager"})
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "manager"
    me = await api.get(f"{ADMIN_API}/auth/me", headers=bearer(operator_tokens))
    assert me.json()["role"] == "manager"

    disabled = await api.patch(f"{ADMIN_API}/admins/{operator.id}", headers=headers, json={"status": "disabled"})
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    assert (await api.get(f"{ADMIN_API}/auth/me", headers=bearer(operator_tokens))).status_code == 401
    relogin = await api.post(f"{ADMIN_API}/auth/login", json={"email": operator.email, "password": DEFAULT_PASSWORD})
    assert relogin.status_code == 403

    entries = await audit_entries(db, action="admin.update", entity_id=str(operator.id))
    assert [entry.details for entry in entries] == [{"role": "manager"}, {"status": "disabled"}]


async def test_list_admins_and_roles(api: AsyncClient, factory: Factory) -> None:
    root, headers = await admin_headers(api, factory)
    admins = await api.get(f"{ADMIN_API}/admins", headers=headers)
    assert admins.status_code == 200
    assert str(root.id) in {item["id"] for item in admins.json()}
    assert all("password_hash" not in item for item in admins.json())

    roles = await api.get(f"{ADMIN_API}/roles", headers=headers)
    assert roles.status_code == 200
    by_code = {role["code"]: role for role in roles.json()}
    assert set(by_code) >= {"superadmin", "manager", "operator"}
    assert len(by_code["superadmin"]["permissions"]) == 16
    assert "clients.write" not in by_code["operator"]["permissions"]


async def test_audit_listing_filters_and_order(api: AsyncClient, factory: Factory) -> None:
    root, headers = await admin_headers(api, factory)
    for index in range(3):
        response = await api.post(
            f"{ADMIN_API}/clients",
            headers=headers,
            json={"phone": f"+38099000770{index}", "first_name": "Аудит", "last_name": str(index), "password": "Aud1tPass"},
        )
        assert response.status_code == 201

    listed = await api.get(
        f"{ADMIN_API}/audit",
        headers=headers,
        params={"admin_id": str(root.id), "action": "client.create"},
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 3
    ids = [item["id"] for item in body["items"]]
    assert ids == sorted(ids, reverse=True)
    assert [item["details"]["phone"] for item in body["items"]] == [
        "+380990007702",
        "+380990007701",
        "+380990007700",
    ]
    for item in body["items"]:
        assert_no_secrets(item["details"])
        assert item["entity_type"] == "client"

    paged = await api.get(
        f"{ADMIN_API}/audit",
        headers=headers,
        params={"admin_id": str(root.id), "action": "client.create", "limit": 1, "offset": 1},
    )
    assert [item["id"] for item in paged.json()["items"]] == [ids[1]]
