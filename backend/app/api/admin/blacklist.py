import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select

from app.api.admin.common import apply_changes, commit_or_conflict, get_or_404, like_pattern, paginate
from app.api.admin.deps import AuditorDep, CurrentAdmin, Limit, Offset, require_permission
from app.api.deps import AdminClientsDb
from app.models.clients import PlateBlacklistEntry
from app.schemas.admin import BlacklistCreate, BlacklistOut, BlacklistUpdate, Page

router = APIRouter(prefix="/blacklist", tags=["admin-blacklist"])

BlacklistReader = Annotated[CurrentAdmin, require_permission("blacklist.read")]
BlacklistWriter = Annotated[CurrentAdmin, require_permission("blacklist.write")]


@router.get("", response_model=Page[BlacklistOut])
async def list_blacklist(
    current: BlacklistReader,
    db: AdminClientsDb,
    q: Annotated[str | None, Query(max_length=32)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[BlacklistOut]:
    statement = select(PlateBlacklistEntry)
    if q:
        normalized = q.replace(" ", "").replace("-", "").upper()
        statement = statement.where(PlateBlacklistEntry.plate_number.like(like_pattern(normalized), escape="\\"))
    items, total = await paginate(
        db, statement.order_by(PlateBlacklistEntry.created_at.desc(), PlateBlacklistEntry.id), limit, offset
    )
    return Page[BlacklistOut](items=[BlacklistOut.model_validate(item) for item in items], total=total)


@router.post("", response_model=BlacklistOut, status_code=status.HTTP_201_CREATED)
async def add_to_blacklist(
    payload: BlacklistCreate, current: BlacklistWriter, db: AdminClientsDb, audit: AuditorDep
) -> PlateBlacklistEntry:
    entry = PlateBlacklistEntry(plate_number=payload.plate_number, reason=payload.reason, created_by=current.admin.id)
    db.add(entry)
    await commit_or_conflict(db, {"plate_blacklist_plate_number_key": "plate_already_blacklisted"})
    await audit("blacklist.add", "clients", "plate_blacklist", entry.id, payload.model_dump())
    return entry


@router.patch("/{entry_id}", response_model=BlacklistOut)
async def update_blacklist_entry(
    entry_id: uuid.UUID, payload: BlacklistUpdate, current: BlacklistWriter, db: AdminClientsDb, audit: AuditorDep
) -> PlateBlacklistEntry:
    entry = await get_or_404(db, PlateBlacklistEntry, entry_id, "blacklist_entry_not_found")
    changes = apply_changes(entry, payload.model_dump())
    if changes:
        await commit_or_conflict(db, {})
        await audit("blacklist.update", "clients", "plate_blacklist", entry.id, changes)
    return entry


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_blacklist(
    entry_id: uuid.UUID, current: BlacklistWriter, db: AdminClientsDb, audit: AuditorDep
) -> None:
    entry = await get_or_404(db, PlateBlacklistEntry, entry_id, "blacklist_entry_not_found")
    plate_number = entry.plate_number
    await db.delete(entry)
    await commit_or_conflict(db, {})
    await audit("blacklist.remove", "clients", "plate_blacklist", entry_id, {"plate_number": plate_number})
