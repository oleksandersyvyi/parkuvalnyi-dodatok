import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clients import Apartment, Client, ParkingSpot, Vehicle


def spot_order() -> tuple[Any, ...]:
    return (
        func.substring(ParkingSpot.code, "^[A-Z]*"),
        func.char_length(ParkingSpot.code),
        ParkingSpot.code,
    )


@dataclass(frozen=True)
class SpotInfo:
    id: uuid.UUID
    code: str
    vehicle_id: uuid.UUID | None
    plate_number: str | None


@dataclass(frozen=True)
class ClientParking:
    apartment_id: uuid.UUID | None = None
    apartment_number: int | None = None
    spots: tuple[SpotInfo, ...] = ()

    @property
    def vehicle_ids(self) -> list[uuid.UUID]:
        return [spot.vehicle_id for spot in self.spots if spot.vehicle_id is not None]

    @property
    def plate_numbers(self) -> set[str]:
        return {spot.plate_number for spot in self.spots if spot.plate_number is not None}


async def apartment_spots(session: AsyncSession, apartment_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[SpotInfo]]:
    spots: dict[uuid.UUID, list[SpotInfo]] = {apartment_id: [] for apartment_id in apartment_ids}
    if not apartment_ids:
        return spots
    rows = await session.execute(
        select(ParkingSpot.apartment_id, ParkingSpot.id, ParkingSpot.code, ParkingSpot.vehicle_id, Vehicle.plate_number)
        .outerjoin(Vehicle, Vehicle.id == ParkingSpot.vehicle_id)
        .where(ParkingSpot.apartment_id.in_(apartment_ids))
        .order_by(*spot_order())
    )
    for apartment_id, spot_id, code, vehicle_id, plate_number in rows.all():
        spots[apartment_id].append(SpotInfo(spot_id, code, vehicle_id, plate_number))
    return spots


async def client_parking(session: AsyncSession, client_id: uuid.UUID) -> ClientParking:
    row = (
        await session.execute(
            select(Apartment.id, Apartment.number)
            .join(Client, Client.apartment_id == Apartment.id)
            .where(Client.id == client_id)
        )
    ).first()
    if row is None:
        return ClientParking()
    apartment_id, number = row
    spots = await apartment_spots(session, [apartment_id])
    return ClientParking(apartment_id=apartment_id, apartment_number=number, spots=tuple(spots[apartment_id]))


async def vehicle_on_spot(session: AsyncSession, vehicle_id: uuid.UUID) -> bool:
    found = select(ParkingSpot.id).where(ParkingSpot.vehicle_id == vehicle_id).exists()
    return bool(await session.scalar(select(found)))


async def client_is_resident(session: AsyncSession, client_id: uuid.UUID) -> bool:
    found = select(Client.id).where(Client.id == client_id, Client.apartment_id.is_not(None)).exists()
    return bool(await session.scalar(select(found)))
