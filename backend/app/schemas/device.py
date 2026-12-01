import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field

MAX_CLOCK_DRIFT = timedelta(days=1)


def printable_text(value: str) -> str:
    if any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError("plate contains control or invalid characters")
    return value


def recent_moment(value: AwareDatetime | None) -> AwareDatetime | None:
    if value is not None and abs(datetime.now(UTC) - value) > MAX_CLOCK_DRIFT:
        raise ValueError("captured_at is too far from the server time")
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


class PlateEventOut(BaseModel):
    id: uuid.UUID
    decision: Literal["opened", "denied", "ignored"]
    reason: str | None
    raw_text: str
    plate_number: str | None
    confidence: float
    driver: str | None
    gate_name: str
    gate_direction: str
    gate_request_id: uuid.UUID | None
    created_at: datetime
