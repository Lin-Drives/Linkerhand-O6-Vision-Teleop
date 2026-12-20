"""Dashboard rendering with and without a camera frame."""

from __future__ import annotations

import numpy as np

from gesture_hand.calibration import CalibrationStatus
from gesture_hand.ui import CANVAS_HEIGHT, CANVAS_WIDTH, UIState, render


def populated_state(**overrides):
    state = UIState(
        mode="follow",
        armed=True,
        driver_label="SIMULATOR",
        source_label="victory.jpg",
        fps=29.8,
        hand_detected=True,
        hand_label="Right",
        hand_score=0.98,
        gesture="victory",
        joint_values=[0.8, 0.3, 1.0, 1.0, 0.2, 0.1],
        joint_raw=[204, 77, 255, 255, 51, 26],
        calibration_source="default ranges",
        hold_label="Hold VICTORY to switch mode",
        hold_progress=0.6,
        event_text="MODE -> PRESET",
        message="Show your right hand in the camera",
    )
    for key, value in overrides.items():
        setattr(state, key, value)
    return state


def test_render_camera_frame():
    frame = np.full((540, 960, 3), 90, dtype=np.uint8)
    canvas = render(frame, populated_state())
    assert canvas.shape == (CANVAS_HEIGHT, CANVAS_WIDTH, 3)
    assert canvas.dtype == np.uint8
    # The left camera area should not be uniformly the panel background.
    assert not np.all(canvas[100:400, 100:800] == canvas[600, 1000])


def test_render_without_frame_and_without_fps():
    state = populated_state(
        armed=False,
        hand_detected=False,
        hand_label="",
        hand_score=0.0,
        gesture=None,
        show_fps=False,
        hold_label=None,
        hold_progress=0.0,
        event_text="",
        message="",
    )
    canvas = render(None, state)
    assert canvas.shape == (CANVAS_HEIGHT, CANVAS_WIDTH, 3)


def test_render_calibration_overlay():
    status = CalibrationStatus(
        phase="open",
        instruction="Hold your hand OPEN and still",
        capturing=True,
        phase_remaining=1.2,
        total_remaining=4.0,
        finished=False,
        open_samples=12,
        fist_samples=0,
        progress=0.35,
    )
    state = populated_state(
        armed=False,
        hand_detected=False,
        gesture=None,
        calibration=status,
        paused_for_calibration=True,
        hold_label=None,
        hold_progress=0.0,
    )
    canvas = render(None, state)
    assert canvas.shape == (CANVAS_HEIGHT, CANVAS_WIDTH, 3)
