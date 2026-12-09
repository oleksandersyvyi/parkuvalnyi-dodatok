import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

DIRECTIONS = ("entry", "exit")
UA_PLATE = re.compile(r"[A-Z]{2}\d{4}[A-Z]{2}")
SEEN_LIMIT = 512


def format_plate(plate: str | None) -> str:
    if not isinstance(plate, str) or not plate:
        return ""
    return f"{plate[:2]} {plate[2:6]} {plate[6:]}" if UA_PLATE.fullmatch(plate) else plate


def caption_for(event: dict[str, Any]) -> str:
    source = event.get("source")
    plate = format_plate(event.get("plate_number"))
    if source == "admin":
        return "Адміністратор"
    if source == "operator":
        return "Оператор (вручну)"
    if source == "app":
        parts = ["Додаток", event.get("driver"), plate]
    elif source == "camera":
        parts = ["Гість" if event.get("guest") else "Камера", plate]
    else:
        parts = ["Ворота відкрито", plate]
    return " · ".join(str(part) for part in parts if part)


@dataclass
class Barrier:
    closes_at: float | None = None
    opened_at: str | None = None
    caption: str | None = None
    source: str | None = None
    event_id: str | None = None
    openings: int = 0
    online: bool | None = None


class BarrierBoard:
    def __init__(
        self,
        open_seconds: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
        seen_limit: int = SEEN_LIMIT,
    ) -> None:
        self._open_seconds = open_seconds
        self._clock = clock
        self._seen_limit = seen_limit
        self._seen: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._primed: set[str] = set()
        self._barriers = {direction: Barrier() for direction in DIRECTIONS}
        self._lock = threading.Lock()

    def absorb(self, direction: str, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            barrier = self._barriers[direction]
            barrier.online = True
            priming = direction not in self._primed
            self._primed.add(direction)
            fresh = []
            for event in events:
                event_id = str(event.get("id") or "")
                if not event_id or not self._remember(direction, event_id):
                    continue
                if priming:
                    continue
                self._raise(barrier, event_id, event)
                fresh.append(event)
            return fresh

    def open_now(self, direction: str, event: dict[str, Any]) -> bool:
        event_id = str(event.get("id") or "")
        if not event_id:
            return False
        with self._lock:
            if not self._remember(direction, event_id):
                return False
            self._raise(self._barriers[direction], event_id, event)
            return True

    def mark_offline(self, direction: str) -> None:
        with self._lock:
            self._barriers[direction].online = False

    def seen_count(self) -> int:
        with self._lock:
            return len(self._seen)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            now = self._clock()
            return {direction: self._describe(barrier, now) for direction, barrier in self._barriers.items()}

    def _remember(self, direction: str, event_id: str) -> bool:
        key = (direction, event_id)
        if key in self._seen:
            return False
        self._seen[key] = None
        while len(self._seen) > self._seen_limit:
            self._seen.popitem(last=False)
        return True

    def _raise(self, barrier: Barrier, event_id: str, event: dict[str, Any]) -> None:
        barrier.closes_at = self._clock() + self._open_seconds
        barrier.opened_at = event.get("opened_at") or datetime.now(UTC).isoformat()
        barrier.caption = caption_for(event)
        barrier.source = event.get("source")
        barrier.event_id = event_id
        barrier.openings += 1

    def _describe(self, barrier: Barrier, now: float) -> dict[str, Any]:
        remaining = 0.0 if barrier.closes_at is None else max(barrier.closes_at - now, 0.0)
        return {
            "open": remaining > 0,
            "opened_at": barrier.opened_at,
            "closes_in": round(remaining, 2),
            "open_seconds": self._open_seconds,
            "caption": barrier.caption,
            "source": barrier.source,
            "event_id": barrier.event_id,
            "openings": barrier.openings,
            "online": barrier.online,
        }
