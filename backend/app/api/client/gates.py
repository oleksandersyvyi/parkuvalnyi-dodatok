import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb, SettingsDep
from app.errors import not_found
from app.models.clients import Gate, GateOpenRequest
from app.schemas.client import GateOpenCommand, GateOut, GateRequestOut
from app.services.gates import GateController, get_gate_controller, open_gate, requires_location

router = APIRouter(tags=["client-gates"])


@router.get("/gates", response_model=list[GateOut])
async def list_gates(current: CurrentClientDep, db: ClientsDb, settings: SettingsDep) -> list[GateOut]:
    result = await db.scalars(select(Gate).where(Gate.status != "disabled").order_by(Gate.name))
    return [
        GateOut.model_validate(gate).model_copy(update={"requires_location": requires_location(settings, gate)})
        for gate in result
    ]


@router.post("/gates/{gate_id}/open", response_model=GateRequestOut, status_code=status.HTTP_201_CREATED)
async def request_gate_open(
    gate_id: uuid.UUID,
    current: CurrentClientDep,
    db: ClientsDb,
    settings: SettingsDep,
    controller: Annotated[GateController, Depends(get_gate_controller)],
    command: GateOpenCommand | None = None,
    idempotency_key: Annotated[uuid.UUID | None, Header(alias="Idempotency-Key")] = None,
) -> GateOpenRequest:
    return await open_gate(
        db,
        settings,
        controller,
        client_id=current.client.id,
        device_id=current.session.device_id,
        gate_id=gate_id,
        command=command or GateOpenCommand(),
        idempotency_key=idempotency_key,
    )


@router.get("/gate-requests", response_model=list[GateRequestOut])
async def list_gate_requests(
    current: CurrentClientDep,
    db: ClientsDb,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[GateOpenRequest]:
    result = await db.scalars(
        select(GateOpenRequest)
        .where(GateOpenRequest.client_id == current.client.id)
        .order_by(GateOpenRequest.requested_at.desc(), GateOpenRequest.id)
        .limit(limit)
        .offset(offset)
    )
    return list(result)


@router.get("/gate-requests/{request_id}", response_model=GateRequestOut)
async def get_gate_request(request_id: uuid.UUID, current: CurrentClientDep, db: ClientsDb) -> GateOpenRequest:
    request = await db.scalar(
        select(GateOpenRequest).where(
            GateOpenRequest.id == request_id,
            GateOpenRequest.client_id == current.client.id,
        )
    )
    if request is None:
        raise not_found("gate_request_not_found")
    return request
