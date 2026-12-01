import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import Request
from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import conflict, not_found
from app.models.clients import Gate, GateOpenRequest, Subscription, Vehicle
from app.schemas.client import GateOpenCommand
from app.services.gate_hardware import SimulatedGateController

IN_FLIGHT_STATUSES = ("pending", "sent")
IN_FLIGHT_TIMEOUT = timedelta(seconds=30)
logger = logging.getLogger("brama.gate")


class GateController(Protocol):
    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool: ...


def get_gate_controller(request: Request) -> GateController:
    controller = getattr(request.app.state, "gate_controller", None)
    return controller if controller is not None else SimulatedGateController()


async def open_safely(controller: GateController, gate: Gate, request_id: uuid.UUID) -> bool:
    try:
        return bool(await controller.open(gate, request_id))
    except Exception:
        logger.exception("gate controller crashed while opening %s", gate.code)
        return False


def active_subscription_condition(client_id: uuid.UUID):
    return and_(
        Subscription.client_id == client_id,
        Subscription.status == "active",
        Subscription.starts_at <= func.now(),
        Subscription.ends_at > func.now(),
    )


async def client_has_active_subscription(session: AsyncSession, client_id: uuid.UUID) -> bool:
    found = select(Subscription.client_id).where(active_subscription_condition(client_id)).exists()
    return bool(await session.scalar(select(found)))


async def _denial_reason(session: AsyncSession, settings: Settings, client_id: uuid.UUID, gate: Gate) -> str | None:
    if gate.status != "active":
        return "gate_unavailable"
    if not await client_has_active_subscription(session, client_id):
        return "no_active_subscription"
    cooldown = timedelta(seconds=settings.gate_open_cooldown_seconds)
    busy = await session.scalar(
        select(
            exists().where(
                GateOpenRequest.client_id == client_id,
                GateOpenRequest.gate_id == gate.id,
                or_(
                    GateOpenRequest.status.in_(IN_FLIGHT_STATUSES),
                    and_(GateOpenRequest.status == "opened", GateOpenRequest.requested_at > func.now() - cooldown),
                ),
            )
        )
    )
    return "rate_limited" if busy else None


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
    if command.vehicle_id is not None:
        owned = await session.scalar(
            select(exists().where(Vehicle.id == command.vehicle_id, Vehicle.client_id == client_id))
        )
        if not owned:
            raise not_found("vehicle_not_found")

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

    reason = await _denial_reason(session, settings, client_id, gate)
    request = GateOpenRequest(
        client_id=client_id,
        gate_id=gate_id,
        device_id=device_id,
        vehicle_id=command.vehicle_id,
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

    await session.commit()
    await session.refresh(request)
    return request


def subscription_state(subscription: Subscription, now: datetime | None = None) -> str:
    moment = now or datetime.now(UTC)
    if subscription.status in ("suspended", "cancelled"):
        return subscription.status
    if subscription.ends_at <= moment:
        return "expired"
    if subscription.starts_at > moment:
        return "upcoming"
    return "active"
