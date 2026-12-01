from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings


class Database:
    def __init__(self, url: str, pool_size: int, echo: bool) -> None:
        self.engine: AsyncEngine = create_async_engine(
            url,
            pool_size=pool_size,
            pool_pre_ping=True,
            echo=echo,
        )
        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False)

    async def dispose(self) -> None:
        await self.engine.dispose()


@dataclass(frozen=True)
class Databases:
    clients: Database
    admin_clients: Database
    admins: Database
    devices: Database

    async def dispose(self) -> None:
        for database in (self.clients, self.admin_clients, self.admins, self.devices):
            await database.dispose()


def create_databases(settings: Settings) -> Databases:
    return Databases(
        clients=Database(settings.clients_database_url, settings.database_pool_size, settings.sql_echo),
        admin_clients=Database(settings.admin_clients_database_url, settings.database_pool_size, settings.sql_echo),
        admins=Database(settings.admins_database_url, settings.database_pool_size, settings.sql_echo),
        devices=Database(settings.devices_database_url, settings.database_pool_size, settings.sql_echo),
    )


async def get_clients_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.databases.clients.sessionmaker() as session:
        yield session


async def get_admin_clients_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.databases.admin_clients.sessionmaker() as session:
        yield session


async def get_admins_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.databases.admins.sessionmaker() as session:
        yield session


async def get_devices_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.databases.devices.sessionmaker() as session:
        yield session
