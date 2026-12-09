import asyncio
import logging
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from app.backend import DRIVER_HINT, REASON_TEXTS, BackendClient, reason_text
from app.barriers import DIRECTIONS, BarrierBoard
from app.camera import CameraWorker
from app.config import Settings
from app.recognizer import Recognizer, readable_only
from app.voting import Decision, PlateVoter

Direction = Literal["entry", "exit"]
DEFAULT_GATE_NAMES = {"entry": "В’їзд", "exit": "Виїзд"}
UNREADABLE_PLATE = "?"
JOURNAL_SIZE = 12
logger = logging.getLogger("anpr.gates")


class PlateService:
    def __init__(
        self,
        settings: Settings,
        recognizer: Recognizer,
        backend: BackendClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.recognizer = recognizer
        self.backend = backend
        self.direction: Direction = "entry"
        self.gates: dict[str, dict[str, Any] | None] = {"entry": None, "exit": None}
        self.events: deque[dict[str, Any]] = deque(maxlen=30)
        self.photos: OrderedDict[str, bytes] = OrderedDict()
        self.barriers = BarrierBoard(settings.barrier_open_seconds, clock=clock)
        self.queue: asyncio.Queue[tuple[Decision | None, bytes]] = asyncio.Queue()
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

    def _enqueue(self, decision: Decision, photo: bytes = b"") -> None:
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, (decision, photo))

    def _enqueue_unreadable(self, now: float, photo: bytes = b"") -> None:
        last = self._unreadable_sent_at
        if last is not None and now - last < self.settings.resend_after_seconds:
            return
        self._unreadable_sent_at = now
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, (None, photo))

    async def refresh_gates(self) -> None:
        for direction in ("entry", "exit"):
            self.gates[direction] = await self.backend.device_info(self.key(direction))

    async def keep_gates_fresh(self, every_seconds: float = 10.0) -> None:
        while True:
            await asyncio.sleep(every_seconds)
            if not all(self.gates.values()):
                await self.refresh_gates()

    async def poll_gate_events_once(self) -> None:
        results = await asyncio.gather(
            *(self.backend.gate_events(self.key(direction)) for direction in DIRECTIONS),
            return_exceptions=True,
        )
        for direction, events in zip(DIRECTIONS, results):
            if isinstance(events, BaseException):
                logger.error("gate events poll failed for %s", direction, exc_info=events)
            if events is None or isinstance(events, BaseException):
                self.barriers.mark_offline(direction)
                continue
            try:
                self.barriers.absorb(direction, events)
            except Exception:
                logger.exception("gate events for %s could not be applied", direction)

    async def follow_gate_events(self) -> None:
        while True:
            await asyncio.sleep(self.settings.gate_poll_seconds)
            await self.poll_gate_events_once()

    async def open_manually(self, direction: Direction) -> dict[str, Any]:
        result = await self.backend.manual_open(self.key(direction))
        opened = result.get("status") == "opened"
        if opened and result.get("id"):
            self.barriers.open_now(direction, {"id": result["id"], "source": "operator"})
        reason = result.get("reason")
        return {
            "ok": opened,
            "direction": direction,
            "id": result.get("id"),
            "status": result.get("status"),
            "reason": reason,
            "message": REASON_TEXTS[None] if opened else REASON_TEXTS.get(reason, "Не вдалося відкрити ворота"),
        }

    def gate_name(self, direction: Direction) -> str:
        info = self.gates.get(direction)
        return info["gate_name"] if info else DEFAULT_GATE_NAMES[direction]

    def choose_direction(self, direction: Direction) -> None:
        if direction != self.direction:
            self.direction = direction
            self.voter.reset()
            self.camera.reset_hint()
            self._unreadable_sent_at = None

    def photo(self, event_id: str) -> bytes | None:
        return self.photos.get(event_id)

    def _keep_photo(self, event_id: str, photo: bytes) -> None:
        self.photos[event_id] = photo
        self.photos.move_to_end(event_id)
        while len(self.photos) > JOURNAL_SIZE:
            self.photos.popitem(last=False)

    def _raise_barrier_for(self, direction: Direction, result: dict[str, Any]) -> None:
        request_id = result.get("gate_request_id")
        if result.get("decision") != "opened" or not request_id:
            return
        self.barriers.open_now(
            direction,
            {
                "id": str(request_id),
                "source": "camera",
                "opened_at": result.get("created_at"),
                "plate_number": result.get("plate_number"),
                "driver": result.get("driver"),
                "guest": bool(result.get("guest")),
                "guest_name": result.get("guest_name"),
            },
        )

    async def submit(self, plate: str, confidence: float, source: str, photo: bytes = b"") -> dict[str, Any]:
        direction = self.direction
        result = await self.backend.send_plate(self.key(direction), plate, confidence, photo or None)
        decision = result.get("decision", "error")
        reason = result.get("reason")
        event_id = str(result.get("id") or uuid.uuid4().hex)
        event = {
            "id": event_id,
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
            "guest": bool(result.get("guest")),
            "guest_name": result.get("guest_name"),
            "photo": f"/api/events/{event_id}/photo" if photo else None,
        }
        if photo:
            self._keep_photo(event_id, photo)
        self.events.appendleft(event)
        self._raise_barrier_for(direction, result)
        return event

    async def consume(self) -> None:
        while True:
            decision, photo = await self.queue.get()
            if decision is None:
                await self.submit(UNREADABLE_PLATE, 0.0, "camera", photo)
            else:
                await self.submit(decision.text, decision.confidence, "camera", photo)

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
            "events": list(self.events)[:JOURNAL_SIZE],
            "barriers": self.barriers.snapshot(),
            "server_time": datetime.now(UTC).isoformat(),
        }
