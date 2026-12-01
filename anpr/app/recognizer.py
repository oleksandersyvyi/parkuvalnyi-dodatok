import re
import statistics
import threading
from dataclasses import dataclass

import cv2
import numpy as np

PLATE_CHARS = re.compile(r"[^0-9A-Z]")
BOX_COLOR = (31, 165, 255)
TEXT_COLOR = (20, 18, 26)


@dataclass(frozen=True)
class Reading:
    text: str
    confidence: float
    box: tuple[int, int, int, int]


def clean_text(text: str) -> str:
    return PLATE_CHARS.sub("", text.upper())


class Recognizer:
    def __init__(self, detector_model: str, ocr_model: str, min_confidence: float) -> None:
        self._detector_model = detector_model
        self._ocr_model = ocr_model
        self._min_confidence = min_confidence
        self._alpr = None
        self._lock = threading.Lock()

    def warm_up(self) -> None:
        with self._lock:
            self._ensure_model()

    def _ensure_model(self):
        if self._alpr is None:
            from fast_alpr import ALPR

            self._alpr = ALPR(detector_model=self._detector_model, ocr_model=self._ocr_model)
        return self._alpr

    def recognize(self, frame: np.ndarray) -> list[Reading]:
        with self._lock:
            results = self._ensure_model().predict(frame)
        readings: list[Reading] = []
        for result in results:
            if result.ocr is None or not result.ocr.text:
                continue
            raw_confidence = result.ocr.confidence
            confidence = statistics.mean(raw_confidence) if isinstance(raw_confidence, list) else float(raw_confidence)
            text = clean_text(result.ocr.text)
            if len(text) < 4 or confidence < self._min_confidence:
                continue
            box = result.detection.bounding_box
            readings.append(Reading(text=text, confidence=float(confidence), box=(box.x1, box.y1, box.x2, box.y2)))
        return readings


def draw_readings(frame: np.ndarray, readings: list[Reading]) -> np.ndarray:
    canvas = frame.copy()
    for reading in readings:
        x1, y1, x2, y2 = reading.box
        cv2.rectangle(canvas, (x1, y1), (x2, y2), BOX_COLOR, 3)
        label = f"{reading.text}  {reading.confidence * 100:.0f}%"
        (width, height), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
        top = max(y1 - height - baseline - 10, 0)
        cv2.rectangle(canvas, (x1, top), (x1 + width + 14, top + height + baseline + 10), BOX_COLOR, -1)
        cv2.putText(canvas, label, (x1 + 7, top + height + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.8, TEXT_COLOR, 2)
    return canvas


def encode_jpeg(frame: np.ndarray, quality: int = 75) -> bytes:
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buffer.tobytes() if ok else b""


def decode_image(data: bytes) -> np.ndarray | None:
    array = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    return image if image is not None and image.size > 0 else None
