"""Configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from gesture_hand.config import ConfigError, load_config
from gesture_hand.hand.base import JOINT_NAMES


def write_config(tmp_path: Path, text: str) -> str:
    path = tmp_path / "custom.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_builtin_defaults_and_shipped_yaml_are_valid():
    config = load_config()
    assert config.hand.side == "right"
    assert config.hand.port is None
    assert config.tracker.hand == "right"
    assert config.gestures.switch_gesture == "victory"
    assert config.features.feature_ranges()[0] == (100.0, 170.0)
    assert len(config.features.feature_ranges()) == 6

    shipped = load_config(Path(__file__).resolve().parents[1] / "config" / "default.yaml")
    assert shipped.hand.slave_id == 0x27
    assert shipped.camera.mirror is True
    assert shipped.gestures.thresholds.flexed == pytest.approx(0.62)


def test_unknown_keys_are_rejected(tmp_path):
    with pytest.raises(ConfigError):
        load_config(write_config(tmp_path, "not_a_section: 1\n"))
    with pytest.raises(ConfigError):
        load_config(write_config(tmp_path, "camera:\n  colour: true\n"))


def test_hand_port_whitespace_becomes_none(tmp_path):
    config = load_config(write_config(tmp_path, "hand:\n  port: '   '\n"))
    assert config.hand.port is None
    config = load_config(write_config(tmp_path, "hand:\n  port: /dev/cu.test\n"))
    assert config.hand.port == "/dev/cu.test"


def test_invalid_thresholds_are_rejected(tmp_path):
    path = write_config(
        tmp_path,
        "gestures:\n  thresholds:\n    extended: 0.5\n    flexed: 0.6\n",
    )
    with pytest.raises(ConfigError):
        load_config(path)


def test_feature_ranges_must_be_ordered(tmp_path):
    path = write_config(tmp_path, "features:\n  finger_ratio: [0.9, 0.1]\n")
    with pytest.raises(ConfigError):
        load_config(path)


def test_hand_soft_limits_must_cover_all_joints(tmp_path):
    path = write_config(
        tmp_path,
        "hand:\n  soft_limits:\n    thumb_flex: [0, 255]\n    unknown_joint: [0, 1]\n",
    )
    with pytest.raises(ConfigError):
        load_config(path)
    # The dataclass default is complete, but an explicit partial mapping replaces it.
    assert len(JOINT_NAMES) == 6


def test_preset_and_startup_pose_validation(tmp_path):
    path = write_config(
        tmp_path,
        "hand:\n  presets:\n    open: [1, 2, 3]\n",
    )
    with pytest.raises(ConfigError):
        load_config(path)
    path = write_config(tmp_path, "hand:\n  startup_pose: missing\n")
    with pytest.raises(ConfigError):
        load_config(path)


def test_write_retry_settings_are_validated(tmp_path):
    config = load_config()
    assert config.hand.write_retries == 2
    assert config.hand.write_retry_delay == pytest.approx(0.05)
    path = write_config(tmp_path, "hand:\n  write_retries: -1\n")
    with pytest.raises(ConfigError):
        load_config(path)
    path = write_config(tmp_path, "hand:\n  write_retry_delay: -0.1\n")
    with pytest.raises(ConfigError):
        load_config(path)


def test_camera_and_runtime_validation(tmp_path):
    path = write_config(tmp_path, "camera:\n  fps: 0\n")
    with pytest.raises(ConfigError):
        load_config(path)
    path = write_config(tmp_path, "camera:\n  process_width: -1\n")
    with pytest.raises(ConfigError):
        load_config(path)
    path = write_config(tmp_path, "runtime:\n  loss_timeout: -0.1\n")
    with pytest.raises(ConfigError):
        load_config(path)
