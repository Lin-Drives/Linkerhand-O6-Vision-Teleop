"""Discrete hand-gesture recognition and FOLLOW/PRESET mode switching.

Hybrid control model
--------------------

* FOLLOW mode streams the six continuous joint signals to the hand.
* PRESET mode holds the current pose until a recognised discrete gesture
  triggers one of the configured presets.
* Making a VICTORY sign for ``hold_switch`` seconds toggles between the two
  modes.  The same held sign cannot toggle again until it is released or the
  hand leaves the frame, which avoids the oscillation that a naive "if gesture
  == victory" implementation produces.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from .config import GestureConfig, GestureThresholds
from .features import NormalizedPose

OPEN_PALM = "open_palm"
FIST = "fist"
POINT = "point"
VICTORY = "victory"
OK = "ok"

GESTURES = (OPEN_PALM, FIST, POINT, VICTORY, OK)
MODE_FOLLOW = "follow"
MODE_PRESET = "preset"


@dataclass(frozen=True)
class GestureEvent:
    kind: str  # "mode_switch" or "preset"
    gesture: str
    mode: str
    preset: Optional[str] = None
    previous_mode: Optional[str] = None


def _finger_values(pose: NormalizedPose) -> tuple:
    # The four fingers occupy indices 2..5 in the six-joint signal vector.
    return tuple(float(v) for v in pose.extension[2:6])


def classify_gesture(
    pose: NormalizedPose, thresholds: GestureThresholds
) -> Optional[str]:
    """Classify a held static gesture.

    Finger thresholds are deliberately separated (``flexed`` < ``extended``)
    so that half-curled fingers produce no gesture instead of a false one.
    The thumb is left out of the four-finger patterns because its landmark
    estimate is the least stable; it is used for the OK pinch distance instead.
    """

    index, middle, ring, pinky = _finger_values(pose)

    def extended(value: float) -> bool:
        return value >= float(thresholds.extended)

    def flexed(value: float) -> bool:
        return value <= float(thresholds.flexed)

    four_extended = all(extended(v) for v in (index, middle, ring, pinky))
    four_flexed = all(flexed(v) for v in (index, middle, ring, pinky))

    if four_flexed:
        return FIST
    if four_extended:
        return OPEN_PALM
    if extended(index) and extended(middle) and flexed(ring) and flexed(pinky):
        return VICTORY
    if (
        extended(index)
        and flexed(middle)
        and flexed(ring)
        and flexed(pinky)
    ):
        return POINT
    if (
        pose.pinch_ratio <= float(thresholds.pinch_ratio)
        and not extended(index)
        and extended(middle)
        and extended(ring)
        and extended(pinky)
    ):
        return OK
    return None


class GestureEngine:
    """Stateful gesture -> mode/preset event machine."""

    def __init__(self, config: GestureConfig) -> None:
        self.config = config
        self.mode: str = config.initial_mode
        self._candidate: Optional[str] = None
        self._candidate_since: float = 0.0
        self._absent_since: Optional[float] = None
        self._last_preset: Optional[str] = None
        self._switch_locked: bool = False

    @property
    def candidate(self) -> Optional[str]:
        """Gesture currently being held, or ``None`` between gestures."""

        return self._candidate

    @property
    def candidate_since(self) -> float:
        return self._candidate_since

    @property
    def switch_locked(self) -> bool:
        """True while the mode-switch gesture still needs a release."""

        return self._switch_locked

    @property
    def last_preset(self) -> Optional[str]:
        """Preset gesture that already fired; it must be released first."""

        return self._last_preset

    # ------------------------------------------------------------------
    def reset_candidate(self) -> None:
        """Forget a held gesture, including its latch and preset lock.

        Called when the controller is armed/disarmed and when calibration
        starts, so a fresh hold is required after any pause.
        """

        self._candidate = None
        self._candidate_since = 0.0
        self._absent_since = None
        self._switch_locked = False
        self._last_preset = None

    def set_mode(self, mode: str) -> None:
        if mode not in (MODE_FOLLOW, MODE_PRESET):
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode
        self._last_preset = None
        self.reset_candidate()

    def toggle_mode(self) -> str:
        self.set_mode(MODE_PRESET if self.mode == MODE_FOLLOW else MODE_FOLLOW)
        return self.mode

    def _toggle(self, gesture: str) -> GestureEvent:
        previous = self.mode
        self.mode = MODE_PRESET if previous == MODE_FOLLOW else MODE_FOLLOW
        self._switch_locked = True
        self._last_preset = None
        return GestureEvent(
            kind="mode_switch",
            gesture=gesture,
            mode=self.mode,
            previous_mode=previous,
        )

    # ------------------------------------------------------------------
    def update(
        self, gesture: Optional[str], pinch_ratio: float, now: float
    ) -> Optional[GestureEvent]:
        """Feed one classified gesture and return an event if one occurred.

        ``pinch_ratio`` is accepted for API completeness; the classifier
        already converted it into an OK gesture.
        """

        del pinch_ratio  # classification happens in classify_gesture()
        now = float(now)
        switch = self.config.switch_gesture

        if gesture is None:
            if self._absent_since is None:
                self._absent_since = now
            if now - self._absent_since >= float(self.config.candidate_grace):
                self._candidate = None
                # A preset gesture must be released before it can fire again.
                # Without this reset, each preset could only ever be triggered
                # once per mode change.
                self._last_preset = None
            if self._switch_locked and (
                now - self._absent_since >= float(self.config.release_absent)
            ):
                self._switch_locked = False
            return None

        self._absent_since = None
        if gesture != self._candidate:
            self._candidate = gesture
            self._candidate_since = now
        else:
            # No-op: hold timer continues while the candidate is unchanged.
            pass

        if gesture != switch:
            self._switch_locked = False

        held = now - self._candidate_since

        if gesture == switch:
            if not self._switch_locked and held >= float(self.config.hold_switch):
                return self._toggle(switch)
            return None

        if self.mode == MODE_PRESET:
            if (
                held >= float(self.config.hold_preset)
                and gesture != self._last_preset
            ):
                preset_name = self.config.presets.get(gesture)
                if preset_name is not None:
                    self._last_preset = gesture
                    return GestureEvent(
                        kind="preset",
                        gesture=gesture,
                        mode=self.mode,
                        preset=preset_name,
                    )
        return None
