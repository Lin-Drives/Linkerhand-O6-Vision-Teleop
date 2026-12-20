"""End-to-end smoke tests through the real MediaPipe + simulator pipeline."""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest

from gesture_hand.app import Demo, apply_overrides, build_parser, main
from gesture_hand.calibration import CalibrationSession, CalibrationStatus
from gesture_hand.config import load_config
from gesture_hand.features import FeatureNormalizer, RawFeatures, load_calibration
from gesture_hand.gestures import GestureEngine

ROOT = Path(__file__).resolve().parents[1]
VICTORY = ROOT / ".artifacts" / "samples" / "victory.jpg"
OPEN_PALM = ROOT / ".artifacts" / "samples" / "rps_paper_119.jpg"


@pytest.mark.skipif(not VICTORY.exists(), reason="sample image is not available")
def test_image_demo_runs_headless_and_writes_snapshot(tmp_path):
    snapshot = tmp_path / "dashboard.png"
    code = main(
        [
            "--sim",
            "--image",
            str(VICTORY),
            "--any-hand",
            "--no-calibration",
            "--no-display",
            # No --max-frames: a headless still image defaults to one frame.
            "--snapshot",
            str(snapshot),
        ]
    )
    assert code == 0
    assert snapshot.exists()
    image = cv2.imread(str(snapshot))
    assert image is not None
    assert image.shape == (720, 1280, 3)


@pytest.mark.skipif(not OPEN_PALM.exists(), reason="sample image is not available")
def test_preset_mode_triggers_from_held_open_palm(capsys):
    code = main(
        [
            "--sim",
            "--image",
            str(OPEN_PALM),
            "--any-hand",
            "--no-calibration",
            "--no-display",
            "--start-mode",
            "preset",
            "--max-frames",
            "30",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "preset -> open" in captured.out


def test_headless_camera_requires_a_frame_limit():
    with pytest.raises(SystemExit) as info:
        main(["--no-display"])
    assert info.value.code == 2


def make_unopened_demo():
    parser = build_parser()
    args = parser.parse_args(
        ["--sim", "--image", str(VICTORY), "--no-display", "--no-calibration"]
    )
    config = load_config()
    apply_overrides(config, args)
    demo = Demo(config, args)
    demo.engine = GestureEngine(config.gestures)
    return demo


def calibration_status(open_samples=4, fist_samples=4):
    return CalibrationStatus(
        phase="done",
        instruction="Calibration captured",
        capturing=False,
        phase_remaining=0.0,
        total_remaining=0.0,
        finished=True,
        open_samples=open_samples,
        fist_samples=fist_samples,
        progress=1.0,
    )


def test_finish_calibration_applies_and_saves(tmp_path):
    demo = make_unopened_demo()
    demo.normalizer = FeatureNormalizer.from_defaults()
    demo.calibration_path = tmp_path / "calibration.json"
    demo._calibration = CalibrationSession(start_time=0.0)
    open_hand = RawFeatures(170.0, 55.0, 1.0, 1.0, 1.0, 1.0, 0.5)
    fist = RawFeatures(100.0, 8.0, 0.0, 0.0, 0.0, 0.0, 0.2)
    demo._calibration.captured.open_samples = [open_hand] * 4
    demo._calibration.captured.fist_samples = [fist] * 4

    demo._finish_calibration(calibration_status(), now=10.0)

    assert demo._calibration is None
    assert demo.calibration_source == "personal calibration"
    assert "Calibration applied" in demo.state.message
    assert demo.state.event_text == "CALIBRATED"
    saved = demo.calibration_path
    assert saved.exists()
    loaded = load_calibration(saved)
    assert loaded is not None
    assert loaded.low[0] == pytest.approx(100.0)
    assert loaded.high[0] == pytest.approx(170.0)


def test_finish_calibration_keeps_old_ranges_on_failure(tmp_path):
    demo = make_unopened_demo()
    demo.normalizer = FeatureNormalizer.from_defaults()
    demo.calibration_path = tmp_path / "calibration.json"
    demo._calibration = CalibrationSession(start_time=0.0)
    static_hand = RawFeatures(150.0, 30.0, 0.8, 0.8, 0.8, 0.8, 0.5)
    demo._calibration.captured.open_samples = [static_hand] * 4
    demo._calibration.captured.fist_samples = [static_hand] * 4

    demo._finish_calibration(calibration_status(), now=10.0)

    assert demo.calibration_source == "default ranges"
    assert "Calibration failed" in demo.state.message
    assert not demo.calibration_path.exists()


def test_calibration_start_and_cancel_state_transition():
    demo = make_unopened_demo()
    demo._armed = True

    demo._start_calibration(now=5.0)
    assert demo._calibration is not None
    assert not demo._armed
    assert demo.state.event_text == "CALIBRATING"

    demo._start_calibration(now=6.0)
    assert demo._calibration is None
    assert demo.state.calibration is None
    assert demo.state.event_text == "CALIBRATION CANCELLED"


def test_calibration_wizard_can_be_disabled():
    demo = make_unopened_demo()
    demo.config.runtime.enable_calibration = False
    demo._start_calibration(now=1.0)
    assert demo._calibration is None
    assert "disabled" in demo.state.message
