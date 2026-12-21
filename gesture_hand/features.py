"""Turn MediaPipe hand landmarks into six physical control signals.

The O6 has six active joints:

    thumb flexion, thumb abduction, index, middle, ring, little

We intentionally use the *image-plane* landmarks.  For the exhibition setup the
hand is held up in front of the laptop, and the image-plane measurements are
the most stable and, more importantly, visibly correspond to what the user is
doing.  In the canonical control space every signal means:

    0 = flexed / tucked   1 = extended / spread

The six raw signals are:

* four finger extension ratios: chord(mcp -> tip) divided by the summed phalanx
  lengths.  A straight finger is near 1.0, a closed finger is much smaller.
* thumb extension in degrees: 180 - (flexion at MCP + flexion at IP).  A straight
  thumb is near 160, a folded thumb is near 50.
* thumb abduction in degrees: the angle of the thumb's first phalanx away from
  the palm's distal axis.

The thumb-index tip distance divided by palm length is carried alongside for
the OK gesture.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .hand.base import JOINT_NAMES


class CalibrationError(ValueError):
    """A calibration capture did not contain enough usable motion."""


THUMB_CHAIN = (1, 2, 3, 4)
FINGER_CHAINS = {
    "index": (5, 6, 7, 8),
    "middle": (9, 10, 11, 12),
    "ring": (13, 14, 15, 16),
    "pinky": (17, 18, 19, 20),
}

# Raw feature ranges in JOINT_NAMES order.  Higher always means "more
# extended" so that every signal uses the same normalisation direction.
DEFAULT_LOW = np.array([100.0, 8.0, 0.52, 0.52, 0.52, 0.52], dtype=float)
DEFAULT_HIGH = np.array([170.0, 55.0, 0.98, 0.98, 0.98, 0.98], dtype=float)
MIN_CALIBRATION_SPAN = np.array([15.0, 5.0, 0.08, 0.08, 0.08, 0.08], dtype=float)
# The OK threshold is placed this fraction of the way from the captured pinch
# distance toward the captured open-hand distance, leaving margin on both
# sides.  A pinch/open separation below MIN_PINCH_SEPARATION is not trusted.
PINCH_THRESHOLD_FRACTION = 0.35
MIN_PINCH_SEPARATION = 0.08
UNITS = ("degrees", "degrees", "ratio", "ratio", "ratio", "ratio")


@dataclass(frozen=True)
class RawFeatures:
    thumb_extension_deg: float
    thumb_abd_deg: float
    index: float
    middle: float
    ring: float
    pinky: float
    pinch_ratio: float

    def signals(self) -> np.ndarray:
        return np.array(
            [
                self.thumb_extension_deg,
                self.thumb_abd_deg,
                self.index,
                self.middle,
                self.ring,
                self.pinky,
            ],
            dtype=float,
        )


@dataclass(frozen=True)
class NormalizedPose:
    """Six signals in 0..1 (0 = flexed/tucked, 1 = extended/abducted)."""

    extension: np.ndarray
    pinch_ratio: float

    def as_list(self) -> List[float]:
        return [float(v) for v in self.extension]

    def at(self, joint: str) -> float:
        return float(self.extension[JOINT_NAMES.index(joint)])


def _xy(points: np.ndarray) -> np.ndarray:
    array = np.asarray(points, dtype=float)
    if array.ndim != 2 or array.shape[0] != 21 or array.shape[1] < 2:
        raise ValueError(f"expected 21x2 or 21x3 landmarks, got {array.shape}")
    return array[:, :2]


def _norm(vector: np.ndarray) -> float:
    return float(np.linalg.norm(vector))


def _unit(vector: np.ndarray) -> np.ndarray:
    length = _norm(vector)
    if length < 1e-9:
        return np.zeros(2, dtype=float)
    return vector / length


def _angle_degrees(first: np.ndarray, second: np.ndarray) -> float:
    a = _unit(first)
    b = _unit(second)
    if _norm(a) < 0.5 or _norm(b) < 0.5:
        return 180.0
    return math.degrees(math.acos(float(np.clip(np.dot(a, b), -1.0, 1.0))))


def chord_ratio(points: np.ndarray, chain: Sequence[int]) -> float:
    """Straightness of a finger chain in the image plane."""

    points = _xy(points)
    start = points[chain[0]]
    end = points[chain[-1]]
    chord = _norm(end - start)
    path = 0.0
    for a, b in zip(chain, chain[1:]):
        path += _norm(points[b] - points[a])
    if path < 1e-9:
        return 0.0
    return float(chord / path)


def thumb_extension_degrees(points: np.ndarray) -> float:
    """How straight the thumb is, in degrees.

    Two interphalangeal joints are measured.  Fully straight gives values
    around 150-170; a thumb folded across the palm gives values around 50-80.
    """

    points = _xy(points)
    cmc, mcp, ip, tip = (points[i] for i in THUMB_CHAIN)
    angle_mcp = _angle_degrees(cmc - mcp, ip - mcp)
    angle_ip = _angle_degrees(mcp - ip, tip - ip)
    return float(angle_mcp + angle_ip - 180.0)


def thumb_abduction_degrees(points: np.ndarray) -> float:
    """Angle of the thumb's first phalanx away from the palm's distal axis."""

    points = _xy(points)
    wrist = points[0]
    thumb_cmc = points[1]
    thumb_mcp = points[2]
    index_mcp = points[5]
    middle_mcp = points[9]
    pinky_mcp = points[17]

    distal = middle_mcp - wrist
    radial = index_mcp - pinky_mcp
    if _norm(radial) < 1e-9:
        return 0.0
    # In 2D the palm plane is the image plane; no projection is needed.
    thumb = thumb_mcp - thumb_cmc
    cosine = float(np.clip(np.dot(_unit(thumb), _unit(distal)), -1.0, 1.0))
    return math.degrees(math.acos(cosine))


def extract_raw_features(image_landmarks: np.ndarray) -> RawFeatures:
    """Compute raw features from 21 image landmarks (normalised or pixels).

    Pass pixel coordinates for best results.  The function accepts 21x2 or
    21x3 arrays and ignores z.
    """

    points = _xy(image_landmarks)
    palm_length = _norm(points[9] - points[0])
    pinch = _norm(points[4] - points[8]) / max(palm_length, 1e-9)
    ratios = {
        name: chord_ratio(points, chain) for name, chain in FINGER_CHAINS.items()
    }
    return RawFeatures(
        thumb_extension_deg=thumb_extension_degrees(points),
        thumb_abd_deg=thumb_abduction_degrees(points),
        index=ratios["index"],
        middle=ratios["middle"],
        ring=ratios["ring"],
        pinky=ratios["pinky"],
        pinch_ratio=float(pinch),
    )


class FeatureNormalizer:
    """Maps raw per-hand signal ranges to the common 0..1 command space."""

    def __init__(
        self,
        low: Sequence[float],
        high: Sequence[float],
        pinch_threshold: Optional[float] = None,
    ) -> None:
        self.low = np.asarray(low, dtype=float)
        self.high = np.asarray(high, dtype=float)
        if self.low.shape != (6,) or self.high.shape != (6,):
            raise ValueError("low/high must contain exactly six values")
        if not np.all(np.isfinite(self.low)) or not np.all(np.isfinite(self.high)):
            raise ValueError("calibration values must be finite")
        if not np.all(self.high > self.low):
            raise ValueError("each calibration high value must exceed its low value")
        if pinch_threshold is not None:
            value = float(pinch_threshold)
            if not np.isfinite(value) or not 0.0 < value <= 1.0:
                raise ValueError("pinch_threshold must be in (0, 1]")
            pinch_threshold = value
        self.pinch_threshold = pinch_threshold

    @classmethod
    def from_defaults(cls) -> "FeatureNormalizer":
        return cls(DEFAULT_LOW, DEFAULT_HIGH)

    @classmethod
    def from_ranges(
        cls,
        ranges: Sequence[Sequence[float]],
        pinch_threshold: Optional[float] = None,
    ) -> "FeatureNormalizer":
        if len(ranges) != 6:
            raise ValueError("expected six [low, high] ranges")
        low = [float(pair[0]) for pair in ranges]
        high = [float(pair[1]) for pair in ranges]
        return cls(low, high, pinch_threshold=pinch_threshold)

    def normalize(self, raw: RawFeatures) -> NormalizedPose:
        values = (raw.signals() - self.low) / (self.high - self.low)
        values = np.clip(values, 0.0, 1.0)
        return NormalizedPose(extension=values, pinch_ratio=float(raw.pinch_ratio))

    def as_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "format": 1,
            "joints": list(JOINT_NAMES),
            "units": list(UNITS),
            "low": [float(v) for v in self.low],
            "high": [float(v) for v in self.high],
        }
        if self.pinch_threshold is not None:
            payload["pinch_threshold"] = float(self.pinch_threshold)
        return payload


@dataclass
class CalibrationCapture:
    """Accumulates open/fist/OK-pinch feature samples during the wizard."""

    open_samples: List[RawFeatures]
    fist_samples: List[RawFeatures]
    pinch_samples: List[RawFeatures] = field(default_factory=list)

    @classmethod
    def empty(cls) -> "CalibrationCapture":
        return cls(open_samples=[], fist_samples=[], pinch_samples=[])

    @staticmethod
    def _median_features(samples: Iterable[RawFeatures]) -> np.ndarray:
        matrix = np.vstack([sample.signals() for sample in samples])
        return np.median(matrix, axis=0)

    def build_normalizer(
        self,
        fallback: Optional[FeatureNormalizer] = None,
        expect_pinch: bool = False,
    ) -> Tuple[FeatureNormalizer, Optional[str]]:
        """Return a normalizer from the capture.

        If one joint did not show enough motion (for example the thumb was
        occluded during the open capture), only that joint falls back to its
        default range.  The returned message names the affected joint(s).

        When an OK-pinch phase was captured, the user's pinch threshold is
        derived from the median pinch distance of the OK pose and the median
        thumb-index distance of the OPEN pose.  An unreliable pinch capture
        leaves the threshold unset (the caller keeps its current value) and
        appends a note.
        """

        if len(self.open_samples) < 3 or len(self.fist_samples) < 3:
            raise CalibrationError(
                "not enough samples: keep a visible hand in frame for both phases "
                f"(open={len(self.open_samples)}, fist={len(self.fist_samples)})"
            )

        low = self._median_features(self.fist_samples)
        high = self._median_features(self.open_samples)
        default = fallback or FeatureNormalizer.from_defaults()
        fallback_names: List[str] = []
        for index, name in enumerate(JOINT_NAMES):
            span = high[index] - low[index]
            if span < MIN_CALIBRATION_SPAN[index]:
                low[index] = default.low[index]
                high[index] = default.high[index]
                fallback_names.append(name)

        if len(fallback_names) == len(JOINT_NAMES):
            raise CalibrationError(
                "none of the six joints moved between the OPEN and FIST "
                "captures; check that the hand stays visible and try again"
            )

        notes: List[str] = []
        if fallback_names:
            notes.append(
                "not enough motion was captured for "
                + ", ".join(fallback_names)
                + "; those joints use default ranges"
            )

        pinch_threshold: Optional[float] = None
        if len(self.pinch_samples) >= 3:
            open_pinch = float(
                np.median([sample.pinch_ratio for sample in self.open_samples])
            )
            pinched = float(
                np.median([sample.pinch_ratio for sample in self.pinch_samples])
            )
            if open_pinch - pinched >= MIN_PINCH_SEPARATION:
                candidate = pinched + PINCH_THRESHOLD_FRACTION * (open_pinch - pinched)
                if 0.0 < candidate <= 1.0:
                    pinch_threshold = candidate
                else:
                    notes.append(
                        "pinch threshold not updated: captured distances were out of range"
                    )
            elif expect_pinch:
                notes.append(
                    "pinch threshold not updated: the OK pinch was not distinct from OPEN"
                )
        elif expect_pinch:
            notes.append(
                "pinch threshold not updated: no clear OK pinch was captured"
            )

        note = "; ".join(notes) or None
        return (
            FeatureNormalizer(
                low=low,
                high=high,
                pinch_threshold=pinch_threshold,
            ),
            note,
        )


def save_calibration(
    path: str | Path,
    normalizer: FeatureNormalizer,
    sample_counts: Optional[Dict[str, int]] = None,
) -> None:
    payload = normalizer.as_dict()
    payload["captured_at"] = datetime.now(timezone.utc).isoformat()
    if sample_counts:
        payload["samples"] = dict(sample_counts)
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def load_calibration(path: str | Path) -> Optional[FeatureNormalizer]:
    source = Path(path)
    if not source.exists():
        return None
    with source.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or "low" not in payload or "high" not in payload:
        raise CalibrationError(f"malformed calibration file: {source}")
    return FeatureNormalizer(
        payload["low"],
        payload["high"],
        pinch_threshold=payload.get("pinch_threshold"),
    )


def default_feature_ranges() -> Tuple[np.ndarray, np.ndarray]:
    return DEFAULT_LOW.copy(), DEFAULT_HIGH.copy()
