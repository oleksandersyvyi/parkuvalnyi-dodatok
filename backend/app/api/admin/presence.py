import uuid
from typing import Annotated

from fastapi import APIRouter, status
from sqlalchemy import func, select, update

from app.api.admin.deps import AuditorDep, CurrentAdmin, Limit, Offset, OptionalId, require_permission
from app.api.deps import AdminClientsDb
from app.errors import conflict, not_found
from app.models.clients import Client, ParkingPresence
from app.schemas.admin import AdminPresenceOut, Page

router = APIRouter(prefix="/presence", tags=["admin-presence"])

PresenceReader = Annotated[CurrentAdmin, require_permission("presence.read")]
PresenceWriter = Annotated[CurrentAdmin, require_permission("presence.write")]


def _out(presence: ParkingPresence, first_name: str, last_name: str) -> AdminPresenceOut:
    return AdminPresenceOut(
        id=presence.id,
        client_id=presence.client_id,
        client_name=f"{first_name} {last_name}",
        subject=presence.subject,
        vehicle_id=presence.vehicle_id,
        guest_pass_id=presence.guest_pass_id,
        plate_number=presence.plate_number,
        entry_request_id=presence.entry_request_id,
        entered_at=presence.entered_at,
        exit_request_id=presence.exit_request_id,
        exited_at=presence.exited_at,
        closed_by=presence.closed_by,
    )


@router.get("", response_model=Page[AdminPresenceOut])
async def list_presence(
    current: PresenceReader,
    db: AdminClientsDb,
    inside: bool = True,
    client_id: OptionalId = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminPresenceOut]:
    condition = ParkingPresence.exited_at.is_(None) if inside else ParkingPresence.exited_at.is_not(None)
    statement = (
        select(ParkingPresence, Client.first_name, Client.last_name)
        .join(Client, Client.id == ParkingPresence.client_id)
        .where(condition)
    )
    if client_id:
        statement = statement.where(ParkingPresence.client_id == client_id)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = (
        await db.execute(
            statement.order_by(ParkingPresence.entered_at.desc(), ParkingPresence.id).limit(limit).offset(offset)
        )
    ).all()
    return Page[AdminPresenceOut](
        items=[_out(row.ParkingPresence, row.first_name, row.last_name) for row in rows], total=int(total or 0)
    )


@router.post("/{presence_id}/close", response_model=AdminPresenceOut)
async def close_presence(
    presence_id: uuid.UUID, current: PresenceWriter, db: AdminClientsDb, audit: AuditorDep
) -> AdminPresenceOut:
    found = await db.scalar(select(ParkingPresence.id).where(ParkingPresence.id == presence_id))
    if found is None:
        raise not_found("presence_not_found")
    closed = await db.scalar(
        update(ParkingPresence)
        .where(ParkingPresence.id == presence_id, ParkingPresence.exited_at.is_(None))
        .values(exited_at=func.clock_timestamp(), closed_by="admin")
        .returning(ParkingPresence.id)
    )
    if closed is None:
        await db.rollback()
        raise conflict("presence_already_closed")
    await db.commit()
    result = (
        await db.execute(
            select(ParkingPresence, Client.first_name, Client.last_name)
            .join(Client, Client.id == ParkingPresence.client_id)
            .where(ParkingPresence.id == presence_id)
            .execution_options(populate_existing=True)
        )
    ).one()
    details = {"plate_number": result.ParkingPresence.plate_number}
    await audit("presence.close", "clients", "parking_presence", presence_id, details)
    return _out(result.ParkingPresence, result.first_name, result.last_name)
