"""Linker Hand O6 over RS485 (Modbus RTU).

Register map (from linker-bot/linkerhand-python-sdk, O6 RS485 driver):

* function 0x10, holding registers 0..5  -> target angles, 0=flexed, 255=extended
* function 0x10, holding registers 6..11 -> max torque
* function 0x10, holding registers 12..17 -> speed
* function 0x04, input registers 0..5 -> measured angles
* function 0x04, input registers 6..11 -> torque
* function 0x04, input registers 12..17 -> speed
* function 0x04, input registers 18..23 -> temperatures
* function 0x04, input registers 24..29 -> fault codes
* function 0x04, input registers 30..44 -> identity / version information

The right hand answers on Modbus slave 0x27, the left hand on 0x28.
Serial settings are 115200 8N1.  The SDK enforces a 30 ms gap between frames.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, List, Optional

import serial

from ..protocol.modbus_rtu import (
    ModbusCRCError,
    ModbusExceptionError,
    ModbusProtocolError,
    ModbusTimeoutError,
    build_read_input_registers,
    build_write_multiple_registers,
    parse_read_input_registers_response,
    parse_write_multiple_registers_response,
)
from .base import DeviceInfo, HandDriver, HandError, RAW_MAX, RAW_MIN, validate_pose

LOGGER = logging.getLogger(__name__)

# Holding registers, written by the controller.
REG_JOINT_POSITIONS = 0
REG_JOINT_TORQUE = 6
REG_JOINT_SPEED = 12

# Input registers, read back from the hand.
REG_CURRENT_POSITIONS = 0
REG_CURRENT_TORQUE = 6
REG_CURRENT_SPEED = 12
REG_CURRENT_TEMPERATURE = 18
REG_CURRENT_FAULT = 24
REG_IDENTITY = 30
IDENTITY_REGISTER_COUNT = 15

FRAME_GAP_SECONDS = 0.030


class O6Error(HandError):
    """Base error for the O6 RS485 transport."""


class O6ConnectionError(O6Error):
    """The serial port could not be opened or was closed."""


class O6IdentityError(O6Error):
    """The device answered, but is not the expected hand."""


class O6RS485Driver(HandDriver):
    """Synchronous Modbus RTU transport for one O6 hand."""

    def __init__(
        self,
        port: str,
        slave_id: int = 0x27,
        baudrate: int = 115200,
        timeout: float = 0.15,
        frame_gap: float = FRAME_GAP_SECONDS,
        serial_factory: Optional[Callable[..., Any]] = None,
        expected_side: Optional[str] = "right",
    ) -> None:
        self.port = port
        self.slave_id = int(slave_id)
        self.baudrate = int(baudrate)
        self.timeout = float(timeout)
        self.frame_gap = max(0.0, float(frame_gap))
        self.expected_side = expected_side.lower() if expected_side else None
        self._serial_factory = serial_factory or serial.Serial
        self._serial: Any = None
        self._lock = threading.RLock()
        self._last_frame_end = 0.0
        self.device_info: Optional[DeviceInfo] = None

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def open(self) -> None:
        with self._lock:
            if self._serial is not None and getattr(self._serial, "is_open", True):
                return
            try:
                self._serial = self._serial_factory(
                    port=self.port,
                    baudrate=self.baudrate,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=self.timeout,
                    write_timeout=self.timeout,
                    xonxoff=False,
                    rtscts=False,
                    dsrdtr=False,
                )
            except Exception as exc:  # pyserial raises SerialException
                raise O6ConnectionError(
                    f"could not open {self.port!r} at {self.baudrate} baud: {exc}"
                ) from exc
            # A freshly opened adapter may contain stale bytes from a previous
            # master.  They are not part of any transaction we started.
            self._flush_input()
            self._last_frame_end = 0.0
            LOGGER.info("Opened %s at %d baud (slave 0x%02X)", self.port, self.baudrate, self.slave_id)

    def close(self) -> None:
        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                finally:
                    self._serial = None
                    LOGGER.info("Closed %s", self.port)

    def __enter__(self) -> "O6RS485Driver":
        self.open()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @property
    def is_open(self) -> bool:
        return self._serial is not None

    # ------------------------------------------------------------------
    # identity and telemetry (safe, read-only)
    # ------------------------------------------------------------------
    def identify(self, expected_side: Optional[str] = None) -> DeviceInfo:
        """Read the 15 identity registers and validate model/side."""

        raw = self._read_input_registers(REG_IDENTITY, IDENTITY_REGISTER_COUNT)
        if len(raw) != 15:
            raise O6IdentityError("unexpected identity register count")
        freedom = int(raw[0])
        hand_version = int(raw[1])
        device_hi, device_mid, device_lo = (int(v) for v in raw[2:5])
        direction_raw = int(raw[5])
        direction = chr(direction_raw) if 32 < direction_raw < 127 else f"0x{direction_raw:02X}"
        hardware = ".".join(str(int(v)) for v in raw[6:9])
        software = ".".join(str(int(v)) for v in raw[9:12])
        mechanical = ".".join(str(int(v)) for v in raw[12:15])
        info = DeviceInfo(
            slave_id=self.slave_id,
            freedom=freedom,
            direction=direction,
            serial_number=f"{device_hi}{device_mid}{device_lo}",
            hardware_version=hardware,
            software_version=software,
            mechanical_version=mechanical,
            hand_version=hand_version,
            raw_registers=list(raw),
        )

        side = (expected_side if expected_side is not None else self.expected_side)
        if side is not None:
            side = side.lower()
            wanted = "R" if side == "right" else "L" if side == "left" else None
            if wanted is not None and direction != wanted:
                raise O6IdentityError(
                    f"port {self.port} answered as hand direction {direction!r}, "
                    f"expected {wanted!r} from config. Check the hand, the USB-RS485 "
                    "adapter and the slave id."
                )
        if freedom != 6:
            raise O6IdentityError(
                f"port {self.port} reports {freedom} DOF; this project is configured "
                "for the 6-DOF Linker Hand O6."
            )
        self.device_info = info
        return info

    def read_angles(self) -> List[int]:
        """Read measured joint angles (0..255)."""

        return self._read_input_registers(REG_CURRENT_POSITIONS, 6)

    def read_torques(self) -> List[int]:
        return self._read_input_registers(REG_CURRENT_TORQUE, 6)

    def read_speeds(self) -> List[int]:
        return self._read_input_registers(REG_CURRENT_SPEED, 6)

    def read_temperatures(self) -> List[int]:
        return self._read_input_registers(REG_CURRENT_TEMPERATURE, 6)

    def read_faults(self) -> List[int]:
        return self._read_input_registers(REG_CURRENT_FAULT, 6)

    # ------------------------------------------------------------------
    # command path
    # ------------------------------------------------------------------
    def configure_motion(self, speed: int, torque: int) -> None:
        """Set the hand's per-joint speed and torque limits.

        The register map uses one value per joint.  The same scalar is applied
        to all six joints by this high-level method.
        """

        if not 0 <= int(speed) <= RAW_MAX or not 0 <= int(torque) <= RAW_MAX:
            raise ValueError("speed and torque must be between 0 and 255")
        speed = int(speed)
        torque = int(torque)
        self._write_holding_registers(REG_JOINT_TORQUE, [torque] * 6)
        self._write_holding_registers(REG_JOINT_SPEED, [speed] * 6)

    def write_raw(self, values: List[int]) -> None:
        """Send six target positions.  0 is flexed, 255 is extended."""

        validate_pose(values)
        self._write_holding_registers(REG_JOINT_POSITIONS, [int(v) for v in values])

    # ------------------------------------------------------------------
    # low-level transactions
    # ------------------------------------------------------------------
    def _require_open(self) -> Any:
        if self._serial is None:
            raise O6ConnectionError("serial port is not open; call open() first")
        return self._serial

    def _flush_input(self) -> None:
        if self._serial is not None:
            try:
                self._serial.reset_input_buffer()
            except Exception:
                pass

    def _wait_for_frame_gap(self) -> None:
        if self.frame_gap <= 0:
            return
        remaining = self.frame_gap - (time.perf_counter() - self._last_frame_end)
        if remaining > 0:
            time.sleep(remaining)

    def _read_exact(self, size: int) -> bytes:
        if size <= 0:
            return b""
        serial_port = self._require_open()
        deadline = time.monotonic() + self.timeout
        data = bytearray()
        while len(data) < size:
            chunk = serial_port.read(size - len(data))
            if chunk:
                data.extend(chunk)
                continue
            if time.monotonic() >= deadline:
                break
        if len(data) < size:
            raise ModbusTimeoutError(
                f"timed out reading {size} bytes; got {len(data)} "
                f"({bytes(data).hex(' ' ) or 'no data'})"
            )
        return bytes(data)

    def _read_response(self, function: int, count: int) -> bytes:
        header = self._read_exact(2)
        returned_function = header[1]
        if returned_function == (function | 0x80):
            remainder = self._read_exact(3)
            frame = header + remainder
            # Raises ModbusCRCError / ModbusExceptionError after CRC check.
            self._validate_frame_crc(frame)
            if frame[0] != self.slave_id:
                raise ModbusProtocolError(
                    f"exception response from slave 0x{frame[0]:02X}, "
                    f"expected 0x{self.slave_id:02X}"
                )
            raise ModbusExceptionError(frame[2])
        if returned_function != function:
            raise ModbusProtocolError(
                f"unexpected Modbus function 0x{returned_function:02X} "
                f"(requested 0x{function:02X})"
            )
        if function == 0x04:
            byte_count = self._read_exact(1)
            frame = header + byte_count
            if byte_count[0] != 2 * count:
                raise ModbusProtocolError(
                    f"read response byte count {byte_count[0]} != {2 * count}"
                )
            # Include the trailing CRC: the parser validates the complete frame.
            frame += self._read_exact(2 * count) + self._read_exact(2)
        elif function == 0x10:
            frame = header + self._read_exact(6)
        else:
            raise ModbusProtocolError(f"unsupported function 0x{function:02X}")
        return frame

    @staticmethod
    def _validate_frame_crc(frame: bytes) -> None:
        from ..protocol.modbus_rtu import frame_crc_ok

        if not frame_crc_ok(frame):
            raise ModbusCRCError(f"bad CRC in response: {frame.hex(' ')}")

    def _transact(self, request: bytes, function: int, count: int) -> bytes:
        with self._lock:
            serial_port = self._require_open()
            self._wait_for_frame_gap()
            try:
                serial_port.reset_input_buffer()
            except Exception:
                pass
            try:
                serial_port.write(request)
                serial_port.flush()
            except Exception as exc:
                self._last_frame_end = time.perf_counter()
                raise O6ConnectionError(f"serial write failed: {exc}") from exc
            try:
                response = self._read_response(function=function, count=count)
            except Exception:
                self._last_frame_end = time.perf_counter()
                self._flush_input()
                raise
            self._last_frame_end = time.perf_counter()
            return response

    def _read_input_registers(self, address: int, count: int) -> List[int]:
        request = build_read_input_registers(self.slave_id, address, count)
        response = self._transact(request, function=0x04, count=count)
        return parse_read_input_registers_response(
            response, slave=self.slave_id, count=count
        )

    def _write_holding_registers(self, address: int, values: List[int]) -> None:
        request = build_write_multiple_registers(self.slave_id, address, values)
        response = self._transact(
            request, function=0x10, count=len(values)
        )
        parse_write_multiple_registers_response(
            response,
            slave=self.slave_id,
            address=address,
            count=len(values),
        )
