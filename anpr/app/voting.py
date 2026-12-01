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

    def reset(self) -> None:
        with self._lock:
            self._readings.clear()
            self._last_sent.clear()
