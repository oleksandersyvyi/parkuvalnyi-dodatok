import uuid
from typing import Any, Literal

from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from app.context import RequestMeta
from app.models.admins import AuditLog

SENSITIVE_MARKERS = ("password", "token", "secret")

TargetDb = Literal["clients", "admins"]


def sanitize_details(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: sanitize_details(item)
            for key, item in value.items()
            if not any(marker in str(key).lower() for marker in SENSITIVE_MARKERS)
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize_details(item) for item in value]
    return value


async def record_audit(
    db: AsyncSession,
    *,
    admin_id: uuid.UUID | None,
    action: str,
    target_db: TargetDb,
    meta: RequestMeta,
    entity_type: str | None = None,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            admin_id=admin_id,
            action=action,
            target_db=target_db,
            entity_type=entity_type if entity_id is not None else None,
            entity_id=str(entity_id) if entity_id is not None and entity_type is not None else None,
            details=jsonable_encoder(sanitize_details(details or {})),
            ip_address=meta.ip_address,
        )
    )
    await db.commit()
