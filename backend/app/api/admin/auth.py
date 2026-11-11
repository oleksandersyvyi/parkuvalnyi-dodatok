from datetime import UTC, datetime

from fastapi import APIRouter, status

from app.api.admin.deps import AuditorDep, CurrentAdminDep
from app.api.deps import AdminsDb, RequestMetaDep, SettingsDep
from app.schemas.admin import AdminLoginRequest, AdminMe
from app.schemas.common import RefreshRequest, TokenPair
from app.services.admin_auth import login_admin, refresh_admin_tokens
from app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["admin-auth"])


@router.post("/login", response_model=TokenPair)
async def login(payload: AdminLoginRequest, db: AdminsDb, settings: SettingsDep, meta: RequestMetaDep) -> TokenPair:
    pair, admin = await login_admin(db, settings, email=payload.email, password=payload.password, meta=meta)
    await record_audit(
        db,
        admin_id=admin.id,
        action="auth.login",
        target_db="admins",
        meta=meta,
        entity_type="admin",
        entity_id=admin.id,
    )
    return pair


@router.post("/refresh", response_model=TokenPair)
async def refresh(payload: RefreshRequest, db: AdminsDb, settings: SettingsDep, meta: RequestMetaDep) -> TokenPair:
    return await refresh_admin_tokens(db, settings, refresh_token=payload.refresh_token, meta=meta)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(current: CurrentAdminDep, db: AdminsDb, audit: AuditorDep) -> None:
    current.session.revoked_at = datetime.now(UTC)
    await db.commit()
    await audit("auth.logout", "admins", "admin", current.admin.id)


@router.get("/me", response_model=AdminMe)
async def me(current: CurrentAdminDep) -> AdminMe:
    admin = current.admin
    return AdminMe(
        id=admin.id,
        email=admin.email,
        full_name=admin.full_name,
        status=admin.status,
        role=current.role,
        permissions=sorted(current.permissions),
        last_login_at=admin.last_login_at,
        created_at=admin.created_at,
    )
