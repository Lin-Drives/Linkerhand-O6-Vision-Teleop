"""Configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from .hand.base import JOINT_NAMES


class ConfigError(ValueError):
    """Raised for malformed or inconsistent configuration."""


def _load_section(cls: Any, data: Optional[Dict[str, Any]]) -> Any:
    """Instantiate a dataclass section, rejecting unknown keys."""

    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"configuration section {cls.__name__} must be a mapping")

    # Dataclass fields keep their default/default_factory values.  Explicit
    # values from YAML are simply assigned over them.
    instance = cls()
    valid = {f.name for f in fields(cls)}
    unknown = set(data) - valid
    if unknown:
        raise ConfigError(
            f"unknown key(s) in {cls.__name__}: {', '.join(sorted(unknown))}"
        )
    for key, value in data.items():
        setattr(instance, key, value)
    if hasattr(instance, "validate"):
        instance.validate()
    return instance


@dataclass
class CameraConfig:
    index: int = 0
    width: int = 1280
    height: int = 720
    fps: int = 30
    process_width: int = 640
    mirror: bool = True

    def validate(self) -> None:
        if int(self.width) <= 0 or int(self.height) <= 0:
            raise ConfigError("camera.width and camera.height must be positive")
        if int(self.fps) <= 0:
            raise ConfigError("camera.fps must be positive")
        if int(self.process_width) < 0:
            raise ConfigError("camera.process_width must be >= 0 (0 disables resizing)")


@dataclass
class TrackerConfig:
    model_complexity: int = 0
    max_num_hands: int = 2
    hand: str = "right"
    min_detection_confidence: float = 0.6
    min_tracking_confidence: float = 0.5

    def validate(self) -> None:
        if self.hand.lower() not in ("right", "left", "any"):
            raise ConfigError("tracker.hand must be right, left or any")
        if self.model_complexity not in (0, 1):
            raise ConfigError("tracker.model_complexity must be 0 or 1")
        if self.max_num_hands not in (1, 2):
            raise ConfigError("tracker.max_num_hands must be 1 or 2")
        for name in ("min_detection_confidence", "min_tracking_confidence"):
            value = getattr(self, name)
            if not 0.0 <= float(value) <= 1.0:
                raise ConfigError(f"tracker.{name} must be in 0..1")


@dataclass
class FeatureConfig:
    # Raw, un-normalised signal ranges.  These are intentionally explicit:
    # the default values work for many adult hands, but calibration records the
    # actual endpoints for the person using the demo.
    finger_ratio: Tuple[float, float] = (0.52, 0.98)
    thumb_extension_deg: Tuple[float, float] = (100.0, 170.0)
    thumb_abd_deg: Tuple[float, float] = (8.0, 55.0)
    calibration_file: Optional[str] = "config/calibration.json"

    def validate(self) -> None:
        for name in ("finger_ratio", "thumb_extension_deg", "thumb_abd_deg"):
            pair = getattr(self, name)
            if len(pair) != 2 or not float(pair[0]) < float(pair[1]):
                raise ConfigError(f"features.{name} must be [low, high] with low < high")

    def feature_ranges(self) -> List[Tuple[float, float]]:
        """Ranges in the canonical six-joint order."""

        return [
            tuple(map(float, self.thumb_extension_deg)),
            tuple(map(float, self.thumb_abd_deg)),
            tuple(map(float, self.finger_ratio)),
            tuple(map(float, self.finger_ratio)),
            tuple(map(float, self.finger_ratio)),
            tuple(map(float, self.finger_ratio)),
        ]


@dataclass
class GestureThresholds:
    extended: float = 0.80
    # Slightly above the half-way point: a real "curled" finger still has some
    # MCP bend and does not reach zero extension.  The gap to ``extended``
    # keeps ambiguous half-curled fingers from firing a gesture.
    flexed: float = 0.62
    pinch_ratio: float = 0.30

    def validate(self) -> None:
        if not float(self.flexed) < float(self.extended):
            raise ConfigError("gestures.thresholds.flexed must be < extended")
        if float(self.pinch_ratio) <= 0.0:
            raise ConfigError("gestures.thresholds.pinch_ratio must be positive")


@dataclass
class GestureConfig:
    switch_gesture: str = "victory"
    hold_switch: float = 0.80
    hold_preset: float = 0.35
    release_absent: float = 0.40
    candidate_grace: float = 0.15
    initial_mode: str = "follow"
    thresholds: GestureThresholds = field(default_factory=GestureThresholds)
    presets: Dict[str, str] = field(
        default_factory=lambda: {
            "open_palm": "open",
            "fist": "fist",
            "point": "point",
            "ok": "ok",
        }
    )

    def validate(self) -> None:
        if self.initial_mode not in ("follow", "preset"):
            raise ConfigError("gestures.initial_mode must be follow or preset")
        if self.switch_gesture not in ("victory", "ok", "point", "fist", "open_palm"):
            raise ConfigError("gestures.switch_gesture is not a known gesture")
        if float(self.hold_switch) <= 0 or float(self.hold_preset) <= 0:
            raise ConfigError("gesture hold durations must be positive")
        for gesture, preset in self.presets.items():
            if gesture not in ("open_palm", "fist", "point", "ok", "victory"):
                raise ConfigError(f"unknown preset-trigger gesture: {gesture}")
            if preset not in ("open", "fist", "point", "ok"):
                raise ConfigError(f"unknown hand preset: {preset}")


@dataclass
class ControllerConfig:
    min_cutoff: float = 1.8
    beta: float = 2.0
    d_cutoff: float = 1.0
    max_rate: float = 4.0
    heartbeat: float = 0.25
    min_command_interval: float = 0.035

    def validate(self) -> None:
        if float(self.min_cutoff) <= 0 or float(self.d_cutoff) <= 0:
            raise ConfigError("controller one-euro cutoffs must be positive")
        if float(self.beta) < 0 or float(self.max_rate) <= 0:
            raise ConfigError("controller.beta must be >= 0 and max_rate > 0")
        if float(self.heartbeat) <= 0:
            raise ConfigError("controller.heartbeat must be positive")


@dataclass
class HandConfig:
    side: str = "right"
    # Serial device for the real hand, e.g. /dev/cu.usbserial-XXXX.  ``None``
    # selects the built-in simulator in the demo app.  A string containing only
    # whitespace is treated as ``None`` as well.
    port: Optional[str] = None
    slave_id: int = 0x27
    baudrate: int = 115200
    timeout: float = 0.15
    frame_gap: float = 0.030
    # A failed serial write is retried before the app disarms.  Writes run on
    # a worker thread, so retries do not stall the camera/render loop.
    write_retries: int = 2
    write_retry_delay: float = 0.05
    speed: int = 150
    torque: int = 100
    startup_pose: str = "open"
    soft_limits: Dict[str, List[int]] = field(
        default_factory=lambda: {
            "thumb_flex": [102, 255],
            "thumb_abd": [18, 70],
            "index": [0, 255],
            "middle": [0, 255],
            "ring": [0, 255],
            "pinky": [0, 255],
        }
    )
    presets: Dict[str, List[int]] = field(
        default_factory=lambda: {
            "open": [255, 70, 255, 255, 255, 255],
            "fist": [102, 18, 0, 0, 0, 0],
            "point": [125, 18, 255, 0, 0, 0],
            "ok": [96, 100, 118, 250, 250, 250],
        }
    )

    def validate(self) -> None:
        if self.side.lower() not in ("left", "right"):
            raise ConfigError("hand.side must be left or right")
        if self.port is not None:
            if not isinstance(self.port, str):
                raise ConfigError("hand.port must be a string or null")
            self.port = self.port.strip() or None
        if not 0 <= int(self.slave_id) <= 247:
            raise ConfigError("hand.slave_id must be 0..247")
        if not 0 <= int(self.write_retries) <= 10:
            raise ConfigError("hand.write_retries must be 0..10")
        if float(self.write_retry_delay) < 0:
            raise ConfigError("hand.write_retry_delay must be >= 0")
        if int(self.speed) < 0 or int(self.speed) > 255:
            raise ConfigError("hand.speed must be 0..255")
        if int(self.torque) < 0 or int(self.torque) > 255:
            raise ConfigError("hand.torque must be 0..255")
        if self.startup_pose not in self.presets:
            raise ConfigError("hand.startup_pose must name one of hand.presets")
        for joint, pair in self.soft_limits.items():
            if joint not in JOINT_NAMES:
                raise ConfigError(f"hand.soft_limits has unknown joint {joint}")
            if len(pair) != 2 or not 0 <= int(pair[0]) <= 255 or not 0 <= int(pair[1]) <= 255:
                raise ConfigError(f"hand.soft_limits.{joint} must be two values in 0..255")
            if int(pair[0]) > int(pair[1]):
                raise ConfigError(f"hand.soft_limits.{joint} must be [low, high]")
        missing = set(JOINT_NAMES) - set(self.soft_limits)
        if missing:
            raise ConfigError(f"hand.soft_limits is missing {', '.join(sorted(missing))}")
        for name, pose in self.presets.items():
            if len(pose) != 6:
                raise ConfigError(f"hand.presets.{name} must have 6 values")
            for value in pose:
                if not 0 <= int(value) <= 255:
                    raise ConfigError(f"hand.presets.{name} values must be 0..255")
        default_id = 0x28 if self.side.lower() == "left" else 0x27
        if int(self.slave_id) != default_id:
            # It is legal to use a custom address, but silently using the wrong
            # default is a common setup mistake, so make it visible.
            print(
                f"warning: hand.side={self.side} normally uses slave id "
                f"0x{default_id:02X}, configured 0x{int(self.slave_id):02X}"
            )


@dataclass
class RuntimeConfig:
    loss_timeout: float = 0.35
    show_landmarks: bool = True
    show_fps: bool = True
    enable_calibration: bool = True

    def validate(self) -> None:
        if float(self.loss_timeout) < 0:
            raise ConfigError("runtime.loss_timeout must be >= 0")


@dataclass
class AppConfig:
    camera: CameraConfig
    tracker: TrackerConfig
    features: FeatureConfig
    gestures: GestureConfig
    controller: ControllerConfig
    hand: HandConfig
    runtime: RuntimeConfig

    def validate(self) -> None:
        self.camera.validate()
        self.gestures.thresholds.validate()
        self.hand.validate()
        self.tracker.validate()
        self.features.validate()
        self.controller.validate()
        self.runtime.validate()


@dataclass
class _RootConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    features: FeatureConfig = field(default_factory=FeatureConfig)
    gestures: GestureConfig = field(default_factory=GestureConfig)
    controller: ControllerConfig = field(default_factory=ControllerConfig)
    hand: HandConfig = field(default_factory=HandConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)


def _build_gestures(data: Dict[str, Any]) -> GestureConfig:
    thresholds_data = data.get("thresholds")
    thresholds = _load_section(GestureThresholds, thresholds_data)
    payload = {k: v for k, v in data.items() if k != "thresholds"}
    payload["thresholds"] = thresholds
    return _load_section(GestureConfig, payload)


def _build_features(data: Dict[str, Any]) -> FeatureConfig:
    feature = _load_section(FeatureConfig, data)
    for name in ("finger_ratio", "thumb_extension_deg", "thumb_abd_deg"):
        setattr(feature, name, tuple(getattr(feature, name)))
    feature.validate()
    return feature


def load_config(path: Optional[str] = None) -> AppConfig:
    """Load a YAML file over built-in defaults.

    Passing ``None`` returns the defaults.  Keys not present in the file keep
    their dataclass defaults; unknown keys are rejected.
    """

    data: Dict[str, Any] = {}
    if path is not None:
        config_path = Path(path)
        if not config_path.exists():
            raise ConfigError(f"config file not found: {config_path}")
        with config_path.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle) or {}
        if not isinstance(loaded, dict):
            raise ConfigError("top-level YAML must be a mapping")
        data = loaded

    root = _RootConfig()
    allowed = {"camera", "tracker", "features", "gestures", "controller", "hand", "runtime"}
    unknown = set(data) - allowed
    if unknown:
        raise ConfigError(f"unknown top-level config key(s): {', '.join(sorted(unknown))}")

    camera = _load_section(CameraConfig, data.get("camera"))
    tracker = _load_section(TrackerConfig, data.get("tracker"))
    features = _build_features(data.get("features", {}))
    gestures = _build_gestures(data.get("gestures", {}))
    controller = _load_section(ControllerConfig, data.get("controller"))
    hand = _load_section(HandConfig, data.get("hand"))
    runtime = _load_section(RuntimeConfig, data.get("runtime"))

    cfg = AppConfig(
        camera=camera,
        tracker=tracker,
        features=features,
        gestures=gestures,
        controller=controller,
        hand=hand,
        runtime=runtime,
    )
    cfg.validate()
    return cfg
