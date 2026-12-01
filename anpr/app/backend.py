from typing import Any

import httpx

DRIVER_HINT = "Протріть номерний знак або відкрийте ворота в додатку «Брама»"

REASON_TEXTS = {
    None: "Ворота відкрито",
    "unknown_plate": "Номера немає в базі",
    "no_active_subscription": "Немає активного абонемента",
    "client_inactive": "Клієнт заблокований",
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

    async def send_plate(self, api_key: str, plate: str, confidence: float) -> dict[str, Any]:
        try:
            response = await self._client.post(
                "/device/api/v1/plate-events",
                headers={"X-Device-Key": api_key},
                json={"plate": plate[:32], "confidence": round(min(max(confidence, 0.0), 1.0), 4)},
            )
        except httpx.HTTPError:
            return {"decision": "error", "reason": "network_error", "plate_number": None, "driver": None}
        if response.status_code == 201:
            return response.json()
        if response.status_code == 401:
            return {"decision": "error", "reason": "invalid_device_key", "plate_number": None, "driver": None}
        return {"decision": "error", "reason": "server_error", "plate_number": None, "driver": None}
