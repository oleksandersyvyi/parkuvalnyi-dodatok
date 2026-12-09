import logging
import sys
import threading
import time
from collections.abc import Callable

import cv2
import numpy as np

from app.recognizer import Reading, Recognizer, draw_readings, encode_jpeg, readable_only, snapshot_jpeg
from app.voting import Decision, PlateVoter, UnreadableWatch

MAX_FAILED_READS = 60
logger = logging.getLogger("anpr.camera")


class CameraWorker:
    def __init__(
        self,
        recognizer: Recognizer,
        voter: PlateVoter,
        *,
        index: int,
        width: int,
        height: int,
        recognize_every_seconds: float,
        unreadable_after_seconds: float,
        on_decision: Callable[[Decision, bytes], None],
        on_unreadable: Callable[[float, bytes], None],
    ) -> None:
        self._recognizer = recognizer
        self._voter = voter
        self._index = index
        self._width = width
        self._height = height
        self._every = recognize_every_seconds
        self._on_decision = on_decision
        self._on_unreadable = on_unreadable
        self._watch = UnreadableWatch(unreadable_after_seconds)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._hint_lock = threading.Lock()
        self._jpeg = b""
        self.status = "off"
        self.message = "Камера вимкнена"
        self.readings: list[Reading] = []
        self.unreadable = False

    def process(self, now: float, readings: list[Reading], frame: np.ndarray | None = None) -> Decision | None:
        if self._stop.is_set():
            return None
        self.readings = readings
        readable = readable_only(readings)
        decision = self._voter.add(now, [(reading.text, reading.confidence) for reading in readable])
        if decision is not None:
            self._on_decision(decision, snapshot_jpeg(frame))
        cooling = any(self._voter.is_cooling_down(reading.text, now) for reading in readable)
        with self._hint_lock:
            fired = self._watch.update(now, plate_visible=bool(readings), settled=decision is not None or cooling)
            self.unreadable = self._watch.active
        if fired:
            self._on_unreadable(now, snapshot_jpeg(frame))
        return decision

    def reset_hint(self) -> None:
        with self._hint_lock:
            self._watch.reset()
            self.unreadable = False

    @property
    def jpeg(self) -> bytes:
        with self._lock:
            return self._jpeg

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self.status = "starting"
        self.message = "Вмикаю камеру і завантажую модель"
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None
        self.status = "off"
        self.message = "Камера вимкнена"
        self.readings = []
        self.reset_hint()
        with self._lock:
            self._jpeg = b""

    def _open(self) -> cv2.VideoCapture | None:
        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self._index, api)
        if not capture.isOpened():
            capture.release()
            return None
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
        return capture

    def _run(self) -> None:
        try:
            self._recognizer.warm_up()
        except Exception:
            logger.exception("recognition model failed to load")
            self.status = "unavailable"
            self.message = "Модель розпізнавання не завантажилась, перевірте інтернет для першого запуску"
            return
        capture = self._open()
        if capture is None:
            self.status = "unavailable"
            self.message = "Вебкамеру не знайдено або її зайняла інша програма"
            return
        self.status = "running"
        self.message = "Камера працює"
        last_recognition = 0.0
        failed_reads = 0
        try:
            while not self._stop.is_set():
                ok, frame = capture.read()
                if not ok or frame is None:
                    failed_reads += 1
                    if failed_reads >= MAX_FAILED_READS:
                        self.status = "unavailable"
                        self.message = "Камера перестала віддавати кадри"
                        return
                    time.sleep(0.05)
                    continue
                failed_reads = 0
                now = time.monotonic()
                if now - last_recognition >= self._every:
                    last_recognition = now
                    try:
                        readings = self._recognizer.recognize(frame)
                    except Exception:
                        logger.exception("plate recognition failed")
                        readings = []
                    self.process(now, readings, frame)
                image = encode_jpeg(draw_readings(frame, self.readings))
                with self._lock:
                    self._jpeg = image
        except Exception:
            logger.exception("camera loop crashed")
            self.status = "unavailable"
            self.message = "Камера зупинилась через помилку, увімкніть її знову"
        finally:
            capture.release()
