import uuid
from typing import Annotated

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.admin.common import apply_changes, changes_from, commit_or_conflict, get_or_404
from app.api.admin.deps import AuditorDep, CurrentAdmin, require_permission
from app.api.deps import AdminsDb
from app.errors import conflict, not_found
from app.models.admins import Admin, Permission, Role, role_permissions
from app.schemas.admin import AdminCreate, AdminOut, AdminUpdate, RoleOut
from app.security import hash_password
from app.services.admin_auth import find_role, revoke_admin_sessions

router = APIRouter(tags=["admin-admins"])

AdminsReader = Annotated[CurrentAdmin, require_permission("admins.read")]
AdminsWriter = Annotated[CurrentAdmin, require_permission("admins.write")]


def _admin_out(admin: Admin, role_code: str) -> AdminOut:
    return AdminOut(
        id=admin.id,
        email=admin.email,
        full_name=admin.full_name,
        role=role_code,
        status=admin.status,
        last_login_at=admin.last_login_at,
        created_by=admin.created_by,
        created_at=admin.created_at,
    )


async def _role_or_404(db: AdminsDb, code: str) -> Role:
    role = await find_role(db, code)
    if role is None:
        raise not_found("role_not_found")
    return role


@router.get("/admins", response_model=list[AdminOut])
async def list_admins(current: AdminsReader, db: AdminsDb) -> list[AdminOut]:
    rows = await db.execute(select(Admin, Role.code).join(Role, Role.id == Admin.role_id).order_by(Admin.created_at, Admin.email))
    return [_admin_out(admin, role_code) for admin, role_code in rows]


@router.post("/admins", response_model=AdminOut, status_code=status.HTTP_201_CREATED)
async def create_admin(payload: AdminCreate, current: AdminsWriter, db: AdminsDb, audit: AuditorDep) -> AdminOut:
    role = await _role_or_404(db, payload.role_code)
    admin = Admin(
        email=payload.email,
        password_hash=await hash_password(payload.password),
        full_name=payload.full_name,
        role_id=role.id,
        created_by=current.admin.id,
    )
    db.add(admin)
    await commit_or_conflict(db, {"admins_email_key": "email_taken"})
    await audit(
        "admin.create",
        "admins",
        "admin",
        admin.id,
        {"email": admin.email, "full_name": admin.full_name, "role": role.code},
    )
    return _admin_out(admin, role.code)


@router.patch("/admins/{admin_id}", response_model=AdminOut)
async def update_admin(
    admin_id: uuid.UUID,
    payload: AdminUpdate,
    current: AdminsWriter,
    db: AdminsDb,
    audit: AuditorDep,
) -> AdminOut:
    target = await get_or_404(db, Admin, admin_id, "admin_not_found")
    data = changes_from(payload.model_dump(exclude_unset=True))
    password = data.pop("password", None)
    role_code = data.pop("role_code", None)
    is_self = target.id == current.admin.id
    if is_self and (data.get("status") == "disabled" or (role_code is not None and role_code != current.role)):
        raise conflict("cannot_modify_self")

    changes = apply_changes(target, data)
    current_role = await db.scalar(select(Role.code).where(Role.id == target.role_id))
    if role_code is not None and role_code != current_role:
        role = await _role_or_404(db, role_code)
        target.role_id = role.id
        current_role = role.code
        changes["role"] = role.code
    if password:
        target.password_hash = await hash_password(password)
        target.failed_login_attempts = 0
        target.locked_until = None
    if password or changes.get("status") == "disabled":
        await revoke_admin_sessions(db, target.id, keep_session_id=current.session.id if is_self else None)
    await commit_or_conflict(db, {})
    if changes or password:
        await audit(
            "admin.update",
            "admins",
            "admin",
            target.id,
            changes | ({"credentials_reset": True} if password else {}),
        )
    return _admin_out(target, current_role or "")


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(current: AdminsReader, db: AdminsDb) -> list[RoleOut]:
    roles = list(await db.scalars(select(Role).order_by(Role.id)))
    rows = await db.execute(
        select(role_permissions.c.role_id, Permission.code)
        .join(Permission, Permission.id == role_permissions.c.permission_id)
        .order_by(Permission.code)
    )
    grouped: dict[int, list[str]] = {}
    for role_id, code in rows:
        grouped.setdefault(role_id, []).append(code)
    return [
        RoleOut(code=role.code, name=role.name, description=role.description, permissions=grouped.get(role.id, []))
        for role in roles
    ]
