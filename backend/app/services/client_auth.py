import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.context import RequestMeta
from app.errors import forbidden, unauthorized
from app.models.clients import Client, ClientDevice, ClientSession
from app.schemas.client import DeviceInfo
from app.schemas.common import TokenPair
from app.security import (
    CLIENT_AUDIENCE,
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from app.services.accounts import authenticate

REFRESH_GRACE = timedelta(seconds=60)


def _token_pair(settings: Settings, client_id: uuid.UUID, session_id: uuid.UUID, refresh_token: str) -> TokenPair:
    access_token = create_access_token(
        subject=client_id,
        session_id=session_id,
        secret=settings.client_jwt_secret,
        audience=CLIENT_AUDIENCE,
        ttl_seconds=settings.access_token_ttl_seconds,
    )
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl_seconds,
    )


async def _upsert_device(session: AsyncSession, client_id: uuid.UUID, device: DeviceInfo, now: datetime) -> uuid.UUID:
    if device.push_token:
        await session.execute(
            update(ClientDevice)
            .where(
                ClientDevice.push_token == device.push_token,
                not_(and_(ClientDevice.client_id == client_id, ClientDevice.device_uid == device.device_uid)),
            )
            .values(push_token=None)
        )
    statement = insert(ClientDevice).values(
        client_id=client_id,
        device_uid=device.device_uid,
        platform=device.platform,
        model=device.model,
        os_version=device.os_version,
        app_version=device.app_version,
        push_token=device.push_token,
        last_seen_at=now,
    )
    statement = statement.on_conflict_do_update(
        constraint="client_devices_client_device_unique",
        set_={
            "platform": statement.excluded.platform,
            "model": statement.excluded.model,
            "os_version": statement.excluded.os_version,
            "app_version": statement.excluded.app_version,
            "push_token": func.coalesce(statement.excluded.push_token, ClientDevice.push_token),
            "last_seen_at": statement.excluded.last_seen_at,
        },
    ).returning(ClientDevice.id)
    return (await session.execute(statement)).scalar_one()


async def login_client(
    session: AsyncSession,
    settings: Settings,
    *,
    phone: str,
    password: str,
    device: DeviceInfo,
    meta: RequestMeta,
) -> TokenPair:
    now = datetime.now(UTC)
    client = await session.scalar(select(Client).where(Client.phone == phone).with_for_update())
    await authenticate(session, settings, client, password, now)
    assert client is not None
    if client.status != "active":
        raise forbidden("account_inactive")

    device_id = await _upsert_device(session, client.id, device, now)
    await session.execute(
        update(ClientSession)
        .where(
            ClientSession.client_id == client.id,
            ClientSession.device_id == device_id,
            ClientSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    refresh_token = new_refresh_token()
    client_session = ClientSession(
        client_id=client.id,
        device_id=device_id,
        refresh_token_hash=hash_token(refresh_token),
        ip_address=meta.ip_address,
        user_agent=meta.user_agent,
        last_used_at=now,
        expires_at=now + timedelta(days=settings.client_refresh_token_ttl_days),
    )
    session.add(client_session)
    await session.flush()
    pair = _token_pair(settings, client.id, client_session.id, refresh_token)
    await session.commit()
    return pair


async def refresh_client_tokens(
    session: AsyncSession,
    settings: Settings,
    *,
    refresh_token: str,
    meta: RequestMeta,
) -> TokenPair:
    now = datetime.now(UTC)
    presented_hash = hash_token(refresh_token)
    row = (
        await session.execute(
            select(ClientSession, Client)
            .join(Client, Client.id == ClientSession.client_id)
            .where(
                or_(
                    ClientSession.refresh_token_hash == presented_hash,
                    and_(
                        ClientSession.previous_refresh_token_hash == presented_hash,
                        ClientSession.rotated_at > now - REFRESH_GRACE,
                    ),
                )
            )
            .with_for_update(of=ClientSession)
        )
    ).first()
    if row is None:
        raise unauthorized("invalid_refresh_token")
    client_session, client = row
    if client_session.revoked_at is not None or client_session.expires_at <= now or client.status != "active":
        raise unauthorized("invalid_refresh_token")

    new_token = new_refresh_token()
    if client_session.refresh_token_hash == presented_hash:
        client_session.previous_refresh_token_hash = presented_hash
        client_session.rotated_at = now
    client_session.refresh_token_hash = hash_token(new_token)
    client_session.last_used_at = now
    client_session.expires_at = now + timedelta(days=settings.client_refresh_token_ttl_days)
    client_session.ip_address = meta.ip_address
    client_session.user_agent = meta.user_agent
    pair = _token_pair(settings, client.id, client_session.id, new_token)
    await session.commit()
    return pair


async def revoke_client_session(session: AsyncSession, client_session: ClientSession) -> None:
    client_session.revoked_at = datetime.now(UTC)
    if client_session.device_id is not None:
        await session.execute(
            update(ClientDevice)
            .where(ClientDevice.id == client_session.device_id, ClientDevice.client_id == client_session.client_id)
            .values(push_token=None)
        )
    await session.commit()


async def change_client_password(
    session: AsyncSession,
    client: Client,
    current_session: ClientSession,
    *,
    current_password: str,
    new_password: str,
) -> None:
    if not await verify_password(current_password, client.password_hash):
        raise forbidden("invalid_current_password")
    client.password_hash = await hash_password(new_password)
    revoked_devices = set(
        await session.scalars(
            update(ClientSession)
            .where(
                ClientSession.client_id == client.id,
                ClientSession.id != current_session.id,
                ClientSession.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
            .returning(ClientSession.device_id)
        )
    )
    revoked_devices.discard(None)
    revoked_devices.discard(current_session.device_id)
    if revoked_devices:
        await session.execute(
            update(ClientDevice)
            .where(ClientDevice.client_id == client.id, ClientDevice.id.in_(revoked_devices))
            .values(push_token=None)
        )
    await session.commit()
