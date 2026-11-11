import uuid

from fastapi import APIRouter, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb
from app.errors import conflict, not_found, violated_constraint
from app.models.clients import Vehicle
from app.schemas.client import VehicleCreate, VehicleOut

MAX_VEHICLES_PER_CLIENT = 5

router = APIRouter(prefix="/vehicles", tags=["client-vehicles"])


@router.get("", response_model=list[VehicleOut])
async def list_vehicles(current: CurrentClientDep, db: ClientsDb) -> list[Vehicle]:
    result = await db.scalars(
        select(Vehicle).where(Vehicle.client_id == current.client.id).order_by(Vehicle.created_at)
    )
    return list(result)


@router.post("", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
async def add_vehicle(payload: VehicleCreate, current: CurrentClientDep, db: ClientsDb) -> Vehicle:
    existing = await db.scalars(select(Vehicle.id).where(Vehicle.client_id == current.client.id))
    if len(existing.all()) >= MAX_VEHICLES_PER_CLIENT:
        raise conflict("vehicle_limit_reached")
    vehicle = Vehicle(client_id=current.client.id, **payload.model_dump())
    db.add(vehicle)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if violated_constraint(exc) == "vehicles_plate_number_key":
            raise conflict("plate_taken") from exc
        raise
    return vehicle


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_vehicle(vehicle_id: uuid.UUID, current: CurrentClientDep, db: ClientsDb) -> None:
    result = await db.execute(
        delete(Vehicle)
        .where(Vehicle.id == vehicle_id, Vehicle.client_id == current.client.id)
        .returning(Vehicle.id)
    )
    if result.scalar_one_or_none() is None:
        raise not_found("vehicle_not_found")
    await db.commit()
