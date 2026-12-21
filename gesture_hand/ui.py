"""OpenCV dashboard for the live teleoperation demo."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from .calibration import CalibrationStatus

# Layout: 16:9 canvas, camera on the left, status strip below it, controls on
# the right.  Keeping a fixed canvas makes the text crisp and avoids layout
# jitter when the input resolution changes.
CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 720
CAMERA_WIDTH = 960
CAMERA_HEIGHT = 540
PANEL_X = CAMERA_WIDTH
PANEL_WIDTH = CANVAS_WIDTH - CAMERA_WIDTH
STRIP_Y = CAMERA_HEIGHT
STRIP_HEIGHT = CANVAS_HEIGHT - CAMERA_HEIGHT

# BGR colours.
BG = (26, 22, 20)
PANEL = (42, 35, 30)
CARD = (55, 46, 39)
TEXT = (242, 240, 234)
MUTED = (168, 160, 150)
GREEN = (178, 240, 84)
GREEN_DARK = (16, 38, 28)
AMBER = (86, 184, 255)
AMBER_DARK = (38, 28, 12)
CYAN = (242, 204, 86)
RED = (99, 99, 255)
DIM = (96, 92, 86)
WHITE = (255, 255, 255)

FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_BOLD = cv2.FONT_HERSHEY_DUPLEX


@dataclass
class UIState:
    mode: str = "follow"
    armed: bool = False
    driver_label: str = "SIMULATOR"
    source_label: str = "camera 0"
    fps: float = 0.0
    hand_detected: bool = False
    hand_label: str = ""
    hand_score: float = 0.0
    gesture: Optional[str] = None
    # Six normalised values in the order thumb flex, thumb swing, index,
    # middle, ring, pinky.  These are the values currently being filtered for
    # output, i.e. what the hand is (about to be) commanded to do.
    joint_values: List[float] = field(default_factory=lambda: [0.0] * 6)
    joint_raw: List[int] = field(default_factory=lambda: [0] * 6)
    calibration: Optional[CalibrationStatus] = None
    calibration_source: str = "default ranges"
    hold_label: Optional[str] = None
    hold_progress: float = 0.0
    event_text: str = ""
    message: str = ""
    paused_for_calibration: bool = False
    show_fps: bool = True

    def __post_init__(self) -> None:
        self.joint_values = [float(v) for v in self.joint_values[:6]]
        self.joint_raw = [int(v) for v in self.joint_raw[:6]]
        if len(self.joint_values) != 6:
            self.joint_values = [0.0] * 6
        if len(self.joint_raw) != 6:
            self.joint_raw = [0] * 6


def _text(
    image: np.ndarray,
    text: str,
    origin: Tuple[int, int],
    scale: float = 0.5,
    color: tuple = TEXT,
    thickness: int = 1,
    font: int = FONT,
    shadow: bool = False,
) -> None:
    if shadow:
        cv2.putText(
            image,
            text,
            (origin[0] + 2, origin[1] + 2),
            font,
            scale,
            (0, 0, 0),
            thickness + 1,
            cv2.LINE_AA,
        )
    cv2.putText(
        image,
        text,
        origin,
        font,
        scale,
        color,
        thickness,
        cv2.LINE_AA,
    )


def _shorten(text: str, limit: int) -> str:
    """Keep dashboard text inside fixed-width slots using ASCII only."""

    if len(text) <= limit:
        return text
    if limit <= 2:
        return text[:limit]
    return text[: limit - 2] + ".."


def _panel_rect(image: np.ndarray, x1: int, y1: int, x2: int, y2: int, color: tuple) -> None:
    cv2.rectangle(image, (x1, y1), (x2, y2), color, -1)


def _outline_rect(
    image: np.ndarray, x1: int, y1: int, x2: int, y2: int, color: tuple, thickness: int = 1
) -> None:
    cv2.rectangle(image, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)


def _semi_transparent_rect(
    image: np.ndarray, x1: int, y1: int, x2: int, y2: int, color: tuple, alpha: float
) -> None:
    overlay = image.copy()
    cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
    cv2.addWeighted(overlay, alpha, image, 1.0 - alpha, 0.0, image)


def _letterbox(frame: np.ndarray, width: int, height: int, background: tuple = (0, 0, 0)) -> np.ndarray:
    canvas = np.full((height, width, 3), background, dtype=np.uint8)
    if frame is None or frame.size == 0:
        return canvas
    h, w = frame.shape[:2]
    if h <= 0 or w <= 0:
        return canvas
    scale = min(width / float(w), height / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    resized = cv2.resize(frame, (new_w, new_h), interpolation=interpolation)
    x0 = (width - new_w) // 2
    y0 = (height - new_h) // 2
    canvas[y0 : y0 + new_h, x0 : x0 + new_w] = resized
    return canvas


def _draw_header(canvas: np.ndarray) -> None:
    _text(canvas, "LINKER HAND", (PANEL_X + 18, 36), 0.44, MUTED, 1, FONT_BOLD)
    _text(canvas, "O6  /  RIGHT", (PANEL_X + 18, 76), 0.76, TEXT, 2, FONT_BOLD)
    _outline_rect(canvas, PANEL_X + 18, 92, CANVAS_WIDTH - 18, 92, CARD, 1)


def _draw_mode(canvas: np.ndarray, state: UIState) -> None:
    x1, y1, x2, y2 = PANEL_X + 18, 108, CANVAS_WIDTH - 18, 148
    mode_color = GREEN if state.mode == "follow" else AMBER
    mode_bg = GREEN_DARK if state.mode == "follow" else AMBER_DARK
    _panel_rect(canvas, x1, y1, x2, y2, mode_bg)
    _outline_rect(canvas, x1, y1, x2, y2, mode_color, 1)
    _text(
        canvas,
        "MODE  " + state.mode.upper(),
        (x1 + 12, y1 + 27),
        0.54,
        mode_color,
        2,
        FONT_BOLD,
    )

    if state.calibration is not None:
        status_text, status_color = "CALIBRATING", AMBER
    elif state.armed:
        status_text, status_color = "ARMED", GREEN
    else:
        status_text, status_color = "PREVIEW", MUTED
    dot_x = x2 - 14 - int(len(status_text) * 9.4)
    _text(canvas, status_text, (x1 + 12, y2 + 27), 0.44, status_color, 1, FONT_BOLD)
    cv2.circle(canvas, (x2 - 14, y2 + 21), 4, status_color, -1, cv2.LINE_AA)


def _draw_hand_status(canvas: np.ndarray, state: UIState) -> None:
    y = 204
    label = state.hand_label.upper() if state.hand_label else "NONE"
    if state.hand_detected:
        hand_text = f"HAND  {label}  {state.hand_score:.2f}"
        hand_color = GREEN
    else:
        hand_text = "HAND  -"
        hand_color = MUTED
    _text(canvas, "CONTROLLING", (PANEL_X + 18, y), 0.36, MUTED)
    _text(canvas, hand_text, (PANEL_X + 18, y + 28), 0.48, hand_color, 1, FONT_BOLD)

    _text(canvas, "GESTURE", (PANEL_X + 18, y + 64), 0.36, MUTED)
    gesture_color = CYAN if state.gesture else DIM
    _text(
        canvas,
        (state.gesture or "-").replace("_", " ").upper(),
        (PANEL_X + 18, y + 94),
        0.56,
        gesture_color,
        2,
        FONT_BOLD,
    )


def _draw_joint_bars(canvas: np.ndarray, state: UIState) -> None:
    names = ("THUMB FLEX", "THUMB SWING", "INDEX", "MIDDLE", "RING", "PINKY")
    colours = (AMBER, AMBER, GREEN, GREEN, GREEN, GREEN)
    y = 324
    left = PANEL_X + 18
    right = CANVAS_WIDTH - 18
    _text(canvas, "JOINT OUTPUT  0 - 255", (left, y), 0.36, MUTED)
    y += 18
    for index, (name, colour) in enumerate(zip(names, colours)):
        value = max(0.0, min(1.0, float(state.joint_values[index])))
        raw = state.joint_raw[index]
        row = y + index * 49
        _text(canvas, name, (left, row + 15), 0.42, TEXT)
        raw_text = f"{raw:3d}"
        (text_width, _), _ = cv2.getTextSize(raw_text, FONT, 0.42, 1)
        _text(canvas, raw_text, (right - text_width, row + 15), 0.42, TEXT)
        bar_x1, bar_x2 = left, right
        bar_y1, bar_y2 = row + 24, row + 31
        _panel_rect(canvas, bar_x1, bar_y1, bar_x2, bar_y2, CARD)
        fill_x2 = bar_x1 + max(0, int(round((bar_x2 - bar_x1) * value)))
        if fill_x2 > bar_x1:
            _panel_rect(canvas, bar_x1, bar_y1, fill_x2, bar_y2, colour)
        _outline_rect(canvas, bar_x1, bar_y1, bar_x2, bar_y2, (70, 62, 54), 1)


def _draw_footer(canvas: np.ndarray, state: UIState) -> None:
    y = 638
    left = PANEL_X + 18
    _text(canvas, "DRIVER", (left, y), 0.36, MUTED)
    driver_colour = GREEN if "SIM" not in state.driver_label.upper() else CYAN
    _text(
        canvas,
        _shorten(state.driver_label, 26),
        (left, y + 22),
        0.44,
        driver_colour,
        1,
        FONT_BOLD,
    )
    source_line = f"source {_shorten(state.source_label, 26)}"
    if state.show_fps:
        source_line += f"  |  {state.fps:4.1f} fps"
    _text(canvas, source_line, (left, y + 48), 0.36, MUTED)
    _text(
        canvas,
        f"calibration: {_shorten(state.calibration_source, 24)}",
        (left, y + 72),
        0.36,
        MUTED,
    )
    _outline_rect(canvas, left, 704, CANVAS_WIDTH - 18, 704, CARD, 1)


def _draw_camera_overlay(canvas: np.ndarray, state: UIState) -> None:
    # A subtle dark band at the top keeps the source/FPS labels readable.
    _semi_transparent_rect(canvas, 0, 0, CAMERA_WIDTH, 42, (15, 13, 12), 0.68)
    _text(
        canvas,
        _shorten(state.source_label.upper(), 48),
        (18, 27),
        0.44,
        TEXT,
        1,
        FONT_BOLD,
    )
    if state.calibration is None:
        status = "LIVE" if state.armed else "PREVIEW"
        status_colour = GREEN if state.armed else AMBER
    else:
        status = "CALIBRATING"
        status_colour = AMBER
    _text(canvas, status, (CAMERA_WIDTH - 190, 27), 0.46, status_colour, 2, FONT_BOLD)

    # Gesture label at the bottom-left of the camera image.
    if state.gesture:
        label = state.gesture.replace("_", " ").upper()
        _semi_transparent_rect(canvas, 16, CAMERA_HEIGHT - 74, 16 + 22 * len(label) + 36, CAMERA_HEIGHT - 26, (15, 13, 12), 0.72)
        _text(canvas, label, (30, CAMERA_HEIGHT - 40), 0.58, CYAN, 2, FONT_BOLD)
    elif state.hand_detected:
        _text(canvas, "NO GESTURE", (20, CAMERA_HEIGHT - 32), 0.46, MUTED, 1, FONT_BOLD, shadow=False)

    if state.message:
        (message_width, _), _ = cv2.getTextSize(state.message, FONT, 0.44, 1)
        message_right = min(CAMERA_WIDTH - 16, 28 + message_width + 16)
        _semi_transparent_rect(
            canvas,
            16,
            CAMERA_HEIGHT - 124,
            max(260, message_right),
            CAMERA_HEIGHT - 86,
            (15, 13, 12),
            0.7,
        )
        _text(canvas, state.message, (28, CAMERA_HEIGHT - 99), 0.44, AMBER, 1)


def _draw_strip(canvas: np.ndarray, state: UIState) -> None:
    # Background for the lower-left strip.
    _panel_rect(canvas, 0, STRIP_Y, CAMERA_WIDTH, CANVAS_HEIGHT, (22, 19, 17))
    _outline_rect(canvas, 0, STRIP_Y, CAMERA_WIDTH, STRIP_Y, CARD, 1)
    left = 22
    top = STRIP_Y + 30

    if state.calibration is not None:
        calibration = state.calibration
        _text(canvas, f"CALIBRATION  {calibration.phase.upper()}", (left, top), 0.46, AMBER, 1, FONT_BOLD)
        _text(canvas, calibration.instruction, (left, top + 38), 0.68, TEXT, 2, FONT_BOLD)
        progress = max(0.0, min(1.0, float(calibration.progress)))
        bar_x1, bar_x2 = left, CAMERA_WIDTH - 22
        bar_y = STRIP_Y + 104
        _panel_rect(canvas, bar_x1, bar_y, bar_x2, bar_y + 10, CARD)
        _panel_rect(canvas, bar_x1, bar_y, bar_x1 + int((bar_x2 - bar_x1) * progress), bar_y + 10, AMBER)
        countdown = (
            f"{calibration.phase_remaining:3.1f}s   samples "
            f"open={calibration.open_samples} fist={calibration.fist_samples} "
            f"pinch={calibration.pinch_samples}"
        )
        _text(canvas, countdown, (left, STRIP_Y + 140), 0.4, MUTED)
        _text(canvas, "C cancels", (CAMERA_WIDTH - 110, STRIP_Y + 140), 0.4, MUTED)
        return

    if not state.armed:
        _text(canvas, "PREVIEW", (left, top), 0.46, AMBER, 1, FONT_BOLD)
        _text(canvas, "press SPACE to arm the hand", (left, top + 38), 0.66, TEXT, 2, FONT_BOLD)
    else:
        mode_line = "FOLLOW  |  hand pose drives all 6 joints" if state.mode == "follow" else "PRESET  |  gestures trigger saved poses"
        _text(canvas, mode_line, (left, top + 16), 0.58, TEXT, 1, FONT_BOLD)
        if state.gesture:
            detail = f"Recognised: {state.gesture.replace('_', ' ').upper()}"
            _text(canvas, detail, (left, top + 50), 0.42, CYAN)

    # Hold-progress bar (VICTORY -> switch mode, other gestures -> preset).
    if state.hold_label:
        bar_x1, bar_x2 = left, CAMERA_WIDTH - 22
        bar_y = STRIP_Y + 126
        _text(canvas, state.hold_label, (left, bar_y - 8), 0.42, AMBER)
        _panel_rect(canvas, bar_x1, bar_y, bar_x2, bar_y + 9, CARD)
        _panel_rect(
            canvas,
            bar_x1,
            bar_y,
            bar_x1 + int((bar_x2 - bar_x1) * max(0.0, min(1.0, state.hold_progress))),
            bar_y + 9,
            AMBER,
        )
    else:
        _text(
            canvas,
            "FIST / OPEN PALM / POINT / OK trigger presets   |   hold VICTORY to switch mode",
            (left, STRIP_Y + 126),
            0.38,
            MUTED,
        )

    _text(
        canvas,
        "SPACE arm/pause   C calibrate   M mode   ESC quit",
        (left, STRIP_Y + 164),
        0.38,
        MUTED,
    )
    if state.event_text:
        event = state.event_text.upper()
        (event_width, _), _ = cv2.getTextSize(event, FONT_BOLD, 0.36, 1)
        _text(canvas, event, (CAMERA_WIDTH - 22 - event_width, top + 16), 0.36, AMBER, 1, FONT_BOLD)


def render(frame: Optional[np.ndarray], state: UIState) -> np.ndarray:
    """Compose the camera image and the dashboard into one BGR frame."""

    canvas = np.full((CANVAS_HEIGHT, CANVAS_WIDTH, 3), BG, dtype=np.uint8)

    camera = _letterbox(frame if frame is not None else np.zeros((1, 1, 3), np.uint8), CAMERA_WIDTH, CAMERA_HEIGHT)
    canvas[0:CAMERA_HEIGHT, 0:CAMERA_WIDTH] = camera
    _panel_rect(canvas, PANEL_X, 0, CANVAS_WIDTH, CANVAS_HEIGHT, PANEL)
    _outline_rect(canvas, PANEL_X, 0, PANEL_X, CANVAS_HEIGHT, CARD, 2)
    _outline_rect(canvas, 0, STRIP_Y, CAMERA_WIDTH, STRIP_Y, CARD, 1)

    _draw_camera_overlay(canvas, state)
    _draw_strip(canvas, state)
    _draw_header(canvas)
    _draw_mode(canvas, state)
    _draw_hand_status(canvas, state)
    _draw_joint_bars(canvas, state)
    _draw_footer(canvas, state)
    return canvas
