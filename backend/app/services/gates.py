import logging
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from fastapi import Request
from sqlalchemy import and_, exists, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import conflict, not_found
from app.models.clients import Gate, GateOpenRequest, PlateBlacklistEntry, Vehicle
from app.schemas.client import GateOpenCommand
from app.services.parking import ClientParking, client_parking
from app.services.presence import PresenceSubject, blocks_entry, can_leave, is_inside, record_passage

IN_FLIGHT_STATUSES = ("pending", "sent")
IN_FLIGHT_TIMEOUT = timedelta(seconds=30)
EARTH_RADIUS_M = 6_371_008.8
LOCATION_CLOCK_SKEW = timedelta(seconds=30)
logger = logging.getLogger("brama.gate")


class GateController(Protocol):
    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool: ...


class VirtualGateController:
    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool:
        logger.info("virtual gate %s opened for request %s", gate.code, request_id)
        return True


def get_gate_controller(request: Request) -> GateController:
    controller = getattr(request.app.state, "gate_controller", None)
    return controller if controller is not None else VirtualGateController()


async def open_safely(controller: GateController, gate: Gate, request_id: uuid.UUID) -> bool:
    try:
        return bool(await controller.open(gate, request_id))
    except Exception:
        logger.exception("gate controller crashed while opening %s", gate.code)
        return False


def distance_m(latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float) -> float:
    phi_a, phi_b = math.radians(latitude_a), math.radians(latitude_b)
    delta_phi = phi_b - phi_a
    delta_lambda = math.radians(longitude_b - longitude_a)
    haversine = math.sin(delta_phi / 2) ** 2 + math.cos(phi_a) * math.cos(phi_b) * math.sin(delta_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(haversine)))


def requires_location(settings: Settings, gate: Gate) -> bool:
    return (
        settings.gate_geofence_enabled
        and gate.latitude is not None
        and gate.longitude is not None
        and gate.geofence_radius_m is not None
    )


def geofence_reason(
    settings: Settings, gate: Gate, command: GateOpenCommand, now: datetime | None = None
) -> Literal["location_required", "out_of_range"] | None:
    if not requires_location(settings, gate):
        return None
    if command.latitude is None or command.longitude is None:
        return "location_required"
    captured_at = command.location_captured_at
    if captured_at is None:
        return "location_required"
    moment = now or datetime.now(UTC)
    max_age = timedelta(seconds=settings.gate_location_max_age_seconds)
    if captured_at < moment - max_age or captured_at > moment + LOCATION_CLOCK_SKEW:
        return "location_required"
    distance = distance_m(
        float(command.latitude), float(command.longitude), float(gate.latitude), float(gate.longitude)
    )
    slack = min(command.location_accuracy_m or 0.0, float(settings.gate_location_accuracy_cap_m))
    return "out_of_range" if distance > gate.geofence_radius_m + slack else None


async def plate_blacklisted(session: AsyncSession, plates: list[str]) -> str | None:
    if not plates:
        return None
    listed = set(
        await session.scalars(
            select(PlateBlacklistEntry.plate_number).where(PlateBlacklistEntry.plate_number.in_(plates))
        )
    )
    return next((plate for plate in plates if plate in listed), None)


async def _client_blacklisted(session: AsyncSession, client_id: uuid.UUID, vehicle: Vehicle | None) -> bool:
    if vehicle is not None:
        return await plate_blacklisted(session, [vehicle.plate_number]) is not None
    listed = (
        select(Vehicle.id)
        .join(PlateBlacklistEntry, PlateBlacklistEntry.plate_number == Vehicle.plate_number)
        .where(Vehicle.client_id == client_id)
        .exists()
    )
    return bool(await session.scalar(select(listed)))


def _subject(client_id: uuid.UUID, vehicle: Vehicle | None) -> PresenceSubject:
    if vehicle is None:
        return PresenceSubject(client_id=client_id, kind="client")
    return PresenceSubject(
        client_id=client_id, kind="vehicle", vehicle_id=vehicle.id, plate_number=vehicle.plate_number
    )


async def _denial_reason(
    session: AsyncSession,
    settings: Settings,
    client_id: uuid.UUID,
    gate: Gate,
    vehicle: Vehicle | None,
    spot_vehicle_ids: list[uuid.UUID],
    command: GateOpenCommand,
) -> str | None:
    if gate.status != "active":
        return "gate_unavailable"
    subject = _subject(client_id, vehicle)
    leaving = await can_leave(session, gate, subject)
    if not leaving and (not spot_vehicle_ids or (vehicle is not None and vehicle.id not in spot_vehicle_ids)):
        return "no_parking_spot"
    location = geofence_reason(settings, gate, command)
    if location is not None:
        return location
    if not leaving and await _client_blacklisted(session, client_id, vehicle):
        return "blacklisted"
    cooldown = timedelta(seconds=settings.gate_open_cooldown_seconds)
    busy = await session.scalar(
        select(
            exists().where(
                GateOpenRequest.client_id == client_id,
                GateOpenRequest.gate_id == gate.id,
                GateOpenRequest.guest_pass_id.is_(None),
                or_(
                    GateOpenRequest.status.in_(IN_FLIGHT_STATUSES),
                    and_(GateOpenRequest.status == "opened", GateOpenRequest.requested_at > func.now() - cooldown),
                ),
            )
        )
    )
    if busy:
        return "rate_limited"
    if await blocks_entry(session, gate, subject):
        return "already_inside"
    return None


async def _spot_vehicle(
    session: AsyncSession, gate: Gate, client_id: uuid.UUID, parking: ClientParking
) -> Vehicle | None:
    if not parking.vehicle_ids:
        return None
    rows = await session.scalars(
        select(Vehicle).where(Vehicle.id.in_(parking.vehicle_ids), Vehicle.client_id == client_id)
    )
    found = {vehicle.id: vehicle for vehicle in rows}
    own = [found[vehicle_id] for vehicle_id in parking.vehicle_ids if vehicle_id in found]
    if not own:
        return None
    leaving = gate.direction == "exit"
    for vehicle in own:
        if await is_inside(session, _subject(client_id, vehicle)) == leaving:
            return vehicle
    return own[0]


async def _find_by_idempotency_key(
    session: AsyncSession, client_id: uuid.UUID, idempotency_key: uuid.UUID
) -> GateOpenRequest | None:
    return await session.scalar(
        select(GateOpenRequest).where(
            GateOpenRequest.client_id == client_id,
            GateOpenRequest.idempotency_key == idempotency_key,
        )
    )


async def open_gate(
    session: AsyncSession,
    settings: Settings,
    controller: GateController,
    *,
    client_id: uuid.UUID,
    device_id: uuid.UUID | None,
    gate_id: uuid.UUID,
    command: GateOpenCommand,
    idempotency_key: uuid.UUID | None,
) -> GateOpenRequest:
    gate = await session.get(Gate, gate_id)
    if gate is None or gate.status == "disabled":
        raise not_found("gate_not_found")
    parking = await client_parking(session, client_id)
    if command.vehicle_id is not None:
        vehicle = await session.scalar(
            select(Vehicle).where(Vehicle.id == command.vehicle_id, Vehicle.client_id == client_id)
        )
        if vehicle is None:
            raise not_found("vehicle_not_found")
    else:
        vehicle = await _spot_vehicle(session, gate, client_id, parking)

    await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"gate-open:{client_id}", 0))))

    if idempotency_key is not None:
        existing = await _find_by_idempotency_key(session, client_id, idempotency_key)
        if existing is not None:
            await session.commit()
            if existing.gate_id != gate_id:
                raise conflict("idempotency_key_reused")
            return existing

    await session.execute(
        update(GateOpenRequest)
        .where(
            GateOpenRequest.client_id == client_id,
            GateOpenRequest.gate_id == gate_id,
            GateOpenRequest.status.in_(IN_FLIGHT_STATUSES),
            GateOpenRequest.requested_at < func.now() - IN_FLIGHT_TIMEOUT,
        )
        .values(status="expired", resolved_at=func.clock_timestamp())
    )

    reason = await _denial_reason(session, settings, client_id, gate, vehicle, parking.vehicle_ids, command)
    request = GateOpenRequest(
        client_id=client_id,
        gate_id=gate_id,
        device_id=device_id,
        vehicle_id=vehicle.id if vehicle is not None else None,
        idempotency_key=idempotency_key,
        client_latitude=command.latitude,
        client_longitude=command.longitude,
        location_accuracy_m=command.location_accuracy_m,
        location_captured_at=command.location_captured_at,
        status="denied" if reason else "pending",
        denial_reason=reason,
        resolved_at=func.clock_timestamp() if reason else None,
    )
    session.add(request)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise conflict("gate_request_conflict") from exc

    if reason is None:
        opened = await open_safely(controller, gate, request.id)
        request.status = "opened" if opened else "failed"
        request.resolved_at = func.clock_timestamp()
        if opened:
            await record_passage(session, gate, _subject(client_id, vehicle), request.id)

    await session.commit()
    await session.refresh(request)
    return request


async def open_manually(
    session: AsyncSession,
    controller: GateController,
    gate: Gate,
    *,
    source: Literal["admin", "operator"],
    admin_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, str]:
    if gate.status != "active":
        raise conflict("gate_unavailable")
    values: dict[str, object] = {"gate_id": gate.id, "source": source, "status": "pending"}
    if admin_id is not None:
        values["admin_id"] = admin_id
    request_id = (
        await session.execute(insert(GateOpenRequest).values(**values).returning(GateOpenRequest.id))
    ).scalar_one()
    opened = await open_safely(controller, gate, request_id)
    status = "opened" if opened else "failed"
    await session.execute(
        update(GateOpenRequest)
        .where(GateOpenRequest.id == request_id)
        .values(status=status, resolved_at=func.clock_timestamp())
    )
    await session.commit()
    return request_id, status

