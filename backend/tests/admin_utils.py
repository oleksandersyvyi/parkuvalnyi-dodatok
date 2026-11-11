from typing import Any

from httpx import AsyncClient
from sqlalchemy import select, text

from app.models.admins import Admin, AuditLog
from app.models.clients import ClientSession
from tests.conftest import DEFAULT_PASSWORD, DbHandles, Factory, bearer

ADMIN_API = "/admin/api/v1"


async def login_admin(api: AsyncClient, admin: Admin, password: str = DEFAULT_PASSWORD) -> dict[str, Any]:
    response = await api.post(f"{ADMIN_API}/auth/login", json={"email": admin.email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


async def admin_headers(api: AsyncClient, factory: Factory, role: str = "superadmin") -> tuple[Admin, dict[str, str]]:
    admin = await factory.admin(role=role)
    tokens = await login_admin(api, admin)
    return admin, bearer(tokens)


async def audit_entries(db: DbHandles, action: str | None = None, entity_id: str | None = None) -> list[AuditLog]:
    await db.admins.execute(text("RESET ROLE"))
    statement = select(AuditLog).order_by(AuditLog.id)
    if action:
        statement = statement.where(AuditLog.action == action)
    if entity_id:
        statement = statement.where(AuditLog.entity_id == entity_id)
    entries = list(await db.admins.scalars(statement))
    await db.admins.commit()
    return entries


async def client_sessions(db: DbHandles, client_id: Any) -> list[ClientSession]:
    await db.clients.execute(text("RESET ROLE"))
    sessions = list(
        await db.clients.scalars(
            select(ClientSession).where(ClientSession.client_id == client_id).execution_options(populate_existing=True)
        )
    )
    await db.clients.commit()
    return sessions


def assert_no_secrets(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            assert "password" not in str(key).lower(), value
            assert_no_secrets(item)
    elif isinstance(value, list):
        for item in value:
            assert_no_secrets(item)
    elif isinstance(value, str):
        assert not value.startswith("$2"), value
        assert DEFAULT_PASSWORD not in value, value
