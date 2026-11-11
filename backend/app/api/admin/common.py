from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import Select, and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import conflict, not_found, violated_constraint
from app.models.clients import Subscription
from app.schemas.admin import AdminSubscriptionBase, AdminSubscriptionOut
from app.services.gates import subscription_state

T = TypeVar("T")


async def get_or_404(db: AsyncSession, model: type[T], entity_id: Any, code: str) -> T:
    entity = await db.get(model, entity_id)
    if entity is None:
        raise not_found(code)
    return entity


def changes_from(data: Mapping[str, Any], nullable: Iterable[str] = ()) -> dict[str, Any]:
    allowed_nulls = set(nullable)
    return {key: value for key, value in data.items() if value is not None or key in allowed_nulls}


def apply_changes(entity: object, changes: Mapping[str, Any]) -> dict[str, Any]:
    applied: dict[str, Any] = {}
    for field, value in changes.items():
        if getattr(entity, field) != value:
            setattr(entity, field, value)
            applied[field] = value
    return applied


async def commit_or_conflict(
    db: AsyncSession,
    conflicts: Mapping[str, str],
    fallback: str | None = None,
) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        code = conflicts.get(violated_constraint(exc) or "", fallback)
        if code is None:
            raise
        raise conflict(code) from exc


async def paginate(db: AsyncSession, statement: Select[Any], limit: int, offset: int) -> tuple[list[Any], int]:
    total = await db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    items = list(await db.scalars(statement.limit(limit).offset(offset)))
    return items, int(total or 0)


def like_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def subscription_out(subscription: Subscription, now: datetime) -> AdminSubscriptionOut:
    base = AdminSubscriptionBase.model_validate(subscription)
    return AdminSubscriptionOut(**base.model_dump(), state=subscription_state(subscription, now))


def subscription_state_condition(state: str) -> Any:
    if state in ("suspended", "cancelled"):
        return Subscription.status == state
    active = Subscription.status == "active"
    if state == "expired":
        return and_(active, Subscription.ends_at <= func.now())
    if state == "upcoming":
        return and_(active, Subscription.starts_at > func.now(), Subscription.ends_at > func.now())
    return and_(active, Subscription.starts_at <= func.now(), Subscription.ends_at > func.now())
