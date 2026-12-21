"""Background latest-wins writer with bounded retries."""

from __future__ import annotations

import threading
import time

import pytest

from gesture_hand.hand.background import BackgroundHandDriver, HandWriteError
from gesture_hand.hand.base import HandDriver


POSE_A = [10, 20, 30, 40, 50, 60]
POSE_B = [20, 30, 40, 50, 60, 70]
POSE_C = [30, 40, 50, 60, 70, 80]


def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    assert predicate(), "condition was not reached before the timeout"


class RecordingDriver(HandDriver):
    def __init__(self, write_failures=0, configure_failures=0):
        self.write_failures = write_failures
        self.configure_failures = configure_failures
        self.write_attempts = []
        self.writes = []
        self.configure_attempts = 0
        self.configured = []
        self.opened = False

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    def read_angles(self):
        return list(self.writes[-1]) if self.writes else [0] * 6

    def write_raw(self, values):
        self.write_attempts.append([int(v) for v in values])
        if self.write_failures > 0:
            self.write_failures -= 1
            raise RuntimeError("simulated serial timeout")
        self.writes.append([int(v) for v in values])

    def configure_motion(self, speed, torque):
        self.configure_attempts += 1
        if self.configure_failures > 0:
            self.configure_failures -= 1
            raise RuntimeError("simulated speed write failure")
        self.configured.append((speed, torque))

    def identify(self):
        return None


class BlockingDriver(RecordingDriver):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self._first = True

    def write_raw(self, values):
        self.write_attempts.append([int(v) for v in values])
        if self._first:
            self._first = False
            self.started.set()
            assert self.release.wait(timeout=2.0)
        self.writes.append([int(v) for v in values])


def test_write_returns_immediately_and_skips_stale_targets():
    driver = BlockingDriver()
    wrapper = BackgroundHandDriver(driver, retries=0, retry_delay=0.0)
    wrapper.open()
    try:
        wrapper.write_raw(POSE_A)
        assert driver.started.wait(timeout=1.0)

        started = time.monotonic()
        wrapper.write_raw(POSE_B)
        wrapper.write_raw(POSE_C)
        assert time.monotonic() - started < 0.5

        driver.release.set()
        wait_until(lambda: len(driver.writes) >= 2)
        assert driver.writes == [POSE_A, POSE_C]
        assert wrapper.poll_failure() is None
    finally:
        driver.release.set()
        wrapper.close()


def test_failed_write_is_retried_within_budget():
    driver = RecordingDriver(write_failures=2)
    wrapper = BackgroundHandDriver(driver, retries=2, retry_delay=0.01)
    wrapper.open()
    try:
        wrapper.write_raw(POSE_A)
        wait_until(lambda: len(driver.writes) == 1)
        assert len(driver.write_attempts) == 3
        assert wrapper.poll_failure() is None
        assert wrapper.successful_writes == 1
    finally:
        wrapper.close()


def test_exhausted_retries_latch_and_clear_on_rearm():
    driver = RecordingDriver(write_failures=10)
    wrapper = BackgroundHandDriver(driver, retries=2, retry_delay=0.01)
    wrapper.open()
    try:
        wrapper.write_raw(POSE_A)
        wait_until(lambda: wrapper.poll_failure() is not None)
        assert len(driver.write_attempts) == 3
        with pytest.raises(HandWriteError):
            wrapper.write_raw(POSE_B)

        driver.write_failures = 0
        wrapper.clear_failure()
        wrapper.write_raw(POSE_C)
        wait_until(lambda: driver.writes == [POSE_C])
        assert wrapper.poll_failure() is None
    finally:
        wrapper.close()


def test_configure_motion_uses_retries():
    driver = RecordingDriver(configure_failures=1)
    wrapper = BackgroundHandDriver(driver, retries=2, retry_delay=0.01)
    wrapper.open()
    try:
        wrapper.configure_motion(120, 80)
        assert driver.configure_attempts == 2
        assert driver.configured == [(120, 80)]
    finally:
        wrapper.close()


def test_cancel_pending_drops_the_queued_target():
    driver = BlockingDriver()
    wrapper = BackgroundHandDriver(driver, retries=0, retry_delay=0.0)
    wrapper.open()
    try:
        wrapper.write_raw(POSE_A)
        assert driver.started.wait(timeout=1.0)
        wrapper.write_raw(POSE_B)
        wrapper.cancel_pending()
        driver.release.set()
        wait_until(lambda: len(driver.writes) >= 1)
        time.sleep(0.05)
        assert driver.writes == [POSE_A]
    finally:
        driver.release.set()
        wrapper.close()
