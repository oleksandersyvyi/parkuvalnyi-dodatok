import base64
from typing import Any

import httpx

DRIVER_HINT = "Протріть номерний знак або відкрийте ворота в додатку «Брама»"
PHOTO_LIMIT_BYTES = 512 * 1024
JPEG_MAGIC = b"\xff\xd8"
GATE_EVENTS_TIMEOUT_SECONDS = 3.0

REASON_TEXTS = {
    None: "Ворота відкрито",
    "unknown_plate": "Номера немає в базі",
    "no_parking_spot": "Авто не закріплене за паркомісцем квартири",
    "client_inactive": "Клієнт заблокований",
    "blacklisted": "Номер у чорному списку",
    "already_inside": "Авто вже на парковці",
    "gate_unavailable": "Ворота на обслуговуванні",
    "controller_failed": "Збій воріт",
    "duplicate": "Вже відкрито для цього авто",
    "low_confidence": DRIVER_HINT,
    "unreadable_plate": DRIVER_HINT,
    "network_error": "Немає зв’язку з сервером",
    "invalid_device_key": "Камеру не зареєстровано на сервері",
    "server_error": "Помилка сервера",
}


def reason_text(decision: str, reason: str | None) -> str:
    if decision == "opened":
        return REASON_TEXTS[None]
    return REASON_TEXTS.get(reason, "Відмовлено")


def encode_photo(photo: bytes | None) -> str | None:
    if not photo or len(photo) > PHOTO_LIMIT_BYTES or not photo.startswith(JPEG_MAGIC):
        return None
    return base64.b64encode(photo).decode("ascii")


def open_failure(reason: str) -> dict[str, Any]:
    return {"id": None, "status": "error", "reason": reason, "gate_direction": None}


class BackendClient:
    def __init__(self, api_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(base_url=api_url.rstrip("/"), timeout=12.0, transport=transport)

    async def close(self) -> None:
        await self._client.aclose()

    async def device_info(self, api_key: str) -> dict[str, Any] | None:
        try:
            response = await self._client.get("/device/api/v1/me", headers={"X-Device-Key": api_key})
        except httpx.HTTPError:
            return None
        return response.json() if response.status_code == 200 else None

    async def send_plate(self, api_key: str, plate: str, confidence: float, photo: bytes | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"plate": plate[:32], "confidence": round(min(max(confidence, 0.0), 1.0), 4)}
        encoded = encode_photo(photo)
        if encoded is not None:
            body["photo_jpeg_base64"] = encoded
        try:
            response = await self._post_plate(api_key, body)
            if response.status_code == 422 and encoded is not None:
                body.pop("photo_jpeg_base64")
                response = await self._post_plate(api_key, body)
        except httpx.HTTPError:
            return {"decision": "error", "reason": "network_error", "plate_number": None, "driver": None}
        if response.status_code == 201:
            return response.json()
        if response.status_code == 401:
            return {"decision": "error", "reason": "invalid_device_key", "plate_number": None, "driver": None}
        return {"decision": "error", "reason": "server_error", "plate_number": None, "driver": None}

    async def _post_plate(self, api_key: str, body: dict[str, Any]) -> httpx.Response:
        return await self._client.post("/device/api/v1/plate-events", headers={"X-Device-Key": api_key}, json=body)

    async def gate_events(self, api_key: str) -> list[dict[str, Any]] | None:
        try:
            response = await self._client.get(
                "/device/api/v1/gate-events",
                headers={"X-Device-Key": api_key},
                timeout=GATE_EVENTS_TIMEOUT_SECONDS,
            )
        except httpx.HTTPError:
            return None
        if response.status_code != 200:
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        events = payload.get("events") if isinstance(payload, dict) else None
        if not isinstance(events, list):
            return None
        return [event for event in events if isinstance(event, dict) and event.get("id")]

    async def manual_open(self, api_key: str) -> dict[str, Any]:
        try:
            response = await self._client.post("/device/api/v1/gate/open", headers={"X-Device-Key": api_key})
        except httpx.HTTPError:
            return open_failure("network_error")
        if response.status_code == 201:
            try:
                payload = response.json()
            except ValueError:
                return open_failure("server_error")
            status = payload.get("status") if isinstance(payload, dict) else None
            if status not in ("opened", "failed"):
                return open_failure("server_error")
            return {
                "id": payload.get("id"),
                "status": status,
                "reason": None if status == "opened" else "controller_failed",
                "gate_direction": payload.get("gate_direction"),
            }
        if response.status_code == 409:
            return open_failure("gate_unavailable")
        if response.status_code == 401:
            return open_failure("invalid_device_key")
        return open_failure("server_error")
