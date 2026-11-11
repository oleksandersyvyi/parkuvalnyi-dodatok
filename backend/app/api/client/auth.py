from fastapi import APIRouter, status

from app.api.client.deps import CurrentClientDep
from app.api.deps import ClientsDb, RequestMetaDep, SettingsDep
from app.schemas.client import ClientLoginRequest
from app.schemas.common import RefreshRequest, TokenPair
from app.services.client_auth import login_client, refresh_client_tokens, revoke_client_session

router = APIRouter(prefix="/auth", tags=["client-auth"])


@router.post("/login", response_model=TokenPair)
async def login(payload: ClientLoginRequest, db: ClientsDb, settings: SettingsDep, meta: RequestMetaDep) -> TokenPair:
    return await login_client(
        db,
        settings,
        phone=payload.phone,
        password=payload.password,
        device=payload.device,
        meta=meta,
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh(payload: RefreshRequest, db: ClientsDb, settings: SettingsDep, meta: RequestMetaDep) -> TokenPair:
    return await refresh_client_tokens(db, settings, refresh_token=payload.refresh_token, meta=meta)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(current: CurrentClientDep, db: ClientsDb) -> None:
    await revoke_client_session(db, current.session)
