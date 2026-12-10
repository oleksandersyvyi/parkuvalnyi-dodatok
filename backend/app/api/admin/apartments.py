import uuid
from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.api.admin.common import commit_or_conflict
from app.api.admin.deps import AuditorDep, CurrentAdmin, require_permission
from app.api.deps import AdminClientsDb
from app.errors import conflict, not_found, violated_constraint
from app.models.clients import Apartment, Client, ParkingSpot
from app.schemas.admin import (
    AdminApartmentOut,
    AdminApartmentSpotUpdate,
    AdminParkingSpotRef,
    AdminResidentOut,
)
from app.services.parking import apartment_spots

router = APIRouter(tags=["admin-apartments"])

ApartmentsReader = Annotated[CurrentAdmin, require_permission("apartments.read")]
ApartmentsWriter = Annotated[CurrentAdmin, require_permission("apartments.write")]

SPOT_CONFLICTS = {"parking_spots_apartment_limit": "apartment_spot_limit"}


async def _apartments(db: AdminClientsDb, apartment_id: uuid.UUID | None = None) -> list[AdminApartmentOut]:
    statement = select(Apartment).order_by(Apartment.number)
    residents_query = select(Client).where(Client.apartment_id.is_not(None)).order_by(Client.last_name, Client.id)
    if apartment_id is not None:
        statement = statement.where(Apartment.id == apartment_id)
        residents_query = residents_query.where(Client.apartment_id == apartment_id)
    apartments = list(await db.scalars(statement))
    residents: dict[uuid.UUID, list[AdminResidentOut]] = defaultdict(list)
    for client in await db.scalars(residents_query):
        residents[client.apartment_id].append(
            AdminResidentOut(id=client.id, first_name=client.first_name, last_name=client.last_name, status=client.status)
        )
    spots = await apartment_spots(db, [apartment.id for apartment in apartments])
    return [
        AdminApartmentOut(
            id=apartment.id,
            number=apartment.number,
            parking_spots=[
                AdminParkingSpotRef(id=spot.id, code=spot.code, vehicle_id=spot.vehicle_id, plate_number=spot.plate_number)
                for spot in spots[apartment.id]
            ],
            residents=residents[apartment.id],
        )
        for apartment in apartments
    ]


async def _locked_apartment(db: AdminClientsDb, apartment_id: uuid.UUID, *, deleting: bool = False) -> Apartment:
    apartment = await db.scalar(
        select(Apartment).where(Apartment.id == apartment_id).with_for_update(key_share=not deleting)
    )
    if apartment is None:
        raise not_found("apartment_not_found")
    return apartment


async def _apartment_spot(db: AdminClientsDb, apartment: Apartment, spot_id: uuid.UUID) -> ParkingSpot:
    spot = await db.scalar(
        select(ParkingSpot).where(ParkingSpot.id == spot_id, ParkingSpot.apartment_id == apartment.id).with_for_update()
    )
    if spot is None:
        raise not_found("spot_not_found")
    return spot


async def _free_spot(db: AdminClientsDb, spot_id: uuid.UUID) -> ParkingSpot:
    spot = await db.scalar(select(ParkingSpot).where(ParkingSpot.id == spot_id).with_for_update())
    if spot is None:
        raise conflict("spot_not_found")
    if spot.apartment_id is not None:
        raise conflict("spot_taken")
    if not spot.is_active:
        raise conflict("spot_inactive")
    return spot


async def _set_spot(db: AdminClientsDb, spot_id: uuid.UUID, **values: Any) -> None:
    try:
        await db.execute(
            update(ParkingSpot)
            .where(ParkingSpot.id == spot_id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
    except IntegrityError as exc:
        await db.rollback()
        code = SPOT_CONFLICTS.get(violated_constraint(exc) or "")
        if code is None:
            raise
        raise conflict(code) from exc


async def _fill(db: AdminClientsDb, apartment_id: uuid.UUID) -> None:
    await db.execute(select(func.fill_parking_spot_vehicle(apartment_id)))


@router.get("/apartments", response_model=list[AdminApartmentOut])
async def list_apartments(current: ApartmentsReader, db: AdminClientsDb) -> list[AdminApartmentOut]:
    return await _apartments(db)


@router.post(
    "/apartments/{apartment_id}/parking-spots", response_model=AdminApartmentOut, status_code=status.HTTP_201_CREATED
)
async def assign_apartment_spot(
    apartment_id: uuid.UUID,
    payload: AdminApartmentSpotUpdate,
    current: ApartmentsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminApartmentOut:
    apartment = await _locked_apartment(db, apartment_id)
    spot = await _free_spot(db, payload.spot_id)
    await _set_spot(db, spot.id, apartment_id=apartment.id)
    await _fill(db, apartment.id)
    await commit_or_conflict(db, SPOT_CONFLICTS)
    await audit(
        "apartment.spot_assign", "clients", "apartment", apartment.id, {"number": apartment.number, "spot_code": spot.code}
    )
    return (await _apartments(db, apartment.id))[0]


@router.put("/apartments/{apartment_id}/parking-spots/{spot_id}", response_model=AdminApartmentOut)
async def move_apartment_spot(
    apartment_id: uuid.UUID,
    spot_id: uuid.UUID,
    payload: AdminApartmentSpotUpdate,
    current: ApartmentsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminApartmentOut:
    apartment = await _locked_apartment(db, apartment_id)
    source = await _apartment_spot(db, apartment, spot_id)
    target = await _free_spot(db, payload.spot_id)
    vehicle_id = source.vehicle_id
    await _set_spot(db, source.id, apartment_id=None, vehicle_id=None)
    await _set_spot(db, target.id, apartment_id=apartment.id, vehicle_id=vehicle_id)
    await commit_or_conflict(db, SPOT_CONFLICTS)
    await audit(
        "apartment.spot_move",
        "clients",
        "apartment",
        apartment.id,
        {"number": apartment.number, "from": source.code, "to": target.code},
    )
    return (await _apartments(db, apartment.id))[0]


@router.delete("/apartments/{apartment_id}/parking-spots/{spot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def release_apartment_spot(
    apartment_id: uuid.UUID,
    spot_id: uuid.UUID,
    current: ApartmentsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> None:
    apartment = await _locked_apartment(db, apartment_id)
    spot = await _apartment_spot(db, apartment, spot_id)
    await _set_spot(db, spot.id, apartment_id=None, vehicle_id=None)
    await _fill(db, apartment.id)
    await commit_or_conflict(db, {})
    await audit(
        "apartment.spot_release", "clients", "apartment", apartment.id, {"number": apartment.number, "spot_code": spot.code}
    )


@router.delete("/apartments/{apartment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_apartment(
    apartment_id: uuid.UUID,
    current: ApartmentsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> None:
    apartment = await _locked_apartment(db, apartment_id, deleting=True)
    if await db.scalar(select(Client.id).where(Client.apartment_id == apartment.id).limit(1)) is not None:
        raise conflict("apartment_has_residents")
    number = apartment.number
    spot_codes = [spot.code for spot in (await apartment_spots(db, [apartment.id]))[apartment.id]]
    await db.execute(
        update(ParkingSpot)
        .where(ParkingSpot.apartment_id == apartment.id)
        .values(apartment_id=None, vehicle_id=None)
        .execution_options(synchronize_session=False)
    )
    await db.delete(apartment)
    await commit_or_conflict(db, {"clients_apartment_id_fkey": "apartment_has_residents"})
    await audit("apartment.delete", "clients", "apartment", apartment_id, {"number": number, "spot_codes": spot_codes})
