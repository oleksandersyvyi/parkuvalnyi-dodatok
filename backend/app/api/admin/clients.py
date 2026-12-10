import re
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin.common import (
    apply_changes,
    changes_from,
    commit_or_conflict,
    get_or_404,
    like_pattern,
    paginate,
)
from app.api.admin.deps import AuditorDep, CurrentAdmin, Limit, Offset, require_permission
from app.api.deps import AdminClientsDb
from app.models.clients import Apartment, Client, ClientDevice, ClientSession, Vehicle
from app.schemas.admin import (
    AdminClientCreate,
    AdminClientDetail,
    AdminClientOut,
    AdminClientUpdate,
    AdminParkingSpotRef,
    AdminVehicleCreate,
    AdminVehicleOut,
    ClientStatus,
    Page,
)
from app.security import hash_password
from app.services.parking import client_parking

router = APIRouter(tags=["admin-clients"])

CLIENT_CONFLICTS = {
    "clients_phone_key": "phone_taken",
    "clients_email_key": "email_taken",
    "clients_active_requires_password": "password_required",
}

ClientsReader = Annotated[CurrentAdmin, require_permission("clients.read")]
ClientsWriter = Annotated[CurrentAdmin, require_permission("clients.write")]
VehiclesWriter = Annotated[CurrentAdmin, require_permission("vehicles.write")]


async def apartment_id_for(db: AsyncSession, number: int) -> uuid.UUID:
    while True:
        created = await db.scalar(
            insert(Apartment)
            .values(number=number)
            .on_conflict_do_nothing(index_elements=["number"])
            .returning(Apartment.id)
        )
        if created is not None:
            return created
        existing = await db.scalar(
            select(Apartment.id).where(Apartment.number == number).with_for_update(read=True, key_share=True)
        )
        if existing is not None:
            return existing


async def clients_out(db: AsyncSession, clients: list[Client]) -> list[AdminClientOut]:
    ids = {client.apartment_id for client in clients if client.apartment_id is not None}
    numbers: dict[uuid.UUID, int] = {}
    if ids:
        numbers = dict((await db.execute(select(Apartment.id, Apartment.number).where(Apartment.id.in_(ids)))).all())
    return [
        AdminClientOut.model_validate(client).model_copy(update={"apartment_number": numbers.get(client.apartment_id)})
        for client in clients
    ]


async def client_out(db: AsyncSession, client: Client) -> AdminClientOut:
    return (await clients_out(db, [client]))[0]


@router.get("/clients", response_model=Page[AdminClientOut])
async def list_clients(
    current: ClientsReader,
    db: AdminClientsDb,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    status_filter: Annotated[ClientStatus | None, Query(alias="status")] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminClientOut]:
    statement = select(Client)
    if q:
        pattern = like_pattern(q.strip())
        phone_pattern = like_pattern(re.sub(r"[\s\-()]", "", q))
        statement = statement.where(
            or_(
                Client.phone.ilike(phone_pattern, escape="\\"),
                Client.first_name.ilike(pattern, escape="\\"),
                Client.last_name.ilike(pattern, escape="\\"),
                Client.email.ilike(pattern, escape="\\"),
            )
        )
    if status_filter:
        statement = statement.where(Client.status == status_filter)
    items, total = await paginate(db, statement.order_by(Client.created_at.desc(), Client.id), limit, offset)
    return Page[AdminClientOut](items=await clients_out(db, items), total=total)


@router.get("/clients/{client_id}", response_model=AdminClientDetail)
async def get_client(client_id: uuid.UUID, current: ClientsReader, db: AdminClientsDb) -> AdminClientDetail:
    client = await get_or_404(db, Client, client_id, "client_not_found")
    vehicles = await db.scalars(select(Vehicle).where(Vehicle.client_id == client_id).order_by(Vehicle.created_at))
    parking = await client_parking(db, client_id)
    return AdminClientDetail(
        **(await client_out(db, client)).model_dump(),
        vehicles=[AdminVehicleOut.model_validate(vehicle) for vehicle in vehicles],
        parking_spots=[
            AdminParkingSpotRef(id=spot.id, code=spot.code, vehicle_id=spot.vehicle_id, plate_number=spot.plate_number)
            for spot in parking.spots
        ],
    )


@router.post("/clients", response_model=AdminClientOut, status_code=status.HTTP_201_CREATED)
async def create_client(
    payload: AdminClientCreate,
    current: ClientsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminClientOut:
    client = Client(
        phone=payload.phone,
        email=payload.email,
        first_name=payload.first_name,
        last_name=payload.last_name,
        password_hash=await hash_password(payload.password) if payload.password else None,
        status="active" if payload.password else "pending",
    )
    if payload.apartment_number is not None:
        client.apartment_id = await apartment_id_for(db, payload.apartment_number)
    db.add(client)
    await commit_or_conflict(db, CLIENT_CONFLICTS)
    await audit(
        "client.create",
        "clients",
        "client",
        client.id,
        payload.model_dump(exclude={"password"}) | {"status": client.status},
    )
    return await client_out(db, client)


@router.patch("/clients/{client_id}", response_model=AdminClientOut)
async def update_client(
    client_id: uuid.UUID,
    payload: AdminClientUpdate,
    current: ClientsWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminClientOut:
    client = await get_or_404(db, Client, client_id, "client_not_found")
    data = payload.model_dump(exclude_unset=True)
    password = data.pop("password", None)
    moving = "apartment_number" in data
    apartment_number = data.pop("apartment_number", None)
    changes = apply_changes(client, changes_from(data, nullable={"email"}))
    if moving:
        apartment_id = await apartment_id_for(db, apartment_number) if apartment_number is not None else None
        if client.apartment_id != apartment_id:
            client.apartment_id = apartment_id
            changes["apartment_number"] = apartment_number
    if password:
        client.password_hash = await hash_password(password)
        client.failed_login_attempts = 0
        client.locked_until = None
    if password or changes.get("status") == "blocked":
        await db.execute(
            update(ClientSession)
            .where(ClientSession.client_id == client.id, ClientSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
            .execution_options(synchronize_session=False)
        )
        await db.execute(
            update(ClientDevice)
            .where(ClientDevice.client_id == client.id, ClientDevice.push_token.is_not(None))
            .values(push_token=None)
            .execution_options(synchronize_session=False)
        )
    await commit_or_conflict(db, CLIENT_CONFLICTS)
    if changes or password:
        await audit(
            "client.update",
            "clients",
            "client",
            client.id,
            changes | ({"credentials_reset": True} if password else {}),
        )
    return await client_out(db, client)


@router.delete("/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_client(client_id: uuid.UUID, current: ClientsWriter, db: AdminClientsDb, audit: AuditorDep) -> None:
    client = await get_or_404(db, Client, client_id, "client_not_found")
    phone = client.phone
    await db.delete(client)
    await commit_or_conflict(db, {}, fallback="client_has_history")
    await audit("client.delete", "clients", "client", client_id, {"phone": phone})


@router.post(
    "/clients/{client_id}/vehicles",
    response_model=AdminVehicleOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_vehicle(
    client_id: uuid.UUID,
    payload: AdminVehicleCreate,
    current: VehiclesWriter,
    db: AdminClientsDb,
    audit: AuditorDep,
) -> AdminVehicleOut:
    await get_or_404(db, Client, client_id, "client_not_found")
    vehicle = Vehicle(client_id=client_id, **payload.model_dump())
    db.add(vehicle)
    await commit_or_conflict(db, {"vehicles_plate_number_key": "plate_taken"})
    await audit("vehicle.create", "clients", "vehicle", vehicle.id, payload.model_dump() | {"client_id": client_id})
    return AdminVehicleOut.model_validate(vehicle)


@router.delete("/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vehicle(vehicle_id: uuid.UUID, current: VehiclesWriter, db: AdminClientsDb, audit: AuditorDep) -> None:
    vehicle = await get_or_404(db, Vehicle, vehicle_id, "vehicle_not_found")
    details = {"client_id": vehicle.client_id, "plate_number": vehicle.plate_number}
    await db.delete(vehicle)
    await commit_or_conflict(db, {})
    await audit("vehicle.delete", "clients", "vehicle", vehicle_id, details)
