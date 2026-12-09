from typing import Annotated

from fastapi import APIRouter
from pydantic import AwareDatetime
from sqlalchemy import select

from app.api.admin.common import paginate
from app.api.admin.deps import CurrentAdmin, Limit, Offset, OptionalId, require_permission
from app.api.deps import AdminClientsDb
from app.models.clients import GateOpenRequest
from app.schemas.admin import AdminGateRequestOut, GateRequestSource, GateRequestStatus, Page

router = APIRouter(prefix="/gate-requests", tags=["admin-gate-requests"])

GateRequestsReader = Annotated[CurrentAdmin, require_permission("gate_requests.read")]


@router.get("", response_model=Page[AdminGateRequestOut])
async def list_gate_requests(
    current: GateRequestsReader,
    db: AdminClientsDb,
    client_id: OptionalId = None,
    gate_id: OptionalId = None,
    status: GateRequestStatus | None = None,
    source: GateRequestSource | None = None,
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminGateRequestOut]:
    statement = select(GateOpenRequest)
    if client_id:
        statement = statement.where(GateOpenRequest.client_id == client_id)
    if gate_id:
        statement = statement.where(GateOpenRequest.gate_id == gate_id)
    if status:
        statement = statement.where(GateOpenRequest.status == status)
    if source:
        statement = statement.where(GateOpenRequest.source == source)
    if date_from:
        statement = statement.where(GateOpenRequest.requested_at >= date_from)
    if date_to:
        statement = statement.where(GateOpenRequest.requested_at < date_to)
    items, total = await paginate(
        db, statement.order_by(GateOpenRequest.requested_at.desc(), GateOpenRequest.id), limit, offset
    )
    return Page[AdminGateRequestOut](items=[AdminGateRequestOut.model_validate(item) for item in items], total=total)
