import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from app.api.deps import AdminsDb, RequestMetaDep, SettingsDep, bearer_scheme
from app.errors import forbidden, unauthorized
from app.models.admins import Admin, AdminSession, Role
from app.security import ADMIN_AUDIENCE, decode_access_token
from app.services.admin_auth import load_permissions
from app.services.audit import TargetDb, record_audit


@dataclass(frozen=True)
class CurrentAdmin:
    admin: Admin
    session: AdminSession
    role: str
    permissions: frozenset[str]


async def get_current_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: AdminsDb,
    settings: SettingsDep,
) -> CurrentAdmin:
    if credentials is None:
        raise unauthorized()
    claims = decode_access_token(credentials.credentials, secret=settings.admin_jwt_secret, audience=ADMIN_AUDIENCE)
    if claims is None:
        raise unauthorized("invalid_token")
    row = (
        await db.execute(
            select(AdminSession, Admin, Role.code)
            .join(Admin, Admin.id == AdminSession.admin_id)
            .join(Role, Role.id == Admin.role_id)
            .where(AdminSession.id == claims.session_id, AdminSession.admin_id == claims.subject)
        )
    ).first()
    if row is None:
        raise unauthorized("invalid_token")
    admin_session, admin, role_code = row
    if (
        admin_session.revoked_at is not None
        or admin_session.expires_at <= datetime.now(UTC)
        or admin.status != "active"
    ):
        raise unauthorized("session_expired")
    permissions = await load_permissions(db, admin.role_id)
    return CurrentAdmin(admin=admin, session=admin_session, role=role_code, permissions=permissions)


CurrentAdminDep = Annotated[CurrentAdmin, Depends(get_current_admin)]


def require_permission(permission: str) -> Any:
    async def dependency(current: CurrentAdminDep) -> CurrentAdmin:
        if permission not in current.permissions:
            raise forbidden("permission_denied")
        return current

    return Depends(dependency)


Auditor = Callable[..., Awaitable[None]]


def get_auditor(current: CurrentAdminDep, db: AdminsDb, meta: RequestMetaDep) -> Auditor:
    async def audit(
        action: str,
        target_db: TargetDb,
        entity_type: str | None = None,
        entity_id: Any = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        await record_audit(
            db,
            admin_id=current.admin.id,
            action=action,
            target_db=target_db,
            meta=meta,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )

    return audit


AuditorDep = Annotated[Auditor, Depends(get_auditor)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]
OptionalId = Annotated[uuid.UUID | None, Query()]
