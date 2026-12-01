from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import DevicesDb, SettingsDep
from app.api.device.deps import CurrentDeviceDep
from app.schemas.device import DeviceInfoOut, PlateEventIn, PlateEventOut
from app.services.gates import GateController, get_gate_controller
from app.services.plates import handle_plate_event

router = APIRouter(tags=["device"])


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
    controller: Annotated[GateController, Depends(get_gate_controller)],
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
    )
    recognition = outcome.recognition
    return PlateEventOut(
        id=recognition.id,
        decision=recognition.decision,
        reason=recognition.reason,
        raw_text=recognition.raw_text,
        plate_number=recognition.plate_number,
        confidence=recognition.confidence,
        driver=outcome.driver,
        gate_name=current.gate.name,
        gate_direction=current.gate.direction,
        gate_request_id=recognition.gate_request_id,
        created_at=recognition.created_at,
    )
