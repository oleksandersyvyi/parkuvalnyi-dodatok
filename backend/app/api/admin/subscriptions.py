import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, status
from sqlalchemy import func, select

from app.api.admin.common import (
    commit_or_conflict,
    get_or_404,
    paginate,
    subscription_out,
    subscription_state_condition,
)
from app.api.admin.deps import AuditorDep, CurrentAdmin, Limit, Offset, OptionalId, require_permission
from app.api.deps import AdminClientsDb
from app.errors import conflict
from app.models.clients import Client, ParkingSpot, Subscription, Tariff
from app.schemas.admin import (
    AdminSubscriptionCreate,
    AdminSubscriptionOut,
    AdminSubscriptionUpdate,
    Page,
    SubscriptionState,
)

router = APIRouter(prefix="/subscriptions", tags=["admin-subscriptions"])

SUBSCRIPTION_CONFLICTS = {"subscriptions_spot_no_overlap": "spot_already_taken"}

SubscriptionsReader = Annotated[CurrentAdmin, require_permission("subscriptions.read")]
SubscriptionsWriter = Annotated[CurrentAdmin, require_permission("subscriptions.write")]


@router.get("", response_model=Page[AdminSubscriptionOut])
async def list_subscriptions(
    current: SubscriptionsReader,
    db: AdminClientsDb,
    client_id: OptionalId = None,
    state: SubscriptionState | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminSubscriptionOut]:
    statement = select(Subscription)
    if client_id:
        statement = statement.where(Subscription.client_id == client_id)
    if state:
        statement = statement.where(subscription_state_condition(state))
    items, total = await paginate(
        db, statement.order_by(Subscription.created_at.desc(), Subscription.id), limit, offset
    )
    now = datetime.now(UTC)
    return Page[AdminSubscriptionOut](items=[subscription_out(item, now) for item in items], total=total)


@router.post("", response_model=AdminSubscriptionOut, status_code=status.HTTP_201_CREATED)
async def create_subscription(
    payload: AdminSubscriptionCreate,
    current: SubscriptionsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminSubscriptionOut:
    client = await get_or_404(db, Client, payload.client_id, "client_not_found")
    tariff = await get_or_404(db, Tariff, payload.tariff_id, "tariff_not_found")
    if not tariff.is_active:
        raise conflict("tariff_inactive")
    if payload.parking_spot_id is not None:
        spot = await get_or_404(db, ParkingSpot, payload.parking_spot_id, "spot_not_found")
        if not spot.is_active:
            raise conflict("spot_inactive")
    starts_at = payload.starts_at if payload.starts_at is not None else func.now()
    subscription = Subscription(
        client_id=client.id,
        tariff_id=tariff.id,
        parking_spot_id=payload.parking_spot_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(days=tariff.duration_days),
        status="active",
        price_cents=tariff.price_cents,
        currency=tariff.currency,
    )
    db.add(subscription)
    await commit_or_conflict(db, SUBSCRIPTION_CONFLICTS)
    await db.refresh(subscription)
    await audit(
        "subscription.create",
        "clients",
        "subscription",
        subscription.id,
        {
            "client_id": client.id,
            "tariff_id": tariff.id,
            "parking_spot_id": payload.parking_spot_id,
            "starts_at": subscription.starts_at,
            "ends_at": subscription.ends_at,
            "price_cents": subscription.price_cents,
            "currency": subscription.currency,
        },
    )
    return subscription_out(subscription, datetime.now(UTC))


@router.patch("/{subscription_id}", response_model=AdminSubscriptionOut)
async def update_subscription(
    subscription_id: uuid.UUID,
    payload: AdminSubscriptionUpdate,
    current: SubscriptionsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminSubscriptionOut:
    subscription = await get_or_404(db, Subscription, subscription_id, "subscription_not_found")
    previous = subscription.status
    if previous != payload.status:
        subscription.status = payload.status
        await commit_or_conflict(db, SUBSCRIPTION_CONFLICTS)
        await audit(
            "subscription.update",
            "clients",
            "subscription",
            subscription.id,
            {"status": payload.status, "previous_status": previous},
        )
    return subscription_out(subscription, datetime.now(UTC))
