import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.schemas.common import Email, NewPassword, OrmModel, PersonName, Phone, PlateNumber


class DeviceInfo(BaseModel):
    device_uid: str = Field(min_length=1, max_length=128)
    platform: Literal["ios", "android"] = "ios"
    model: str | None = Field(default=None, max_length=64)
    os_version: str | None = Field(default=None, max_length=32)
    app_version: str | None = Field(default=None, max_length=32)
    push_token: str | None = Field(default=None, min_length=1, max_length=512)


class ClientLoginRequest(BaseModel):
    phone: Phone
    password: str = Field(min_length=1, max_length=128)
    device: DeviceInfo


class ClientProfile(OrmModel):
    id: uuid.UUID
    phone: str
    email: str | None
    first_name: str
    last_name: str
    status: str
    created_at: datetime


class ClientProfileWithAccess(ClientProfile):
    has_active_subscription: bool


class ClientProfileUpdate(BaseModel):
    email: Email | None = None
    first_name: PersonName | None = None
    last_name: PersonName | None = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: NewPassword


class VehicleCreate(BaseModel):
    plate_number: PlateNumber
    brand: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=50)
    color: str | None = Field(default=None, max_length=30)


class VehicleOut(OrmModel):
    id: uuid.UUID
    plate_number: str
    brand: str | None
    model: str | None
    color: str | None
    created_at: datetime


SubscriptionState = Literal["active", "upcoming", "expired", "suspended", "cancelled"]


class SubscriptionOut(BaseModel):
    id: uuid.UUID
    tariff_name: str | None
    parking_spot_code: str | None
    starts_at: datetime
    ends_at: datetime
    status: str
    state: SubscriptionState
    price_cents: int
    currency: str


class GateOut(OrmModel):
    id: uuid.UUID
    code: str
    name: str
    direction: str
    status: str
    latitude: Decimal | None
    longitude: Decimal | None
    geofence_radius_m: int | None
    requires_location: bool = False


class GateOpenCommand(BaseModel):
    vehicle_id: uuid.UUID | None = None
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    location_accuracy_m: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)
    location_captured_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_location(self) -> "GateOpenCommand":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        if self.latitude is None and (self.location_accuracy_m is not None or self.location_captured_at is not None):
            raise ValueError("location metadata requires coordinates")
        return self


class GateRequestOut(OrmModel):
    id: uuid.UUID
    gate_id: uuid.UUID
    vehicle_id: uuid.UUID | None
    guest_pass_id: uuid.UUID | None
    source: str
    status: str
    denial_reason: str | None
    requested_at: datetime
    resolved_at: datetime | None


GuestPassState = Literal["active", "upcoming", "expired", "cancelled"]


class GuestPassCreate(BaseModel):
    plate_number: PlateNumber
    guest_name: PersonName | None = None
    valid_on: date


class GuestPassOut(BaseModel):
    id: uuid.UUID
    plate_number: str
    guest_name: str | None
    valid_on: date
    cancelled_at: datetime | None
    created_at: datetime
    state: GuestPassState


class PresenceOut(OrmModel):
    id: uuid.UUID
    subject: Literal["vehicle", "guest", "client"]
    plate_number: str | None
    guest_name: str | None = None
    entered_at: datetime


class PushTokenUpdate(BaseModel):
    push_token: str = Field(min_length=1, max_length=512)
