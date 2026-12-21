# Linker Hand O6 Vision Teleop

[中文](README.md) | English

A gesture-teleoperation demo that uses a laptop camera to control a **Linker Hand O6
(right hand, 6 active DoF, RS485/Modbus RTU)** in real time.

Data flow: `camera → MediaPipe hand landmarks → six continuous joint signals →
One-Euro smoothing + slew-rate limiting → Modbus RTU / built-in simulator →
dexterous hand`.

> License: [MIT](LICENSE) · third-party assets and dependency notices:
> [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

![FOLLOW mode](docs/images/dashboard-follow.png)

![PRESET mode](docs/images/dashboard-preset.png)

> Screenshots use the built-in in-memory simulator and sample images from the
> repository; the UI is fixed at 1280×720 with the camera on the left, the status
> panel on the right and hints at the bottom.

## Implemented features

- Camera / video file / still-image input with MediaPipe Hands landmark tracking
- Six-dimensional continuous mapping: four fingers + thumb flexion + thumb abduction,
  with soft limits
- FOLLOW (continuous following) and PRESET (gesture-triggered preset poses) modes
- Hold VICTORY to switch modes; hold FIST / OPEN PALM / POINT / OK to trigger presets
- One-Euro filtering, slew-rate limiting on all six joints, heartbeat resend and a
  minimum send interval
- Background thread for real-hand target writes (latest target wins), bounded retry on
  serial write failures, so one serial timeout does not freeze the UI
- Built-in O6 RS485 Modbus RTU driver, read-only device probe and simulator
- Open/fist + pinch calibration wizard: `config/calibration.json` stores the personal
  ranges and the OK-pinch threshold; output is sent only after SPACE arms it
- Safety: the built-in simulator is armed by default; a real hand starts in preview
  mode and must be armed explicitly with SPACE; the last target is held when the hand
  is lost, and sending stops after a write failure
- Clear UI hints, keyboard snapshots, headless mode and snapshot output
- Unit tests + fake-serial protocol tests + end-to-end sample-image tests

## Environment and verification conditions

This project uses two isolated Python environments; simulation dependencies are never
installed into the shared environment used by the gesture demo:

| Purpose | Environment | Key dependencies |
|---|---|---|
| Camera gesture demo | Shared `common` on this machine | Python 3.12.16; MediaPipe 0.10.21; OpenCV 4.10; NumPy 1.26.4; PyYAML 6.0.5; pyserial 3.5; pytest 8.4.2 |
| MuJoCo simulation study | Dedicated `linker-sim-mujoco` venv | Python 3.12.16; MuJoCo 4.2.0; linker-sim-mujoco 2.2.0; linker-sim-assets v2.0.0 |

The examples use `$TOOLS_ROOT` as a placeholder for the local directory that
holds the tools and the isolated venvs. Set it first:

```bash
export TOOLS_ROOT=/path/to/tools
PY="$TOOLS_ROOT/Python/venvs/common/bin/python"
$PY --version
$PY -c "import cv2, mediapipe, yaml, serial; print(cv2.__version__, mediapipe.__version__)"
```

The gesture demo uses the shared environment (no `.venv` inside the repository);
do not install the simulation stack's dependencies there:

Dependencies are listed in [requirements.txt](requirements.txt). If the shared
environment is missing packages:

```bash
$PY -m pip install -r requirements.txt
```

**Current validation host**: macOS 15.7.4, arm64 (Apple M3). `$TOOLS_ROOT` is a
placeholder; other machines should use their own tools directory and recreate the
environments from [requirements.txt](requirements.txt) and
[sim/README.en.md](sim/README.en.md). The built-in `SimulatedHand` is only an
in-memory record of target poses, not a physics simulation.

## Simulation study (MuJoCo, separate environment)

The real MuJoCo environment lives under a separate tools directory (still written as
`$TOOLS_ROOT` below) and is deliberately isolated from the shared `common`
environment:

```text
Repo:   $TOOLS_ROOT/Simulation/linker-sim-mujoco
Assets: $TOOLS_ROOT/Simulation/linker-sim-assets   (v2.0.0)
venv:   $TOOLS_ROOT/Python/venvs/linker-sim-mujoco
```

### Current simulation conditions

| Item | Current value / note |
|---|---|
| Platform | Apple Silicon Mac (verified on an M3); the simulation stack does not support Intel Macs |
| Physics engine | MuJoCo 4.2.0, CPU only; no GPU required |
| Linker simulation stack | `linker-sim-mujoco` 2.2.0; official `linker-lw-v0` 2.0.0 assets |
| Models | LW-v0 dual-arm workstation (two AR5 arms + two O6 hands, table, camera mounts); standalone right-hand O6 MJCF |
| Verified | `doctor` passes; the `play` browser viewer works (pressing `2` closes the right hand and increases contacts from 4 to 8); `mujoco-studio --gfx web` opens the standalone O6 |
| Current stage | Only the chain `camera → six 0..1 signals → simulated O6 hand`; arms, MCP, Isaac, RL and real hardware are out of scope for now |
| Known limits | The CPU stack does not render camera sensor images; the pure-MuJoCo minimal script uses MJCF position actuators, not the official self-locking motor model or the real hand's 0..255 semantics; simulation is not hardware validation |

- For paths, rebuild steps and `doctor` / `play` commands, see
  [sim/README.en.md](sim/README.en.md) and
  `$TOOLS_ROOT/Simulation/README.md`.
- Minimal "pure MuJoCo + O6" script:
  [sim/o6_mujoco_standalone.py](sim/o6_mujoco_standalone.py).
- Chinese simulation notes: [sim/README.md](sim/README.md).
- Verification results for this part (`doctor`, `play`, O6 standalone viewer) are
  recorded in [sim/README.en.md](sim/README.en.md).

## Quick start

### 1. Built-in simulator + camera (default)

```bash
./scripts/run_demo.sh
```

`hand.port: null` is the default, so the built-in in-memory simulator starts even
without a real hand. The camera, recognition, pose mapping and UI all work; no
serial data is sent.

> On first camera use, macOS may ask for camera permission for the terminal /
> DeepSeek Harness. Grant it and restart. If the command-line environment prints
> `not authorized to capture video`, enable the relevant application under
> System Settings → Privacy & Security → Camera.

### 2. Offline sample image (no camera)

```bash
./scripts/run_demo.sh \
  --sim --image .artifacts/samples/victory.jpg --any-hand \
  --no-calibration --no-display --max-frames 3 \
  --snapshot .artifacts/snapshots/victory.png
```

The hand in a sample image is not necessarily labeled as a right hand, hence
`--any-hand`. Normal camera use expects the configured right hand.

### 3. Real hand (read-only probe → preview → arm)

```bash
# 1) Find the serial port (USB-RS485 adapter)
./scripts/probe_hand.sh --list-ports

# 2) Read-only probe: no joint / torque / speed writes
./scripts/probe_hand.sh --port /dev/cu.usbserial-XXXX

# 3) Start the demo. The real hand starts in preview (no sending);
#    press SPACE to arm.
./scripts/run_demo.sh --port /dev/cu.usbserial-XXXX
```

Or use an environment variable:

```bash
export O6_PORT=/dev/cu.usbserial-XXXX
./scripts/run_demo.sh
```

You can also put the port in `config/default.yaml` under `hand.port`.

Port precedence: `--sim` (force simulator) > `--port` > `O6_PORT` > `hand.port` > simulator.

**Safety advice**: before connecting a real hand for the first time, lower
`hand.speed` / `hand.torque` in `config/default.yaml` (for example 80 / 80),
confirm direction and range, then increase gradually. Make sure the hand has
clear space before arming. The software `SPACE` pause only stops sending new
commands; the joints hold their last target and do not automatically lose torque.
Use the physical power switch in an emergency.

## Controls

| Key | Action |
|---|---|
| `SPACE` | arm / pause output (a real hand starts paused and must be armed explicitly) |
| `C` | start or cancel the open/fist/pinch calibration wizard (no commands are sent during calibration) |
| `M` | toggle FOLLOW / PRESET mode |
| `S` | save the current frame under `.artifacts/snapshots/` |
| `ESC` / `Q` | quit |

Calibration does not auto-arm afterwards; press `SPACE` again.

### Continuous mode (FOLLOW)

All finger and thumb landmarks map continuously to six joints:

| Joint | Signal |
|---|---|
| `thumb_flex` | Thumb extension (CMC/MCP/IP angle) |
| `thumb_abd` | Thumb abduction relative to the palm's distal axis |
| `index` | Index finger `chord(mcp→tip) / sum of phalanx lengths` |
| `middle` | Same metric for the middle finger |
| `ring` | Same metric for the ring finger |
| `pinky` | Same metric for the little finger |

The O6 raw registers use `0 = flexed`, `255 = extended`; for `thumb_abd`, `0 = tucked`,
`1 = spread`. Each joint is mapped through `hand.soft_limits` (`[flexed, extended]`)
to avoid the mechanical limits.

### Discrete gestures and PRESET

- **FOLLOW mode**: hold VICTORY for `hold_switch` seconds → switch to PRESET; other
  gestures are only continuous poses and do not trigger presets.
- **PRESET mode**: hold FIST / OPEN PALM / POINT / OK for `hold_preset` seconds →
  send the corresponding preset; hold VICTORY → switch back to FOLLOW.
- The same gesture must be released and made again before it can retrigger; VICTORY
  also needs a release after switching modes, avoiding oscillation from jitter.
- Default presets: `open` / `fist` / `point` / `ok`; values are under `hand.presets`
  in `config/default.yaml`.

## Calibration

The built-in raw ranges (usually adequate for adult hands) are used by default. To
adapt to your own hand:

1. Make sure only your right hand is in view (or use `--any-hand` / change
   `tracker.hand`).
2. Press `C`, hold an open hand, then a fist, then an OK pinch (thumb and index
   fingertips touching, other fingers open). The full sequence lasts about 9.6 s
   (1.2 s preparation + 2 s sampling per phase, three phases).
3. The result is written to `config/calibration.json`. Output stays paused; press
   `SPACE` to arm.
4. The next launch loads `config/calibration.json` automatically (path from
   `features.calibration_file`) and applies the saved pinch threshold to the OK
   gesture.

Constraints:

- If a joint does not move enough between open and fist, that joint falls back to
  the default range and the terminal reports it.
- If none of the six joints moves noticeably, calibration fails and does not
  overwrite an existing file.
- If the pinch phase has too few samples or the OK pose is not distinct enough, the
  existing pinch threshold is kept (default or previous value) and the terminal
  reports it.
- The calibration file is ignored by `.gitignore` and is local personal data.
- `--no-calibration` ignores a saved calibration for this run and uses built-in
  ranges; calibration remains available.
- `--calibrate` enters the calibration wizard at startup.

## Configuration

Main configuration: [config/default.yaml](config/default.yaml). Every key has a
default; unknown keys are rejected explicitly.

Common keys:

```yaml
camera:
  index: 0
  mirror: true        # selfie mirror; also aligns MediaPipe handedness with the user

tracker:
  hand: right         # right / left / any

gestures:
  switch_gesture: victory
  hold_switch: 0.80
  hold_preset: 0.35

hand:
  side: right
  port: null          # real-hand serial port; null = built-in simulator
  slave_id: 0x27      # right hand; left hand is 0x28
  baudrate: 115200
  write_retries: 2       # extra retries; writes run off the UI thread
  write_retry_delay: 0.05
  speed: 150
  torque: 100
  soft_limits: { ... }
  presets: { ... }
```

> **Mirroring and handedness**: MediaPipe Hands' handedness assumes a selfie-mirrored
> input. This project horizontally flips the frame before the model when
> `camera.mirror: true`, so the right-hand label is correct. With `--no-mirror` or an
> unmirrored video, the left/right labels may be swapped; use `--any-hand` or set
> `tracker.hand` to the side the model actually labels.

## Command-line reference

```text
python -m gesture_hand [--config PATH]
  [--camera INDEX | --image PATH | --video PATH]
  [--port DEVICE | --sim] [--mirror | --no-mirror]
  [--any-hand] [--start-mode follow|preset]
  [--no-calibration] [--calibrate] [--auto-arm]
  [--speed N] [--torque N]
  [--no-display] [--max-frames N] [--max-seconds SEC]
  [--snapshot PATH] [--list-ports] [--verbose]
```

- With `--no-display`, a camera source needs `--max-frames` or `--max-seconds`; a
  still image defaults to one frame in headless mode.
- `--auto-arm` is meaningful only for a real hand (the simulator is armed by
  default). Auto-arming a real hand means you explicitly accept the risk.
- Read-only probe: `python -m gesture_hand.probe --list-ports` / `--port ...`.
- Full help: `./scripts/run_demo.sh --help`.

## Tests

```bash
./scripts/run_tests.sh
```

Current coverage:

- Modbus RTU known CRCs, request bytes, CRC validation, exception responses,
  length/slave-ID errors
- O6 driver against a fake serial port: identity read, left/right validation,
  torque/speed writes, target writes, timeout/exception paths
- Gesture classification, VICTORY switch lock, PRESET retrigger after release,
  short-dropout candidate retention
- Smoothing/slew-rate limiting, heartbeat, no writes before arm, disarm stops writes
- Background writer: latest-target overwrite, non-blocking enqueue, bounded retries,
  failure latch and clear
- Feature normalization, open/fist + pinch calibration, save/load, pinch-threshold
  persistence, calibration failure protection
- UI rendering (camera frame, calibration screen, no frame)
- MediaPipe + sample-image end-to-end run and PRESET triggering

## Verification status

Verification date: 2026-12-21.

Verified in the shared `common` environment on this machine:

- Full test suite passes (67 passed)
- Built-in in-memory simulator + sample images (VICTORY / OPEN PALM / FIST, etc.)
  end-to-end
- Calibration state and FOLLOW/PRESET UI snapshots
- O6 driver against an in-memory Modbus slave (including the read-response CRC fix)

Verified in the separate `linker-sim-mujoco` environment:

- `linker-sim-mujoco doctor` passes; LW-v0 2.0.0, MuJoCo 4.2.0, 1 s of simulation
  at about 15× real time on one CPU thread
- The `play` browser viewer loads; pressing `2` closes the right hand and increases
  contacts from 4 to 8
- `mujoco-studio --gfx web` opens the standalone O6 MJCF
- The pure-MuJoCo O6 minimal script runs open / close / pinch; close's thumb yaw
  stops at about 0.72 rad (command 1.2) because of contact, which is expected

**Not yet verified in this environment**:

- Live camera frames (the current command-line environment has no camera
  authorization; OpenCV reports `not authorized to capture video`)
- Real O6 serial communication (the sandbox does not allow opening `/dev/cu.*`; the
  machine currently shows only an Espressif USB JTAG/serial device, which may or may
  not be the RS485 adapter)
- Sim-to-real consistency; the equivalence between the pure-MuJoCo position drive
  and the official self-locking motor model

After connecting the real hand, run first:

```bash
./scripts/probe_hand.sh --list-ports
./scripts/probe_hand.sh --port /dev/cu.usbserial-XXXX
```

The read-only probe confirms slave ID `0x27`, 6 DoF, direction `R` and version
information before a `--port` demo is recommended. If the probe reports a direction
mismatch or no response, check USB-RS485 wiring, A/B polarity, 115200 8N1, slave ID
and whether another program holds the serial port.

## Project structure

```text
README.md           Chinese README
README.en.md        English README
gesture_hand/
  app.py            main program: CLI, event loop, keys, calibration, state machine wiring
  probe.py          read-only real-hand probe entry
  camera.py         camera / video / image input
  tracker.py        MediaPipe Hands wrapper, left/right selection, skeleton drawing
  features.py       6 raw features + normalization + calibration persistence
  calibration.py    open/fist/pinch calibration timing
  gestures.py       static gesture classifier + FOLLOW/PRESET event machine
  mapping.py        continuous signals → O6 raw 0..255 pose
  filters.py        One-Euro filter, slew-rate limiter
  controller.py     arm/send pacing/heartbeat/failure handling
  ui.py             OpenCV 1280×720 dashboard
  hand/
    base.py         joint order, pose validation, transport interface
    simulator.py    in-memory simulator
    background.py   real-hand background writer, latest target wins, bounded retries
    o6_rs485.py     O6 RS485 Modbus RTU driver
  protocol/
    modbus_rtu.py   pure-function encoding/decoding, CRC, exception/response validation
config/default.yaml
tests/
scripts/
docs/
  architecture.md   pipeline, state machine and safety design
  o6-rs485.md       register/protocol notes from the official SDK
sim/
  README.md                 simulation notes (Chinese)
  README.en.md              simulation notes (English)
  o6_mujoco_standalone.py   minimal pure MuJoCo + O6 script
third_party/        Apache-2.0 license copies for MediaPipe / MediaPipe Samples
THIRD_PARTY_NOTICES.md  third-party image, dependency and protocol notices
LICENSE             MIT license
.artifacts/samples/ sample gesture images (from MediaPipe example data)
```

## Notes and limitations

- This project targets a **right-hand 6-DoF O6**; the left hand (slave `0x28`) and
  direction validation exist in configuration but are not verified on hardware.
- It uses image-plane MediaPipe Hands landmarks, not true 3D hand reconstruction;
  strong backlight, occlusion, very fast motion and fingers held together can cause
  jitter. Filtering and soft limits are applied in the control layer.
- The current control loop is open-loop: the hand does not feed measured angles back
  into the vision/control loop; `read_angles` is used only for probing/diagnostics.
- Real-hand target writes run on a background thread; speed/torque configuration at
  arm time is still synchronous, so pressing SPACE may briefly wait or report a
  failure. The background thread waits for in-flight writes on exit, bounded by
  `hand.timeout`.
- Preset poses are fixed raw values and bypass soft limits; verify mechanical safety
  when changing them.
- Real-time operation works best on laptop power with other bandwidth/camera-heavy
  programs closed.
- Vendor manuals, the official SDK, grasp demos and alternative models are not
  redistributed in this repository (left locally and ignored); protocol notes are in
  [docs/o6-rs485.md](docs/o6-rs485.md), and the original SDK is at
  [linker-bot/linkerhand-python-sdk](https://github.com/linker-bot/linkerhand-python-sdk).
- `.artifacts/samples/` contains 10 MediaPipe sample images as end-to-end test
  fixtures (about 2.3 MB); exclude them in `.gitignore` if you do not want to
  redistribute them.
- The simulation study environment is a separate venv and directory; simulation
  results are for development and validation and do not represent real-hand
  performance. The real hand still needs its own direction, limit, speed and torque
  verification.
- The pure-MuJoCo O6 script uses MJCF position actuators, not the official motor
  model; use the official Linker Sim stack for higher-fidelity behavior.

## License / sources

- Original code and documentation in this repository are released under the
  **MIT License**; see [LICENSE](LICENSE).
- The Linker Hand O6 protocol and register table are summarized from Linker Bot's
  public documentation and Python SDK; this repository does not distribute the
  official SDK, manuals or drivers. See [docs/o6-rs485.md](docs/o6-rs485.md).
- Hand landmarks are provided by Google MediaPipe Hands (Apache-2.0); this project
  uses it as a dependency and does not embed its code.
- The 10 sample images under `.artifacts/samples/` and the dashboard screenshots in
  `docs/images/` that show them are from Google MediaPipe example resources and are
  used only as test fixtures and demos; they are **not** covered by this project's
  MIT license. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for sources,
  license copies and notes.
- The One-Euro filter follows Casiez, Roussel and Vogel, CHI 2012; the implementation
  is original code, cited in `THIRD_PARTY_NOTICES.md`.
