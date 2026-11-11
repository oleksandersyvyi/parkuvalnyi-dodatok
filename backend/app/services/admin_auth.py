import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.context import RequestMeta
from app.errors import forbidden, unauthorized
from app.models.admins import Admin, AdminSession, Permission, Role, role_permissions
from app.schemas.common import TokenPair
from app.security import ADMIN_AUDIENCE, create_access_token, hash_token, new_refresh_token
from app.services.accounts import authenticate


def _token_pair(settings: Settings, admin_id: uuid.UUID, session_id: uuid.UUID, refresh_token: str) -> TokenPair:
    access_token = create_access_token(
        subject=admin_id,
        session_id=session_id,
        secret=settings.admin_jwt_secret,
        audience=ADMIN_AUDIENCE,
        ttl_seconds=settings.access_token_ttl_seconds,
    )
    return TokenPair(access_token=access_token, refresh_token=refresh_token, expires_in=settings.access_token_ttl_seconds)


async def load_permissions(db: AsyncSession, role_id: int) -> frozenset[str]:
    result = await db.scalars(
        select(Permission.code)
        .join(role_permissions, role_permissions.c.permission_id == Permission.id)
        .where(role_permissions.c.role_id == role_id)
    )
    return frozenset(result)


async def find_role(db: AsyncSession, code: str) -> Role | None:
    return await db.scalar(select(Role).where(Role.code == code))


async def login_admin(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    meta: RequestMeta,
) -> tuple[TokenPair, Admin]:
    now = datetime.now(UTC)
    admin = await db.scalar(select(Admin).where(Admin.email == email).with_for_update())
    await authenticate(db, settings, admin, password, now)
    assert admin is not None
    if admin.status != "active":
        raise forbidden("account_inactive")

    refresh_token = new_refresh_token()
    admin_session = AdminSession(
        admin_id=admin.id,
        refresh_token_hash=hash_token(refresh_token),
        ip_address=meta.ip_address,
        user_agent=meta.user_agent,
        last_used_at=now,
        expires_at=now + timedelta(hours=settings.admin_refresh_token_ttl_hours),
    )
    db.add(admin_session)
    await db.flush()
    pair = _token_pair(settings, admin.id, admin_session.id, refresh_token)
    await db.commit()
    return pair, admin


async def refresh_admin_tokens(
    db: AsyncSession,
    settings: Settings,
    *,
    refresh_token: str,
    meta: RequestMeta,
) -> TokenPair:
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(AdminSession, Admin)
            .join(Admin, Admin.id == AdminSession.admin_id)
            .where(AdminSession.refresh_token_hash == hash_token(refresh_token))
            .with_for_update(of=AdminSession)
        )
    ).first()
    if row is None:
        raise unauthorized("invalid_refresh_token")
    admin_session, admin = row
    if admin_session.revoked_at is not None or admin_session.expires_at <= now or admin.status != "active":
        raise unauthorized("invalid_refresh_token")

    new_token = new_refresh_token()
    admin_session.refresh_token_hash = hash_token(new_token)
    admin_session.last_used_at = now
    admin_session.expires_at = now + timedelta(hours=settings.admin_refresh_token_ttl_hours)
    admin_session.ip_address = meta.ip_address
    admin_session.user_agent = meta.user_agent
    pair = _token_pair(settings, admin.id, admin_session.id, new_token)
    await db.commit()
    return pair


async def revoke_admin_sessions(
    db: AsyncSession,
    admin_id: uuid.UUID,
    *,
    keep_session_id: uuid.UUID | None = None,
) -> None:
    statement = update(AdminSession).where(AdminSession.admin_id == admin_id, AdminSession.revoked_at.is_(None))
    if keep_session_id is not None:
        statement = statement.where(AdminSession.id != keep_session_id)
    await db.execute(statement.values(revoked_at=func.now()).execution_options(synchronize_session=False))
