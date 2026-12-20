"""Static gesture classification and the FOLLOW/PRESET event machine."""

from __future__ import annotations

import numpy as np

from gesture_hand.config import GestureConfig, GestureThresholds
from gesture_hand.features import NormalizedPose
from gesture_hand.gestures import (
    FIST,
    OPEN_PALM,
    POINT,
    VICTORY,
    OK,
    GestureEngine,
    classify_gesture,
)


def pose(index, middle, ring, pinky, pinch=1.0, thumb_ext=1.0, thumb_abd=1.0):
    return NormalizedPose(
        extension=np.array([thumb_ext, thumb_abd, index, middle, ring, pinky], dtype=float),
        pinch_ratio=float(pinch),
    )


def test_static_gesture_classification():
    thresholds = GestureThresholds()
    assert classify_gesture(pose(1, 1, 1, 1), thresholds) == OPEN_PALM
    assert classify_gesture(pose(0, 0, 0, 0), thresholds) == FIST
    assert classify_gesture(pose(1, 1, 0, 0), thresholds) == VICTORY
    assert classify_gesture(pose(1, 0, 0, 0), thresholds) == POINT
    assert classify_gesture(pose(0, 1, 1, 1, pinch=0.2), thresholds) == OK


def test_half_curled_fingers_do_not_fire_gestures():
    thresholds = GestureThresholds()
    # Index is neither clearly extended nor clearly flexed.
    assert classify_gesture(pose(0.7, 1, 1, 1), thresholds) is None
    # Pinky is slightly bent but still above the flexed threshold.
    assert classify_gesture(pose(1, 1, 0, 0.7), thresholds) is None
    # OK needs the pinch, not just the finger pattern.
    assert classify_gesture(pose(0, 1, 1, 1, pinch=0.9), thresholds) is None


def make_engine(mode="follow"):
    return GestureEngine(
        GestureConfig(
            initial_mode=mode,
            hold_switch=0.5,
            hold_preset=0.3,
            release_absent=0.2,
            candidate_grace=0.1,
        )
    )


def test_victory_hold_toggles_mode_and_requires_release():
    engine = make_engine()
    assert engine.update(VICTORY, 0.0, 0.0) is None
    assert engine.update(VICTORY, 0.0, 0.2) is None
    assert engine.update(VICTORY, 0.0, 0.49) is None

    event = engine.update(VICTORY, 0.0, 0.5)
    assert event is not None
    assert event.kind == "mode_switch"
    assert event.previous_mode == "follow"
    assert event.mode == "preset"
    assert engine.mode == "preset"
    assert engine.switch_locked

    # Still held: no repeated toggle.
    assert engine.update(VICTORY, 0.0, 0.6) is None
    assert engine.mode == "preset"

    # Release, then wait past both the candidate grace and release window.
    assert engine.update(None, 0.0, 0.7) is None
    assert engine.update(None, 0.0, 0.85) is None
    assert engine.candidate is None
    assert engine.switch_locked
    assert engine.update(None, 0.0, 0.91) is None
    assert not engine.switch_locked

    # A fresh hold toggles back.
    assert engine.update(VICTORY, 0.0, 1.0) is None
    event = engine.update(VICTORY, 0.0, 1.5)
    assert event is not None
    assert event.mode == "follow"
    assert event.previous_mode == "preset"
    assert engine.mode == "follow"


def test_preset_fires_once_per_hold_and_rearms_after_release():
    engine = make_engine("preset")
    assert engine.update(FIST, 0.0, 0.0) is None
    event = engine.update(FIST, 0.0, 0.3)
    assert event is not None
    assert event.kind == "preset"
    assert event.gesture == FIST
    assert event.preset == "fist"
    assert engine.last_preset == FIST

    # Holding the same gesture must not repeatedly send the preset.
    assert engine.update(FIST, 0.0, 0.4) is None
    assert engine.update(FIST, 0.0, 0.9) is None

    # Release; after the grace window the preset gesture can fire again.
    assert engine.update(None, 0.0, 1.0) is None
    assert engine.update(None, 0.0, 1.15) is None
    assert engine.last_preset is None
    assert engine.update(FIST, 0.0, 1.2) is None
    event = engine.update(FIST, 0.0, 1.5)
    assert event is not None
    assert event.kind == "preset"
    assert event.preset == "fist"


def test_short_tracking_dropout_keeps_candidate_timer():
    engine = make_engine("preset")
    assert engine.update(FIST, 0.0, 0.0) is None
    assert engine.update(FIST, 0.0, 0.2) is None
    # A 50 ms dropout is below candidate_grace (100 ms), so the timer survives.
    assert engine.update(None, 0.0, 0.25) is None
    assert engine.candidate == FIST
    event = engine.update(FIST, 0.0, 0.31)
    assert event is not None
    assert event.preset == "fist"


def test_mode_switch_and_toggle_reset_candidate():
    engine = make_engine()
    engine.update(VICTORY, 0.0, 0.0)
    assert engine.candidate == VICTORY
    engine.toggle_mode()
    assert engine.mode == "preset"
    assert engine.candidate is None
    engine.set_mode("follow")
    assert engine.mode == "follow"
    assert engine.candidate is None


def test_reset_candidate_clears_preset_latch():
    engine = make_engine("preset")
    engine.update(FIST, 0.0, 0.0)
    assert engine.update(FIST, 0.0, 0.3) is not None
    assert engine.last_preset == FIST
    engine.reset_candidate()
    assert engine.candidate is None
    assert engine.last_preset is None
    assert engine.switch_locked is False
