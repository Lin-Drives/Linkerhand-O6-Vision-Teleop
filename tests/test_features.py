"""Feature extraction, normalisation and calibration persistence."""

from __future__ import annotations

import json

import numpy as np
import pytest

from gesture_hand.calibration import CalibrationSession
from gesture_hand.features import (
    CalibrationCapture,
    CalibrationError,
    DEFAULT_HIGH,
    DEFAULT_LOW,
    FeatureNormalizer,
    RawFeatures,
    chord_ratio,
    load_calibration,
    save_calibration,
    thumb_abduction_degrees,
    thumb_extension_degrees,
)


def sample(thumb_ext=170.0, thumb_abd=55.0, value=1.0, pinch=0.5):
    return RawFeatures(
        thumb_extension_deg=thumb_ext,
        thumb_abd_deg=thumb_abd,
        index=value,
        middle=value,
        ring=value,
        pinky=value,
        pinch_ratio=pinch,
    )


def test_chord_ratio_straight_and_bent():
    points = np.zeros((21, 2), dtype=float)
    points[5:9] = [[0, 0], [1, 0], [2, 0], [3, 0]]
    assert chord_ratio(points, (5, 6, 7, 8)) == pytest.approx(1.0)

    points[5:9] = [[0, 0], [1, 0], [1, 1], [2, 1]]
    assert chord_ratio(points, (5, 6, 7, 8)) == pytest.approx((5 ** 0.5) / 3.0)


def test_thumb_extension_straight_is_larger_than_folded():
    points = np.zeros((21, 2), dtype=float)
    points[1:5] = [[0, 0], [1, 0], [2, 0], [3, 0]]
    straight = thumb_extension_degrees(points)
    points[1:5] = [[0, 0], [1, 0], [1, 1], [0, 1]]
    folded = thumb_extension_degrees(points)
    assert straight == pytest.approx(180.0)
    assert folded == pytest.approx(0.0)
    assert straight > folded


def test_thumb_abduction_degrees():
    points = np.zeros((21, 2), dtype=float)
    points[0] = [0, 0]  # wrist
    points[1] = [0, 0]  # thumb CMC
    points[2] = [1, 0]  # thumb MCP
    points[5] = [1, 0.5]  # index MCP
    points[9] = [0, 1]  # middle MCP, so distal axis points up
    points[17] = [-1, 0.5]  # pinky MCP
    assert thumb_abduction_degrees(points) == pytest.approx(90.0)


def test_normalizer_maps_and_clips():
    normalizer = FeatureNormalizer([100, 8, 0.5, 0.5, 0.5, 0.5], [170, 55, 1.0, 1.0, 1.0, 1.0])
    pose = normalizer.normalize(sample(thumb_ext=135, thumb_abd=31.5, value=0.75))
    assert pose.extension == pytest.approx([0.5, 0.5, 0.5, 0.5, 0.5, 0.5])
    low = normalizer.normalize(sample(thumb_ext=50, thumb_abd=0, value=0.0))
    assert np.all(low.extension == 0.0)
    high = normalizer.normalize(sample(thumb_ext=200, thumb_abd=100, value=2.0))
    assert np.all(high.extension == 1.0)


def test_calibration_capture_builds_medians_and_reports_fallback():
    capture = CalibrationCapture(
        open_samples=[sample(170, 55, 1.0) for _ in range(4)],
        fist_samples=[sample(100, 53, 0.5) for _ in range(4)],
    )
    normalizer, note = capture.build_normalizer()
    assert note is not None
    assert "thumb_abd" in note
    # Thumb abduction did not move enough, so it falls back to defaults.
    assert normalizer.low[1] == pytest.approx(DEFAULT_LOW[1])
    assert normalizer.high[1] == pytest.approx(DEFAULT_HIGH[1])
    # The other joints use the calibrated endpoints.
    assert normalizer.low[0] == pytest.approx(100.0)
    assert normalizer.high[0] == pytest.approx(170.0)
    assert normalizer.low[2] == pytest.approx(0.5)
    assert normalizer.high[2] == pytest.approx(1.0)


def test_calibration_needs_samples():
    capture = CalibrationCapture(open_samples=[sample()], fist_samples=[sample()])
    with pytest.raises(CalibrationError):
        capture.build_normalizer()


def test_calibration_rejects_a_capture_with_no_motion():
    capture = CalibrationCapture(
        open_samples=[sample(170, 55, 1.0) for _ in range(4)],
        fist_samples=[sample(170, 55, 1.0) for _ in range(4)],
    )
    with pytest.raises(CalibrationError, match="none of the six joints moved"):
        capture.build_normalizer()


def test_calibration_round_trip(tmp_path):
    normalizer = FeatureNormalizer.from_defaults()
    path = tmp_path / "config" / "calibration.json"
    save_calibration(path, normalizer, {"open": 5, "fist": 6})
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["format"] == 1
    assert payload["samples"] == {"open": 5, "fist": 6}
    assert payload["joints"][0] == "thumb_flex"

    loaded = load_calibration(path)
    assert loaded is not None
    assert np.allclose(loaded.low, normalizer.low)
    assert np.allclose(loaded.high, normalizer.high)
    assert load_calibration(tmp_path / "missing.json") is None


def test_calibration_session_phases_and_progress():
    session = CalibrationSession(start_time=0.0, prepare_seconds=1.0, capture_seconds=1.0)
    status = session.update(0.5, sample())
    assert status.phase == "open"
    assert not status.capturing
    assert not status.finished
    assert status.open_samples == 0

    status = session.update(1.5, sample())
    assert status.phase == "open"
    assert status.capturing
    assert status.open_samples == 1
    assert status.progress == pytest.approx(1.5 / 6.0)

    status = session.update(2.5, sample(value=0.0))
    assert status.phase == "fist"
    assert not status.capturing
    assert status.fist_samples == 0

    status = session.update(3.5, sample(value=0.0))
    assert status.phase == "fist"
    assert status.capturing
    assert status.fist_samples == 1

    status = session.update(4.5, sample(pinch=0.2))
    assert status.phase == "pinch"
    assert not status.capturing
    assert status.pinch_samples == 0

    status = session.update(5.5, sample(pinch=0.2))
    assert status.phase == "pinch"
    assert status.capturing
    assert status.pinch_samples == 1

    status = session.update(6.0, None)
    assert status.finished
    assert status.progress == pytest.approx(1.0)
    assert status.phase_remaining == 0.0
    assert status.pinch_samples == 1


def test_calibration_derives_pinch_threshold():
    capture = CalibrationCapture(
        open_samples=[sample(170, 55, 1.0, pinch=0.60) for _ in range(4)],
        fist_samples=[sample(100, 8, 0.5, pinch=0.30) for _ in range(4)],
        pinch_samples=[sample(150, 40, 0.8, pinch=0.20) for _ in range(4)],
    )
    normalizer, note = capture.build_normalizer(expect_pinch=True)
    assert note is None
    assert normalizer.pinch_threshold == pytest.approx(0.20 + 0.35 * (0.60 - 0.20))


def test_calibration_keeps_threshold_when_pinch_is_not_distinct():
    capture = CalibrationCapture(
        open_samples=[sample(170, 55, 1.0, pinch=0.60) for _ in range(4)],
        fist_samples=[sample(100, 8, 0.5, pinch=0.30) for _ in range(4)],
        pinch_samples=[sample(150, 40, 0.8, pinch=0.58) for _ in range(4)],
    )
    normalizer, note = capture.build_normalizer(expect_pinch=True)
    assert normalizer.pinch_threshold is None
    assert note is not None
    assert "pinch threshold not updated" in note


def test_calibration_round_trip_includes_pinch_threshold(tmp_path):
    normalizer = FeatureNormalizer(
        [100, 8, 0.5, 0.5, 0.5, 0.5],
        [170, 55, 1.0, 1.0, 1.0, 1.0],
        pinch_threshold=0.27,
    )
    path = tmp_path / "calibration.json"
    save_calibration(path, normalizer, {"open": 5, "fist": 6, "pinch": 7})
    loaded = load_calibration(path)
    assert loaded is not None
    assert loaded.pinch_threshold == pytest.approx(0.27)
    assert json.loads(path.read_text(encoding="utf-8"))["samples"]["pinch"] == 7
