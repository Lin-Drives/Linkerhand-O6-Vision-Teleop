"""Convert normalised human signals into O6 raw joint targets."""

from __future__ import annotations

from typing import List

import numpy as np

from .config import HandConfig
from .hand.base import JOINT_NAMES


def signals_to_raw_pose(signals: np.ndarray, config: HandConfig) -> List[int]:
    """Map six 0..1 signals through the per-joint soft limits.

    Signal order is the O6 joint order.  For the four fingers and thumb flexion
    0 is fully flexed and 1 is fully extended; for thumb abduction 0 is a
    tucked thumb and 1 is a spread thumb.
    """

    values = np.asarray(signals, dtype=float).reshape(-1)
    if values.shape != (6,):
        raise ValueError(f"expected six signals, got {values.shape}")
    values = np.clip(values, 0.0, 1.0)
    pose: List[int] = []
    for name, value in zip(JOINT_NAMES, values):
        low, high = config.soft_limits[name]
        pose.append(int(round(float(low) + (float(high) - float(low)) * float(value))))
    return pose


def preset_pose(config: HandConfig, preset_name: str) -> List[int]:
    if preset_name not in config.presets:
        raise KeyError(f"unknown hand preset {preset_name!r}")
    pose = [int(v) for v in config.presets[preset_name]]
    if len(pose) != 6:
        raise ValueError(f"preset {preset_name!r} does not have six values")
    return pose


def signals_to_normalized_raw(signals: np.ndarray, config: HandConfig) -> np.ndarray:
    """Like :func:`signals_to_raw_pose` but returns the 0..1 raw-register space.

    The controller filters in this space and then multiplies by 255, which
    keeps presets and continuous targets in the same units.
    """

    return np.asarray(signals_to_raw_pose(signals, config), dtype=float) / 255.0
