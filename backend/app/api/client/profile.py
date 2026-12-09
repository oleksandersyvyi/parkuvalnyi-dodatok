from fastapi import APIRouter, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb
from app.errors import conflict, violated_constraint
from app.models.clients import ClientDevice
from app.schemas.client import (
    ClientProfile,
    ClientProfileUpdate,
    ClientProfileWithAccess,
    PasswordChangeRequest,
    PushTokenUpdate,
)
from app.services.client_auth import change_client_password
from app.services.gates import client_has_active_subscription

router = APIRouter(prefix="/me", tags=["client-profile"])


async def _profile(db: ClientsDb, current: CurrentClientDep) -> ClientProfileWithAccess:
    has_access = await client_has_active_subscription(db, current.client.id)
    profile = ClientProfile.model_validate(current.client)
    return ClientProfileWithAccess(**profile.model_dump(), has_active_subscription=has_access)


@router.get("", response_model=ClientProfileWithAccess)
async def get_profile(current: CurrentClientDep, db: ClientsDb) -> ClientProfileWithAccess:
    return await _profile(db, current)


@router.patch("", response_model=ClientProfileWithAccess)
async def update_profile(payload: ClientProfileUpdate, current: CurrentClientDep, db: ClientsDb) -> ClientProfileWithAccess:
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field in ("first_name", "last_name") and value is None:
            continue
        setattr(current.client, field, value)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if violated_constraint(exc) == "clients_email_key":
            raise conflict("email_taken") from exc
        raise
    return await _profile(db, current)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(payload: PasswordChangeRequest, current: CurrentClientDep, db: ClientsDb) -> None:
    await change_client_password(
        db,
        current.client,
        current.session,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )


@router.put("/push-token", status_code=status.HTTP_204_NO_CONTENT)
async def set_push_token(payload: PushTokenUpdate, current: CurrentClientDep, db: ClientsDb) -> None:
    device_id = current.session.device_id
    if device_id is None:
        raise conflict("device_unknown")
    await db.execute(
        update(ClientDevice)
        .where(ClientDevice.push_token == payload.push_token, ClientDevice.id != device_id)
        .values(push_token=None)
    )
    await db.execute(
        update(ClientDevice)
        .where(ClientDevice.id == device_id, ClientDevice.client_id == current.client.id)
        .values(push_token=payload.push_token)
    )
    await db.commit()


@router.delete("/push-token", status_code=status.HTTP_204_NO_CONTENT)
async def clear_push_token(current: CurrentClientDep, db: ClientsDb) -> None:
    device_id = current.session.device_id
    if device_id is not None:
        await db.execute(
            update(ClientDevice)
            .where(ClientDevice.id == device_id, ClientDevice.client_id == current.client.id)
            .values(push_token=None)
        )
        await db.commit()
