from app.voting import PlateVoter


def test_needs_enough_votes_inside_window() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=3, resend_after_seconds=10)
    assert voter.add(0.0, [("AA1234BC", 0.9)]) is None
    assert voter.add(0.5, [("AA1234BC", 0.8)]) is None
    decision = voter.add(1.0, [("AA1234BC", 1.0)])
    assert decision is not None
    assert decision.text == "AA1234BC"
    assert decision.votes == 3
    assert abs(decision.confidence - 0.9) < 1e-9


def test_majority_wins_over_misreads() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=3, resend_after_seconds=10)
    voter.add(0.0, [("AA1234BC", 0.9)])
    voter.add(0.2, [("AA1Z34BC", 0.6)])
    voter.add(0.4, [("AA1234BC", 0.9)])
    decision = voter.add(0.6, [("AA1234BC", 0.9)])
    assert decision is not None and decision.text == "AA1234BC"


def test_old_readings_expire() -> None:
    voter = PlateVoter(window_seconds=1.0, min_votes=3, resend_after_seconds=10)
    voter.add(0.0, [("AA1234BC", 0.9)])
    voter.add(0.5, [("AA1234BC", 0.9)])
    assert voter.add(2.0, [("AA1234BC", 0.9)]) is None


def test_same_plate_is_not_resent_until_cooldown() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=1, resend_after_seconds=10)
    assert voter.add(0.0, [("AA1234BC", 0.9)]) is not None
    assert voter.add(1.0, [("AA1234BC", 0.9)]) is None
    assert voter.add(3.0, [("KA7777AI", 0.9)]) is not None
    assert voter.add(11.0, [("AA1234BC", 0.9)]) is not None


def test_next_car_wins_while_previous_plate_still_visible() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=2, resend_after_seconds=10)
    voter.add(0.0, [("AA1234BC", 0.9)])
    assert voter.add(0.2, [("AA1234BC", 0.9)]) is not None
    voter.add(0.4, [("AA1234BC", 0.9), ("KA7777AI", 0.8)])
    voter.add(0.6, [("AA1234BC", 0.9)])
    decision = voter.add(0.8, [("AA1234BC", 0.9), ("KA7777AI", 0.8)])
    assert decision is not None and decision.text == "KA7777AI"


def test_reset_forgets_everything() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=1, resend_after_seconds=10)
    assert voter.add(0.0, [("AA1234BC", 0.9)]) is not None
    voter.reset()
    assert voter.add(0.5, [("AA1234BC", 0.9)]) is not None


def test_empty_frames_do_not_decide() -> None:
    voter = PlateVoter(window_seconds=2.0, min_votes=1, resend_after_seconds=10)
    assert voter.add(0.0, []) is None
