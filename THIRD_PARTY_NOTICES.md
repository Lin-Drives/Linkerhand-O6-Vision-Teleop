# Third-Party Notices

The original source code and documentation in this repository are licensed under
the MIT License (see [LICENSE](LICENSE)). The third-party assets and
dependencies below are **not** covered by that MIT license and remain under
their own terms. This file is provided for attribution and provenance; it is
not legal advice.

## MediaPipe sample images

The following files in `.artifacts/samples/` are unmodified copies of images
from Google's public MediaPipe sample assets. They are included only as
automated-test fixtures and for the screenshots in `docs/images/`.

| Local file | Original source |
|---|---|
| `victory.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/victory.jpg> |
| `thumbs_up.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/thumbs_up.jpg> |
| `pointing_up.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/pointing_up.jpg> |
| `rps_paper_103.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/paper/103.jpg> |
| `rps_paper_119.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/paper/119.jpg> |
| `rps_rock_133.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/rock/133.jpg> |
| `rps_rock_147.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/rock/147.jpg> |
| `rps_scissors_100.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/scissors/100.jpg> |
| `rps_scissors_104.jpg` | <https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/rps_data_sample/scissors/104.jpg> |
| `woman_hands.jpg` | <https://storage.googleapis.com/mediapipe-tasks/hand_landmarker/woman_hands.jpg> |

The screenshots `docs/images/dashboard-follow.png` and
`docs/images/dashboard-preset.png` were produced by this project and display
some of the sample images above; the imagery inside them remains third-party
material.

The MediaPipe project and the MediaPipe Samples repository are distributed
under the Apache License 2.0. Copies of their license texts are included here:

- [third_party/mediapipe/LICENSE](third_party/mediapipe/LICENSE)
- [third_party/mediapipe-samples/LICENSE](third_party/mediapipe-samples/LICENSE)

Source projects:

- <https://github.com/google-ai-edge/mediapipe>
- <https://github.com/google-ai-edge/mediapipe-samples>

If an individual image is governed by separate terms, those terms apply. If you
are a rights holder and believe an asset is used incorrectly, please open an
issue and it will be removed.

## Direct dependencies

These packages are not vendored in this repository; they are installed
separately and remain under their own licenses. Transitive dependencies are
likewise not vendored.

| Dependency | License |
|---|---|
| MediaPipe (`mediapipe`) | Apache-2.0 |
| OpenCV (`opencv-contrib-python`) | Apache-2.0 |
| NumPy (`numpy`) | BSD-3-Clause |
| PyYAML (`PyYAML`) | MIT |
| pyserial (`pyserial`) | BSD-3-Clause |
| pytest (`pytest`) | MIT |

## Linker Hand O6 protocol information

`docs/o6-rs485.md` summarizes public register and protocol information from
Linker Bot's official O6 documentation and Python SDK. No official SDK files,
manuals, or Windows driver are distributed in this repository. Linker Hand and
O6 are trademarks or product names of their respective owner.

## Linker Sim / O6 simulation assets

`sim/o6_mujoco_standalone.py` reuses the O6 open/close/pinch shaft target values
from Linker Sim's `linker_sim_mujoco.hand.PRESETS` (Apache-2.0,
<https://github.com/linker-bot/linker-sim-mujoco>). The script expects the
standalone O6 MJCF and meshes from
<https://github.com/linker-bot/linker-sim-assets> (tag `v2.0.0`, Apache-2.0),
which are installed locally under `/Users/hpp/Work/05_Tools/Simulation/` and
are **not** vendored in this repository. The full simulation environment has
its own licenses and third-party notices; see that checkout for details.

## Algorithms and references

The One-Euro smoothing implementation in `gesture_hand/filters.py` is original
code following the algorithm described in:

- G. Casiez, N. Roussel, D. Vogel, "1€ Filter: A Simple Speed-based Low-pass
  Filter for Noisy Input in Interactive Systems", CHI 2012,
  <https://doi.org/10.1145/2207676.2208639>
