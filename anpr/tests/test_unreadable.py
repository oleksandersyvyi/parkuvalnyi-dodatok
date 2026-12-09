from app.backend import BackendClient
from app.camera import CameraWorker
from app.config import Settings
from app.recognizer import Reading
from app.service import PlateService
from app.voting import PlateVoter, UnreadableWatch

BLURRY = Reading("", 0.0, (10, 10, 120, 40), readable=False)
CLEAR = Reading("AA1234BC", 0.97, (10, 10, 120, 40))


def test_watch_fires_once_after_delay() -> None:
    watch = UnreadableWatch(after_seconds=2.0)
    fired = [watch.update(step * 0.5, plate_visible=True, settled=False) for step in range(10)]
    assert fired.count(True) == 1
    assert fired.index(True) == 4
    assert watch.active


def test_watch_tolerates_short_gaps_but_resets_when_car_leaves() -> None:
    watch = UnreadableWatch(after_seconds=2.0, grace_seconds=0.6)
    fired = []
    for step in range(25):
        now = step * 0.1
        fired.append(watch.update(now, plate_visible=step % 6 != 5, settled=False))
    assert fired.count(True) == 1
    assert watch.active is True
    assert watch.update(4.0, plate_visible=False, settled=False) is False
    assert watch.active is False
    assert watch.update(4.1, plate_visible=True, settled=False) is False


def test_watch_ignores_flickering_false_detections() -> None:
    watch = UnreadableWatch(after_seconds=2.0, grace_seconds=0.6)
    fired = [watch.update(step * 0.1, plate_visible=step % 2 == 0, settled=False) for step in range(60)]
    assert True not in fired
    assert watch.active is False


def test_watch_never_fires_without_plates() -> None:
    watch = UnreadableWatch(after_seconds=2.0)
    fired = [watch.update(step * 0.1, plate_visible=False, settled=False) for step in range(100)]
    assert True not in fired
    assert watch.active is False


def test_watch_settles_when_plate_is_read() -> None:
    watch = UnreadableWatch(after_seconds=1.0)
    for step in range(5):
        assert watch.update(step * 0.5, plate_visible=True, settled=True) is False
    assert watch.active is False


def make_worker(events: list[str]) -> CameraWorker:
    return CameraWorker(
        recognizer=None,
        voter=PlateVoter(window_seconds=2.0, min_votes=3, resend_after_seconds=15.0),
        index=0,
        width=640,
        height=480,
        recognize_every_seconds=0.1,
        unreadable_after_seconds=2.0,
        on_decision=lambda decision, photo: events.append(decision.text),
        on_unreadable=lambda now, photo: events.append("unreadable"),
    )


def test_camera_hints_driver_when_plate_stays_unreadable() -> None:
    events: list[str] = []
    worker = make_worker(events)
    for step in range(30):
        worker.process(step * 0.1, [BLURRY])
    assert events == ["unreadable"]
    assert worker.unreadable is True


def test_camera_does_not_hint_when_plate_is_read() -> None:
    events: list[str] = []
    worker = make_worker(events)
    for step in range(40):
        worker.process(step * 0.1, [CLEAR])
    assert events == ["AA1234BC"]
    assert worker.unreadable is False


def test_stop_clears_hint() -> None:
    events: list[str] = []
    worker = make_worker(events)
    for step in range(30):
        worker.process(step * 0.1, [BLURRY])
    worker.stop()
    assert worker.unreadable is False


def test_watch_stays_quiet_after_plate_was_read_until_car_leaves() -> None:
    watch = UnreadableWatch(after_seconds=1.0, grace_seconds=0.6)
    assert watch.update(0.0, plate_visible=True, settled=True) is False
    fired = [watch.update(0.1 * step, plate_visible=True, settled=False) for step in range(1, 40)]
    assert True not in fired
    assert watch.active is False
    assert watch.update(5.0, plate_visible=False, settled=False) is False
    fired = [watch.update(5.0 + 0.1 * step, plate_visible=True, settled=False) for step in range(1, 20)]
    assert fired.count(True) == 1


def test_watch_fires_only_on_round_with_visible_plate() -> None:
    watch = UnreadableWatch(after_seconds=1.0, grace_seconds=0.6, min_visible_share=0.5)
    for step in range(10):
        assert watch.update(step * 0.1, plate_visible=True, settled=False) is False
    assert watch.update(1.0, plate_visible=False, settled=False) is False
    assert watch.update(1.1, plate_visible=True, settled=False) is True


def test_camera_does_not_hint_after_opening_while_car_is_still_in_frame() -> None:
    events: list[str] = []
    worker = make_worker(events)
    for step in range(10):
        worker.process(step * 0.1, [CLEAR])
    for step in range(10, 60):
        worker.process(step * 0.1, [BLURRY])
    assert events == ["AA1234BC"]
    assert worker.unreadable is False


def test_reset_hint_clears_active_hint() -> None:
    events: list[str] = []
    worker = make_worker(events)
    for step in range(30):
        worker.process(step * 0.1, [BLURRY])
    worker.reset_hint()
    assert worker.unreadable is False
    for step in range(30, 60):
        worker.process(step * 0.1, [BLURRY])
    assert events == ["unreadable", "unreadable"]


def test_stopped_camera_ignores_late_frames() -> None:
    events: list[str] = []
    worker = make_worker(events)
    worker.stop()
    for step in range(30):
        assert worker.process(step * 0.1, [BLURRY]) is None
    assert events == []
    assert worker.readings == []


class RecordingLoop:
    def __init__(self) -> None:
        self.calls: list[object] = []

    def call_soon_threadsafe(self, callback, item) -> None:
        self.calls.append(item)


def make_service() -> PlateService:
    settings = Settings(
        _env_file=None,
        entry_camera_key="entry-key-for-tests-000000",
        exit_camera_key="exit-key-for-tests-0000000",
        camera_enabled=False,
        resend_after_seconds=15,
    )
    return PlateService(settings, recognizer=None, backend=BackendClient("http://backend.test"))


def test_service_sends_unreadable_plate_at_most_once_per_cooldown() -> None:
    service = make_service()
    loop = RecordingLoop()
    service.loop = loop
    for now in (100.0, 104.0, 114.0, 115.5, 120.0):
        service._enqueue_unreadable(now)
    assert loop.calls == [(None, b""), (None, b"")]


def test_switching_direction_resets_hint_and_cooldown() -> None:
    service = make_service()
    loop = RecordingLoop()
    service.loop = loop
    for step in range(30):
        service.camera.process(step * 0.1, [BLURRY])
    assert service.camera.unreadable is True
    service.choose_direction("exit")
    assert service.camera.unreadable is False
    service._enqueue_unreadable(3.5)
    assert loop.calls == [(None, b""), (None, b"")]


def test_watch_hints_next_car_in_queue_after_hold() -> None:
    watch = UnreadableWatch(after_seconds=2.0, grace_seconds=0.6, settled_hold_seconds=5.0)
    assert watch.update(0.0, plate_visible=True, settled=True) is False
    fired = [(round(0.1 * step, 1), watch.update(0.1 * step, plate_visible=True, settled=False)) for step in range(1, 100)]
    moments = [moment for moment, hit in fired if hit]
    assert len(moments) == 1
    assert 7.0 <= moments[0] <= 7.2


def test_watch_keeps_hold_when_opened_car_briefly_hides_plate() -> None:
    watch = UnreadableWatch(after_seconds=1.0, grace_seconds=0.6, settled_hold_seconds=5.0)
    assert watch.update(0.0, plate_visible=True, settled=True) is False
    for step in range(1, 11):
        assert watch.update(0.1 * step, plate_visible=True, settled=False) is False
    assert watch.update(2.0, plate_visible=False, settled=False) is False
    fired = [(round(2.1 + 0.1 * step, 1), watch.update(2.1 + 0.1 * step, plate_visible=True, settled=False)) for step in range(50)]
    moments = [moment for moment, hit in fired if hit]
    assert len(moments) == 1
    assert moments[0] >= 6.0
