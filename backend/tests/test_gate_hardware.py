import threading
import uuid
from types import SimpleNamespace

import serial
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.services.gate_hardware import (
    AutoGateController,
    SerialGateController,
    SimulatedGateController,
    build_gate_controller,
    detect_arduino_port,
)
from tests.conftest import bearer, login_client

CHANNELS = {"MAIN_ENTRY": 1, "MAIN_EXIT": 2}


def sketch_reply(command):
    if command == "PING":
        return ["PONG"]
    if command.startswith("OPEN "):
        return [f"OK {command.split()[1]}"]
    return ["ERR"]


class FakeArduino:
    def __init__(self, reply=sketch_reply, boot_lines=("READY BRAMA",), broken_write=False):
        self.reply = reply
        self.pending = [f"{line}\n".encode("ascii") for line in boot_lines]
        self.broken_write = broken_write
        self.commands = []
        self.is_open = True

    def readline(self):
        return self.pending.pop(0) if self.pending else b""

    def write(self, data):
        if self.broken_write:
            raise serial.SerialException("device disconnected")
        command = data.decode("ascii").strip()
        self.commands.append(command)
        self.pending.extend(f"{line}\n".encode("ascii") for line in self.reply(command))

    def flush(self):
        return None

    def reset_input_buffer(self):
        self.pending.clear()

    def close(self):
        self.is_open = False


class Board:
    def __init__(self, *devices):
        self.devices = list(devices)
        self.connections = []

    def connect(self):
        if not self.devices:
            raise serial.SerialException("port is busy")
        device = self.devices.pop(0)
        if isinstance(device, Exception):
            raise device
        self.connections.append(device)
        return device


def gate(code="MAIN_ENTRY"):
    return SimpleNamespace(code=code)


def controller(board, port="COM5", timeout=0.05):
    return SerialGateController(
        port,
        channels=CHANNELS,
        response_timeout=timeout,
        ready_seconds=0.05,
        ping_seconds=0.05,
        connect=board.connect,
    )


async def test_serial_controller_opens_entry_and_exit_channels():
    arduino = FakeArduino()
    hardware = controller(Board(arduino))

    assert await hardware.open(gate("MAIN_ENTRY"), uuid.uuid4()) is True
    assert await hardware.open(gate("MAIN_EXIT"), uuid.uuid4()) is True
    assert arduino.commands == ["OPEN 1", "OPEN 2"]
    assert hardware.describe() == "serial:COM5"


async def test_unknown_gate_uses_first_channel():
    arduino = FakeArduino()
    hardware = controller(Board(arduino))

    assert await hardware.open(gate("SIDE_GATE"), uuid.uuid4()) is True
    assert arduino.commands == ["OPEN 1"]


async def test_error_answer_means_gate_not_opened():
    arduino = FakeArduino(reply=lambda command: ["ERR"])
    hardware = controller(Board(arduino))

    assert await hardware.open(gate(), uuid.uuid4()) is False


async def test_silent_board_times_out():
    arduino = FakeArduino(reply=lambda command: [])
    hardware = controller(Board(arduino))

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert arduino.is_open is True


async def test_wrong_channel_confirmation_is_not_accepted():
    arduino = FakeArduino(reply=lambda command: ["OK 2"])
    hardware = controller(Board(arduino))

    assert await hardware.open(gate("MAIN_ENTRY"), uuid.uuid4()) is False


async def test_boot_noise_is_ignored():
    arduino = FakeArduino(boot_lines=("garbage", "READY BRAMA", "late noise"))
    hardware = controller(Board(arduino))

    assert await hardware.open(gate(), uuid.uuid4()) is True
    assert arduino.commands == ["OPEN 1"]


async def test_board_that_did_not_reset_answers_ping():
    arduino = FakeArduino(boot_lines=())
    hardware = controller(Board(arduino))

    assert await hardware.open(gate(), uuid.uuid4()) is True
    assert arduino.commands == ["PING", "OPEN 1"]
    assert hardware.describe() == "serial:COM5"


async def test_board_without_sketch_is_reported_and_released():
    stranger = FakeArduino(reply=lambda command: [], boot_lines=())
    hardware = controller(Board(stranger))
    assert hardware.describe() == "serial:COM5:checking"

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert stranger.commands == ["PING"]
    assert stranger.is_open is False
    assert hardware.describe() == "serial:COM5:no-answer"


async def test_late_answer_is_not_taken_for_next_command():
    arduino = FakeArduino(reply=lambda command: [])
    hardware = controller(Board(arduino))
    assert await hardware.open(gate(), uuid.uuid4()) is False

    arduino.pending.append(b"OK 1\n")

    assert await hardware.open(gate(), uuid.uuid4()) is False


async def test_missing_board_fails_without_exception():
    hardware = controller(Board(serial.SerialException("could not open port")))

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert hardware.describe() == "serial:COM5:no-answer"


async def test_controller_reconnects_after_failed_connect():
    arduino = FakeArduino()
    board = Board(serial.SerialException("could not open port"), arduino)
    hardware = controller(board)

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert await hardware.open(gate(), uuid.uuid4()) is True
    assert board.connections == [arduino]


async def test_stale_connection_is_replaced_in_same_request():
    unplugged = FakeArduino()
    replugged = FakeArduino()
    board = Board(unplugged, replugged)
    hardware = controller(board)
    assert await hardware.open(gate(), uuid.uuid4()) is True

    unplugged.broken_write = True

    assert await hardware.open(gate(), uuid.uuid4()) is True
    assert unplugged.is_open is False
    assert replugged.commands == ["OPEN 1"]


async def test_fresh_connection_failure_is_not_retried():
    broken = FakeArduino(broken_write=True)
    board = Board(broken, FakeArduino())
    hardware = controller(board)

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert board.connections == [broken]


def test_warm_up_connects_once():
    arduino = FakeArduino()
    board = Board(arduino)
    hardware = controller(board)

    assert hardware.warm_up() is True
    assert hardware.warm_up() is True
    assert board.connections == [arduino]


def test_warm_up_reports_missing_board():
    hardware = controller(Board(serial.SerialException("could not open port")))

    assert hardware.warm_up() is False


async def test_controller_without_port_never_opens():
    hardware = controller(Board(FakeArduino()), port=None)

    assert await hardware.open(gate(), uuid.uuid4()) is False
    assert hardware.warm_up() is False
    assert hardware.describe() == "serial:not-found"


def test_close_drops_connection():
    arduino = FakeArduino()
    hardware = controller(Board(arduino))
    hardware.warm_up()

    hardware.close()

    assert arduino.is_open is False


def port(device, *, vid=None, description="", manufacturer=""):
    return SimpleNamespace(device=device, vid=vid, description=description, manufacturer=manufacturer)


def test_detects_original_arduino_by_vendor():
    ports = [port("COM1", description="Communications Port"), port("COM4", vid=0x2341, description="USB Device")]

    assert detect_arduino_port(ports) == "COM4"


def test_detects_clone_by_chip_name():
    ports = [port("COM7", vid=0x9999, description="USB-SERIAL CH340 (COM7)")]

    assert detect_arduino_port(ports) == "COM7"


def test_detects_nothing_without_board():
    ports = [port("COM1", description="Communications Port"), port("COM3", vid=0x8087, description="Bluetooth")]

    assert detect_arduino_port(ports) is None
    assert detect_arduino_port([]) is None


class FakeSerialController:
    def __init__(self, port):
        self.port = port
        self.opened = []
        self.closed = False
        self.warmed = threading.Event()

    async def open(self, gate, request_id):
        self.opened.append(gate.code)
        return True

    def describe(self):
        return f"serial:{self.port}"

    def warm_up(self):
        self.warmed.set()
        return True

    def close(self):
        self.closed = True


async def test_auto_controller_simulates_without_board():
    built = []
    auto = AutoGateController(lambda found: built.append(found) or FakeSerialController(found), detect=lambda: None)

    assert await auto.open(gate(), uuid.uuid4()) is True
    assert auto.describe() == "auto:simulated"
    assert auto.warm_up() is False
    assert built == []


async def test_auto_controller_follows_board_between_ports():
    ports = iter(["COM5", "COM5", "COM8", None])
    built = []

    def build(found):
        hardware = FakeSerialController(found)
        built.append(hardware)
        return hardware

    auto = AutoGateController(build, detect=lambda: next(ports))

    assert await auto.open(gate(), uuid.uuid4()) is True
    assert await auto.open(gate("MAIN_EXIT"), uuid.uuid4()) is True
    assert [hardware.port for hardware in built] == ["COM5"]
    assert built[0].warmed.wait(1)
    assert built[0].opened == ["MAIN_ENTRY", "MAIN_EXIT"]

    assert auto.describe() == "serial:COM8"
    assert built[0].closed is True

    assert auto.describe() == "auto:simulated"
    assert built[1].closed is True


def settings(mode, port=None):
    return SimpleNamespace(
        gate_controller=mode,
        gate_serial_port=port,
        gate_serial_baudrate=115200,
        gate_channels=CHANNELS,
        gate_response_timeout_seconds=2.5,
    )


def test_build_simulated_controller():
    assert isinstance(build_gate_controller(settings("simulated", "COM5")), SimulatedGateController)


def test_build_serial_controller_with_fixed_port():
    hardware = build_gate_controller(settings("serial", "COM9"))

    assert isinstance(hardware, SerialGateController)
    assert hardware.describe() == "serial:COM9:checking"
    assert hardware.channel_for(gate("MAIN_EXIT")) == 2


def test_build_auto_controller_with_fixed_port(monkeypatch):
    attempts = threading.Event()

    def unavailable(*args, **kwargs):
        attempts.set()
        raise serial.SerialException("could not open port")

    monkeypatch.setattr("app.services.gate_hardware.serial.Serial", unavailable)
    auto = build_gate_controller(settings("auto", "COM6"))

    assert isinstance(auto, AutoGateController)
    assert auto.describe().startswith("serial:COM6")
    assert attempts.wait(1)
    auto.close()


def test_build_auto_controller_detects_ports(monkeypatch):
    monkeypatch.setattr("app.services.gate_hardware.list_ports.comports", lambda: [])

    auto = build_gate_controller(settings("auto"))

    assert isinstance(auto, AutoGateController)
    assert auto.describe() == "auto:simulated"


async def test_client_gate_request_moves_the_motor(app, api, factory):
    arduino = FakeArduino()
    app.state.gate_controller = controller(Board(arduino))
    client = await factory.client()
    await factory.subscription(client)
    tokens = await login_client(api, client)
    entry = await factory.gate()

    response = await api.post(f"/api/v1/gates/{entry.id}/open", headers=bearer(tokens))

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "opened"
    assert arduino.commands == ["OPEN 1"]


async def test_client_gate_request_fails_when_motor_is_silent(app, api, factory):
    app.state.gate_controller = controller(Board(FakeArduino(reply=lambda command: [])))
    client = await factory.client()
    await factory.subscription(client)
    tokens = await login_client(api, client)
    entry = await factory.gate()

    response = await api.post(f"/api/v1/gates/{entry.id}/open", headers=bearer(tokens))

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "failed"


async def test_health_reports_gate_controller():
    application = create_app()
    application.state.gate_controller = FakeSerialController("COM5")

    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.get("/health")

    assert response.json() == {"status": "ok", "gate_controller": "serial:COM5"}


class ExplodingController:
    async def open(self, gate, request_id):
        raise RuntimeError("driver crashed")


async def test_client_gate_request_survives_controller_crash(app, api, factory):
    app.state.gate_controller = ExplodingController()
    client = await factory.client()
    await factory.subscription(client)
    tokens = await login_client(api, client)
    entry = await factory.gate()

    response = await api.post(f"/api/v1/gates/{entry.id}/open", headers=bearer(tokens))

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "failed"


async def test_slow_board_ready_after_ping_still_connects():
    arduino = FakeArduino(boot_lines=(), reply=lambda command: ["READY BRAMA"] if command == "PING" else sketch_reply(command))
    hardware = controller(Board(arduino))

    assert await hardware.open(gate(), uuid.uuid4()) is True
    assert arduino.commands == ["PING", "OPEN 1"]
    assert hardware.describe() == "serial:COM5"
