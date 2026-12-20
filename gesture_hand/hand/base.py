"""Common hand transport types.

The application only relies on this deliberately small interface, so that a
simulator, the O6 RS485 driver, or a future CAN driver can be swapped without
touching the vision/mapping code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

JOINT_NAMES = (
    "thumb_flex",
    "thumb_abd",
    "index",
    "middle",
    "ring",
    "pinky",
)

# Official O6 mapping from raw 0..255 to a human-friendly percentage:
# 0 is fully flexed, 255 is fully extended.
RAW_MIN = 0
RAW_MAX = 255


class HandError(Exception):
    """Base error for a hand transport."""


@dataclass
class DeviceInfo:
    slave_id: int
    freedom: int
    direction: str
    serial_number: str
    hardware_version: str
    software_version: str
    mechanical_version: str
    hand_version: int
    raw_registers: List[int]

    def summary(self) -> str:
        return (
            f"O6 {self.direction} hand, {self.freedom} DOF, "
            f"slave=0x{self.slave_id:02X}, SN={self.serial_number}, "
            f"HW={self.hardware_version}, SW={self.software_version}, "
            f"mechanical={self.mechanical_version}"
        )


class HandDriver:
    """Transport interface used by the controller."""

    def open(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def read_angles(self) -> List[int]:  # pragma: no cover - interface
        raise NotImplementedError

    def write_raw(self, values: List[int]) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def configure_motion(self, speed: int, torque: int) -> None:  # pragma: no cover
        raise NotImplementedError

    def identify(self) -> Optional[DeviceInfo]:  # pragma: no cover - interface
        raise NotImplementedError


def validate_pose(values: List[int]) -> None:
    if len(values) != 6:
        raise ValueError(f"an O6 pose needs exactly 6 values, got {len(values)}")
    for index, value in enumerate(values):
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(
                f"joint {index} value must be an integer, got {value!r}"
            )
        if not RAW_MIN <= int(value) <= RAW_MAX:
            raise ValueError(
                f"joint {index} value {value!r} is outside {RAW_MIN}..{RAW_MAX}"
            )
