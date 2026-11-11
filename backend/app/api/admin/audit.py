from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.admin.common import paginate
from app.api.admin.deps import CurrentAdmin, Limit, Offset, OptionalId, require_permission
from app.api.deps import AdminsDb
from app.models.admins import AuditLog
from app.schemas.admin import AuditOut, Page

router = APIRouter(prefix="/audit", tags=["admin-audit"])

AuditReader = Annotated[CurrentAdmin, require_permission("audit.read")]


@router.get("", response_model=Page[AuditOut])
async def list_audit(
    current: AuditReader,
    db: AdminsDb,
    admin_id: OptionalId = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    entity_type: Annotated[str | None, Query(max_length=64)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AuditOut]:
    statement = select(AuditLog)
    if admin_id:
        statement = statement.where(AuditLog.admin_id == admin_id)
    if action:
        statement = statement.where(AuditLog.action == action)
    if entity_type:
        statement = statement.where(AuditLog.entity_type == entity_type)
    if entity_id:
        statement = statement.where(AuditLog.entity_id == entity_id)
    items, total = await paginate(db, statement.order_by(AuditLog.id.desc()), limit, offset)
    return Page[AuditOut](items=[AuditOut.model_validate(item) for item in items], total=total)
