from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from app.api.deps import ClientsDb, SettingsDep, bearer_scheme
from app.errors import unauthorized
from app.models.clients import Client, ClientSession
from app.security import CLIENT_AUDIENCE, decode_access_token


@dataclass(frozen=True)
class CurrentClient:
    client: Client
    session: ClientSession


async def get_current_client(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: ClientsDb,
    settings: SettingsDep,
) -> CurrentClient:
    if credentials is None:
        raise unauthorized()
    claims = decode_access_token(credentials.credentials, secret=settings.client_jwt_secret, audience=CLIENT_AUDIENCE)
    if claims is None:
        raise unauthorized("invalid_token")
    row = (
        await db.execute(
            select(ClientSession, Client)
            .join(Client, Client.id == ClientSession.client_id)
            .where(ClientSession.id == claims.session_id, ClientSession.client_id == claims.subject)
        )
    ).first()
    if row is None:
        raise unauthorized("invalid_token")
    client_session, client = row
    if (
        client_session.revoked_at is not None
        or client_session.expires_at <= datetime.now(UTC)
        or client.status != "active"
    ):
        raise unauthorized("session_expired")
    return CurrentClient(client=client, session=client_session)


CurrentClientDep = Annotated[CurrentClient, Depends(get_current_client)]
