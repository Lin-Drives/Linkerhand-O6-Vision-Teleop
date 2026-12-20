"""Small, dependency-free Modbus RTU encoder/decoder.

The O6 exposes its six joints through holding registers 0..5 (function 0x10
write) and mirrors current values in input registers 0..5 (function 0x04
read).  This module only handles framing/CRC so that it can be unit-tested
without a serial port.
"""

from __future__ import annotations

import struct
from typing import Iterable, List, Sequence

READ_INPUT_REGISTERS = 0x04
WRITE_MULTIPLE_REGISTERS = 0x10
EXCEPTION_FLAG = 0x80


class ModbusError(Exception):
    """Base error for Modbus transport or protocol failures."""


class ModbusTimeoutError(ModbusError):
    """No complete response arrived before the deadline."""


class ModbusCRCError(ModbusError):
    """A response had an invalid CRC."""


class ModbusProtocolError(ModbusError):
    """A response did not match the request."""


class ModbusExceptionError(ModbusProtocolError):
    """The slave returned a Modbus exception response."""

    def __init__(self, code: int, message: str = "") -> None:
        self.code = code
        self.description = EXCEPTION_TEXT.get(code, "unknown exception")
        text = f"Modbus exception 0x{code:02X} ({self.description})"
        if message:
            text += f": {message}"
        super().__init__(text)


EXCEPTION_TEXT = {
    0x01: "illegal function",
    0x02: "illegal data address",
    0x03: "illegal data value",
    0x04: "slave device failure",
    0x05: "acknowledge",
    0x06: "slave device busy",
    0x08: "memory parity error",
    0x0A: "gateway path unavailable",
    0x0B: "gateway target failed to respond",
}


def crc16(data: bytes) -> int:
    """Return the Modbus CRC-16 (poly 0xA001, init 0xFFFF)."""

    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def _append_crc(payload: bytes) -> bytes:
    return payload + struct.pack("<H", crc16(payload))


def frame_crc_ok(frame: bytes) -> bool:
    """Check a complete RTU frame's trailing CRC."""

    if len(frame) < 4:
        return False
    expected = crc16(frame[:-2])
    (actual,) = struct.unpack("<H", frame[-2:])
    return expected == actual


def _validate_slave(slave: int) -> None:
    if not 0 <= slave <= 247:
        raise ValueError("slave id must be 0..247")


def build_read_input_registers(slave: int, address: int, count: int) -> bytes:
    """Build function 0x04 request (read input registers)."""

    _validate_slave(slave)
    if not 0 <= address <= 0xFFFF:
        raise ValueError("address must be 0..65535")
    if not 1 <= count <= 125:
        raise ValueError("count must be 1..125")
    payload = struct.pack(">BBHH", slave, READ_INPUT_REGISTERS, address, count)
    return _append_crc(payload)


def build_write_multiple_registers(
    slave: int, address: int, values: Iterable[int]
) -> bytes:
    """Build function 0x10 request (write multiple holding registers)."""

    _validate_slave(slave)
    vals: List[int] = [int(v) for v in values]
    if not 1 <= len(vals) <= 123:
        raise ValueError("1..123 register values are required")
    if not 0 <= address <= 0xFFFF or address + len(vals) - 1 > 0xFFFF:
        raise ValueError("register range is outside 0..65535")
    for value in vals:
        if not 0 <= value <= 0xFFFF:
            raise ValueError("register values must be 0..65535")

    payload = struct.pack(
        ">BBHHB",
        slave,
        WRITE_MULTIPLE_REGISTERS,
        address,
        len(vals),
        2 * len(vals),
    )
    payload += b"".join(struct.pack(">H", v) for v in vals)
    return _append_crc(payload)


def _check_response_header(
    frame: bytes, slave: int, function: int, minimum_length: int = 5
) -> None:
    if len(frame) < minimum_length:
        raise ModbusProtocolError(
            f"response too short: {len(frame)} bytes, expected at least {minimum_length}"
        )
    if not frame_crc_ok(frame):
        raise ModbusCRCError(f"bad CRC in response: {frame.hex(' ')}")
    if frame[0] != slave:
        raise ModbusProtocolError(
            f"response slave id 0x{frame[0]:02X} != expected 0x{slave:02X}"
        )


def _raise_if_exception(frame: bytes, function: int) -> None:
    if frame[1] == (function | EXCEPTION_FLAG):
        if len(frame) != 5:
            raise ModbusProtocolError(
                f"malformed exception response: {frame.hex(' ')}"
            )
        raise ModbusExceptionError(frame[2])
    if frame[1] != function:
        raise ModbusProtocolError(
            f"response function 0x{frame[1]:02X} != expected 0x{function:02X}"
        )


def parse_read_input_registers_response(
    frame: bytes, slave: int, count: int
) -> List[int]:
    """Validate and decode a function 0x04 response."""

    if not 1 <= count <= 125:
        raise ValueError("count must be 1..125")
    _check_response_header(frame, slave, READ_INPUT_REGISTERS)
    # An exception response is always five bytes, independent of the requested
    # register count, so check for it before applying the normal length rule.
    _raise_if_exception(frame, READ_INPUT_REGISTERS)
    expected_length = 3 + 2 * count + 2
    if len(frame) != expected_length:
        raise ModbusProtocolError(
            f"response length {len(frame)} != expected {expected_length}"
        )
    if frame[2] != 2 * count:
        raise ModbusProtocolError(
            f"byte count {frame[2]} != expected {2 * count}"
        )
    return [int(v) for v in struct.unpack(f">{count}H", frame[3:-2])]


def parse_write_multiple_registers_response(
    frame: bytes, slave: int, address: int, count: int
) -> None:
    """Validate a function 0x10 response."""

    _check_response_header(frame, slave, WRITE_MULTIPLE_REGISTERS)
    # See the read path: exception responses are five bytes, not eight.
    _raise_if_exception(frame, WRITE_MULTIPLE_REGISTERS)
    if len(frame) != 8:
        raise ModbusProtocolError(
            f"response length {len(frame)} != expected 8"
        )
    returned_address, returned_count = struct.unpack(">HH", frame[2:6])
    if returned_address != address or returned_count != count:
        raise ModbusProtocolError(
            "write echo mismatch: "
            f"got address={returned_address}, count={returned_count}; "
            f"expected address={address}, count={count}"
        )


def parse_response(
    frame: bytes,
    *,
    slave: int,
    function: int,
    count: int | None = None,
    address: int | None = None,
) -> List[int]:
    """Convenience dispatcher used by probes and tests."""

    if function == READ_INPUT_REGISTERS:
        if count is None:
            raise ValueError("count is required for a read response")
        return parse_read_input_registers_response(frame, slave=slave, count=count)
    if function == WRITE_MULTIPLE_REGISTERS:
        if count is None or address is None:
            raise ValueError("count and address are required for a write response")
        parse_write_multiple_registers_response(
            frame, slave=slave, address=address, count=count
        )
        return []
    raise ValueError(f"unsupported function 0x{function:02X}")


def expected_response_length(function: int, count: int) -> int:
    """Return the exact valid response length for a known O6 request."""

    if function == READ_INPUT_REGISTERS:
        return 3 + 2 * count + 2
    if function == WRITE_MULTIPLE_REGISTERS:
        return 8
    raise ValueError("unsupported function")


def describe_exception(code: int) -> str:
    return EXCEPTION_TEXT.get(code, "unknown exception")


# Guard against accidental use of Python 2 style sequences.
Sequence  # noqa: B018  (keeps typing import meaningful for older linters)
