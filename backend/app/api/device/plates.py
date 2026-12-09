import logging
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy import func, select

from app.api.deps import DevicesDb, SettingsDep
from app.api.device.deps import CurrentDeviceDep
from app.models.clients import Client, GateOpenRequest, GuestPass, Vehicle
from app.schemas.device import (
    DeviceInfoOut,
    GateEventOut,
    GateEventsOut,
    ManualOpenOut,
    PlateEventIn,
    PlateEventOut,
)
from app.services.gates import GateController, get_gate_controller, open_manually
from app.services.plates import handle_plate_event
from app.services.push import PushSender, get_push_sender, push_messages

router = APIRouter(tags=["device"])
logger = logging.getLogger("brama.push")

GateControllerDep = Annotated[GateController, Depends(get_gate_controller)]


@router.get("/me", response_model=DeviceInfoOut)
async def device_info(current: CurrentDeviceDep) -> DeviceInfoOut:
    return DeviceInfoOut(
        id=current.device.id,
        name=current.device.name,
        kind=current.device.kind,
        gate_id=current.gate.id,
        gate_code=current.gate.code,
        gate_name=current.gate.name,
        gate_direction=current.gate.direction,
        gate_status=current.gate.status,
    )


@router.post("/plate-events", response_model=PlateEventOut, status_code=status.HTTP_201_CREATED)
async def plate_event(
    payload: PlateEventIn,
    current: CurrentDeviceDep,
    db: DevicesDb,
    settings: SettingsDep,
    controller: GateControllerDep,
    sender: Annotated[PushSender, Depends(get_push_sender)],
    background: BackgroundTasks,
) -> PlateEventOut:
    outcome = await handle_plate_event(
        db,
        settings,
        controller,
        device=current.device,
        gate=current.gate,
        raw_text=payload.plate,
        confidence=payload.confidence,
        captured_at=payload.captured_at,
        photo=payload.photo(),
    )
    if outcome.notice is not None and settings.push_notifications_enabled:
        try:
            messages = await push_messages(db, settings, outcome.notice)
        except Exception:
            logger.exception("could not prepare push for client %s", outcome.notice.client_id)
            messages = []
        if messages:
            background.add_task(sender.send, messages)
    recognition = outcome.recognition
    return PlateEventOut(
        id=recognition.id,
        decision=recognition.decision,
        reason=recognition.reason,
        raw_text=recognition.raw_text,
        plate_number=recognition.plate_number,
        confidence=recognition.confidence,
        driver=outcome.driver,
        guest=outcome.guest,
        guest_name=outcome.guest_name,
        gate_name=current.gate.name,
        gate_direction=current.gate.direction,
        gate_request_id=recognition.gate_request_id,
        created_at=recognition.created_at,
    )


@router.get("/gate-events", response_model=GateEventsOut)
async def gate_events(current: CurrentDeviceDep, db: DevicesDb, settings: SettingsDep) -> GateEventsOut:
    window = timedelta(seconds=settings.gate_event_window_seconds)
    server_time = await db.scalar(select(func.clock_timestamp()))
    rows = (
        await db.execute(
            select(
                GateOpenRequest.id,
                GateOpenRequest.source,
                GateOpenRequest.resolved_at,
                GateOpenRequest.guest_pass_id,
                Client.first_name,
                Client.last_name,
                Vehicle.plate_number.label("vehicle_plate"),
                GuestPass.plate_number.label("guest_plate"),
                GuestPass.guest_name,
            )
            .outerjoin(Client, Client.id == GateOpenRequest.client_id)
            .outerjoin(Vehicle, Vehicle.id == GateOpenRequest.vehicle_id)
            .outerjoin(GuestPass, GuestPass.id == GateOpenRequest.guest_pass_id)
            .where(
                GateOpenRequest.gate_id == current.gate.id,
                GateOpenRequest.status == "opened",
                GateOpenRequest.resolved_at > server_time - window,
            )
            .order_by(GateOpenRequest.resolved_at, GateOpenRequest.id)
            .limit(50)
        )
    ).all()
    await db.commit()
    events = [
        GateEventOut(
            id=row.id,
            source=row.source,
            opened_at=row.resolved_at,
            gate_direction=current.gate.direction,
            driver=f"{row.first_name} {row.last_name[:1]}." if row.first_name else None,
            plate_number=row.guest_plate if row.guest_pass_id else row.vehicle_plate,
            guest=row.guest_pass_id is not None,
            guest_name=row.guest_name,
        )
        for row in rows
    ]
    return GateEventsOut(server_time=server_time, events=events)


@router.post("/gate/open", response_model=ManualOpenOut, status_code=status.HTTP_201_CREATED)
async def operator_open(current: CurrentDeviceDep, db: DevicesDb, controller: GateControllerDep) -> ManualOpenOut:
    request_id, result = await open_manually(db, controller, current.gate, source="operator")
    return ManualOpenOut(id=request_id, status=result, source="operator", gate_direction=current.gate.direction)
