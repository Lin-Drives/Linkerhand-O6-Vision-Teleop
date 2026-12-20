"""Low-lag smoothing helpers for real-time teleoperation."""

from __future__ import annotations

import math
from typing import Iterable, Optional

import numpy as np


class OneEuroFilterVector:
    """One-Euro filter for a fixed-size vector.

    One-Euro was chosen because it behaves like a slow low-pass filter at rest
    (removing hand-landmark jitter) but opens up as the signal moves quickly
    (keeping the responsive "mirror my hand" feel).
    """

    def __init__(
        self,
        size: int,
        min_cutoff: float = 1.8,
        beta: float = 2.0,
        d_cutoff: float = 1.0,
    ) -> None:
        if size <= 0:
            raise ValueError("size must be positive")
        if min_cutoff <= 0 or d_cutoff <= 0 or beta < 0:
            raise ValueError("invalid One-Euro parameters")
        self.size = size
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x: Optional[np.ndarray] = None
        self._dx: np.ndarray = np.zeros(size, dtype=float)
        self._last_time: Optional[float] = None

    @staticmethod
    def _alpha(dt: float, cutoff: float) -> float:
        if dt <= 0:
            return 1.0
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self, values: Optional[Iterable[float]] = None) -> None:
        if values is None:
            self._x = None
        else:
            array = np.asarray(list(values), dtype=float)
            if array.shape != (self.size,):
                raise ValueError(f"expected {self.size} values")
            self._x = array.copy()
        self._dx = np.zeros(self.size, dtype=float)
        self._last_time = None

    def filter(self, values: Iterable[float], timestamp: float) -> np.ndarray:
        array = np.asarray(list(values), dtype=float)
        if array.shape != (self.size,):
            raise ValueError(f"expected {self.size} values")
        if not np.all(np.isfinite(array)):
            raise ValueError("non-finite filter input")

        if self._x is None or self._last_time is None:
            self._x = array.copy()
            self._dx = np.zeros(self.size, dtype=float)
            self._last_time = float(timestamp)
            return array.copy()

        raw_dt = float(timestamp) - self._last_time
        # A long pause should not turn into a giant derivative spike.
        dt = min(max(raw_dt, 1e-4), 0.1)
        self._last_time = float(timestamp)

        derivative = (array - self._x) / dt
        alpha_d = self._alpha(dt, self.d_cutoff)
        self._dx = alpha_d * derivative + (1.0 - alpha_d) * self._dx

        cutoff = self.min_cutoff + self.beta * np.abs(self._dx)
        alpha = 1.0 / (1.0 + (1.0 / (2.0 * math.pi * cutoff)) / dt)
        self._x = alpha * array + (1.0 - alpha) * self._x
        return self._x.copy()


class SlewRateLimiter:
    """Limit how far a vector may travel per second."""

    def __init__(self, max_rate: float) -> None:
        if max_rate <= 0:
            raise ValueError("max_rate must be positive")
        self.max_rate = float(max_rate)
        self._value: Optional[np.ndarray] = None

    def reset(self, values: Optional[Iterable[float]] = None) -> None:
        if values is None:
            self._value = None
        else:
            self._value = np.asarray(list(values), dtype=float).copy()

    @property
    def value(self) -> Optional[np.ndarray]:
        return None if self._value is None else self._value.copy()

    def limit(self, target: Iterable[float], dt: float) -> np.ndarray:
        target_array = np.asarray(list(target), dtype=float)
        if self._value is None:
            self._value = target_array.copy()
            return self._value.copy()
        if self._value.shape != target_array.shape:
            raise ValueError("target shape changed")
        dt = min(max(float(dt), 1e-4), 0.1)
        max_delta = self.max_rate * dt
        difference = np.clip(target_array - self._value, -max_delta, max_delta)
        self._value = self._value + difference
        return self._value.copy()
