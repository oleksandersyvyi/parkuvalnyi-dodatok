from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ANPR_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ANPR_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    api_url: str = "http://127.0.0.1:8030"
    entry_camera_key: str = Field(min_length=24)
    exit_camera_key: str = Field(min_length=24)

    camera_enabled: bool = True
    camera_index: int = Field(default=0, ge=0)
    frame_width: int = Field(default=1280, ge=320)
    frame_height: int = Field(default=720, ge=240)
    recognize_every_seconds: float = Field(default=0.12, ge=0.02)

    detector_model: str = "yolo-v9-t-384-license-plate-end2end"
    ocr_model: str = "cct-s-relu-v1-global-model"
    min_ocr_confidence: float = Field(default=0.5, ge=0, le=1)
    min_plate_detection: float = Field(default=0.6, ge=0, le=1)
    min_plate_length: int = Field(default=6, ge=2, le=12)
    vote_window_seconds: float = Field(default=2.0, gt=0)
    vote_min_count: int = Field(default=3, ge=1)
    resend_after_seconds: float = Field(default=15.0, ge=0)
    unreadable_after_seconds: float = Field(default=2.5, gt=0)
    gate_poll_seconds: float = Field(default=1.0, gt=0)
    barrier_open_seconds: float = Field(default=5.0, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
