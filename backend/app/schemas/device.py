import base64
import binascii
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field

MAX_CLOCK_DRIFT = timedelta(days=1)
MAX_PHOTO_BYTES = 512 * 1024
MIN_PHOTO_BYTES = 100
JPEG_MAGIC = b"\xff\xd8"


def printable_text(value: str) -> str:
    if any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError("plate contains control or invalid characters")
    return value


def recent_moment(value: AwareDatetime | None) -> AwareDatetime | None:
    if value is not None and abs(datetime.now(UTC) - value) > MAX_CLOCK_DRIFT:
        raise ValueError("captured_at is too far from the server time")
    return value


def decode_photo(value: str) -> bytes:
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("photo must be base64") from exc
    return data


def jpeg_photo(value: str | None) -> str | None:
    if value is None:
        return None
    data = decode_photo(value)
    if not MIN_PHOTO_BYTES <= len(data) <= MAX_PHOTO_BYTES:
        raise ValueError("photo size is out of range")
    if not data.startswith(JPEG_MAGIC):
        raise ValueError("photo must be a JPEG image")
    return value


class DeviceInfoOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    gate_id: uuid.UUID
    gate_code: str
    gate_name: str
    gate_direction: str
    gate_status: str


class PlateEventIn(BaseModel):
    plate: Annotated[str, Field(min_length=1, max_length=32), AfterValidator(printable_text)]
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    captured_at: Annotated[AwareDatetime | None, AfterValidator(recent_moment)] = None
    photo_jpeg_base64: Annotated[str | None, Field(max_length=700_000), AfterValidator(jpeg_photo)] = None

    def photo(self) -> bytes | None:
        return decode_photo(self.photo_jpeg_base64) if self.photo_jpeg_base64 is not None else None


class PlateEventOut(BaseModel):
    id: uuid.UUID
    decision: Literal["opened", "denied", "ignored"]
    reason: str | None
    raw_text: str
    plate_number: str | None
    confidence: float
    driver: str | None
    guest: bool
    guest_name: str | None
    gate_name: str
    gate_direction: str
    gate_request_id: uuid.UUID | None
    created_at: datetime


class GateEventOut(BaseModel):
    id: uuid.UUID
    source: Literal["app", "camera", "admin", "operator"]
    opened_at: datetime
    gate_direction: str
    driver: str | None
    plate_number: str | None
    guest: bool
    guest_name: str | None


class GateEventsOut(BaseModel):
    server_time: datetime
    events: list[GateEventOut]


class ManualOpenOut(BaseModel):
    id: uuid.UUID
    status: Literal["opened", "failed"]
    source: Literal["operator"]
    gate_direction: str
