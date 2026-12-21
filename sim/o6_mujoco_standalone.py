#!/usr/bin/env python3
"""Minimal pure-MuJoCo smoke test for the Linker Hand O6.

This script deliberately does not import ``linker_sim_mujoco``.  It loads the
standalone O6 MJCF from a pinned ``linker-sim-assets`` checkout, maps the
official open/close/pinch shaft targets to the model's position actuators,
steps the physics, and prints the measured active joints.

The O6 MJCF's position actuators are used as-is.  This is a teaching and smoke
test: it does not reproduce the self-locking motor model used by the full
Linker Sim stack, and it does not speak the real hand's RS485 protocol.  A
position target can stop short of the command when fingers contact each other
(the close pose's thumb yaw is a common example), so the output shows both the
command and the measured joint positions.  For the complete LW-v0 workstation
with the official motor model, use ``linker-sim-mujoco play``.

The preset values are the O6 shaft targets from
``linker_sim_mujoco.hand.PRESETS`` (Linker Sim, Apache-2.0).

The model path comes from ``--model``, ``LINKER_O6_MJCF``, or
``$TOOLS_ROOT/Simulation/linker-sim-assets/hands/o6/o6_right.xml``.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Optional, Sequence

import mujoco


def default_model_path() -> Optional[Path]:
    override = os.environ.get("LINKER_O6_MJCF")
    if override:
        return Path(override)
    tools_root = os.environ.get("TOOLS_ROOT")
    if tools_root:
        return (
            Path(tools_root)
            / "Simulation"
            / "linker-sim-assets"
            / "hands"
            / "o6"
            / "o6_right.xml"
        )
    return None


DEFAULT_MODEL = default_model_path()

# Shaft order used by the official presets: thumb pitch, thumb yaw, then fingers.
SHAFTS = ("thumb pitch", "thumb yaw", "index", "middle", "ring", "pinky")
SHAFT_JOINTS = (
    "rh_thumb_cmc_pitch",
    "rh_thumb_cmc_yaw",
    "rh_index_mcp_pitch",
    "rh_middle_mcp_pitch",
    "rh_ring_mcp_pitch",
    "rh_pinky_mcp_pitch",
)
PRESETS = {
    "open": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    "close": (0.45, 1.2, 1.45, 1.45, 1.45, 1.45),
    "pinch": (0.37, 1.04, 0.85, 0.0, 0.0, 0.0),
}


def joint_id(model: mujoco.MjModel, name: str) -> int:
    jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
    if jid < 0:
        raise SystemExit(f"model has no joint named {name!r}")
    return int(jid)


def actuator_ids(model: mujoco.MjModel) -> list[int]:
    """Find the single actuator driving each active O6 joint, by name."""

    ids: list[int] = []
    for name in SHAFT_JOINTS:
        jid = joint_id(model, name)
        matches = [i for i in range(model.nu) if int(model.actuator_trnid[i, 0]) == jid]
        if len(matches) != 1:
            raise SystemExit(
                f"expected exactly one actuator for joint {name!r}, found {matches}"
            )
        ids.append(matches[0])
    return ids


def qpos_addresses(model: mujoco.MjModel) -> list[int]:
    return [int(model.jnt_qposadr[joint_id(model, name)]) for name in SHAFT_JOINTS]


def set_preset(
    data: mujoco.MjData, ids: Sequence[int], preset: Sequence[float]
) -> None:
    for actuator, target in zip(ids, preset):
        data.ctrl[actuator] = float(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        type=Path,
        default=DEFAULT_MODEL,
        help=(
            "path to o6_right.xml (default: $LINKER_O6_MJCF, or "
            "$TOOLS_ROOT/Simulation/linker-sim-assets/hands/o6/o6_right.xml)"
        ),
    )
    parser.add_argument(
        "--settle-seconds",
        type=float,
        default=1.0,
        help="simulated time after each preset (default: 1.0 s)",
    )
    parser.add_argument(
        "--sequence",
        nargs="+",
        choices=tuple(PRESETS),
        default=("open", "close", "pinch", "open"),
        help="presets to run in order",
    )
    args = parser.parse_args()

    if args.model is None:
        parser.error(
            "no model path: pass --model, set LINKER_O6_MJCF, or set TOOLS_ROOT"
        )
    if not args.model.exists():
        parser.error(f"model file not found: {args.model}")

    model = mujoco.MjModel.from_xml_path(str(args.model))
    data = mujoco.MjData(model)
    ids = actuator_ids(model)
    addresses = qpos_addresses(model)
    steps = max(1, round(float(args.settle_seconds) / float(model.opt.timestep)))

    print(f"model: {args.model}")
    print(
        f"nq={model.nq} nv={model.nv} nu={model.nu} "
        f"timestep={model.opt.timestep:.6g}s steps_per_preset={steps}"
    )
    for name, actuator, joint in zip(SHAFTS, ids, SHAFT_JOINTS):
        low, high = model.jnt_range[joint_id(model, joint)]
        print(
            f"  {name:>10s}: {joint} -> actuator {actuator} "
            f"(range {low:.3f}..{high:.3f} rad)"
        )

    for preset_name in args.sequence:
        targets = PRESETS[preset_name]
        set_preset(data, ids, targets)
        for _ in range(steps):
            mujoco.mj_step(model, data)
        measured = [float(data.qpos[address]) for address in addresses]
        commanded = " ".join(
            f"{name}={value:.3f}" for name, value in zip(SHAFTS, targets)
        )
        actual = " ".join(
            f"{name}={value:.3f}" for name, value in zip(SHAFTS, measured)
        )
        print(f"{preset_name:>5s} command : {commanded}")
        print(f"      measured: {actual}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
