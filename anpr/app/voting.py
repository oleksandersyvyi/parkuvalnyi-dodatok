import statistics
import threading
from collections import Counter, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    text: str
    confidence: float
    votes: int


class PlateVoter:
    def __init__(self, window_seconds: float, min_votes: int, resend_after_seconds: float) -> None:
        self._window = window_seconds
        self._min_votes = min_votes
        self._resend_after = resend_after_seconds
        self._readings: deque[tuple[float, str, float]] = deque()
        self._last_sent: dict[str, float] = {}
        self._lock = threading.Lock()

    def add(self, now: float, readings: list[tuple[str, float]]) -> Decision | None:
        with self._lock:
            for text, confidence in readings:
                self._readings.append((now, text, confidence))
            while self._readings and now - self._readings[0][0] > self._window:
                self._readings.popleft()
            if not self._readings:
                return None

            counts = Counter(text for _, text, _ in self._readings if not self._cooling_down(text, now))
            if not counts:
                return None
            text, votes = counts.most_common(1)[0]
            if votes < self._min_votes:
                return None

            confidence = statistics.mean(value for _, candidate, value in self._readings if candidate == text)
            self._last_sent[text] = now
            self._readings = deque(item for item in self._readings if item[1] != text)
            return Decision(text=text, confidence=confidence, votes=votes)

    def _cooling_down(self, text: str, now: float) -> bool:
        last = self._last_sent.get(text)
        return last is not None and now - last < self._resend_after

    def is_cooling_down(self, text: str, now: float) -> bool:
        with self._lock:
            return self._cooling_down(text, now)

    def reset(self) -> None:
        with self._lock:
            self._readings.clear()
            self._last_sent.clear()


class UnreadableWatch:
    def __init__(
        self,
        after_seconds: float,
        grace_seconds: float = 0.6,
        min_visible_share: float = 0.7,
        settled_hold_seconds: float = 5.0,
    ) -> None:
        self._after = after_seconds
        self._grace = grace_seconds
        self._min_share = min_visible_share
        self._hold = settled_hold_seconds
        self._since: float | None = None
        self._last_seen: float | None = None
        self._settled_at: float | None = None
        self._rounds = 0
        self._visible_rounds = 0
        self._reported = False
        self.active = False

    def update(self, now: float, plate_visible: bool, settled: bool) -> bool:
        if plate_visible:
            self._last_seen = now
        lost = self._last_seen is None or now - self._last_seen > self._grace
        if lost:
            self._restart_episode()
            self._last_seen = None
            return False
        if settled:
            self._settled_at = now
        if self._settled_at is not None and now - self._settled_at < self._hold:
            self._restart_episode()
            return False
        if self._since is None:
            self._since = now
        self._rounds += 1
        self._visible_rounds += 1 if plate_visible else 0
        steady = self._visible_rounds >= self._min_share * self._rounds
        if now - self._since < self._after or not steady:
            self.active = False
            return False
        self.active = True
        if self._reported or not plate_visible:
            return False
        self._reported = True
        return True

    def _restart_episode(self) -> None:
        self._since = None
        self._rounds = 0
        self._visible_rounds = 0
        self._reported = False
        self.active = False

    def reset(self) -> None:
        self._restart_episode()
        self._last_seen = None
        self._settled_at = None
