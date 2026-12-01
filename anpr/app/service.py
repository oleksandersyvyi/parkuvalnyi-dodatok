import asyncio
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any, Literal

from app.backend import DRIVER_HINT, BackendClient, reason_text
from app.camera import CameraWorker
from app.config import Settings
from app.recognizer import Recognizer, readable_only
from app.voting import Decision, PlateVoter

Direction = Literal["entry", "exit"]
DEFAULT_GATE_NAMES = {"entry": "В’їзд", "exit": "Виїзд"}
UNREADABLE_PLATE = "?"


class PlateService:
    def __init__(self, settings: Settings, recognizer: Recognizer, backend: BackendClient) -> None:
        self.settings = settings
        self.recognizer = recognizer
        self.backend = backend
        self.direction: Direction = "entry"
        self.gates: dict[str, dict[str, Any] | None] = {"entry": None, "exit": None}
        self.events: deque[dict[str, Any]] = deque(maxlen=30)
        self.queue: asyncio.Queue[Decision | None] = asyncio.Queue()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._unreadable_sent_at: float | None = None
        self.voter = PlateVoter(settings.vote_window_seconds, settings.vote_min_count, settings.resend_after_seconds)
        self.camera = CameraWorker(
            recognizer,
            self.voter,
            index=settings.camera_index,
            width=settings.frame_width,
            height=settings.frame_height,
            recognize_every_seconds=settings.recognize_every_seconds,
            unreadable_after_seconds=settings.unreadable_after_seconds,
            on_decision=self._enqueue,
            on_unreadable=self._enqueue_unreadable,
        )

    def key(self, direction: Direction | None = None) -> str:
        chosen = direction or self.direction
        return self.settings.entry_camera_key if chosen == "entry" else self.settings.exit_camera_key

    def _enqueue(self, decision: Decision) -> None:
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, decision)

    def _enqueue_unreadable(self, now: float) -> None:
        last = self._unreadable_sent_at
        if last is not None and now - last < self.settings.resend_after_seconds:
            return
        self._unreadable_sent_at = now
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, None)

    async def refresh_gates(self) -> None:
        for direction in ("entry", "exit"):
            self.gates[direction] = await self.backend.device_info(self.key(direction))

    async def keep_gates_fresh(self, every_seconds: float = 10.0) -> None:
        while True:
            await asyncio.sleep(every_seconds)
            if not all(self.gates.values()):
                await self.refresh_gates()

    def gate_name(self, direction: Direction) -> str:
        info = self.gates.get(direction)
        return info["gate_name"] if info else DEFAULT_GATE_NAMES[direction]

    def choose_direction(self, direction: Direction) -> None:
        if direction != self.direction:
            self.direction = direction
            self.voter.reset()
            self.camera.reset_hint()
            self._unreadable_sent_at = None

    async def submit(self, plate: str, confidence: float, source: str) -> dict[str, Any]:
        direction = self.direction
        result = await self.backend.send_plate(self.key(direction), plate, confidence)
        decision = result.get("decision", "error")
        reason = result.get("reason")
        event = {
            "id": result.get("id") or uuid.uuid4().hex,
            "time": datetime.now(UTC).isoformat(),
            "source": source,
            "direction": direction,
            "gate_name": result.get("gate_name") or self.gate_name(direction),
            "raw": plate,
            "plate": result.get("plate_number") or plate,
            "confidence": round(confidence, 4),
            "decision": decision,
            "reason": reason,
            "message": reason_text(decision, reason),
            "driver": result.get("driver"),
        }
        self.events.appendleft(event)
        return event

    async def consume(self) -> None:
        while True:
            decision = await self.queue.get()
            if decision is None:
                await self.submit(UNREADABLE_PLATE, 0.0, "camera")
            else:
                await self.submit(decision.text, decision.confidence, "camera")

    def state(self) -> dict[str, Any]:
        return {
            "camera": {"status": self.camera.status, "message": self.camera.message},
            "unreadable": self.camera.unreadable,
            "unreadable_message": DRIVER_HINT,
            "direction": self.direction,
            "gates": {direction: self.gate_name(direction) for direction in ("entry", "exit")},
            "registered": {direction: self.gates[direction] is not None for direction in ("entry", "exit")},
            "readings": [
                {"text": reading.text, "confidence": round(reading.confidence, 3)}
                for reading in readable_only(self.camera.readings)
            ],
            "events": list(self.events)[:15],
            "server_time": datetime.now(UTC).isoformat(),
        }
