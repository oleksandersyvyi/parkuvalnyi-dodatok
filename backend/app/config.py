from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Parking API"
    environment: Literal["development", "test", "production"] = "development"

    clients_database_url: str
    admin_clients_database_url: str
    admins_database_url: str
    devices_database_url: str
    database_pool_size: int = Field(default=5, ge=1, le=50)
    sql_echo: bool = False

    client_jwt_secret: str = Field(min_length=32)
    admin_jwt_secret: str = Field(min_length=32)
    access_token_ttl_seconds: int = Field(default=900, ge=60)
    client_refresh_token_ttl_days: int = Field(default=30, ge=1)
    admin_refresh_token_ttl_hours: int = Field(default=12, ge=1)

    max_failed_logins: int = Field(default=5, ge=1)
    login_lock_minutes: int = Field(default=15, ge=1)
    gate_open_cooldown_seconds: int = Field(default=5, ge=0)

    plate_min_confidence: float = Field(default=0.6, ge=0, le=1)
    plate_repeat_seconds: int = Field(default=20, ge=0)

    gate_geofence_enabled: bool = True
    gate_location_max_age_seconds: int = Field(default=120, ge=5)
    gate_location_accuracy_cap_m: int = Field(default=100, ge=0, le=5000)
    gate_event_window_seconds: int = Field(default=15, ge=1, le=300)
    gate_passage_window_seconds: int = Field(default=30, ge=0, le=600)

    local_timezone: str = "Europe/Kyiv"
    guest_pass_max_days_ahead: int = Field(default=30, ge=0, le=365)
    guest_pass_max_active: int = Field(default=5, ge=1, le=100)

    push_notifications_enabled: bool = True
    expo_push_url: str = "https://exp.host/--/api/v2/push/send"

    cors_origins: list[str] = Field(default_factory=list)


@lru_cache
def get_settings() -> Settings:
    return Settings()
