from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import select

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb
from app.models.clients import ParkingSpot, Subscription, Tariff
from app.schemas.client import SubscriptionOut
from app.services.gates import subscription_state

router = APIRouter(prefix="/subscriptions", tags=["client-subscriptions"])


@router.get("", response_model=list[SubscriptionOut])
async def list_subscriptions(current: CurrentClientDep, db: ClientsDb) -> list[SubscriptionOut]:
    rows = await db.execute(
        select(Subscription, Tariff.name, ParkingSpot.code)
        .outerjoin(Tariff, Tariff.id == Subscription.tariff_id)
        .outerjoin(ParkingSpot, ParkingSpot.id == Subscription.parking_spot_id)
        .where(Subscription.client_id == current.client.id)
        .order_by(Subscription.ends_at.desc())
    )
    now = datetime.now(UTC)
    return [
        SubscriptionOut(
            id=subscription.id,
            tariff_name=tariff_name,
            parking_spot_code=spot_code,
            starts_at=subscription.starts_at,
            ends_at=subscription.ends_at,
            status=subscription.status,
            state=subscription_state(subscription, now),
            price_cents=subscription.price_cents,
            currency=subscription.currency,
        )
        for subscription, tariff_name, spot_code in rows
    ]
