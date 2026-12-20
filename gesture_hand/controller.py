"""Safety-bounded, smoothed command output to a hand transport."""

from __future__ import annotations

import time
from typing import List, Optional, Sequence

import numpy as np

from .config import ControllerConfig
from .filters import OneEuroFilterVector, SlewRateLimiter
from .hand.base import HandDriver, validate_pose


class HandController:
    """Turn the latest target pose into rate-limited Modbus commands.

    The controller never sends anything unless :meth:`arm` has been called.
    Arming resets the output to a known startup pose, so the first frames after
    arming cannot jump to an old camera pose.
    """

    def __init__(
        self,
        driver: HandDriver,
        config: ControllerConfig,
        startup_pose: Sequence[int],
    ) -> None:
        if len(startup_pose) != 6:
            raise ValueError("startup pose needs six values")
        validate_pose(list(startup_pose))
        self.driver = driver
        self.config = config
        self.startup_pose = [int(v) for v in startup_pose]
        self.startup_normalized = np.asarray(self.startup_pose, dtype=float) / 255.0
        self.target_normalized = self.startup_normalized.copy()
        self.output_normalized = self.startup_normalized.copy()
        self._filter = OneEuroFilterVector(
            6,
            min_cutoff=float(config.min_cutoff),
            beta=float(config.beta),
            d_cutoff=float(config.d_cutoff),
        )
        self._limiter = SlewRateLimiter(float(config.max_rate))
        self._filter.reset(self.startup_normalized)
        self._limiter.reset(self.startup_normalized)
        self.armed = False
        self.last_sent_raw: Optional[List[int]] = None
        self.last_send_time: Optional[float] = None
        self._last_update_time: Optional[float] = None

    # ------------------------------------------------------------------
    def arm(self) -> None:
        """Enable output and reset to the startup pose."""

        self.target_normalized = self.startup_normalized.copy()
        self.output_normalized = self.startup_normalized.copy()
        self._filter.reset(self.startup_normalized)
        self._limiter.reset(self.startup_normalized)
        self._last_update_time = None
        self.last_sent_raw = None
        self.last_send_time = None
        self.armed = True

    def disarm(self) -> None:
        self.armed = False

    def set_target_raw(self, pose: Sequence[int]) -> None:
        pose_list = [int(v) for v in pose]
        validate_pose(pose_list)
        self.target_normalized = np.asarray(pose_list, dtype=float) / 255.0

    def set_target_normalized(self, values: np.ndarray) -> None:
        array = np.asarray(values, dtype=float).reshape(-1)
        if array.shape != (6,):
            raise ValueError("target needs six values")
        if not np.all(np.isfinite(array)):
            raise ValueError("non-finite target")
        self.target_normalized = np.clip(array, 0.0, 1.0)

    @property
    def current_raw(self) -> List[int]:
        return [int(round(v * 255.0)) for v in np.clip(self.output_normalized, 0.0, 1.0)]

    @property
    def target_raw(self) -> List[int]:
        return [int(round(v * 255.0)) for v in np.clip(self.target_normalized, 0.0, 1.0)]

    # ------------------------------------------------------------------
    def update(self, now: float, allow_send: bool = True) -> Optional[List[int]]:
        """Advance the filters and, if due, send one command.

        Returns the six raw values that were written, or ``None`` when no
        command was due.
        """

        now = float(now)
        if self._last_update_time is None:
            self._last_update_time = now
            dt = 1.0 / 30.0
        else:
            dt = now - self._last_update_time
            self._last_update_time = now

        filtered = self._filter.filter(self.target_normalized, now)
        self.output_normalized = self._limiter.limit(filtered, dt)

        if not self.armed or not allow_send:
            return None
        if (
            self.last_send_time is not None
            and now - self.last_send_time < float(self.config.min_command_interval)
        ):
            return None

        raw = self.current_raw
        if self.last_sent_raw is None:
            should_send = True
        elif raw != self.last_sent_raw:
            should_send = True
        elif (
            self.last_send_time is not None
            and now - self.last_send_time >= float(self.config.heartbeat)
        ):
            should_send = True
        else:
            should_send = False

        if not should_send:
            return None

        self.driver.write_raw(raw)
        self.last_sent_raw = raw
        self.last_send_time = now
        return raw
