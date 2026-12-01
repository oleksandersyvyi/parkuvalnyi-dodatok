import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, exists, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models.clients import Client, Gate, GateDevice, GateOpenRequest, PlateRecognition, Vehicle
from app.plate_text import plate_candidates
from app.services.gates import GateController, client_has_active_subscription


def read_plate(raw_text: str) -> str | None:
    candidates = plate_candidates(raw_text)
    return candidates[-1] if candidates else None


@dataclass(frozen=True)
class PlateOutcome:
    recognition: PlateRecognition
    driver: str | None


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


async def _find_vehicle(session: AsyncSession, candidates: list[str]):
    rows = (
        await session.execute(
            select(Vehicle.id, Vehicle.client_id, Vehicle.plate_number).where(Vehicle.plate_number.in_(candidates))
        )
    ).all()
    by_plate = {row.plate_number: row for row in rows}
    return next((by_plate[candidate] for candidate in candidates if candidate in by_plate), None)


async def _open(controller: GateController, gate: Gate, request_id: uuid.UUID) -> bool:
    try:
        return bool(await controller.open(gate, request_id))
    except Exception:
        return False


async def _decide(
    session: AsyncSession,
    controller: GateController,
    recognition: PlateRecognition,
    gate: Gate,
    candidates: list[str],
) -> str | None:
    vehicle = await _find_vehicle(session, candidates)
    if vehicle is None:
        recognition.decision = "denied"
        recognition.reason = "unknown_plate"
        return None

    client = (
        await session.execute(
            select(Client.id, Client.status, Client.first_name, Client.last_name).where(Client.id == vehicle.client_id)
        )
    ).one()
    recognition.plate_number = vehicle.plate_number
    recognition.vehicle_id = vehicle.id
    recognition.client_id = client.id

    reason: str | None = None
    if gate.status != "active":
        reason = "gate_unavailable"
    elif client.status != "active":
        reason = "client_inactive"
    elif not await client_has_active_subscription(session, client.id):
        reason = "no_active_subscription"

    request_id = (
        await session.execute(
            insert(GateOpenRequest)
            .values(
                client_id=client.id,
                gate_id=gate.id,
                vehicle_id=vehicle.id,
                source="camera",
                status="denied" if reason else "pending",
                denial_reason=reason,
                resolved_at=func.clock_timestamp() if reason else None,
            )
            .returning(GateOpenRequest.id)
        )
    ).scalar_one()
    recognition.gate_request_id = request_id

    if reason is None:
        opened = await _open(controller, gate, request_id)
        await session.execute(
            update(GateOpenRequest)
            .where(GateOpenRequest.id == request_id)
            .values(status="opened" if opened else "failed", resolved_at=func.clock_timestamp())
        )
        recognition.decision = "opened" if opened else "denied"
        recognition.reason = None if opened else "controller_failed"
    else:
        recognition.decision = "denied"
        recognition.reason = reason

    return f"{client.first_name} {client.last_name[:1]}."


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
    )
    device.last_seen_at = datetime.now(UTC)
    driver: str | None = None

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
            driver = await _decide(session, controller, recognition, gate, candidates)

    session.add(recognition)
    await session.commit()
    await session.refresh(recognition)
    return PlateOutcome(recognition=recognition, driver=driver)
