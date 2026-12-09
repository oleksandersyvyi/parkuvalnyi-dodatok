import uuid
from datetime import date, datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address

from sqlalchemy import CHAR, REAL, FetchedValue, ForeignKey, ForeignKeyConstraint, LargeBinary, Numeric
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ClientsBase, CreatedAt, UpdatedAt, UuidPk


class Client(ClientsBase):
    __tablename__ = "clients"

    id: Mapped[UuidPk]
    phone: Mapped[str]
    email: Mapped[str | None]
    password_hash: Mapped[str | None]
    first_name: Mapped[str]
    last_name: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="pending")
    phone_verified_at: Mapped[datetime | None]
    failed_login_attempts: Mapped[int] = mapped_column(server_default="0")
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class Vehicle(ClientsBase):
    __tablename__ = "vehicles"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    plate_number: Mapped[str]
    brand: Mapped[str | None]
    model: Mapped[str | None]
    color: Mapped[str | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class ParkingSpot(ClientsBase):
    __tablename__ = "parking_spots"

    id: Mapped[UuidPk]
    code: Mapped[str]
    zone: Mapped[str | None]
    spot_type: Mapped[str] = mapped_column(server_default="standard")
    is_active: Mapped[bool] = mapped_column(server_default="true")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class Tariff(ClientsBase):
    __tablename__ = "tariffs"

    id: Mapped[UuidPk]
    code: Mapped[str]
    name: Mapped[str]
    duration_days: Mapped[int]
    price_cents: Mapped[int]
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="UAH")
    is_active: Mapped[bool] = mapped_column(server_default="true")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class Subscription(ClientsBase):
    __tablename__ = "subscriptions"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    tariff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tariffs.id", ondelete="RESTRICT"))
    parking_spot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("parking_spots.id", ondelete="RESTRICT"))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(server_default="active")
    price_cents: Mapped[int]
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="UAH")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class Gate(ClientsBase):
    __tablename__ = "gates"

    id: Mapped[UuidPk]
    code: Mapped[str]
    name: Mapped[str]
    direction: Mapped[str] = mapped_column(server_default="both")
    status: Mapped[str] = mapped_column(server_default="active")
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    geofence_radius_m: Mapped[int | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class ClientDevice(ClientsBase):
    __tablename__ = "client_devices"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    device_uid: Mapped[str]
    platform: Mapped[str] = mapped_column(server_default="ios")
    model: Mapped[str | None]
    os_version: Mapped[str | None]
    app_version: Mapped[str | None]
    push_token: Mapped[str | None]
    last_seen_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class ClientSession(ClientsBase):
    __tablename__ = "client_sessions"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client_devices.id", ondelete="CASCADE"))
    refresh_token_hash: Mapped[str]
    previous_refresh_token_hash: Mapped[str | None]
    rotated_at: Mapped[datetime | None]
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    user_agent: Mapped[str | None]
    created_at: Mapped[CreatedAt]
    last_used_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class GateOpenRequest(ClientsBase):
    __tablename__ = "gate_open_requests"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"))
    gate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gates.id", ondelete="RESTRICT"))
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client_devices.id", ondelete="SET NULL"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    guest_pass_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("guest_passes.id", ondelete="RESTRICT"), server_default=FetchedValue()
    )
    admin_id: Mapped[uuid.UUID | None] = mapped_column(server_default=FetchedValue())
    adopted_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("gate_open_requests.id", ondelete="RESTRICT"), server_default=FetchedValue()
    )
    idempotency_key: Mapped[uuid.UUID | None]
    source: Mapped[str] = mapped_column(server_default="app")
    status: Mapped[str] = mapped_column(server_default="pending")
    denial_reason: Mapped[str | None]
    client_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    client_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    location_accuracy_m: Mapped[float | None] = mapped_column(REAL)
    location_captured_at: Mapped[datetime | None]
    requested_at: Mapped[CreatedAt]
    resolved_at: Mapped[datetime | None]


class GateDevice(ClientsBase):
    __tablename__ = "gate_devices"

    id: Mapped[UuidPk]
    gate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gates.id", ondelete="RESTRICT"))
    name: Mapped[str]
    kind: Mapped[str] = mapped_column(server_default="plate_camera")
    api_key_hash: Mapped[str]
    is_active: Mapped[bool] = mapped_column(server_default="true")
    last_seen_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class PlateRecognition(ClientsBase):
    __tablename__ = "plate_recognitions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["vehicle_id", "client_id"],
            ["vehicles.id", "vehicles.client_id"],
            name="plate_recognitions_vehicle_fkey",
            ondelete="SET NULL (vehicle_id)",
        ),
    )

    id: Mapped[UuidPk]
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gate_devices.id", ondelete="RESTRICT"))
    gate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gates.id", ondelete="RESTRICT"))
    raw_text: Mapped[str]
    plate_number: Mapped[str | None]
    confidence: Mapped[float] = mapped_column(REAL)
    vehicle_id: Mapped[uuid.UUID | None]
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"))
    gate_request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gate_open_requests.id", ondelete="RESTRICT"))
    guest_pass_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("guest_passes.id", ondelete="RESTRICT"))
    decision: Mapped[str]
    reason: Mapped[str | None]
    captured_at: Mapped[datetime]
    created_at: Mapped[CreatedAt]


class GuestPass(ClientsBase):
    __tablename__ = "guest_passes"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    plate_number: Mapped[str]
    guest_name: Mapped[str | None]
    valid_on: Mapped[date]
    cancelled_at: Mapped[datetime | None] = mapped_column(server_default=FetchedValue())
    created_at: Mapped[CreatedAt]


class PlateBlacklistEntry(ClientsBase):
    __tablename__ = "plate_blacklist"

    id: Mapped[UuidPk]
    plate_number: Mapped[str]
    reason: Mapped[str]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[CreatedAt]


class PlateRecognitionPhoto(ClientsBase):
    __tablename__ = "plate_recognition_photos"

    recognition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plate_recognitions.id", ondelete="CASCADE"), primary_key=True
    )
    content_type: Mapped[str] = mapped_column(server_default="image/jpeg")
    image: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[CreatedAt]


class ParkingPresence(ClientsBase):
    __tablename__ = "parking_presence"

    id: Mapped[UuidPk]
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"))
    subject: Mapped[str]
    vehicle_id: Mapped[uuid.UUID | None]
    guest_pass_id: Mapped[uuid.UUID | None]
    plate_number: Mapped[str | None]
    entry_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gate_open_requests.id", ondelete="RESTRICT"))
    entered_at: Mapped[CreatedAt]
    exit_request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gate_open_requests.id", ondelete="RESTRICT"))
    exited_at: Mapped[datetime | None]
    closed_by: Mapped[str | None]
