import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb, SettingsDep
from app.config import Settings
from app.errors import ApiError, conflict, not_found, violated_constraint
from app.models.clients import GuestPass, ParkingPresence, Vehicle
from app.schemas.client import GuestPassCreate, GuestPassOut, GuestPassState, PresenceOut
from app.services.plates import local_today

router = APIRouter(tags=["client-guests"])


async def _today(db: AsyncSession, settings: Settings) -> date:
    return await db.scalar(select(local_today(settings)))


def _state(guest_pass: GuestPass, today: date) -> GuestPassState:
    if guest_pass.cancelled_at is not None:
        return "cancelled"
    if guest_pass.valid_on < today:
        return "expired"
    if guest_pass.valid_on > today:
        return "upcoming"
    return "active"


def _out(guest_pass: GuestPass, today: date) -> GuestPassOut:
    return GuestPassOut(
        id=guest_pass.id,
        plate_number=guest_pass.plate_number,
        guest_name=guest_pass.guest_name,
        valid_on=guest_pass.valid_on,
        cancelled_at=guest_pass.cancelled_at,
        created_at=guest_pass.created_at,
        state=_state(guest_pass, today),
    )


@router.get("/guest-passes", response_model=list[GuestPassOut])
async def list_guest_passes(
    current: CurrentClientDep,
    db: ClientsDb,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[GuestPassOut]:
    today = await _today(db, settings)
    passes = await db.scalars(
        select(GuestPass)
        .where(GuestPass.client_id == current.client.id)
        .order_by(GuestPass.valid_on.desc(), GuestPass.created_at.desc(), GuestPass.id)
        .limit(limit)
    )
    return [_out(guest_pass, today) for guest_pass in passes]


@router.post("/guest-passes", response_model=GuestPassOut, status_code=status.HTTP_201_CREATED)
async def create_guest_pass(
    payload: GuestPassCreate, current: CurrentClientDep, db: ClientsDb, settings: SettingsDep
) -> GuestPassOut:
    today = await _today(db, settings)
    if not today <= payload.valid_on <= today + timedelta(days=settings.guest_pass_max_days_ahead):
        raise ApiError(422, "guest_date_out_of_range")
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"guest-pass:{current.client.id}", 0))))
    registered = (
        select(Vehicle.id)
        .where(Vehicle.client_id == current.client.id, Vehicle.plate_number == payload.plate_number)
        .exists()
    )
    if await db.scalar(select(registered)):
        await db.rollback()
        raise conflict("plate_registered")
    active = await db.scalar(
        select(func.count())
        .select_from(GuestPass)
        .where(
            GuestPass.client_id == current.client.id,
            GuestPass.cancelled_at.is_(None),
            GuestPass.valid_on >= today,
        )
    )
    if (active or 0) >= settings.guest_pass_max_active:
        await db.rollback()
        raise conflict("guest_pass_limit_reached")
    guest_pass = GuestPass(
        client_id=current.client.id,
        plate_number=payload.plate_number,
        guest_name=payload.guest_name,
        valid_on=payload.valid_on,
    )
    db.add(guest_pass)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if violated_constraint(exc) == "guest_passes_active_unique":
            raise conflict("guest_pass_exists") from exc
        raise
    return _out(guest_pass, today)


@router.delete("/guest-passes/{guest_pass_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_guest_pass(guest_pass_id: uuid.UUID, current: CurrentClientDep, db: ClientsDb) -> None:
    found = await db.scalar(
        select(GuestPass.id).where(GuestPass.id == guest_pass_id, GuestPass.client_id == current.client.id)
    )
    if found is None:
        raise not_found("guest_pass_not_found")
    await db.execute(
        update(GuestPass)
        .where(GuestPass.id == guest_pass_id, GuestPass.cancelled_at.is_(None))
        .values(cancelled_at=func.now())
    )
    await db.commit()


@router.get("/presence", response_model=list[PresenceOut])
async def my_presence(current: CurrentClientDep, db: ClientsDb) -> list[PresenceOut]:
    rows = (
        await db.execute(
            select(
                ParkingPresence.id,
                ParkingPresence.subject,
                ParkingPresence.plate_number,
                ParkingPresence.entered_at,
                GuestPass.guest_name,
            )
            .outerjoin(GuestPass, GuestPass.id == ParkingPresence.guest_pass_id)
            .where(ParkingPresence.client_id == current.client.id, ParkingPresence.exited_at.is_(None))
            .order_by(ParkingPresence.entered_at, ParkingPresence.id)
        )
    ).all()
    return [
        PresenceOut(
            id=row.id,
            subject=row.subject,
            plate_number=row.plate_number,
            guest_name=row.guest_name,
            entered_at=row.entered_at,
        )
        for row in rows
    ]
