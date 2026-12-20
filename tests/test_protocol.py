"""Modbus RTU framing, CRC and response parsing."""

from __future__ import annotations

import struct

import pytest

from gesture_hand.protocol.modbus_rtu import (
    ModbusCRCError,
    ModbusExceptionError,
    ModbusProtocolError,
    build_read_input_registers,
    build_write_multiple_registers,
    crc16,
    expected_response_length,
    frame_crc_ok,
    parse_read_input_registers_response,
    parse_response,
    parse_write_multiple_registers_response,
)


def frame(payload: bytes) -> bytes:
    return payload + struct.pack("<H", crc16(payload))


def read_response(slave: int, values) -> bytes:
    values = list(values)
    payload = bytes([slave, 0x04, 2 * len(values)])
    payload += b"".join(struct.pack(">H", value) for value in values)
    return frame(payload)


def write_response(slave: int, address: int, count: int) -> bytes:
    return frame(struct.pack(">BBHH", slave, 0x10, address, count))


def test_crc_known_vector():
    assert crc16(b"123456789") == 0x4B37


def test_read_request_exact_bytes():
    request = build_read_input_registers(0x27, 30, 15)
    assert request == bytes.fromhex("27 04 00 1e 00 0f d7 0e")
    assert frame_crc_ok(request)


def test_write_request_exact_bytes():
    request = build_write_multiple_registers(0x27, 0, [255, 70, 255, 255, 255, 255])
    assert request == bytes.fromhex(
        "27 10 00 00 00 06 0c 00 ff 00 46 00 ff 00 ff 00 ff 00 ff 4b 87"
    )
    assert frame_crc_ok(request)


def test_request_validation():
    with pytest.raises(ValueError):
        build_read_input_registers(248, 0, 1)
    with pytest.raises(ValueError):
        build_read_input_registers(1, 0, 0)
    with pytest.raises(ValueError):
        build_read_input_registers(1, 0, 126)
    with pytest.raises(ValueError):
        build_write_multiple_registers(1, 0, [])
    with pytest.raises(ValueError):
        build_write_multiple_registers(1, 0, [0x10000])


def test_parse_read_response():
    assert parse_read_input_registers_response(
        read_response(0x27, [1, 2, 3, 4, 5, 6]), slave=0x27, count=6
    ) == [1, 2, 3, 4, 5, 6]
    assert parse_response(
        read_response(0x27, [10, 20]), slave=0x27, function=0x04, count=2
    ) == [10, 20]


def test_parse_write_response():
    parse_write_multiple_registers_response(
        write_response(0x27, 12, 6), slave=0x27, address=12, count=6
    )
    assert (
        parse_response(
            write_response(0x27, 0, 6),
            slave=0x27,
            function=0x10,
            count=6,
            address=0,
        )
        == []
    )


def test_bad_crc_is_rejected():
    good = bytearray(read_response(0x27, [1, 2]))
    good[-1] ^= 0xFF
    with pytest.raises(ModbusCRCError):
        parse_read_input_registers_response(bytes(good), slave=0x27, count=2)


def test_wrong_slave_and_wrong_length_are_rejected():
    with pytest.raises(ModbusProtocolError):
        parse_read_input_registers_response(read_response(0x28, [1, 2]), slave=0x27, count=2)
    with pytest.raises(ModbusProtocolError):
        parse_read_input_registers_response(read_response(0x27, [1]), slave=0x27, count=2)
    with pytest.raises(ModbusProtocolError):
        parse_write_multiple_registers_response(
            write_response(0x27, 0, 5), slave=0x27, address=0, count=6
        )
    with pytest.raises(ModbusProtocolError):
        parse_write_multiple_registers_response(
            write_response(0x27, 1, 6), slave=0x27, address=0, count=6
        )


def test_exception_response_is_five_bytes_for_any_request():
    # A Modbus exception is always slave + function|0x80 + code + CRC.
    exception = frame(bytes([0x27, 0x84, 0x02]))
    with pytest.raises(ModbusExceptionError) as info:
        parse_read_input_registers_response(exception, slave=0x27, count=6)
    assert info.value.code == 0x02

    write_exception = frame(bytes([0x27, 0x90, 0x03]))
    with pytest.raises(ModbusExceptionError) as info:
        parse_write_multiple_registers_response(
            write_exception, slave=0x27, address=0, count=6
        )
    assert info.value.code == 0x03


def test_expected_response_lengths():
    assert expected_response_length(0x04, 6) == 17
    assert expected_response_length(0x10, 6) == 8
    with pytest.raises(ValueError):
        expected_response_length(0x03, 1)
