import re
import statistics
import threading
from dataclasses import dataclass

import cv2
import numpy as np

PLATE_CHARS = re.compile(r"[^0-9A-Z]")
BOX_COLOR = (31, 165, 255)
UNREADABLE_COLOR = (78, 90, 255)
TEXT_COLOR = (20, 18, 26)
MIN_PLATE_LENGTH = 6
SNAPSHOT_MAX_WIDTH = 640
SNAPSHOT_QUALITY = 70
SNAPSHOT_MAX_BYTES = 512 * 1024


@dataclass(frozen=True)
class Reading:
    text: str
    confidence: float
    box: tuple[int, int, int, int]
    readable: bool = True
    detection_confidence: float = 1.0


def readable_only(readings: list[Reading]) -> list[Reading]:
    return [reading for reading in readings if reading.readable]


def clean_text(text: str) -> str:
    return PLATE_CHARS.sub("", text.upper())


class Recognizer:
    def __init__(
        self,
        detector_model: str,
        ocr_model: str,
        min_confidence: float,
        min_plate_detection: float = 0.6,
        min_plate_length: int = MIN_PLATE_LENGTH,
    ) -> None:
        self._detector_model = detector_model
        self._ocr_model = ocr_model
        self._min_confidence = min_confidence
        self._min_plate_detection = min_plate_detection
        self._min_plate_length = min_plate_length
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
            box = result.detection.bounding_box
            corners = (box.x1, box.y1, box.x2, box.y2)
            detection = float(result.detection.confidence)
            text = clean_text(result.ocr.text) if result.ocr is not None and result.ocr.text else ""
            raw_confidence = result.ocr.confidence if result.ocr is not None else 0.0
            confidence = statistics.mean(raw_confidence) if isinstance(raw_confidence, list) else float(raw_confidence)
            readable = len(text) >= self._min_plate_length and confidence >= self._min_confidence
            if not readable and detection < self._min_plate_detection:
                continue
            readings.append(
                Reading(
                    text=text,
                    confidence=float(confidence),
                    box=corners,
                    readable=readable,
                    detection_confidence=detection,
                )
            )
        return readings


def draw_readings(frame: np.ndarray, readings: list[Reading]) -> np.ndarray:
    canvas = frame.copy()
    for reading in readings:
        x1, y1, x2, y2 = reading.box
        color = BOX_COLOR if reading.readable else UNREADABLE_COLOR
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 3)
        label = f"{reading.text}  {reading.confidence * 100:.0f}%" if reading.readable else "?"
        (width, height), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
        top = max(y1 - height - baseline - 10, 0)
        cv2.rectangle(canvas, (x1, top), (x1 + width + 14, top + height + baseline + 10), color, -1)
        cv2.putText(canvas, label, (x1 + 7, top + height + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.8, TEXT_COLOR, 2)
    return canvas


def encode_jpeg(frame: np.ndarray, quality: int = 75) -> bytes:
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buffer.tobytes() if ok else b""


def decode_image(data: bytes) -> np.ndarray | None:
    array = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    return image if image is not None and image.size > 0 else None


def snapshot_jpeg(
    frame: np.ndarray | None,
    max_width: int = SNAPSHOT_MAX_WIDTH,
    quality: int = SNAPSHOT_QUALITY,
    max_bytes: int = SNAPSHOT_MAX_BYTES,
) -> bytes:
    if frame is None or frame.size == 0:
        return b""
    try:
        height, width = frame.shape[:2]
        if width > max_width:
            size = (max_width, max(1, round(height * max_width / width)))
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        for attempt in (quality, quality // 2):
            data = encode_jpeg(frame, quality=attempt)
            if data and len(data) <= max_bytes:
                return data
    except cv2.error:
        return b""
    return b""
