import uuid
from typing import Annotated

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.admin.common import apply_changes, changes_from, commit_or_conflict, get_or_404
from app.api.admin.deps import AuditorDep, CurrentAdmin, require_permission
from app.api.deps import AdminClientsDb
from app.errors import ApiError
from app.models.clients import Gate, ParkingSpot, Tariff
from app.schemas.admin import (
    AdminGateOut,
    GateCreate,
    GateUpdate,
    SpotCreate,
    SpotOut,
    SpotUpdate,
    TariffCreate,
    TariffOut,
    TariffUpdate,
)

router = APIRouter(tags=["admin-catalog"])

TariffsReader = Annotated[CurrentAdmin, require_permission("tariffs.read")]
TariffsWriter = Annotated[CurrentAdmin, require_permission("tariffs.write")]
SpotsReader = Annotated[CurrentAdmin, require_permission("spots.read")]
SpotsWriter = Annotated[CurrentAdmin, require_permission("spots.write")]
GatesReader = Annotated[CurrentAdmin, require_permission("gates.read")]
GatesWriter = Annotated[CurrentAdmin, require_permission("gates.write")]


@router.get("/tariffs", response_model=list[TariffOut])
async def list_tariffs(current: TariffsReader, db: AdminClientsDb) -> list[Tariff]:
    return list(await db.scalars(select(Tariff).order_by(Tariff.duration_days, Tariff.code)))


@router.post("/tariffs", response_model=TariffOut, status_code=status.HTTP_201_CREATED)
async def create_tariff(payload: TariffCreate, current: TariffsWriter, db: AdminClientsDb, audit: AuditorDep) -> Tariff:
    tariff = Tariff(**payload.model_dump())
    db.add(tariff)
    await commit_or_conflict(db, {"tariffs_code_key": "code_taken"})
    await audit("tariff.create", "clients", "tariff", tariff.id, payload.model_dump())
    return tariff


@router.patch("/tariffs/{tariff_id}", response_model=TariffOut)
async def update_tariff(
    tariff_id: uuid.UUID,
    payload: TariffUpdate,
    current: TariffsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> Tariff:
    tariff = await get_or_404(db, Tariff, tariff_id, "tariff_not_found")
    changes = apply_changes(tariff, changes_from(payload.model_dump(exclude_unset=True)))
    if changes:
        await commit_or_conflict(db, {})
        await audit("tariff.update", "clients", "tariff", tariff.id, changes)
    return tariff


@router.delete("/tariffs/{tariff_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tariff(tariff_id: uuid.UUID, current: TariffsWriter, db: AdminClientsDb, audit: AuditorDep) -> None:
    tariff = await get_or_404(db, Tariff, tariff_id, "tariff_not_found")
    code = tariff.code
    await db.delete(tariff)
    await commit_or_conflict(db, {}, fallback="tariff_in_use")
    await audit("tariff.delete", "clients", "tariff", tariff_id, {"code": code})


@router.get("/parking-spots", response_model=list[SpotOut])
async def list_spots(current: SpotsReader, db: AdminClientsDb) -> list[ParkingSpot]:
    return list(await db.scalars(select(ParkingSpot).order_by(ParkingSpot.code)))


@router.post("/parking-spots", response_model=SpotOut, status_code=status.HTTP_201_CREATED)
async def create_spot(payload: SpotCreate, current: SpotsWriter, db: AdminClientsDb, audit: AuditorDep) -> ParkingSpot:
    spot = ParkingSpot(**payload.model_dump())
    db.add(spot)
    await commit_or_conflict(db, {"parking_spots_code_key": "code_taken"})
    await audit("parking_spot.create", "clients", "parking_spot", spot.id, payload.model_dump())
    return spot


@router.patch("/parking-spots/{spot_id}", response_model=SpotOut)
async def update_spot(
    spot_id: uuid.UUID,
    payload: SpotUpdate,
    current: SpotsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> ParkingSpot:
    spot = await get_or_404(db, ParkingSpot, spot_id, "spot_not_found")
    changes = apply_changes(spot, changes_from(payload.model_dump(exclude_unset=True), nullable={"zone"}))
    if changes:
        await commit_or_conflict(db, {})
        await audit("parking_spot.update", "clients", "parking_spot", spot.id, changes)
    return spot


@router.delete("/parking-spots/{spot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_spot(spot_id: uuid.UUID, current: SpotsWriter, db: AdminClientsDb, audit: AuditorDep) -> None:
    spot = await get_or_404(db, ParkingSpot, spot_id, "spot_not_found")
    code = spot.code
    await db.delete(spot)
    await commit_or_conflict(db, {}, fallback="spot_in_use")
    await audit("parking_spot.delete", "clients", "parking_spot", spot_id, {"code": code})


@router.get("/gates", response_model=list[AdminGateOut])
async def list_gates(current: GatesReader, db: AdminClientsDb) -> list[Gate]:
    return list(await db.scalars(select(Gate).order_by(Gate.code)))


@router.post("/gates", response_model=AdminGateOut, status_code=status.HTTP_201_CREATED)
async def create_gate(payload: GateCreate, current: GatesWriter, db: AdminClientsDb, audit: AuditorDep) -> Gate:
    gate = Gate(**payload.model_dump())
    db.add(gate)
    await commit_or_conflict(db, {"gates_code_key": "code_taken"})
    await audit("gate.create", "clients", "gate", gate.id, payload.model_dump())
    return gate


@router.patch("/gates/{gate_id}", response_model=AdminGateOut)
async def update_gate(
    gate_id: uuid.UUID,
    payload: GateUpdate,
    current: GatesWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> Gate:
    gate = await get_or_404(db, Gate, gate_id, "gate_not_found")
    data = changes_from(payload.model_dump(exclude_unset=True), nullable={"latitude", "longitude", "geofence_radius_m"})
    location = [data.get(field, getattr(gate, field)) for field in ("latitude", "longitude", "geofence_radius_m")]
    if len({value is None for value in location}) > 1:
        raise ApiError(422, "invalid_location")
    changes = apply_changes(gate, data)
    if changes:
        await commit_or_conflict(db, {})
        await audit("gate.update", "clients", "gate", gate.id, changes)
    return gate


@router.delete("/gates/{gate_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_gate(gate_id: uuid.UUID, current: GatesWriter, db: AdminClientsDb, audit: AuditorDep) -> None:
    gate = await get_or_404(db, Gate, gate_id, "gate_not_found")
    code = gate.code
    await db.delete(gate)
    await commit_or_conflict(db, {}, fallback="gate_in_use")
    await audit("gate.delete", "clients", "gate", gate_id, {"code": code})
