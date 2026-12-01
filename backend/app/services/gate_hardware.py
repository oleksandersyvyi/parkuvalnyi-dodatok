import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from typing import Any

import serial
from serial.tools import list_ports
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.models.clients import Gate

logger = logging.getLogger("brama.gate")

ARDUINO_VENDOR_IDS = frozenset({0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403})
ARDUINO_HINTS = ("arduino", "ch340", "ch341", "cp210", "usb-serial")
READY_LINE = "READY BRAMA"
CONNECTION_ERRORS = (serial.SerialException, OSError, ValueError)


def detect_arduino_port(ports: Iterable[Any] | None = None) -> str | None:
    candidates = list_ports.comports() if ports is None else ports
    for port in candidates:
        text = f"{getattr(port, 'description', '') or ''} {getattr(port, 'manufacturer', '') or ''}".lower()
        if getattr(port, "vid", None) in ARDUINO_VENDOR_IDS or any(hint in text for hint in ARDUINO_HINTS):
            return port.device
    return None


class SimulatedGateController:
    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool:
        return True

    def describe(self) -> str:
        return "simulated"

    def warm_up(self) -> bool:
        return False

    def close(self) -> None:
        return None


class SerialGateController:
    def __init__(
        self,
        port: str | None,
        *,
        baudrate: int = 115200,
        channels: dict[str, int] | None = None,
        response_timeout: float = 2.5,
        ready_seconds: float = 2.5,
        ping_seconds: float = 1.0,
        connect: Callable[[], Any] | None = None,
    ) -> None:
        self.port = port
        self._baudrate = baudrate
        self._channels = channels or {}
        self._timeout = response_timeout
        self._ready_seconds = ready_seconds
        self._ping_seconds = ping_seconds
        self._connect = connect or self._open_serial
        self._connection: Any = None
        self._lock = threading.Lock()
        self.answered: bool | None = None

    def _open_serial(self) -> Any:
        return serial.Serial(self.port, self._baudrate, timeout=0.2, write_timeout=1)

    def describe(self) -> str:
        if not self.port:
            return "serial:not-found"
        if self.answered is None:
            return f"serial:{self.port}:checking"
        return f"serial:{self.port}" if self.answered else f"serial:{self.port}:no-answer"

    def channel_for(self, gate: Gate) -> int:
        return self._channels.get(gate.code, 1)

    @staticmethod
    def _wait_for(connection: Any, expected: tuple[str, ...], seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if connection.readline().decode("ascii", "ignore").strip() in expected:
                return True
        return False

    def _handshake(self, connection: Any) -> None:
        if not self._wait_for(connection, (READY_LINE,), self._ready_seconds):
            connection.reset_input_buffer()
            connection.write(b"PING\n")
            connection.flush()
            if not self._wait_for(connection, (READY_LINE, "PONG"), self._ping_seconds):
                raise serial.SerialException(f"gate board on {self.port} did not answer")
        connection.reset_input_buffer()

    def _ensure_connection(self) -> Any:
        if self._connection is not None and self._connection.is_open:
            return self._connection
        connection = None
        try:
            connection = self._connect()
            self._handshake(connection)
        except CONNECTION_ERRORS:
            self.answered = False
            if connection is not None:
                self._close_quietly(connection)
            raise
        self.answered = True
        self._connection = connection
        return connection

    @staticmethod
    def _close_quietly(connection: Any) -> None:
        try:
            connection.close()
        except Exception:
            logger.debug("closing gate connection failed", exc_info=True)

    def _drop_connection(self) -> None:
        if self._connection is not None:
            self._close_quietly(self._connection)
        self._connection = None

    def warm_up(self) -> bool:
        if not self.port:
            return False
        with self._lock:
            try:
                self._ensure_connection()
                return True
            except CONNECTION_ERRORS:
                logger.warning("gate controller on %s is unreachable", self.port, exc_info=True)
                self._drop_connection()
                return False

    def _send_open(self, channel: int) -> bool:
        connection = self._ensure_connection()
        connection.reset_input_buffer()
        connection.write(f"OPEN {channel}\n".encode("ascii"))
        connection.flush()
        expected = f"OK {channel}"
        deadline = time.monotonic() + self._timeout
        while time.monotonic() < deadline:
            answer = connection.readline().decode("ascii", "ignore").strip()
            if answer == expected:
                return True
            if answer == "ERR":
                return False
        logger.warning("gate controller on %s did not confirm channel %s", self.port, channel)
        return False

    def open_sync(self, channel: int) -> bool:
        if not self.port:
            return False
        with self._lock:
            for _ in range(2):
                reused = self._connection is not None
                try:
                    return self._send_open(channel)
                except CONNECTION_ERRORS:
                    logger.warning("gate controller on %s is unreachable", self.port, exc_info=True)
                    self._drop_connection()
                    if not reused:
                        return False
            return False

    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool:
        return await run_in_threadpool(self.open_sync, self.channel_for(gate))

    def close(self) -> None:
        with self._lock:
            self._drop_connection()


class AutoGateController:
    def __init__(
        self,
        build_serial: Callable[[str], SerialGateController],
        detect: Callable[[], str | None] = detect_arduino_port,
    ) -> None:
        self._build_serial = build_serial
        self._detect = detect
        self._hardware: SerialGateController | None = None
        self._simulated = SimulatedGateController()
        self._lock = threading.Lock()

    def _current(self) -> SerialGateController | None:
        port = self._detect()
        with self._lock:
            if port is None:
                if self._hardware is not None:
                    self._hardware.close()
                self._hardware = None
            elif self._hardware is None or self._hardware.port != port:
                if self._hardware is not None:
                    self._hardware.close()
                self._hardware = self._build_serial(port)
                threading.Thread(target=self._hardware.warm_up, daemon=True).start()
            return self._hardware

    async def open(self, gate: Gate, request_id: uuid.UUID) -> bool:
        hardware = await run_in_threadpool(self._current)
        if hardware is None:
            return await self._simulated.open(gate, request_id)
        return await hardware.open(gate, request_id)

    def describe(self) -> str:
        hardware = self._current()
        return hardware.describe() if hardware is not None else "auto:simulated"

    def warm_up(self) -> bool:
        return self._current() is not None

    def close(self) -> None:
        with self._lock:
            if self._hardware is not None:
                self._hardware.close()
            self._hardware = None


def build_gate_controller(settings: Settings):
    def serial_controller(port: str | None) -> SerialGateController:
        return SerialGateController(
            port,
            baudrate=settings.gate_serial_baudrate,
            channels=settings.gate_channels,
            response_timeout=settings.gate_response_timeout_seconds,
        )

    if settings.gate_controller == "simulated":
        return SimulatedGateController()
    if settings.gate_controller == "serial":
        return serial_controller(settings.gate_serial_port or detect_arduino_port())
    if settings.gate_serial_port:
        return AutoGateController(serial_controller, detect=lambda: settings.gate_serial_port)
    return AutoGateController(serial_controller)
