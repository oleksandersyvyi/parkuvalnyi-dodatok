from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Security
from fastapi.security import APIKeyHeader
from sqlalchemy import select

from app.api.deps import DevicesDb
from app.errors import unauthorized
from app.models.clients import Gate, GateDevice
from app.security import hash_token

device_key_header = APIKeyHeader(name="X-Device-Key", auto_error=False)


@dataclass(frozen=True)
class CurrentDevice:
    device: GateDevice
    gate: Gate


async def get_current_device(
    api_key: Annotated[str | None, Security(device_key_header)],
    db: DevicesDb,
) -> CurrentDevice:
    if not api_key:
        raise unauthorized("device_key_required")
    row = (
        await db.execute(
            select(GateDevice, Gate)
            .join(Gate, Gate.id == GateDevice.gate_id)
            .where(GateDevice.api_key_hash == hash_token(api_key))
        )
    ).first()
    if row is None or not row[0].is_active:
        raise unauthorized("invalid_device_key")
    return CurrentDevice(device=row[0], gate=row[1])


CurrentDeviceDep = Annotated[CurrentDevice, Depends(get_current_device)]
