import re
import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, model_validator

from app.schemas.common import Email, NewPassword, OrmModel, PersonName, Phone, PlateNumber, strip_text

T = TypeVar("T")

ClientStatus = Literal["pending", "active", "blocked"]
SubscriptionStatus = Literal["active", "suspended", "cancelled"]
SubscriptionState = Literal["active", "upcoming", "expired", "suspended", "cancelled"]
SpotType = Literal["standard", "disabled", "ev", "motorcycle", "large"]
GateDirection = Literal["entry", "exit", "both"]
GateStatus = Literal["active", "maintenance", "disabled"]
GateRequestStatus = Literal["pending", "sent", "opened", "denied", "failed", "expired"]
GateRequestSource = Literal["app", "camera", "admin", "operator"]
RecognitionDecision = Literal["opened", "denied", "ignored"]
AdminStatus = Literal["active", "disabled"]


def _normalize_login_email(value: str) -> str:
    return value.strip().lower()


def _upper_code(pattern: str) -> Callable[[str], str]:
    compiled = re.compile(pattern)

    def validate(value: str) -> str:
        normalized = value.strip().upper()
        if not compiled.fullmatch(normalized):
            raise ValueError("invalid code")
        return normalized

    return validate


LoginEmail = Annotated[str, Field(min_length=3, max_length=254), AfterValidator(_normalize_login_email)]
SpotCode = Annotated[str, AfterValidator(_upper_code(r"[A-Z0-9-]{1,16}"))]
GateCode = Annotated[str, AfterValidator(_upper_code(r"[A-Z0-9_-]{1,32}"))]
TariffCode = Annotated[str, Field(pattern=r"^[a-z0-9_]{2,32}$")]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
RoleCode = Annotated[str, Field(pattern=r"^[a-z_]{2,32}$")]
Title = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(strip_text)]
FullName = Annotated[str, Field(min_length=1, max_length=150), AfterValidator(strip_text)]
Latitude = Annotated[Decimal, Field(ge=-90, le=90, max_digits=9, decimal_places=6)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, max_digits=9, decimal_places=6)]
Radius = Annotated[int, Field(gt=0, le=10000)]
DurationDays = Annotated[int, Field(gt=0, le=3660)]
PriceCents = Annotated[int, Field(ge=0, le=100_000_000)]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int


class AdminLoginRequest(BaseModel):
    email: LoginEmail
    password: str = Field(min_length=1, max_length=128)


class AdminMe(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    status: str
    role: str
    permissions: list[str]
    last_login_at: datetime | None
    created_at: datetime


class AdminClientCreate(BaseModel):
    phone: Phone
    email: Email | None = None
    first_name: PersonName
    last_name: PersonName
    password: NewPassword | None = None


class AdminClientUpdate(BaseModel):
    phone: Phone | None = None
    email: Email | None = None
    first_name: PersonName | None = None
    last_name: PersonName | None = None
    status: ClientStatus | None = None
    password: NewPassword | None = None


class AdminClientOut(OrmModel):
    id: uuid.UUID
    phone: str
    email: str | None
    first_name: str
    last_name: str
    status: str
    phone_verified_at: datetime | None
    failed_login_attempts: int
    locked_until: datetime | None
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdminVehicleCreate(BaseModel):
    plate_number: PlateNumber
    brand: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=50)
    color: str | None = Field(default=None, max_length=30)


class AdminVehicleOut(OrmModel):
    id: uuid.UUID
    client_id: uuid.UUID
    plate_number: str
    brand: str | None
    model: str | None
    color: str | None
    created_at: datetime


class AdminSubscriptionBase(OrmModel):
    id: uuid.UUID
    client_id: uuid.UUID
    tariff_id: uuid.UUID | None
    parking_spot_id: uuid.UUID | None
    starts_at: datetime
    ends_at: datetime
    status: str
    price_cents: int
    currency: str
    created_at: datetime
    updated_at: datetime


class AdminSubscriptionOut(AdminSubscriptionBase):
    state: SubscriptionState


class AdminClientDetail(AdminClientOut):
    vehicles: list[AdminVehicleOut]
    subscriptions: list[AdminSubscriptionOut]


class AdminSubscriptionCreate(BaseModel):
    client_id: uuid.UUID
    tariff_id: uuid.UUID
    parking_spot_id: uuid.UUID | None = None
    starts_at: AwareDatetime | None = None


class AdminSubscriptionUpdate(BaseModel):
    status: SubscriptionStatus


class TariffCreate(BaseModel):
    code: TariffCode
    name: Title
    duration_days: DurationDays
    price_cents: PriceCents
    currency: Currency = "UAH"
    is_active: bool = True


class TariffUpdate(BaseModel):
    name: Title | None = None
    duration_days: DurationDays | None = None
    price_cents: PriceCents | None = None
    currency: Currency | None = None
    is_active: bool | None = None


class TariffOut(OrmModel):
    id: uuid.UUID
    code: str
    name: str
    duration_days: int
    price_cents: int
    currency: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SpotCreate(BaseModel):
    code: SpotCode
    zone: str | None = Field(default=None, max_length=50)
    spot_type: SpotType = "standard"
    is_active: bool = True


class SpotUpdate(BaseModel):
    zone: str | None = Field(default=None, max_length=50)
    spot_type: SpotType | None = None
    is_active: bool | None = None


class SpotOut(OrmModel):
    id: uuid.UUID
    code: str
    zone: str | None
    spot_type: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class GateCreate(BaseModel):
    code: GateCode
    name: Title
    direction: GateDirection = "both"
    status: GateStatus = "active"
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    geofence_radius_m: Radius | None = None

    @model_validator(mode="after")
    def check_location(self) -> "GateCreate":
        if len({self.latitude is None, self.longitude is None, self.geofence_radius_m is None}) > 1:
            raise ValueError("latitude, longitude and geofence_radius_m must be set together")
        return self


class GateUpdate(BaseModel):
    name: Title | None = None
    direction: GateDirection | None = None
    status: GateStatus | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    geofence_radius_m: Radius | None = None


class AdminGateOut(OrmModel):
    id: uuid.UUID
    code: str
    name: str
    direction: str
    status: str
    latitude: Decimal | None
    longitude: Decimal | None
    geofence_radius_m: int | None
    created_at: datetime
    updated_at: datetime


class AdminGateRequestOut(OrmModel):
    id: uuid.UUID
    client_id: uuid.UUID | None
    gate_id: uuid.UUID
    device_id: uuid.UUID | None
    vehicle_id: uuid.UUID | None
    guest_pass_id: uuid.UUID | None
    admin_id: uuid.UUID | None
    source: str
    status: str
    denial_reason: str | None
    client_latitude: Decimal | None
    client_longitude: Decimal | None
    location_accuracy_m: float | None
    location_captured_at: datetime | None
    requested_at: datetime
    resolved_at: datetime | None


class AdminCreate(BaseModel):
    email: Email
    full_name: FullName
    role_code: RoleCode
    password: NewPassword


class AdminUpdate(BaseModel):
    full_name: FullName | None = None
    role_code: RoleCode | None = None
    status: AdminStatus | None = None
    password: NewPassword | None = None


class AdminOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    status: str
    last_login_at: datetime | None
    created_by: uuid.UUID | None
    created_at: datetime


class RoleOut(BaseModel):
    code: str
    name: str
    description: str | None
    permissions: list[str]


class AuditOut(OrmModel):
    id: int
    admin_id: uuid.UUID | None
    action: str
    target_db: str | None
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any]
    ip_address: IPv4Address | IPv6Address | None
    created_at: datetime


BlacklistReason = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(strip_text)]


class BlacklistCreate(BaseModel):
    plate_number: PlateNumber
    reason: BlacklistReason


class BlacklistUpdate(BaseModel):
    reason: BlacklistReason


class BlacklistOut(OrmModel):
    id: uuid.UUID
    plate_number: str
    reason: str
    created_by: uuid.UUID | None
    created_at: datetime


class AdminPresenceOut(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    subject: str
    vehicle_id: uuid.UUID | None
    guest_pass_id: uuid.UUID | None
    plate_number: str | None
    entry_request_id: uuid.UUID
    entered_at: datetime
    exit_request_id: uuid.UUID | None
    exited_at: datetime | None
    closed_by: str | None


class AdminRecognitionOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    gate_id: uuid.UUID
    raw_text: str
    plate_number: str | None
    confidence: float
    decision: str
    reason: str | None
    vehicle_id: uuid.UUID | None
    client_id: uuid.UUID | None
    guest_pass_id: uuid.UUID | None
    gate_request_id: uuid.UUID | None
    captured_at: datetime
    created_at: datetime
    has_photo: bool


class AdminManualOpenOut(BaseModel):
    id: uuid.UUID
    gate_id: uuid.UUID
    status: Literal["opened", "failed"]
    source: Literal["admin"]
