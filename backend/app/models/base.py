import uuid
from datetime import datetime
from typing import Annotated, Any

from sqlalchemy import DateTime, FetchedValue, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, mapped_column

UuidPk = Annotated[uuid.UUID, mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))]
CreatedAt = Annotated[datetime, mapped_column(server_default=func.now())]
UpdatedAt = Annotated[datetime, mapped_column(server_default=func.now(), server_onupdate=FetchedValue())]

TYPE_MAP: dict[Any, Any] = {
    datetime: DateTime(timezone=True),
    uuid.UUID: UUID(as_uuid=True),
    str: Text(),
}


class ClientsBase(DeclarativeBase):
    type_annotation_map = TYPE_MAP
    __mapper_args__ = {"eager_defaults": True}


class AdminsBase(DeclarativeBase):
    type_annotation_map = TYPE_MAP
    __mapper_args__ = {"eager_defaults": True}
