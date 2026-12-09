import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AwareDatetime
from sqlalchemy import exists, func, select

from app.api.admin.common import get_or_404, like_pattern
from app.api.admin.deps import AuditorDep, CurrentAdmin, Limit, Offset, OptionalId, require_permission
from app.api.deps import AdminClientsDb
from app.errors import not_found
from app.models.clients import Gate, PlateRecognition, PlateRecognitionPhoto
from app.schemas.admin import AdminManualOpenOut, AdminRecognitionOut, Page, RecognitionDecision
from app.services.gates import GateController, get_gate_controller, open_manually

router = APIRouter(tags=["admin-journal"])

JournalReader = Annotated[CurrentAdmin, require_permission("gate_requests.read")]
GateOpener = Annotated[CurrentAdmin, require_permission("gates.open")]


@router.get("/plate-recognitions", response_model=Page[AdminRecognitionOut])
async def list_recognitions(
    current: JournalReader,
    db: AdminClientsDb,
    gate_id: OptionalId = None,
    decision: RecognitionDecision | None = None,
    plate: Annotated[str | None, Query(max_length=32)] = None,
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminRecognitionOut]:
    has_photo = exists().where(PlateRecognitionPhoto.recognition_id == PlateRecognition.id).label("has_photo")
    statement = select(PlateRecognition, has_photo)
    if gate_id:
        statement = statement.where(PlateRecognition.gate_id == gate_id)
    if decision:
        statement = statement.where(PlateRecognition.decision == decision)
    if plate:
        normalized = plate.replace(" ", "").replace("-", "").upper()
        statement = statement.where(PlateRecognition.plate_number.like(like_pattern(normalized), escape="\\"))
    if date_from:
        statement = statement.where(PlateRecognition.created_at >= date_from)
    if date_to:
        statement = statement.where(PlateRecognition.created_at < date_to)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = (
        await db.execute(
            statement.order_by(PlateRecognition.created_at.desc(), PlateRecognition.id).limit(limit).offset(offset)
        )
    ).all()
    items = [
        AdminRecognitionOut(
            id=row.PlateRecognition.id,
            device_id=row.PlateRecognition.device_id,
            gate_id=row.PlateRecognition.gate_id,
            raw_text=row.PlateRecognition.raw_text,
            plate_number=row.PlateRecognition.plate_number,
            confidence=row.PlateRecognition.confidence,
            decision=row.PlateRecognition.decision,
            reason=row.PlateRecognition.reason,
            vehicle_id=row.PlateRecognition.vehicle_id,
            client_id=row.PlateRecognition.client_id,
            guest_pass_id=row.PlateRecognition.guest_pass_id,
            gate_request_id=row.PlateRecognition.gate_request_id,
            captured_at=row.PlateRecognition.captured_at,
            created_at=row.PlateRecognition.created_at,
            has_photo=bool(row.has_photo),
        )
        for row in rows
    ]
    return Page[AdminRecognitionOut](items=items, total=int(total or 0))


@router.get(
    "/plate-recognitions/{recognition_id}/photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def recognition_photo(recognition_id: uuid.UUID, current: JournalReader, db: AdminClientsDb) -> Response:
    photo = await db.scalar(
        select(PlateRecognitionPhoto.image).where(PlateRecognitionPhoto.recognition_id == recognition_id)
    )
    if photo is None:
        raise not_found("photo_not_found")
    return Response(content=photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/gates/{gate_id}/open", response_model=AdminManualOpenOut, status_code=status.HTTP_201_CREATED)
async def open_gate_manually(
    gate_id: uuid.UUID,
    current: GateOpener,
    db: AdminClientsDb,
    audit: AuditorDep,
    controller: Annotated[GateController, Depends(get_gate_controller)],
) -> AdminManualOpenOut:
    gate = await get_or_404(db, Gate, gate_id, "gate_not_found")
    gate_code = gate.code
    request_id, result = await open_manually(db, controller, gate, source="admin", admin_id=current.admin.id)
    details = {"code": gate_code, "request_id": str(request_id), "status": result}
    await audit("gate.open", "clients", "gate", gate_id, details)
    return AdminManualOpenOut(id=request_id, gate_id=gate_id, status=result, source="admin")
