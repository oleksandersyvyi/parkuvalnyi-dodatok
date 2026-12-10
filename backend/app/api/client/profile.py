import uuid

from fastapi import APIRouter, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb
from app.errors import conflict, not_found, violated_constraint
from app.models.clients import Client, ClientDevice, ParkingSpot, Vehicle
from app.schemas.client import (
    ClientProfile,
    ClientProfileUpdate,
    ClientProfileWithParking,
    ParkingSpotOut,
    ParkingVehicleUpdate,
    PasswordChangeRequest,
    PushTokenUpdate,
)
from app.services.client_auth import change_client_password
from app.services.parking import client_parking

router = APIRouter(prefix="/me", tags=["client-profile"])


async def _profile(db: ClientsDb, current: CurrentClientDep) -> ClientProfileWithParking:
    parking = await client_parking(db, current.client.id)
    profile = ClientProfile.model_validate(current.client)
    spots = [
        ParkingSpotOut(id=spot.id, code=spot.code, vehicle_id=spot.vehicle_id, plate_number=spot.plate_number)
        for spot in parking.spots
    ]
    return ClientProfileWithParking(
        **profile.model_dump(), apartment_number=parking.apartment_number, parking_spots=spots
    )


@router.get("", response_model=ClientProfileWithParking)
async def get_profile(current: CurrentClientDep, db: ClientsDb) -> ClientProfileWithParking:
    return await _profile(db, current)


@router.put("/parking-spots/{spot_id}", response_model=ClientProfileWithParking)
async def set_parking_vehicle(
    spot_id: uuid.UUID, payload: ParkingVehicleUpdate, current: CurrentClientDep, db: ClientsDb
) -> ClientProfileWithParking:
    await db.execute(select(Client.id).where(Client.id == current.client.id).with_for_update(read=True))
    vehicle_id = await db.scalar(
        select(Vehicle.id)
        .where(Vehicle.id == payload.vehicle_id, Vehicle.client_id == current.client.id)
        .with_for_update(read=True, key_share=True)
    )
    if vehicle_id is None:
        raise not_found("vehicle_not_found")
    parking = await client_parking(db, current.client.id)
    spot = next((spot for spot in parking.spots if spot.id == spot_id), None)
    if spot is None:
        raise not_found("spot_not_found")
    if spot.vehicle_id == vehicle_id:
        return await _profile(db, current)
    if vehicle_id in parking.vehicle_ids:
        raise conflict("vehicle_already_on_spot")
    try:
        result = await db.execute(
            update(ParkingSpot)
            .where(ParkingSpot.id == spot.id, ParkingSpot.apartment_id == parking.apartment_id)
            .values(vehicle_id=vehicle_id)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            await db.rollback()
            raise not_found("spot_not_found")
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        constraint = violated_constraint(exc)
        if constraint == "parking_spots_vehicle_unique":
            raise conflict("vehicle_already_on_spot") from exc
        if constraint == "parking_spots_vehicle_of_apartment":
            raise not_found("spot_not_found") from exc
        raise
    return await _profile(db, current)


@router.patch("", response_model=ClientProfileWithParking)
async def update_profile(payload: ClientProfileUpdate, current: CurrentClientDep, db: ClientsDb) -> ClientProfileWithParking:
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field in ("first_name", "last_name") and value is None:
            continue
        setattr(current.client, field, value)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if violated_constraint(exc) == "clients_email_key":
            raise conflict("email_taken") from exc
        raise
    return await _profile(db, current)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(payload: PasswordChangeRequest, current: CurrentClientDep, db: ClientsDb) -> None:
    await change_client_password(
        db,
        current.client,
        current.session,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )


@router.put("/push-token", status_code=status.HTTP_204_NO_CONTENT)
async def set_push_token(payload: PushTokenUpdate, current: CurrentClientDep, db: ClientsDb) -> None:
    device_id = current.session.device_id
    if device_id is None:
        raise conflict("device_unknown")
    await db.execute(
        update(ClientDevice)
        .where(ClientDevice.push_token == payload.push_token, ClientDevice.id != device_id)
        .values(push_token=None)
    )
    await db.execute(
        update(ClientDevice)
        .where(ClientDevice.id == device_id, ClientDevice.client_id == current.client.id)
        .values(push_token=payload.push_token)
    )
    await db.commit()


@router.delete("/push-token", status_code=status.HTTP_204_NO_CONTENT)
async def clear_push_token(current: CurrentClientDep, db: ClientsDb) -> None:
    device_id = current.session.device_id
    if device_id is not None:
        await db.execute(
            update(ClientDevice)
            .where(ClientDevice.id == device_id, ClientDevice.client_id == current.client.id)
            .values(push_token=None)
        )
        await db.commit()
