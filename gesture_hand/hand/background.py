"""Background, latest-wins hand command writer with bounded retries.

The O6's RS485 link can occasionally drop a reply or take longer than the
configured timeout.  Doing those transactions on the camera/render thread makes
the whole dashboard freeze for the duration.  This wrapper keeps the public
``HandDriver`` surface, but enqueues target writes onto a small worker thread:

* only the newest target is kept (stale poses are skipped, not queued);
* a failed target is attempted at most ``1 + retries`` times;
* after the retry budget is used up the failure is latched for the caller to
  poll, and no further commands are written until ``clear_failure()``;
* arm-time speed/torque configuration stays synchronous (it is a one-off user
  action) but uses the same retry budget.

The wrapped driver is still the only owner of the serial port; reads remain
synchronous and delegate straight through.
"""

from __future__ import annotations

import threading
import time
from typing import List, Optional

from .base import DeviceInfo, HandDriver, HandError, validate_pose


class HandWriteError(HandError):
    """A commanded pose could not be delivered after all retry attempts."""


class BackgroundHandDriver(HandDriver):
    """Serialize writes on a worker thread while keeping only the latest pose."""

    def __init__(
        self,
        driver: HandDriver,
        retries: int = 2,
        retry_delay: float = 0.05,
        name: str = "hand-writer",
    ) -> None:
        if int(retries) < 0:
            raise ValueError("retries must be >= 0")
        if float(retry_delay) < 0:
            raise ValueError("retry_delay must be >= 0")
        self._inner = driver
        self.retries = int(retries)
        self.retry_delay = float(retry_delay)
        self._name = name
        self._condition = threading.Condition()
        self._inner_lock = threading.RLock()
        self._pending: Optional[List[int]] = None
        self._generation = 0
        self._stopping = False
        self._started = False
        self._failure: Optional[HandWriteError] = None
        self._thread: Optional[threading.Thread] = None
        self.successful_writes = 0

    # ------------------------------------------------------------------
    # lifecycle and delegation
    # ------------------------------------------------------------------
    def open(self) -> None:
        with self._condition:
            if self._started:
                return
        self._inner.open()
        with self._condition:
            self._stopping = False
            self._failure = None
            self._pending = None
            self._generation += 1
            self._thread = threading.Thread(
                target=self._run,
                name=self._name,
                daemon=True,
            )
            self._thread.start()
            self._started = True

    def close(self) -> None:
        with self._condition:
            self._stopping = True
            self._pending = None
            self._generation += 1
            self._condition.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            # Allow one full retry budget plus a little slack.  The inner
            # driver's own serial timeout bounds each attempt.
            timeout = float(getattr(self._inner, "timeout", 0.15))
            frame_gap = float(getattr(self._inner, "frame_gap", 0.030))
            # A transaction can wait for the frame gap, time out on the write
            # and time out again on the response; leave extra slack.
            per_attempt = 2.0 * timeout + frame_gap + self.retry_delay
            join_timeout = max(1.0, (self.retries + 1) * per_attempt + 1.0)
            thread.join(timeout=join_timeout)
        with self._condition:
            self._thread = None
            self._started = False
        self._inner.close()

    @property
    def is_open(self) -> bool:  # pragma: no cover - thin delegation
        return bool(getattr(self._inner, "is_open", True))

    def identify(self, expected_side: Optional[str] = None) -> DeviceInfo:
        if expected_side is None:
            return self._inner.identify()
        return self._inner.identify(expected_side)  # type: ignore[call-arg]

    def read_angles(self) -> List[int]:
        return self._inner.read_angles()

    def read_torques(self) -> List[int]:  # pragma: no cover - telemetry
        return self._inner.read_torques()  # type: ignore[attr-defined]

    def read_speeds(self) -> List[int]:  # pragma: no cover - telemetry
        return self._inner.read_speeds()  # type: ignore[attr-defined]

    def read_temperatures(self) -> List[int]:  # pragma: no cover - telemetry
        return self._inner.read_temperatures()  # type: ignore[attr-defined]

    def read_faults(self) -> List[int]:  # pragma: no cover - telemetry
        return self._inner.read_faults()  # type: ignore[attr-defined]

    # ------------------------------------------------------------------
    # write path
    # ------------------------------------------------------------------
    def configure_motion(self, speed: int, torque: int) -> None:
        """Apply speed/torque limits, retrying the whole sequence.

        This runs on the caller's thread (normally the arm key handler).  It is
        deliberately synchronous so arming can report a failure immediately.
        """

        self.cancel_pending()
        with self._condition:
            if self._failure is not None:
                raise self._failure
        last_error: Optional[BaseException] = None
        for attempt in range(self.retries + 1):
            try:
                with self._inner_lock:
                    self._inner.configure_motion(int(speed), int(torque))
                return
            except Exception as exc:  # noqa: BLE001 - surfaced to the caller
                last_error = exc
                if attempt < self.retries:
                    time.sleep(self.retry_delay)
        raise HandWriteError(
            f"could not configure hand motion after {self.retries + 1} attempt(s): "
            f"{last_error}"
        ) from last_error

    def write_raw(self, values: List[int]) -> None:
        """Queue a pose.  Returns immediately; the worker sends the newest one."""

        pose = [int(value) for value in values]
        validate_pose(pose)
        with self._condition:
            if not self._started:
                raise HandError("background writer is not open; call open() first")
            if self._failure is not None:
                raise self._failure
            self._pending = pose
            self._generation += 1
            self._condition.notify()

    def cancel_pending(self) -> None:
        """Drop a queued target without waiting for an in-flight write."""

        with self._condition:
            self._pending = None
            self._generation += 1
            self._condition.notify_all()

    def poll_failure(self) -> Optional[HandError]:
        """Return the latched write failure, if any, without clearing it."""

        with self._condition:
            return self._failure

    def clear_failure(self) -> None:
        """Forget a previous failure (call before re-arming)."""

        with self._condition:
            self._failure = None
            self._pending = None
            self._generation += 1
            self._condition.notify_all()

    # ------------------------------------------------------------------
    # worker
    # ------------------------------------------------------------------
    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._stopping and self._pending is None:
                    self._condition.notify_all()
                    self._condition.wait()
                if self._stopping:
                    self._condition.notify_all()
                    return
                pose = self._pending
                generation = self._generation
                self._pending = None

            self._deliver(pose, generation)

    def _deliver(self, pose: List[int], generation: int) -> bool:
        last_error: Optional[BaseException] = None
        attempts = self.retries + 1
        for attempt in range(attempts):
            with self._condition:
                if self._stopping or self._failure is not None:
                    return False
                # Newer pose arrived while this one was in flight (or during a
                # retry): send the newest target instead of the stale one.
                if self._generation != generation:
                    if self._pending is None:
                        return False
                    pose = self._pending
                    generation = self._generation
                    self._pending = None
            try:
                with self._inner_lock:
                    self._inner.write_raw(pose)
                with self._condition:
                    self.successful_writes += 1
                return True
            except Exception as exc:  # noqa: BLE001 - reported via poll_failure
                last_error = exc
                if attempt + 1 < attempts and self.retry_delay > 0:
                    time.sleep(self.retry_delay)

        failure = HandWriteError(
            f"hand write failed after {attempts} attempt(s): {last_error}"
        )
        with self._condition:
            self._failure = failure
            self._pending = None
        return False
