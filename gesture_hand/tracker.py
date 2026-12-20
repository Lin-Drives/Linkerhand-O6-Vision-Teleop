"""MediaPipe hand-landmark tracking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

import mediapipe as mp
import numpy as np

from .config import TrackerConfig


@dataclass(frozen=True)
class HandObservation:
    label: str  # "Left" or "Right"
    score: float
    image_landmarks: np.ndarray  # 21x3, normalised image coordinates
    world_landmarks: Optional[np.ndarray] = None  # 21x3, metres


class HandTracker:
    """Thin wrapper around MediaPipe's hand landmarker.

    Pass a horizontally mirrored frame for a laptop selfie view; MediaPipe's
    handedness is defined for that mirrored input, so the user's right hand is
    then labelled "Right".
    """

    def __init__(self, config: TrackerConfig, static_image_mode: bool = False) -> None:
        self.config = config
        self._hands = mp.solutions.hands.Hands(
            static_image_mode=bool(static_image_mode),
            max_num_hands=int(config.max_num_hands),
            model_complexity=int(config.model_complexity),
            min_detection_confidence=float(config.min_detection_confidence),
            min_tracking_confidence=float(config.min_tracking_confidence),
        )

    def process(self, rgb_frame: np.ndarray) -> List[HandObservation]:
        if rgb_frame is None or rgb_frame.size == 0:
            return []
        result = self._hands.process(rgb_frame)
        if not result.multi_hand_landmarks:
            return []

        observations: List[HandObservation] = []
        classifications = result.multi_handedness or []
        worlds = result.multi_hand_world_landmarks or []
        for index, landmarks in enumerate(result.multi_hand_landmarks):
            label = "Unknown"
            score = 0.0
            if index < len(classifications):
                classification = classifications[index].classification[0]
                label = classification.label
                score = float(classification.score)
            image_points = np.asarray(
                [[p.x, p.y, p.z] for p in landmarks.landmark], dtype=float
            )
            world_points = None
            if index < len(worlds):
                world_points = np.asarray(
                    [[p.x, p.y, p.z] for p in worlds[index].landmark], dtype=float
                )
            observations.append(
                HandObservation(
                    label=label,
                    score=score,
                    image_landmarks=image_points,
                    world_landmarks=world_points,
                )
            )
        observations.sort(key=lambda item: item.score, reverse=True)
        return observations

    def close(self) -> None:
        self._hands.close()


def select_hand(
    observations: Sequence[HandObservation], preference: str
) -> Optional[HandObservation]:
    """Pick the hand the demo should react to.

    ``preference`` is "right", "left" or "any".  If the requested side is not
    visible, no hand is selected: silently switching to the other hand would
    make the robot mimic a left hand with right-hand joint signs.
    """

    if not observations:
        return None
    preference = preference.lower()
    if preference == "any":
        return observations[0]
    wanted = "Right" if preference == "right" else "Left" if preference == "left" else None
    if wanted is None:
        return observations[0]
    for observation in observations:
        if observation.label == wanted:
            return observation
    return None


def hand_connections() -> Iterable[tuple]:
    return mp.solutions.hands.HAND_CONNECTIONS


def draw_landmarks(
    frame: np.ndarray,
    observation: HandObservation,
    color: tuple = (80, 230, 170),
    thickness: int = 2,
) -> None:
    """Draw a hand skeleton on a BGR frame in place."""

    height, width = frame.shape[:2]
    points = []
    for x, y, _ in observation.image_landmarks:
        points.append((int(round(float(x) * width)), int(round(float(y) * height))))
    for start, end in hand_connections():
        cv2_line(frame, points[start], points[end], color, thickness, crop=True)
    for x, y in points:
        cv2_circle(frame, (x, y), 4, color, -1)
        cv2_circle(frame, (x, y), 5, (20, 30, 40), 1)


# The drawing helpers are defined below the module-level import so this file can
# be imported by tests without needing a GUI.  Keeping cv2 imports local avoids
# a second copy of the connection list.
def cv2_line(frame, p1, p2, color, thickness, crop=True) -> None:  # pragma: no cover
    import cv2

    height, width = frame.shape[:2]
    x1, y1 = p1
    x2, y2 = p2
    if crop:
        x1 = max(0, min(width - 1, x1))
        y1 = max(0, min(height - 1, y1))
        x2 = max(0, min(width - 1, x2))
        y2 = max(0, min(height - 1, y2))
    cv2.line(frame, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)


def cv2_circle(frame, center, radius, color, thickness=1) -> None:  # pragma: no cover
    import cv2

    cv2.circle(frame, center, radius, color, thickness, cv2.LINE_AA)
