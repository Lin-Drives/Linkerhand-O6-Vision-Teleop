"""Camera gesture teleoperation demo for a Linker Hand O6.

The module owns everything that is specific to the interactive application:
choosing a frame source, wiring the tracker, gesture engine, controller and
hand transport together, handling the keyboard, and drawing the dashboard.
The vision, mapping and protocol pieces stay in their own modules so they can
be tested without a window or a serial port.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

import cv2
import numpy as np

from . import __version__
from .calibration import CalibrationSession, CalibrationStatus
from .camera import CameraSource, ImageSource, VideoSource
from .config import AppConfig, ConfigError, load_config
from .controller import HandController
from .features import (
    CalibrationError,
    FeatureNormalizer,
    extract_raw_features,
    load_calibration,
    save_calibration,
)
from .gestures import GestureEngine, GestureEvent, classify_gesture
from .hand.base import HandError
from .hand.background import BackgroundHandDriver
from .hand.o6_rs485 import O6RS485Driver
from .hand.simulator import SimulatedHand
from .mapping import preset_pose, signals_to_raw_pose
from .tracker import HandObservation, HandTracker, draw_landmarks, select_hand
from .ui import UIState, render

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WINDOW_NAME = "Linker Hand O6 - Gesture Teleop"
SNAPSHOT_DIR = PROJECT_ROOT / ".artifacts" / "snapshots"

SELECTED_LANDMARK_COLOUR = (178, 240, 84)
OTHER_LANDMARK_COLOUR = (150, 150, 150)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gesture_hand",
        description=(
            "Control a Linker Hand O6 from hand gestures seen by the built-in "
            "camera.  Without a serial port the built-in simulator is used."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Dashboard keys:\n"
            "  SPACE  arm / pause output to the hand\n"
            "  C      start or cancel the open/fist/pinch calibration wizard\n"
            "  M      toggle FOLLOW / PRESET mode\n"
            "  S      save a dashboard screenshot\n"
            "  ESC/Q  quit (use Ctrl+C from a terminal if the window is hidden)\n"
            "\n"
            "Examples:\n"
            "  python -m gesture_hand\n"
            "  python -m gesture_hand --sim --image .artifacts/samples/victory.jpg --max-frames 2 --snapshot out.png\n"
            "  python -m gesture_hand --port /dev/cu.usbserial-XXXX --no-calibration\n"
            "  O6_PORT=/dev/cu.usbserial-XXXX python -m gesture_hand\n"
        ),
    )
    parser.add_argument(
        "--config",
        default=str(PROJECT_ROOT / "config" / "default.yaml"),
        help="YAML configuration file (default: config/default.yaml)",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--camera",
        type=int,
        metavar="INDEX",
        help="camera index; overrides camera.index (default: use the config value)",
    )
    source.add_argument("--image", metavar="PATH", help="still image source for demos and tests")
    source.add_argument("--video", metavar="PATH", help="video file source")

    device = parser.add_mutually_exclusive_group()
    device.add_argument(
        "--port",
        metavar="DEVICE",
        help="RS485 serial device, e.g. /dev/cu.usbserial-XXXX; overrides hand.port and O6_PORT",
    )
    device.add_argument(
        "--sim",
        action="store_true",
        help="force the built-in simulator even when a port is configured",
    )

    mirror = parser.add_mutually_exclusive_group()
    mirror.add_argument(
        "--mirror",
        dest="mirror",
        action="store_true",
        help="mirror frames before tracking (default for the camera comes from the config)",
    )
    mirror.add_argument(
        "--no-mirror",
        dest="mirror",
        action="store_false",
        help="do not mirror frames (also allowed for file sources)",
    )
    parser.set_defaults(mirror=None)

    parser.add_argument(
        "--any-hand",
        action="store_true",
        help="accept whichever hand is detected instead of tracker.hand",
    )
    parser.add_argument(
        "--start-mode",
        choices=("follow", "preset"),
        help="initial control mode; overrides gestures.initial_mode",
    )
    parser.add_argument(
        "--no-calibration",
        action="store_true",
        help="ignore the saved calibration JSON for this run (built-in ranges are used)",
    )
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="start with the open/fist/pinch calibration wizard (hand output stays paused)",
    )
    parser.add_argument(
        "--auto-arm",
        action="store_true",
        help="arm immediately, including for a real hand; the simulator is armed by default",
    )
    parser.add_argument(
        "--speed",
        type=int,
        metavar="0..255",
        help="override hand.speed when arming",
    )
    parser.add_argument(
        "--torque",
        type=int,
        metavar="0..255",
        help="override hand.torque when arming",
    )
    parser.add_argument(
        "--no-display",
        action="store_true",
        help="run without an OpenCV window (use --max-frames/--max-seconds for a camera)",
    )
    parser.add_argument("--max-frames", type=int, help="stop after this many processed frames")
    parser.add_argument("--max-seconds", type=float, help="stop after this many seconds")
    parser.add_argument(
        "--snapshot",
        metavar="PATH",
        help="save the last rendered dashboard frame (PNG by default)",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="list serial ports and exit",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="print extra diagnostics")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def validate_arguments(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.max_frames is not None and args.max_frames <= 0:
        parser.error("--max-frames must be > 0")
    if args.max_seconds is not None and args.max_seconds <= 0:
        parser.error("--max-seconds must be > 0")
    for name in ("speed", "torque"):
        value = getattr(args, name)
        if value is not None and not 0 <= value <= 255:
            parser.error(f"--{name} must be 0..255")

    camera_selected = args.image is None and args.video is None
    if args.no_display and camera_selected:
        if args.max_frames is None and args.max_seconds is None:
            parser.error(
                "--no-display with the camera needs --max-frames or --max-seconds"
            )
    if args.no_display and args.image is not None:
        if args.max_frames is None and args.max_seconds is None:
            # A still image would otherwise spin forever without a window.
            args.max_frames = 1


def list_serial_ports() -> int:
    try:
        from serial.tools import list_ports
    except ImportError:
        print("pyserial is not installed; cannot list serial ports", file=sys.stderr)
        return 1
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return 0
    for port in ports:
        print(f"{port.device}\t{port.description}\t{port.hwid}")
    return 0


def apply_overrides(config: AppConfig, args: argparse.Namespace) -> None:
    if args.camera is not None:
        config.camera.index = int(args.camera)
    if args.any_hand:
        config.tracker.hand = "any"
    if args.speed is not None:
        config.hand.speed = int(args.speed)
    if args.torque is not None:
        config.hand.torque = int(args.torque)
    if args.start_mode is not None:
        config.gestures.initial_mode = args.start_mode


# ---------------------------------------------------------------------------
# Runtime
# ---------------------------------------------------------------------------
class Demo:
    def __init__(self, config: AppConfig, args: argparse.Namespace) -> None:
        self.config = config
        self.args = args
        self.state = UIState()

        self.source_kind = (
            "image" if args.image else "video" if args.video else "camera"
        )
        if args.mirror is not None:
            self.mirror = bool(args.mirror)
        elif self.source_kind == "camera":
            self.mirror = bool(config.camera.mirror)
        else:
            self.mirror = False

        # Configuration precedence for the serial device:
        #   --sim  >  --port  >  O6_PORT  >  hand.port  >  simulator
        if args.sim:
            port: Optional[str] = None
        else:
            port = args.port or os.environ.get("O6_PORT") or config.hand.port
            port = port.strip() if isinstance(port, str) else port
            port = port or None
        self.port = port
        self.driver_is_sim = self.port is None
        self.driver_label = "SIMULATOR" if self.driver_is_sim else "O6 RS485"

        self.hand_preference = config.tracker.hand
        self.source = None
        self.tracker = None
        self.driver = None
        self.controller: Optional[HandController] = None
        self.engine: Optional[GestureEngine] = None
        self.normalizer: Optional[FeatureNormalizer] = None
        self.calibration_source = "default ranges"
        self.calibration_path: Optional[Path] = None

        self._calibration: Optional[CalibrationSession] = None
        self._armed = False
        self._running = True
        self._window_created = False
        self._last_frame_time: Optional[float] = None
        self._fps = 0.0
        self._last_hand_seen: Optional[float] = None
        self._message = ""
        self._message_until = 0.0
        self._event_text = ""
        self._event_until = 0.0
        self._frames = 0
        self._commands = 0
        self._snapshot_frame: Optional[np.ndarray] = None

    # -- setup ----------------------------------------------------------
    def run(self) -> int:
        try:
            self._open()
            return self._loop()
        finally:
            self._close()

    def _open(self) -> None:
        config = self.config
        args = self.args

        if (
            self.hand_preference in ("left", "right")
            and self.hand_preference != config.hand.side
        ):
            print(
                "warning: tracker.hand="
                f"{self.hand_preference!r} but hand.side={config.hand.side!r}; "
                "the tracked hand and the physical hand should match.",
                file=sys.stderr,
            )

        self.normalizer, self.calibration_source, self.calibration_path = (
            self._load_normalizer()
        )

        self.source = self._make_source()
        self.source.open()
        self.state.source_label = self.source.name

        self.tracker = HandTracker(
            config.tracker, static_image_mode=self.source_kind == "image"
        )

        self.driver = self._make_driver()
        self.driver.open()
        if not self.driver_is_sim:
            info = self.driver.identify(expected_side=config.hand.side)
            print(info.summary())
            print(f"Serial port: {self.port} @ {config.hand.baudrate} baud")
        else:
            print("Using the built-in hand simulator (no serial output).")

        self.controller = HandController(
            self.driver,
            config.controller,
            preset_pose(config.hand, config.hand.startup_pose),
        )
        self.engine = GestureEngine(config.gestures)

        print(
            f"Source: {self.source.name} ({self.source_kind}); "
            f"mirror={self.mirror}; tracking={self.hand_preference}"
        )
        print(f"Calibration ranges: {self.calibration_source}")

        if not args.no_display:
            try:
                cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
                cv2.resizeWindow(WINDOW_NAME, 1280, 720)
            except cv2.error as exc:  # pragma: no cover - depends on the desktop
                raise RuntimeError(
                    "could not open an OpenCV window. If this machine has no "
                    "display, rerun with --no-display."
                ) from exc
            self._window_created = True

        now = time.perf_counter()
        if args.calibrate:
            self._start_calibration(now)
        elif self.driver_is_sim or args.auto_arm:
            self._arm(now)

    def _load_normalizer(self):
        config = self.config
        fallback = FeatureNormalizer.from_ranges(config.features.feature_ranges())
        path: Optional[Path] = None
        if config.features.calibration_file:
            candidate = Path(config.features.calibration_file).expanduser()
            if not candidate.is_absolute():
                candidate = PROJECT_ROOT / candidate
            path = candidate

        if path is None:
            return fallback, "default ranges", path
        if self.args.no_calibration:
            if path.exists():
                print(f"Ignoring saved calibration: {path}")
            return fallback, "default ranges", path
        if not path.exists():
            return fallback, "default ranges", path
        try:
            normalizer = load_calibration(path)
        except Exception as exc:  # malformed file, permissions, bad JSON
            print(
                f"warning: could not load calibration {path}: {exc}; "
                "using built-in ranges",
                file=sys.stderr,
            )
            return fallback, "default ranges", path
        if normalizer is None:
            return fallback, "default ranges", path
        if normalizer.pinch_threshold is not None:
            config.gestures.thresholds.pinch_ratio = float(
                normalizer.pinch_threshold
            )
        print(f"Loaded calibration: {path}")
        if normalizer.pinch_threshold is not None:
            print(f"Pinch threshold: {normalizer.pinch_threshold:.3f}")
        return normalizer, "personal calibration", path

    def _make_source(self):
        if self.source_kind == "image":
            return ImageSource(self.args.image)
        if self.source_kind == "video":
            return VideoSource(self.args.video)
        return CameraSource(self.config.camera)

    def _make_driver(self):
        if self.driver_is_sim:
            return SimulatedHand(verbose=self.args.verbose)
        config = self.config
        driver = O6RS485Driver(
            port=self.port,
            slave_id=config.hand.slave_id,
            baudrate=config.hand.baudrate,
            timeout=config.hand.timeout,
            frame_gap=config.hand.frame_gap,
            expected_side=config.hand.side,
        )
        # Target writes are moved off the camera/render thread; a slow or lost
        # reply now costs latency, not a frozen dashboard.  Reads and identity
        # probing still go straight to the serial driver.
        return BackgroundHandDriver(
            driver,
            retries=config.hand.write_retries,
            retry_delay=config.hand.write_retry_delay,
        )

    # -- main loop ------------------------------------------------------
    def _loop(self) -> int:
        args = self.args
        start = time.perf_counter()
        read_failures = 0

        try:
            while self._running:
                if args.max_seconds is not None:
                    if time.perf_counter() - start >= float(args.max_seconds):
                        break
                if args.max_frames is not None and self._frames >= args.max_frames:
                    break

                frame = self.source.read()
                if frame is None:
                    if self.source_kind == "camera" and read_failures < 10:
                        read_failures += 1
                        time.sleep(0.03)
                        continue
                    print("Input source ended.")
                    break
                read_failures = 0

                now = time.perf_counter()
                if self._last_frame_time is not None:
                    dt = now - self._last_frame_time
                    if dt > 0:
                        instant = min(240.0, 1.0 / dt)
                        self._fps = (
                            instant
                            if self._fps <= 0
                            else 0.9 * self._fps + 0.1 * instant
                        )
                self._last_frame_time = now

                canvas = self._process_frame(frame, now)
                self._frames += 1
                self._snapshot_frame = canvas

                if not args.no_display:
                    cv2.imshow(WINDOW_NAME, canvas)
                    key = cv2.waitKey(1) & 0xFF
                    self._handle_key(key, now, canvas)
                    if self._running:
                        try:
                            if (
                                cv2.getWindowProperty(
                                    WINDOW_NAME, cv2.WND_PROP_VISIBLE
                                )
                                < 1
                            ):
                                self._running = False
                        except cv2.error:
                            pass
        except KeyboardInterrupt:
            print("\nInterrupted.")
            return 130

        if self._frames == 0:
            print("No frames were processed.")
        return 0

    # -- per-frame processing -------------------------------------------
    def _process_frame(self, frame: np.ndarray, now: float) -> np.ndarray:
        config = self.config
        if self.mirror:
            frame = cv2.flip(frame, 1)

        detection_frame = frame
        height, width = frame.shape[:2]
        process_width = int(config.camera.process_width)
        if process_width > 0 and width > process_width:
            new_height = max(1, int(round(height * process_width / float(width))))
            detection_frame = cv2.resize(
                frame,
                (process_width, new_height),
                interpolation=cv2.INTER_AREA,
            )

        rgb = cv2.cvtColor(detection_frame, cv2.COLOR_BGR2RGB)
        observations: List[HandObservation] = self.tracker.process(rgb)
        selected = select_hand(observations, self.hand_preference)

        raw = None
        pose = None
        gesture = None
        if selected is not None:
            det_height, det_width = detection_frame.shape[:2]
            points = selected.image_landmarks[:, :2] * np.array(
                [det_width, det_height], dtype=float
            )
            raw = extract_raw_features(points)
            pose = self.normalizer.normalize(raw)
            gesture = classify_gesture(pose, config.gestures.thresholds)
            self._last_hand_seen = now

        if config.runtime.show_landmarks:
            for observation in observations:
                if observation is selected:
                    draw_landmarks(
                        frame,
                        observation,
                        color=SELECTED_LANDMARK_COLOUR,
                        thickness=2,
                    )
                else:
                    draw_landmarks(
                        frame,
                        observation,
                        color=OTHER_LANDMARK_COLOUR,
                        thickness=1,
                    )

        event: Optional[GestureEvent] = None
        allow_send = False

        if self._calibration is not None:
            status: CalibrationStatus = self._calibration.update(now, raw)
            if status.finished:
                self._finish_calibration(status, now)
                self.state.calibration = None
            else:
                self.state.calibration = status
            allow_send = False
        else:
            self.state.calibration = None
            if self._armed:
                event = self.engine.update(
                    gesture, raw.pinch_ratio if raw is not None else 0.0, now
                )
                if event is not None:
                    self._handle_event(event, now)
            else:
                # Preview: no mode changes or presets, but keep timers reset.
                self.engine.update(None, 0.0, now)

            if self.engine.mode == "follow" and pose is not None:
                self.controller.set_target_raw(
                    signals_to_raw_pose(pose.extension, config.hand)
                )
            elif (
                event is not None
                and event.kind == "preset"
                and event.preset is not None
            ):
                self.controller.set_target_raw(
                    preset_pose(config.hand, event.preset)
                )
            allow_send = self._armed

        try:
            sent = self.controller.update(now, allow_send=allow_send)
            if sent is not None:
                self._commands += 1
        except Exception as exc:  # keep the window alive and stop sending
            self._handle_hand_failure(exc, now)
        else:
            poll = getattr(self.driver, "poll_failure", None)
            failure = poll() if callable(poll) else None
            if failure is not None and self._armed:
                self._handle_hand_failure(failure, now)

        self._update_state(now, observations, selected, gesture)
        return render(frame, self.state)

    def _update_state(
        self,
        now: float,
        observations: Sequence[HandObservation],
        selected: Optional[HandObservation],
        gesture: Optional[str],
    ) -> None:
        state = self.state
        state.mode = self.engine.mode
        state.armed = self._armed
        state.driver_label = self.driver_label
        state.source_label = self.source.name
        state.fps = self._fps
        state.show_fps = bool(self.config.runtime.show_fps)
        state.calibration_source = self.calibration_source
        state.paused_for_calibration = self._calibration is not None

        if selected is not None:
            state.hand_detected = True
            state.hand_label = selected.label
            state.hand_score = float(selected.score)
        else:
            state.hand_detected = False
            state.hand_label = ""
            state.hand_score = 0.0
        state.gesture = gesture

        state.joint_values = [
            float(value) for value in self.controller.output_normalized
        ]
        state.joint_raw = self.controller.current_raw

        state.event_text = self._event_text if now < self._event_until else ""
        state.event_text = state.event_text.upper()

        hint = self._hint_text(now, observations, selected)
        if self._message and now < self._message_until:
            state.message = self._message
        else:
            state.message = hint

        hold_label, hold_progress = self._hold_feedback(now, selected, gesture)
        state.hold_label = hold_label
        state.hold_progress = hold_progress

    def _hint_text(
        self,
        now: float,
        observations: Sequence[HandObservation],
        selected: Optional[HandObservation],
    ) -> str:
        if selected is not None:
            return ""
        preference = self.hand_preference
        if observations:
            if preference in ("left", "right"):
                return (
                    f"No {preference} hand in view - show your {preference} hand"
                )
            return "Show a hand in view"
        if (
            self._last_hand_seen is None
            or now - self._last_hand_seen >= float(self.config.runtime.loss_timeout)
        ):
            if preference in ("left", "right"):
                return f"Show your {preference} hand in the camera"
            return "Show a hand in the camera"
        return ""

    def _hold_feedback(
        self,
        now: float,
        selected: Optional[HandObservation],
        gesture: Optional[str],
    ) -> tuple:
        if (
            not self._armed
            or self._calibration is not None
            or selected is None
            or gesture is None
        ):
            return None, 0.0
        candidate = self.engine.candidate
        if candidate is None or candidate != gesture:
            return None, 0.0

        switch_gesture = self.config.gestures.switch_gesture
        if candidate == switch_gesture:
            if self.engine.switch_locked:
                return None, 0.0
            duration = float(self.config.gestures.hold_switch)
            label = (
                f"Hold {candidate.replace('_', ' ').upper()} to switch mode"
            )
        elif self.engine.mode == "preset" and candidate in self.config.gestures.presets:
            if candidate == self.engine.last_preset:
                return None, 0.0
            preset = self.config.gestures.presets[candidate]
            duration = float(self.config.gestures.hold_preset)
            label = (
                f"Hold {candidate.replace('_', ' ').upper()} "
                f"to trigger {preset.upper()}"
            )
        else:
            return None, 0.0

        progress = (now - self.engine.candidate_since) / max(duration, 1e-9)
        return label, min(1.0, max(0.0, progress))

    # -- state transitions ----------------------------------------------
    def _handle_hand_failure(self, exc: BaseException, now: float) -> None:
        """Stop sending after an exhausted serial retry budget."""

        self._disarm(now, announce=False)
        self._set_message(f"Hand write failed: {exc}", now, 6.0)
        print(f"error: hand write failed: {exc}", file=sys.stderr)
        if self.args.verbose:
            traceback.print_exc()

    def _handle_event(self, event: GestureEvent, now: float) -> None:
        if event.kind == "mode_switch":
            self._set_event(f"MODE -> {event.mode.upper()}", now)
            print(f"mode -> {event.mode} (held {event.gesture})")
        elif event.kind == "preset":
            self._set_event(f"PRESET {str(event.preset).upper()}", now)
            print(f"preset -> {event.preset} (held {event.gesture})")

    def _handle_key(self, key: int, now: float, canvas: np.ndarray) -> None:
        if key in (255, -1):
            return
        char = chr(key).lower() if 32 <= key < 127 else ""
        if key == 27 or char == "q":
            self._running = False
        elif key == 32:
            if self._calibration is not None:
                self._set_message(
                    "Calibration in progress - press C to cancel", now, 3.0
                )
            elif self._armed:
                self._disarm(now, announce=True)
            else:
                self._arm(now)
        elif char == "c":
            self._start_calibration(now)
        elif char == "m":
            if self._calibration is not None:
                self._set_message(
                    "Calibration in progress - press C to cancel", now, 3.0
                )
            else:
                mode = self.engine.toggle_mode()
                self._set_event(f"MODE -> {mode.upper()}", now)
                print(f"mode -> {mode}")
        elif char == "s":
            self._save_manual_snapshot(canvas, now)

    def _arm(self, now: Optional[float] = None) -> bool:
        if self.controller is None or self.engine is None:
            return False
        if now is None:
            now = time.perf_counter()
        try:
            clear_failure = getattr(self.driver, "clear_failure", None)
            if callable(clear_failure):
                clear_failure()
            self.driver.configure_motion(
                int(self.config.hand.speed), int(self.config.hand.torque)
            )
            self.controller.arm()
        except Exception as exc:
            self._disarm(now, announce=False)
            self._set_message(f"Could not arm the hand: {exc}", now, 6.0)
            print(f"error: could not arm the hand: {exc}", file=sys.stderr)
            return False
        self._armed = True
        self.engine.reset_candidate()
        self._set_event("ARMED", now)
        print("Armed: commands are now sent to the hand.")
        return True

    def _disarm(self, now: Optional[float] = None, announce: bool = True) -> None:
        was_armed = self._armed
        if self.controller is not None:
            self.controller.disarm()
        cancel_pending = getattr(self.driver, "cancel_pending", None)
        if callable(cancel_pending):
            cancel_pending()
        self._armed = False
        if self.engine is not None:
            self.engine.reset_candidate()
        if now is not None and announce and was_armed:
            self._set_event("PAUSED", now)
            print("Paused: output stopped; the hand holds its last commanded pose.")

    def _start_calibration(self, now: float) -> None:
        if not self.config.runtime.enable_calibration:
            self._set_message(
                "Calibration is disabled by runtime.enable_calibration", now, 4.0
            )
            return
        if self._calibration is not None:
            self._calibration = None
            self.state.calibration = None
            self.engine.reset_candidate()
            self._set_event("CALIBRATION CANCELLED", now)
            print("Calibration cancelled.")
            return
        if self._armed:
            self._disarm(now, announce=False)
        if self.controller is not None:
            self.controller.disarm()
        if self.engine is not None:
            self.engine.reset_candidate()
        self._calibration = CalibrationSession(start_time=now)
        self.state.calibration = None
        self._set_event("CALIBRATING", now)
        print(
            "Calibration started: hold the hand OPEN, then make a FIST, "
            "then an OK pinch (thumb and index tips together)."
        )

    def _finish_calibration(self, status: CalibrationStatus, now: float) -> None:
        session = self._calibration
        self._calibration = None
        self.state.calibration = None
        if session is None:
            return
        try:
            normalizer, note = session.captured.build_normalizer(
                fallback=self.normalizer,
                expect_pinch=True,
            )
        except CalibrationError as exc:
            self._set_message(f"Calibration failed: {exc}", now, 8.0)
            print(f"Calibration failed: {exc}", file=sys.stderr)
            return

        self.normalizer = normalizer
        self.calibration_source = "personal calibration"
        if normalizer.pinch_threshold is None:
            # The pinch phase was not usable; keep the threshold that was in
            # effect (the default or a previous calibration) and persist it.
            normalizer.pinch_threshold = float(
                self.config.gestures.thresholds.pinch_ratio
            )
        else:
            self.config.gestures.thresholds.pinch_ratio = float(
                normalizer.pinch_threshold
            )
        save_problem: Optional[str] = None
        if self.calibration_path is not None:
            try:
                save_calibration(
                    self.calibration_path,
                    normalizer,
                    {
                        "open": int(status.open_samples),
                        "fist": int(status.fist_samples),
                        "pinch": int(status.pinch_samples),
                    },
                )
                print(f"Saved calibration: {self.calibration_path}")
            except Exception as exc:
                save_problem = str(exc)
                print(
                    f"error: calibration applied but could not be saved: {exc}",
                    file=sys.stderr,
                )
        else:
            save_problem = "features.calibration_file is not configured"

        if note:
            print(f"Calibration note: {note}")
        print(f"Pinch threshold: {normalizer.pinch_threshold:.3f}")
        print(
            "Calibration applied. Output is still paused; press SPACE to arm."
        )

        if note:
            self._set_message(
                "Calibration applied; some values use fallbacks (see console)",
                now,
                6.0,
            )
        elif save_problem:
            self._set_message(
                "Calibration applied in memory; saving failed (see console)",
                now,
                6.0,
            )
        else:
            self._set_message("Calibration applied - press SPACE to arm", now, 6.0)
        self._set_event("CALIBRATED", now)
        self.engine.reset_candidate()

    # -- notifications and snapshots ------------------------------------
    def _set_message(self, text: str, now: float, seconds: float) -> None:
        self._message = text
        self._message_until = now + max(0.0, seconds)
        # Keep the dashboard state in sync immediately (also useful outside
        # the frame loop, e.g. while opening the app and in tests).
        self.state.message = text

    def _set_event(self, text: str, now: float, seconds: float = 2.5) -> None:
        self._event_text = text.upper()
        self._event_until = now + max(0.0, seconds)
        self.state.event_text = self._event_text

    def _save_frame(self, frame: Optional[np.ndarray], path: Path) -> bool:
        if frame is None:
            print("Nothing to save: no frame was rendered.", file=sys.stderr)
            return False
        if not path.suffix:
            path = path.with_suffix(".png")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            ok = cv2.imwrite(str(path), frame)
        except Exception as exc:
            print(f"error: could not save snapshot {path}: {exc}", file=sys.stderr)
            return False
        if not ok:
            print(f"error: OpenCV could not write snapshot {path}", file=sys.stderr)
            return False
        print(f"Snapshot saved: {path.resolve()}")
        return True

    def _save_manual_snapshot(self, canvas: np.ndarray, now: float) -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S%f")[:-3]
        path = SNAPSHOT_DIR / f"snapshot-{stamp}.png"
        if self._save_frame(canvas, path):
            self._set_message("Snapshot saved", now, 2.5)

    # -- shutdown -------------------------------------------------------
    def _close(self) -> None:
        if self.args.snapshot and self._snapshot_frame is not None:
            self._save_frame(
                self._snapshot_frame, Path(self.args.snapshot).expanduser()
            )
        if self._window_created:
            try:
                cv2.destroyAllWindows()
                cv2.waitKey(1)
            except cv2.error:
                pass
            self._window_created = False
        if self.tracker is not None:
            try:
                self.tracker.close()
            except Exception:
                pass
        if self.source is not None:
            try:
                self.source.close()
            except Exception:
                pass
        if self.driver is not None:
            try:
                self.driver.close()
            except Exception as exc:
                print(f"warning: error while closing the hand: {exc}", file=sys.stderr)
        if self._frames:
            print(
                f"Processed {self._frames} frame(s); "
                f"sent {self._commands} command(s)."
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_ports:
        return list_serial_ports()
    validate_arguments(parser, args)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    apply_overrides(config, args)

    demo = Demo(config, args)
    try:
        return demo.run()
    except (HandError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        if args.verbose:
            traceback.print_exc()
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
