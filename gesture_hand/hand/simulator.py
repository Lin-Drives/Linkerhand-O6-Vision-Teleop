"""In-memory Linker Hand O6 substitute used when no hardware is attached."""

from __future__ import annotations

import time
from typing import List, Optional

from .base import DeviceInfo, HandDriver, RAW_MAX, RAW_MIN, validate_pose


class SimulatedHand(HandDriver):
    """Pretend to be a right O6 connected at slave id 0x27.

    Commands are accepted and remembered; nothing is sent over USB.  This is
    the default transport so that the camera, gesture mapping and UI can be
    exercised safely before powering a real hand.
    """

    def __init__(self, verbose: bool = False) -> None:
        self.verbose = verbose
        self._last_pose = [self._midpoint()] * 6
        self._speed = 150
        self._torque = 100
        self.command_count = 0
        self._is_open = False
        self._last_log_time = 0.0

    @staticmethod
    def _midpoint() -> int:
        return (RAW_MIN + RAW_MAX) // 2

    def open(self) -> None:
        self._is_open = True
        if self.verbose:
            print("simulator: session opened")

    def close(self) -> None:
        self._is_open = False
        if self.verbose:
            print(
                "simulator: session closed "
                f"(last pose {self._last_pose}, {self.command_count} commands)"
            )

    def identify(self) -> Optional[DeviceInfo]:
        return DeviceInfo(
            slave_id=0x27,
            freedom=6,
            direction="R",
            serial_number="SIMULATED",
            hardware_version="SIM",
            software_version="SIM",
            mechanical_version="SIM",
            hand_version=1,
            raw_registers=[],
        )

    def read_angles(self) -> List[int]:
        return list(self._last_pose)

    def write_raw(self, values: List[int]) -> None:
        validate_pose(values)
        self._last_pose = [int(v) for v in values]
        self.command_count += 1
        if self.verbose:
            now = time.monotonic()
            if now - self._last_log_time >= 0.5:
                self._last_log_time = now
                print(f"simulator: target={self._last_pose}")

    def configure_motion(self, speed: int, torque: int) -> None:
        if not 0 <= speed <= RAW_MAX or not 0 <= torque <= RAW_MAX:
            raise ValueError("speed and torque must be 0..255")
        self._speed = int(speed)
        self._torque = int(torque)

    @property
    def last_pose(self) -> List[int]:
        return list(self._last_pose)
