"""Rate-limited, safety-gated command output."""

from __future__ import annotations

import pytest

from gesture_hand.config import ControllerConfig
from gesture_hand.controller import HandController
from gesture_hand.hand.base import DeviceInfo, HandDriver, validate_pose


class FakeDriver(HandDriver):
    def __init__(self):
        self.writes = []
        self.configured = []

    def open(self):
        pass

    def close(self):
        pass

    def read_angles(self):
        return self.writes[-1] if self.writes else [0] * 6

    def write_raw(self, values):
        validate_pose(values)
        self.writes.append([int(value) for value in values])

    def configure_motion(self, speed, torque):
        self.configured.append((speed, torque))

    def identify(self):
        return DeviceInfo(0x27, 6, "R", "SIM", "SIM", "SIM", "SIM", 1, [])


def make_controller(driver=None, **overrides):
    settings = dict(
        min_cutoff=10.0,
        beta=0.0,
        d_cutoff=1.0,
        max_rate=4.0,
        heartbeat=0.25,
        min_command_interval=0.035,
    )
    settings.update(overrides)
    driver = driver or FakeDriver()
    controller = HandController(
        driver,
        ControllerConfig(**settings),
        [255, 70, 255, 255, 255, 255],
    )
    return controller, driver


def test_nothing_is_sent_until_armed():
    controller, driver = make_controller()
    controller.set_target_raw([102, 18, 0, 0, 0, 0])
    assert controller.update(0.0) is None
    assert controller.update(0.5) is None
    # The preview may advance the internal smoothing, but nothing may be sent.
    assert driver.writes == []


def test_arm_sends_startup_pose_first():
    controller, driver = make_controller()
    controller.set_target_raw([102, 18, 0, 0, 0, 0])
    controller.arm()
    assert controller.update(1.0) == [255, 70, 255, 255, 255, 255]
    assert driver.writes == [[255, 70, 255, 255, 255, 255]]


def test_output_is_slew_limited():
    controller, driver = make_controller()
    controller.arm()
    controller.update(1.0)
    controller.set_target_raw([102, 18, 0, 0, 0, 0])

    previous = controller.current_raw
    t = 1.0
    for _ in range(30):
        t += 0.05
        raw = controller.update(t)
        if raw is not None:
            for before, after in zip(previous, raw):
                # max_rate 4.0/s over 50 ms is 0.2 of the 0..255 range = 51 units.
                assert abs(after - before) <= 52
            previous = raw

    assert controller.current_raw == pytest.approx([102, 18, 0, 0, 0, 0], abs=2)
    assert len(driver.writes) >= 5


def test_heartbeat_resends_unchanged_target():
    controller, driver = make_controller()
    controller.arm()
    assert controller.update(0.0) == [255, 70, 255, 255, 255, 255]
    assert controller.update(0.1) is None
    assert controller.update(0.26) == [255, 70, 255, 255, 255, 255]
    assert len(driver.writes) == 2


def test_allow_send_false_still_advances_output_but_does_not_write():
    controller, driver = make_controller()
    controller.arm()
    assert controller.update(0.0) == [255, 70, 255, 255, 255, 255]
    controller.set_target_raw([102, 18, 0, 0, 0, 0])
    assert controller.update(0.05, allow_send=False) is None
    assert controller.update(0.10, allow_send=False) is None
    assert controller.current_raw != [255, 70, 255, 255, 255, 255]
    assert len(driver.writes) == 1


def test_disarm_stops_writes():
    controller, driver = make_controller()
    controller.arm()
    controller.update(0.0)
    controller.disarm()
    controller.set_target_raw([102, 18, 0, 0, 0, 0])
    assert controller.update(0.2) is None
    assert len(driver.writes) == 1


def test_target_validation():
    controller, _ = make_controller()
    with pytest.raises(ValueError):
        controller.set_target_raw([0] * 5)
    with pytest.raises(ValueError):
        controller.set_target_raw([0, 0, 0, 0, 0, 256])
    with pytest.raises(ValueError):
        HandController(FakeDriver(), ControllerConfig(), [0] * 5)
