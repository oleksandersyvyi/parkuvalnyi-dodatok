import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clients import Gate, GateOpenRequest, ParkingPresence

SubjectKind = Literal["vehicle", "guest", "client"]
RECENT_EXIT = timedelta(seconds=60)


@dataclass(frozen=True)
class PresenceSubject:
    client_id: uuid.UUID
    kind: SubjectKind
    vehicle_id: uuid.UUID | None = None
    guest_pass_id: uuid.UUID | None = None
    plate_number: str | None = None


def _inside() -> Any:
    return ParkingPresence.exited_at.is_(None)


def _same_plate(subject: PresenceSubject) -> Any | None:
    if subject.plate_number is None:
        return None
    return and_(_inside(), ParkingPresence.plate_number == subject.plate_number)


def _own_client_row(subject: PresenceSubject) -> Any:
    return and_(_inside(), ParkingPresence.subject == "client", ParkingPresence.client_id == subject.client_id)


def _own_app_vehicle_row(subject: PresenceSubject) -> Any:
    from_app = select(GateOpenRequest.id).where(
        GateOpenRequest.id == ParkingPresence.entry_request_id, GateOpenRequest.source == "app"
    )
    return and_(
        _inside(),
        ParkingPresence.subject == "vehicle",
        ParkingPresence.client_id == subject.client_id,
        from_app.exists(),
    )


def _identity(subject: PresenceSubject) -> list[Any]:
    if subject.kind == "vehicle":
        own = and_(_inside(), ParkingPresence.subject == "vehicle", ParkingPresence.vehicle_id == subject.vehicle_id)
    elif subject.kind == "guest":
        own = and_(_inside(), ParkingPresence.subject == "guest", ParkingPresence.guest_pass_id == subject.guest_pass_id)
    else:
        own = and_(_inside(), ParkingPresence.subject != "guest", ParkingPresence.client_id == subject.client_id)
    plate = _same_plate(subject)
    return [own] if plate is None else [own, plate]


def _exit_candidates(subject: PresenceSubject) -> list[Any]:
    if subject.kind == "vehicle":
        return [*_identity(subject), _own_client_row(subject), _own_app_vehicle_row(subject)]
    if subject.kind == "guest":
        return _identity(subject)
    own_vehicle = and_(_inside(), ParkingPresence.subject == "vehicle", ParkingPresence.client_id == subject.client_id)
    return [_own_client_row(subject), own_vehicle]


async def is_inside(
    session: AsyncSession, subject: PresenceSubject, ignore_entry: uuid.UUID | None = None
) -> bool:
    condition = or_(*_identity(subject))
    if ignore_entry is not None:
        condition = and_(condition, ParkingPresence.entry_request_id != ignore_entry)
    found = select(ParkingPresence.id).where(condition).exists()
    return bool(await session.scalar(select(found)))


async def _last_exit(session: AsyncSession, subject: PresenceSubject) -> Any:
    keys = []
    if subject.kind == "vehicle" and subject.vehicle_id is not None:
        keys.append(ParkingPresence.vehicle_id == subject.vehicle_id)
    if subject.kind == "guest":
        keys.append(ParkingPresence.guest_pass_id == subject.guest_pass_id)
    if subject.plate_number is not None:
        keys.append(ParkingPresence.plate_number == subject.plate_number)
    if not keys:
        return None
    return await session.scalar(
        select(func.max(ParkingPresence.exited_at)).where(
            or_(*keys), ParkingPresence.exited_at > func.clock_timestamp() - RECENT_EXIT
        )
    )


async def _exit_conditions(session: AsyncSession, subject: PresenceSubject) -> list[Any]:
    identity = _identity(subject)
    candidates = _exit_candidates(subject)
    last_exit = await _last_exit(session, subject)
    if last_exit is None:
        return candidates
    entered_later = (
        select(GateOpenRequest.id)
        .where(GateOpenRequest.id == ParkingPresence.entry_request_id, GateOpenRequest.resolved_at > last_exit)
        .exists()
    )
    fallbacks = candidates[len(identity):]
    return [*identity, *(and_(condition, entered_later) for condition in fallbacks)]


async def can_leave(session: AsyncSession, gate: Gate, subject: PresenceSubject) -> bool:
    if gate.direction != "exit":
        return False
    found = select(ParkingPresence.id).where(or_(*await _exit_conditions(session, subject))).exists()
    return bool(await session.scalar(select(found)))


async def record_entry(session: AsyncSession, subject: PresenceSubject, request_id: uuid.UUID) -> None:
    values: dict[str, Any] = {
        "client_id": subject.client_id,
        "subject": subject.kind,
        "entry_request_id": request_id,
    }
    if subject.kind == "vehicle" and subject.vehicle_id is not None:
        values["vehicle_id"] = subject.vehicle_id
    if subject.kind == "guest":
        values["guest_pass_id"] = subject.guest_pass_id
    if subject.plate_number is not None:
        values["plate_number"] = subject.plate_number
    await session.execute(insert(ParkingPresence).values(**values).on_conflict_do_nothing())


async def record_exit(session: AsyncSession, subject: PresenceSubject, request_id: uuid.UUID) -> None:
    for condition in await _exit_conditions(session, subject):
        oldest = (
            select(ParkingPresence.id)
            .where(condition)
            .order_by(ParkingPresence.entered_at, ParkingPresence.id)
            .limit(1)
            .scalar_subquery()
        )
        closed = await session.scalar(
            update(ParkingPresence)
            .where(ParkingPresence.id == oldest, ParkingPresence.exited_at.is_(None))
            .values(exited_at=func.clock_timestamp(), closed_by="exit", exit_request_id=request_id)
            .returning(ParkingPresence.id)
        )
        if closed is not None:
            return


async def record_passage(session: AsyncSession, gate: Gate, subject: PresenceSubject, request_id: uuid.UUID) -> None:
    if gate.direction == "entry":
        await record_entry(session, subject, request_id)
    elif gate.direction == "exit":
        await record_exit(session, subject, request_id)


async def blocks_entry(
    session: AsyncSession, gate: Gate, subject: PresenceSubject, ignore_entry: uuid.UUID | None = None
) -> bool:
    return gate.direction == "entry" and await is_inside(session, subject, ignore_entry)


def _subject_values(subject: PresenceSubject) -> dict[str, Any]:
    if subject.kind == "guest":
        return {"subject": "guest", "guest_pass_id": subject.guest_pass_id, "vehicle_id": None}
    return {"subject": "vehicle", "guest_pass_id": None, "vehicle_id": subject.vehicle_id}


async def _adopt_entry(
    session: AsyncSession, subject: PresenceSubject, app_request_id: uuid.UUID, request_id: uuid.UUID
) -> None:
    row = (
        await session.execute(
            select(
                ParkingPresence.id, ParkingPresence.subject, ParkingPresence.vehicle_id, ParkingPresence.guest_pass_id
            ).where(ParkingPresence.entry_request_id == app_request_id, _inside())
        )
    ).first()
    if row is None:
        await record_entry(session, subject, request_id)
        return
    values = _subject_values(subject)
    if (row.subject, row.vehicle_id, row.guest_pass_id) == (values["subject"], values["vehicle_id"], values["guest_pass_id"]):
        return
    await session.execute(
        update(ParkingPresence)
        .where(ParkingPresence.id == row.id)
        .values(**values, plate_number=subject.plate_number)
    )


async def _reopen(session: AsyncSession, presence_id: uuid.UUID, app_request_id: uuid.UUID) -> None:
    row = (
        await session.execute(
            select(
                ParkingPresence.client_id,
                ParkingPresence.subject,
                ParkingPresence.vehicle_id,
                ParkingPresence.guest_pass_id,
                ParkingPresence.plate_number,
            ).where(ParkingPresence.id == presence_id)
        )
    ).one()
    clashes = []
    if row.subject == "vehicle" and row.vehicle_id is not None:
        clashes.append(and_(ParkingPresence.subject == "vehicle", ParkingPresence.vehicle_id == row.vehicle_id))
    if row.subject == "guest":
        clashes.append(and_(ParkingPresence.subject == "guest", ParkingPresence.guest_pass_id == row.guest_pass_id))
    if row.subject == "client":
        clashes.append(and_(ParkingPresence.subject == "client", ParkingPresence.client_id == row.client_id))
    if row.plate_number is not None:
        clashes.append(ParkingPresence.plate_number == row.plate_number)
    clash = select(ParkingPresence.id).where(_inside(), or_(*clashes)).exists()
    if await session.scalar(select(clash)):
        return
    try:
        async with session.begin_nested():
            await session.execute(
                update(ParkingPresence)
                .where(ParkingPresence.id == presence_id, ParkingPresence.exit_request_id == app_request_id)
                .values(exited_at=None, closed_by=None, exit_request_id=None)
            )
    except IntegrityError:
        return


async def _confirmed_by_camera(session: AsyncSession, presence_id: uuid.UUID) -> bool:
    entry = select(ParkingPresence.entry_request_id).where(ParkingPresence.id == presence_id).scalar_subquery()
    from_camera = select(GateOpenRequest.id).where(GateOpenRequest.id == entry, GateOpenRequest.source == "camera")
    adopted = select(GateOpenRequest.id).where(
        GateOpenRequest.adopted_request_id == entry, GateOpenRequest.status == "opened"
    )
    found = from_camera.union_all(adopted).exists()
    return bool(await session.scalar(select(found)))


async def _adopt_exit(
    session: AsyncSession, subject: PresenceSubject, app_request_id: uuid.UUID, request_id: uuid.UUID
) -> None:
    closed_by_app = (
        await session.execute(
            select(ParkingPresence.id, ParkingPresence.subject, ParkingPresence.vehicle_id, ParkingPresence.plate_number)
            .where(ParkingPresence.exit_request_id == app_request_id, ParkingPresence.closed_by == "exit")
            .limit(1)
        )
    ).first()
    own = await session.scalar(
        select(ParkingPresence.id)
        .where(or_(*_identity(subject)))
        .order_by(ParkingPresence.entered_at, ParkingPresence.id)
        .limit(1)
    )
    if own is not None:
        await session.execute(
            update(ParkingPresence)
            .where(ParkingPresence.id == own, ParkingPresence.exited_at.is_(None))
            .values(exited_at=func.clock_timestamp(), closed_by="exit", exit_request_id=request_id)
        )
        if closed_by_app is not None:
            await _reopen(session, closed_by_app.id, app_request_id)
        return
    if closed_by_app is None or closed_by_app.subject == "client" or closed_by_app.plate_number is None:
        return
    same_car = closed_by_app.plate_number == subject.plate_number or (
        subject.vehicle_id is not None and closed_by_app.vehicle_id == subject.vehicle_id
    )
    if not same_car and await _confirmed_by_camera(session, closed_by_app.id):
        await _reopen(session, closed_by_app.id, app_request_id)


async def adopt_passage(
    session: AsyncSession, gate: Gate, subject: PresenceSubject, app_request_id: uuid.UUID, request_id: uuid.UUID
) -> None:
    if gate.direction == "entry":
        await _adopt_entry(session, subject, app_request_id, request_id)
    elif gate.direction == "exit":
        await _adopt_exit(session, subject, app_request_id, request_id)
