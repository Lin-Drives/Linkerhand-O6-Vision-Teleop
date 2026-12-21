"""Timed open/fist/OK-pinch calibration session used by the on-screen wizard."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .features import CalibrationCapture, RawFeatures


@dataclass
class CalibrationStatus:
    phase: str  # "open", "fist" or "pinch"
    instruction: str
    capturing: bool
    phase_remaining: float
    total_remaining: float
    finished: bool
    open_samples: int
    fist_samples: int
    progress: float = 0.0
    pinch_samples: int = 0


@dataclass
class CalibrationSession:
    start_time: float
    prepare_seconds: float = 1.2
    capture_seconds: float = 2.0
    captured: CalibrationCapture = field(default_factory=CalibrationCapture.empty)
    _last_phase: str = field(default="open", init=False)

    @property
    def phases(self) -> List[str]:
        return ["open", "fist", "pinch"]

    @property
    def phase_seconds(self) -> float:
        return float(self.prepare_seconds) + float(self.capture_seconds)

    @property
    def total_seconds(self) -> float:
        return self.phase_seconds * len(self.phases)

    def _phase_index(self, now: float) -> int:
        elapsed = max(0.0, float(now) - float(self.start_time))
        return int(elapsed // self.phase_seconds)

    def update(self, now: float, sample: Optional[RawFeatures]) -> CalibrationStatus:
        elapsed = max(0.0, float(now) - float(self.start_time))
        index = self._phase_index(now)
        finished = index >= len(self.phases)
        if finished:
            return CalibrationStatus(
                phase="done",
                instruction="Calibration captured",
                capturing=False,
                phase_remaining=0.0,
                total_remaining=0.0,
                finished=True,
                open_samples=len(self.captured.open_samples),
                fist_samples=len(self.captured.fist_samples),
                progress=1.0,
                pinch_samples=len(self.captured.pinch_samples),
            )

        phase = self.phases[index]
        phase_elapsed = elapsed - index * self.phase_seconds
        capturing = phase_elapsed >= float(self.prepare_seconds)
        if capturing and sample is not None:
            samples = {
                "open": self.captured.open_samples,
                "fist": self.captured.fist_samples,
                "pinch": self.captured.pinch_samples,
            }[phase]
            if len(samples) < 900:
                samples.append(sample)

        instructions = {
            "open": (
                "Hold your hand OPEN and still",
                "Get ready: open your hand",
            ),
            "fist": (
                "Make a FIST and hold still",
                "Get ready: make a fist",
            ),
            "pinch": (
                "Touch thumb and index fingertips together (OK sign); keep other fingers open",
                "Get ready: make an OK pinch",
            ),
        }
        hold_text, ready_text = instructions[phase]
        instruction = hold_text if capturing else ready_text
        return CalibrationStatus(
            phase=phase,
            instruction=instruction,
            capturing=capturing,
            phase_remaining=max(0.0, self.phase_seconds - phase_elapsed),
            total_remaining=max(0.0, self.total_seconds - elapsed),
            finished=False,
            open_samples=len(self.captured.open_samples),
            fist_samples=len(self.captured.fist_samples),
            progress=min(1.0, elapsed / max(self.total_seconds, 1e-9)),
            pinch_samples=len(self.captured.pinch_samples),
        )
