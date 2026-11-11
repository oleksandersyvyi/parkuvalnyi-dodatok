import uuid
from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from typing import Any

from sqlalchemy import BigInteger, Column, ForeignKey, Identity, SmallInteger, Table, text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AdminsBase, CreatedAt, UpdatedAt, UuidPk


class Role(AdminsBase):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(SmallInteger, Identity(always=True), primary_key=True)
    code: Mapped[str]
    name: Mapped[str]
    description: Mapped[str | None]


class Permission(AdminsBase):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(SmallInteger, Identity(always=True), primary_key=True)
    code: Mapped[str]
    description: Mapped[str | None]


role_permissions = Table(
    "role_permissions",
    AdminsBase.metadata,
    Column("role_id", SmallInteger, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", SmallInteger, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class Admin(AdminsBase):
    __tablename__ = "admins"

    id: Mapped[UuidPk]
    email: Mapped[str]
    password_hash: Mapped[str]
    full_name: Mapped[str]
    role_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("roles.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(server_default="active")
    failed_login_attempts: Mapped[int] = mapped_column(server_default="0")
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class AdminSession(AdminsBase):
    __tablename__ = "admin_sessions"

    id: Mapped[UuidPk]
    admin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admins.id", ondelete="CASCADE"))
    refresh_token_hash: Mapped[str]
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    user_agent: Mapped[str | None]
    created_at: Mapped[CreatedAt]
    last_used_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class AuditLog(AdminsBase):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    admin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id", ondelete="RESTRICT"))
    action: Mapped[str]
    target_db: Mapped[str | None]
    entity_type: Mapped[str | None]
    entity_id: Mapped[str | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    created_at: Mapped[CreatedAt]
