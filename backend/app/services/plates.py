import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Date, and_, case, cast, exists, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import Settings
from app.models.clients import (
    Client,
    Gate,
    GateDevice,
    GateOpenRequest,
    GuestPass,
    ParkingPresence,
    PlateRecognition,
    PlateRecognitionPhoto,
    Vehicle,
)
from app.plate_text import display_plate, plate_candidates
from app.services.gates import GateController, open_safely, plate_blacklisted
from app.services.parking import client_is_resident, vehicle_on_spot
from app.services.presence import PresenceSubject, adopt_passage, blocks_entry, can_leave, record_passage
from app.services.push import PushNotice


def read_plate(raw_text: str) -> str | None:
    candidates = plate_candidates(raw_text)
    return candidates[-1] if candidates else None


def local_today(settings: Settings) -> Any:
    return cast(func.timezone(settings.local_timezone, func.now()), Date)


@dataclass(frozen=True)
class PlateHolder:
    client_id: uuid.UUID
    plate_number: str
    vehicle_id: uuid.UUID | None = None
    guest_pass_id: uuid.UUID | None = None
    guest_name: str | None = None

    @property
    def is_guest(self) -> bool:
        return self.guest_pass_id is not None

    def subject(self) -> PresenceSubject:
        if self.guest_pass_id is not None:
            return PresenceSubject(
                client_id=self.client_id, kind="guest", guest_pass_id=self.guest_pass_id, plate_number=self.plate_number
            )
        return PresenceSubject(
            client_id=self.client_id, kind="vehicle", vehicle_id=self.vehicle_id, plate_number=self.plate_number
        )


@dataclass(frozen=True)
class Decision:
    driver: str | None = None
    holder: PlateHolder | None = None
    notice: PushNotice | None = None


@dataclass(frozen=True)
class PlateOutcome:
    recognition: PlateRecognition
    driver: str | None
    guest: bool = False
    guest_name: str | None = None
    notice: PushNotice | None = None


async def _decided_recently(
    session: AsyncSession, settings: Settings, gate_id: uuid.UUID, candidates: list[str]
) -> bool:
    window = timedelta(seconds=settings.plate_repeat_seconds)
    return bool(
        await session.scalar(
            select(
                exists().where(
                    PlateRecognition.gate_id == gate_id,
                    PlateRecognition.plate_number.in_(candidates),
                    or_(
                        PlateRecognition.decision == "opened",
                        and_(PlateRecognition.decision == "denied", PlateRecognition.reason != "controller_failed"),
                        and_(PlateRecognition.decision == "ignored", PlateRecognition.reason == "duplicate"),
                    ),
                    PlateRecognition.created_at > func.clock_timestamp() - window,
                )
            )
        )
    )


def _first_by_candidate(rows: list[Any], candidates: list[str]) -> Any:
    by_plate: dict[str, Any] = {}
    for row in rows:
        by_plate.setdefault(row.plate_number, row)
    return next((by_plate[candidate] for candidate in candidates if candidate in by_plate), None)


async def _find_vehicle(session: AsyncSession, candidates: list[str]) -> PlateHolder | None:
    rows = (
        await session.execute(
            select(Vehicle.id, Vehicle.client_id, Vehicle.plate_number).where(Vehicle.plate_number.in_(candidates))
        )
    ).all()
    row = _first_by_candidate(list(rows), candidates)
    if row is None:
        return None
    return PlateHolder(client_id=row.client_id, plate_number=row.plate_number, vehicle_id=row.id)


GUEST_COLUMNS = (GuestPass.id, GuestPass.client_id, GuestPass.plate_number, GuestPass.guest_name)


def _guest_holder(row: Any) -> PlateHolder | None:
    if row is None:
        return None
    return PlateHolder(
        client_id=row.client_id, plate_number=row.plate_number, guest_pass_id=row.id, guest_name=row.guest_name
    )


async def _guest_inside(session: AsyncSession, candidates: list[str]) -> PlateHolder | None:
    rows = (
        await session.execute(
            select(*GUEST_COLUMNS)
            .join(ParkingPresence, ParkingPresence.guest_pass_id == GuestPass.id)
            .where(GuestPass.plate_number.in_(candidates), ParkingPresence.exited_at.is_(None))
            .order_by(ParkingPresence.entered_at, GuestPass.id)
        )
    ).all()
    return _guest_holder(_first_by_candidate(list(rows), candidates))


async def _guest_today(session: AsyncSession, settings: Settings, candidates: list[str]) -> PlateHolder | None:
    rows = (
        await session.execute(
            select(*GUEST_COLUMNS)
            .where(
                GuestPass.plate_number.in_(candidates),
                GuestPass.cancelled_at.is_(None),
                GuestPass.valid_on == local_today(settings),
            )
            .order_by(GuestPass.created_at, GuestPass.id)
        )
    ).all()
    return _guest_holder(_first_by_candidate(list(rows), candidates))


async def _find_holder(
    session: AsyncSession, settings: Settings, gate: Gate, candidates: list[str]
) -> PlateHolder | None:
    if gate.direction == "exit":
        inside = await _guest_inside(session, candidates)
        if inside is not None:
            return inside
        return await _find_vehicle(session, candidates) or await _guest_today(session, settings, candidates)
    return await _guest_today(session, settings, candidates) or await _find_vehicle(session, candidates)


def _notice(gate: Gate, holder: PlateHolder) -> PushNotice:
    plate = display_plate(holder.plate_number)
    if holder.is_guest:
        who = f"Гість {holder.guest_name} ({plate})" if holder.guest_name else f"Гість {plate}"
        verbs = {"entry": "заїхав на парковку", "exit": "виїхав з парковки"}
        fallback = f"проїхав через ворота «{gate.name}»"
    else:
        who = f"Ваше авто {plate}"
        verbs = {"entry": "заїхало на парковку", "exit": "виїхало з парковки"}
        fallback = f"проїхало через ворота «{gate.name}»"
    return PushNotice(client_id=holder.client_id, text=f"{who} {verbs.get(gate.direction, fallback)}")


async def _unclaimed_app_opening(
    session: AsyncSession, settings: Settings, gate: Gate, holder: PlateHolder
) -> uuid.UUID | None:
    if settings.gate_passage_window_seconds == 0:
        return None
    window = timedelta(seconds=settings.gate_passage_window_seconds)
    adopter = aliased(GateOpenRequest)
    claimed = (
        select(adopter.id)
        .where(adopter.adopted_request_id == GateOpenRequest.id, adopter.status == "opened")
        .exists()
    )
    same_car = (
        select(ParkingPresence.id)
        .where(
            or_(
                ParkingPresence.entry_request_id == GateOpenRequest.id,
                ParkingPresence.exit_request_id == GateOpenRequest.id,
            ),
            ParkingPresence.plate_number == holder.plate_number,
        )
        .exists()
    )
    return await session.scalar(
        select(GateOpenRequest.id)
        .where(
            GateOpenRequest.gate_id == gate.id,
            GateOpenRequest.client_id == holder.client_id,
            GateOpenRequest.source == "app",
            GateOpenRequest.status == "opened",
            GateOpenRequest.resolved_at > func.clock_timestamp() - window,
            ~claimed,
        )
        .order_by(case((same_car, 0), else_=1), GateOpenRequest.resolved_at.desc(), GateOpenRequest.id)
        .limit(1)
    )


async def _has_parking_access(session: AsyncSession, holder: PlateHolder) -> bool:
    if holder.is_guest:
        return await client_is_resident(session, holder.client_id)
    return holder.vehicle_id is not None and await vehicle_on_spot(session, holder.vehicle_id)


async def _decide(
    session: AsyncSession,
    settings: Settings,
    controller: GateController,
    recognition: PlateRecognition,
    gate: Gate,
    candidates: list[str],
) -> Decision:
    holder = await _find_holder(session, settings, gate, candidates)
    listed = await plate_blacklisted(session, [holder.plate_number] if holder else candidates)
    if holder is None:
        recognition.decision = "denied"
        recognition.reason = "blacklisted" if listed else "unknown_plate"
        if listed:
            recognition.plate_number = listed
        return Decision()

    client = (
        await session.execute(
            select(Client.id, Client.status, Client.first_name, Client.last_name).where(Client.id == holder.client_id)
        )
    ).one()
    recognition.plate_number = holder.plate_number
    recognition.vehicle_id = holder.vehicle_id
    recognition.guest_pass_id = holder.guest_pass_id
    recognition.client_id = client.id
    subject = holder.subject()
    driver = f"{client.first_name} {client.last_name[:1]}."

    await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"gate-open:{client.id}", 0))))
    app_opening = await _unclaimed_app_opening(session, settings, gate, holder)
    leaving = (app_opening is not None and gate.direction == "exit") or await can_leave(session, gate, subject)
    reason: str | None = None
    if gate.status != "active":
        reason = "gate_unavailable"
    elif not leaving and client.status != "active":
        reason = "client_inactive"
    elif not leaving and listed:
        reason = "blacklisted"
    elif not leaving and app_opening is None and not await _has_parking_access(session, holder):
        reason = "no_parking_spot"
    elif await blocks_entry(session, gate, subject, ignore_entry=app_opening):
        reason = "already_inside"

    values: dict[str, Any] = {
        "client_id": client.id,
        "gate_id": gate.id,
        "source": "camera",
        "status": "denied" if reason else "pending",
        "denial_reason": reason,
        "resolved_at": func.clock_timestamp() if reason else None,
    }
    if holder.vehicle_id is not None:
        values["vehicle_id"] = holder.vehicle_id
    if holder.guest_pass_id is not None:
        values["guest_pass_id"] = holder.guest_pass_id
    if reason is None and app_opening is not None:
        values["adopted_request_id"] = app_opening
    request_id = (
        await session.execute(insert(GateOpenRequest).values(**values).returning(GateOpenRequest.id))
    ).scalar_one()
    recognition.gate_request_id = request_id

    notice: PushNotice | None = None
    if reason is None:
        opened = await open_safely(controller, gate, request_id)
        await session.execute(
            update(GateOpenRequest)
            .where(GateOpenRequest.id == request_id)
            .values(status="opened" if opened else "failed", resolved_at=func.clock_timestamp())
        )
        recognition.decision = "opened" if opened else "denied"
        recognition.reason = None if opened else "controller_failed"
        if opened and app_opening is not None:
            await adopt_passage(session, gate, subject, app_opening, request_id)
            if holder.is_guest:
                notice = _notice(gate, holder)
        elif opened:
            await record_passage(session, gate, subject, request_id)
            notice = _notice(gate, holder)
    else:
        recognition.decision = "denied"
        recognition.reason = reason

    return Decision(driver=driver, holder=holder, notice=notice)


async def handle_plate_event(
    session: AsyncSession,
    settings: Settings,
    controller: GateController,
    *,
    device: GateDevice,
    gate: Gate,
    raw_text: str,
    confidence: float,
    captured_at: datetime | None,
    photo: bytes | None = None,
) -> PlateOutcome:
    candidates = plate_candidates(raw_text)
    recognition = PlateRecognition(
        device_id=device.id,
        gate_id=gate.id,
        raw_text=raw_text.strip()[:32] or "?",
        plate_number=candidates[-1] if candidates else None,
        confidence=confidence,
        captured_at=captured_at or datetime.now(UTC),
        decision="ignored",
        created_at=func.clock_timestamp(),
    )
    device.last_seen_at = datetime.now(UTC)
    decision = Decision()

    if not candidates:
        recognition.reason = "unreadable_plate"
    elif confidence < settings.plate_min_confidence:
        recognition.reason = "low_confidence"
    else:
        await session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(f"plate:{gate.id}:{candidates[-1]}", 0)))
        )
        if await _decided_recently(session, settings, gate.id, candidates):
            recognition.reason = "duplicate"
        else:
            decision = await _decide(session, settings, controller, recognition, gate, candidates)

    session.add(recognition)
    await session.flush()
    if photo is not None and recognition.reason != "duplicate":
        await session.execute(insert(PlateRecognitionPhoto).values(recognition_id=recognition.id, image=photo))
    await session.commit()
    await session.refresh(recognition)
    holder = decision.holder
    return PlateOutcome(
        recognition=recognition,
        driver=decision.driver,
        guest=holder is not None and holder.is_guest,
        guest_name=holder.guest_name if holder is not None else None,
        notice=decision.notice,
    )
