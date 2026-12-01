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

    gate_controller: Literal["auto", "simulated", "serial"] = "auto"
    gate_serial_port: str | None = None
    gate_serial_baudrate: int = Field(default=115200, ge=1200)
    gate_response_timeout_seconds: float = Field(default=2.5, gt=0, le=15)
    gate_channels: dict[str, int] = Field(default_factory=lambda: {"MAIN_ENTRY": 1, "MAIN_EXIT": 2})

    cors_origins: list[str] = Field(default_factory=list)


@lru_cache
def get_settings() -> Settings:
    return Settings()
