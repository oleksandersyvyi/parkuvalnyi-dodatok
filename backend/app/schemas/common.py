import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

PHONE_PATTERN = re.compile(r"^\+[1-9][0-9]{7,14}$")
UA_LOCAL_PHONE_PATTERN = re.compile(r"^0[0-9]{9}$")
PLATE_PATTERN = re.compile(r"^[0-9A-Z]{2,12}$")
CYRILLIC_LOOKALIKES = str.maketrans("АВЕІКМНОРСТХ", "ABEIKMHOPCTX")


def normalize_phone(value: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", value)
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    elif UA_LOCAL_PHONE_PATTERN.fullmatch(cleaned):
        cleaned = "+38" + cleaned
    if not PHONE_PATTERN.fullmatch(cleaned):
        raise ValueError("invalid phone number")
    return cleaned


def normalize_plate(value: str) -> str:
    cleaned = re.sub(r"[\s\-]", "", value).upper().translate(CYRILLIC_LOOKALIKES)
    if not PLATE_PATTERN.fullmatch(cleaned):
        raise ValueError("invalid plate number")
    return cleaned


def validate_new_password(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("password is too long")
    if not re.search(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]", value) or not re.search(r"[0-9]", value):
        raise ValueError("password must contain letters and digits")
    return value


def strip_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("value must not be blank")
    return stripped


def lower_email(value: str) -> str:
    return value.lower()


Phone = Annotated[str, AfterValidator(normalize_phone)]
Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(lower_email)]
PlateNumber = Annotated[str, AfterValidator(normalize_plate)]
NewPassword = Annotated[str, Field(min_length=8, max_length=72), AfterValidator(validate_new_password)]
PersonName = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(strip_text)]


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)
