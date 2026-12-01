from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.context import RequestMeta, get_request_meta
from app.db import get_admin_clients_session, get_admins_session, get_clients_session, get_devices_session

bearer_scheme = HTTPBearer(auto_error=False)

SettingsDep = Annotated[Settings, Depends(get_settings)]
RequestMetaDep = Annotated[RequestMeta, Depends(get_request_meta)]
ClientsDb = Annotated[AsyncSession, Depends(get_clients_session)]
AdminClientsDb = Annotated[AsyncSession, Depends(get_admin_clients_session)]
AdminsDb = Annotated[AsyncSession, Depends(get_admins_session)]
DevicesDb = Annotated[AsyncSession, Depends(get_devices_session)]
