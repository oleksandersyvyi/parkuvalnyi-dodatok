import random
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import BACKEND_DIR, get_settings
from app.db import get_admin_clients_session, get_admins_session, get_clients_session, get_devices_session
from app.main import create_app
from app.models.admins import Admin, Role
from app.models.clients import Apartment, Client, Gate, GateDevice, ParkingSpot, Vehicle
from app.security import hash_password, hash_token
from app.services.parking import spot_order
from app.services.push import PushMessage

DEFAULT_PASSWORD = "Passw0rd!test"


class TestDatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    test_clients_database_url: str
    test_admins_database_url: str


@dataclass
class DbHandles:
    clients_connection: AsyncConnection
    admins_connection: AsyncConnection
    clients: AsyncSession
    admins: AsyncSession


def random_phone() -> str:
    return "+38099" + "".join(random.choices("0123456789", k=7))


def random_plate() -> str:
    letters = "ABCEHIKMOPTX"
    return (
        "".join(random.choices(letters, k=2))
        + "".join(random.choices("0123456789", k=4))
        + "".join(random.choices(letters, k=2))
    )


def random_code(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8].upper()}"


def _joined_session(connection: AsyncConnection) -> AsyncSession:
    return AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")


@pytest.fixture
async def db() -> AsyncIterator[DbHandles]:
    config = TestDatabaseSettings()
    resources = []
    for url in (config.test_clients_database_url, config.test_admins_database_url):
        engine = create_async_engine(url, poolclass=NullPool)
        connection = await engine.connect()
        transaction = await connection.begin()
        resources.append((engine, connection, transaction, _joined_session(connection)))
    try:
        yield DbHandles(
            clients_connection=resources[0][1],
            admins_connection=resources[1][1],
            clients=resources[0][3],
            admins=resources[1][3],
        )
    finally:
        for engine, connection, transaction, session in reversed(resources):
            await session.close()
            await transaction.rollback()
            await connection.close()
            await engine.dispose()


def _session_as(connection: AsyncConnection, role: str) -> Callable[[], AsyncIterator[AsyncSession]]:
    async def dependency() -> AsyncIterator[AsyncSession]:
        session = _joined_session(connection)
        try:
            await session.execute(text(f"SET ROLE {role}"))
            yield session
        finally:
            await session.close()

    return dependency


class RecordingPushSender:
    def __init__(self) -> None:
        self.sent: list[PushMessage] = []

    async def send(self, messages: list[PushMessage]) -> None:
        self.sent.extend(messages)


@pytest.fixture
def push_sender() -> RecordingPushSender:
    return RecordingPushSender()


@pytest.fixture
def app(db: DbHandles, push_sender: RecordingPushSender) -> FastAPI:
    application = create_app()
    settings = get_settings().model_copy(update={"gate_geofence_enabled": False, "push_notifications_enabled": True})
    application.dependency_overrides[get_settings] = lambda: settings
    application.state.push_sender = push_sender
    application.dependency_overrides[get_clients_session] = _session_as(db.clients_connection, "clients_api")
    application.dependency_overrides[get_admin_clients_session] = _session_as(db.clients_connection, "admin_api")
    application.dependency_overrides[get_admins_session] = _session_as(db.admins_connection, "admin_api")
    application.dependency_overrides[get_devices_session] = _session_as(db.clients_connection, "devices_api")
    return application


@pytest.fixture
async def api(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


class Factory:
    def __init__(self, db: DbHandles) -> None:
        self.db = db

    async def _clients(self) -> AsyncSession:
        await self.db.clients.execute(text("RESET ROLE"))
        return self.db.clients

    async def _admins(self) -> AsyncSession:
        await self.db.admins.execute(text("RESET ROLE"))
        return self.db.admins

    async def _save(self, session: AsyncSession, entity: Any) -> Any:
        session.add(entity)
        await session.commit()
        return entity

    async def client(
        self,
        *,
        status: str = "active",
        password: str | None = DEFAULT_PASSWORD,
        phone: str | None = None,
        email: str | None = None,
    ) -> Client:
        session = await self._clients()
        return await self._save(
            session,
            Client(
                phone=phone or random_phone(),
                email=email,
                password_hash=await hash_password(password) if password else None,
                first_name="Тест",
                last_name="Клієнт",
                status=status,
            ),
        )

    async def vehicle(self, client: Client, plate_number: str | None = None) -> Vehicle:
        session = await self._clients()
        return await self._save(session, Vehicle(client_id=client.id, plate_number=plate_number or random_plate()))

    async def gate(self, *, status: str = "active", with_location: bool = True, direction: str = "both") -> Gate:
        session = await self._clients()
        return await self._save(
            session,
            Gate(
                code=random_code("G"),
                name="Тестові ворота",
                direction=direction,
                status=status,
                latitude=Decimal("50.450000") if with_location else None,
                longitude=Decimal("30.520000") if with_location else None,
                geofence_radius_m=50 if with_location else None,
            ),
        )

    async def camera(self, gate: Gate, *, active: bool = True) -> tuple[GateDevice, str]:
        session = await self._clients()
        api_key = uuid.uuid4().hex
        device = await self._save(
            session,
            GateDevice(gate_id=gate.id, name="Тестова камера", api_key_hash=hash_token(api_key), is_active=active),
        )
        return device, api_key

    async def apartment(self) -> Apartment:
        session = await self._clients()
        number = await session.scalar(select(func.coalesce(func.max(Apartment.number), 0) + 1))
        return await self._save(session, Apartment(number=number))

    async def spot(
        self, *, apartment: Apartment | None = None, spot_type: str = "standard", is_active: bool = True
    ) -> ParkingSpot:
        session = await self._clients()
        return await self._save(
            session,
            ParkingSpot(
                code=random_code("T-"),
                spot_type=spot_type,
                is_active=is_active,
                apartment_id=apartment.id if apartment else None,
            ),
        )

    async def link(self, client: Client, apartment: Apartment | None) -> Client:
        session = await self._clients()
        client.apartment_id = apartment.id if apartment else None
        await session.commit()
        await session.refresh(client)
        return client

    async def apartment_of(self, client: Client) -> Apartment:
        session = await self._clients()
        apartment = await session.get(Apartment, client.apartment_id)
        assert apartment is not None
        return apartment

    async def spots_of(self, apartment: Apartment) -> list[ParkingSpot]:
        session = await self._clients()
        spots = list(
            await session.scalars(
                select(ParkingSpot).where(ParkingSpot.apartment_id == apartment.id).order_by(*spot_order())
            )
        )
        for spot in spots:
            await session.refresh(spot)
        return spots

    async def parking(self, client: Client, vehicle: Vehicle | None = None) -> ParkingSpot:
        session = await self._clients()
        apartment = await self.apartment()
        for _ in range(2):
            await self.spot(apartment=apartment)
        client.apartment_id = apartment.id
        await session.commit()
        await session.refresh(client)
        spots = await self.spots_of(apartment)
        if vehicle is None:
            return spots[0]
        if all(spot.vehicle_id != vehicle.id for spot in spots):
            await session.execute(update(ParkingSpot).where(ParkingSpot.id == spots[0].id).values(vehicle_id=vehicle.id))
            await session.commit()
            spots = await self.spots_of(apartment)
        return next(spot for spot in spots if spot.vehicle_id == vehicle.id)

    async def admin(
        self,
        *,
        role: str = "superadmin",
        status: str = "active",
        password: str = DEFAULT_PASSWORD,
        email: str | None = None,
    ) -> Admin:
        session = await self._admins()
        role_id = await session.scalar(select(Role.id).where(Role.code == role))
        assert role_id is not None, f"role {role} is missing, seed the admins database"
        return await self._save(
            session,
            Admin(
                email=email or f"{uuid.uuid4().hex[:12]}@test.local",
                password_hash=await hash_password(password),
                full_name="Тестовий Адмін",
                role_id=role_id,
                status=status,
            ),
        )


@pytest.fixture
def factory(db: DbHandles) -> Factory:
    return Factory(db)


def bearer(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def login_client(
    api: AsyncClient,
    client: Client,
    *,
    password: str = DEFAULT_PASSWORD,
    device_uid: str = "TEST-DEVICE-1",
    push_token: str | None = None,
) -> dict[str, Any]:
    device: dict[str, Any] = {"device_uid": device_uid, "model": "iPhone 15", "os_version": "18.1", "app_version": "0.1.0"}
    if push_token:
        device["push_token"] = push_token
    response = await api.post(
        "/api/v1/auth/login",
        json={"phone": client.phone, "password": password, "device": device},
    )
    assert response.status_code == 200, response.text
    return response.json()
