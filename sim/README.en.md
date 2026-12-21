# Simulation Notes: Pure MuJoCo + Linker Hand O6

[中文](README.md) | English

This directory is the simulation entry point, separate from the real-hand demo.
The simulation environment is intentionally not installed into the project's
shared `common` venv; it lives under the tools path:

```text
Repo:   /Users/hpp/Work/05_Tools/Simulation/linker-sim-mujoco
Assets: /Users/hpp/Work/05_Tools/Simulation/linker-sim-assets   (v2.0.0)
venv:   /Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco
```

For the complete path notes, installation and rebuild commands, see
`/Users/hpp/Work/05_Tools/Simulation/README.md`. The repo-to-venv mapping is
also registered in `05_Tools/Python/README.md`.

## 1. Run the minimal O6 script

```bash
PY=/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/python
$PY sim/o6_mujoco_standalone.py
```

By default it reads:

```text
/Users/hpp/Work/05_Tools/Simulation/linker-sim-assets/hands/o6/o6_right.xml
```

Use `--model` (or the `LINKER_O6_MJCF` environment variable) to point at another
MJCF:

```bash
$PY sim/o6_mujoco_standalone.py --model /path/to/o6_right.xml
```

The script imports only `mujoco` (not `linker_sim_mujoco`). It:

1. loads the O6 MJCF;
2. prints `nq/nv/nu`, the six active joints and their actuators;
3. applies the official open / close / pinch shaft targets in sequence;
4. advances `--settle-seconds` (default 1 s) per target and prints both the
   **command** and the **measured** joint angles.

Expected output (excerpt):

```text
nq=11 nv=11 nu=6 ...
  thumb pitch: rh_thumb_cmc_pitch -> actuator 1 (range 0.000..0.580 rad)
  ...
 open command : thumb pitch=0.000 ...
      measured: thumb pitch=0.000 ...
close command : thumb pitch=0.450 thumb yaw=1.200 ...
      measured: thumb pitch=0.440 thumb yaw=0.721 ...
```

The close pose's thumb yaw stopping short of 1.2 rad is expected: the fingers
contact each other and the position servo is blocked. This script shows
"pure MuJoCo position control"; it is **not** the self-locking motor model in
`linker-sim-mujoco` and it does not use the real hand's 0..255 RS485 semantics.
Use it to verify the model, joints, actuators and basic presets; do not infer
real-hardware behavior from it.

## 2. View the model

**O6 hand only (pure MuJoCo Studio):**

```bash
cd /Users/hpp/Work/05_Tools/Simulation/linker-sim-assets
/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/mujoco-studio \
  --gfx web --model hands/o6/o6_right.xml --port 8091
```

**Full LW-v0 workstation (two arms + two hands + table + box):**

```bash
cd /Users/hpp/Work/05_Tools/Simulation/linker-sim-mujoco
export WARP_CACHE_PATH=/Users/hpp/Work/05_Tools/Simulation/.cache/warp
/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/linker-sim-mujoco \
  play --port 8090
```

After opening `play`, click into the scene first. Keys `1/2/3/4` are
open / close / pinch / thumb oppose; `I/K/J/L/U/O` move the active arm;
`Tab` switches arms; `R` resets. `Ctrl+C` stops the server.

## 3. Verified

- `linker-sim-mujoco doctor`: all checks pass; MuJoCo 4.2.0, LW-v0 2.0.0;
  1 s of simulation runs at about 15× real time on one CPU thread.
- `play`: the LW-v0 page loads in the browser; pressing `2` closes the right
  hand and the contact count goes from 4 to 8.
- `mujoco-studio --gfx web`: the standalone O6 MJCF opens normally.
- Test screenshots are in `.artifacts/sim/` (ignored by `.gitignore`):
  `play-studio.png`, `play-close.png`, `o6-standalone.png`.

Everything above is simulation; no real O6, no RS485.
