"""O6 RS485 driver tested against an in-memory Modbus slave."""

from __future__ import annotations

import struct

import pytest

from gesture_hand.hand.o6_rs485 import O6IdentityError, O6RS485Driver
from gesture_hand.protocol.modbus_rtu import ModbusExceptionError, crc16


def frame(payload: bytes) -> bytes:
    return payload + struct.pack("<H", crc16(payload))


class FakeSerial:
    """Enough of pyserial.Serial to answer the driver's requests."""

    def __init__(self):
        self.is_open = True
        self.requests = []
        self.writes = []
        self._incoming = bytearray()
        self.direction = ord("R")
        self.exception_code = None
        self.respond = True

    # pyserial surface used by O6RS485Driver
    def write(self, data):
        request = bytes(data)
        self.requests.append(request)
        if not self.respond:
            return len(request)
        slave = request[0]
        function = request[1]
        if self.exception_code is not None:
            self._incoming = bytearray(
                frame(bytes([slave, function | 0x80, self.exception_code]))
            )
            return len(request)

        if function == 0x04:
            address, count = struct.unpack(">HH", request[2:6])
            values = self._read_values(address, count)
            payload = bytes([slave, 0x04, 2 * count])
            payload += b"".join(struct.pack(">H", value) for value in values)
            self._incoming = bytearray(frame(payload))
        elif function == 0x10:
            address, count = struct.unpack(">HH", request[2:6])
            values = [
                struct.unpack(">H", request[7 + 2 * index : 9 + 2 * index])[0]
                for index in range(count)
            ]
            self.writes.append((address, values))
            self._incoming = bytearray(frame(struct.pack(">BBHH", slave, 0x10, address, count)))
        else:  # pragma: no cover - driver only issues 0x04/0x10
            raise AssertionError(f"unexpected function 0x{function:02X}")
        return len(request)

    def _read_values(self, address, count):
        if address == 30 and count == 15:
            return [
                6,
                1,
                1,
                2,
                3,
                self.direction,
                1,
                0,
                0,
                2,
                0,
                0,
                3,
                0,
                0,
            ]
        tables = {
            0: [10, 20, 30, 40, 50, 60],
            6: [1, 2, 3, 4, 5, 6],
            12: [11, 12, 13, 14, 15, 16],
            18: [31, 32, 33, 34, 35, 36],
            24: [0, 0, 0, 0, 0, 0],
        }
        if address not in tables or count != 6:
            raise AssertionError(f"unexpected read address={address} count={count}")
        return tables[address]

    def read(self, size):
        if not self._incoming:
            return b""
        chunk = bytes(self._incoming[:size])
        del self._incoming[:size]
        return chunk

    def flush(self):
        pass

    def reset_input_buffer(self):
        self._incoming.clear()

    def close(self):
        self.is_open = False


def make_driver(side="right"):
    serial_port = FakeSerial()
    driver = O6RS485Driver(
        port="/dev/fake-o6",
        slave_id=0x27,
        baudrate=115200,
        timeout=0.05,
        frame_gap=0.0,
        serial_factory=lambda **kwargs: serial_port,
        expected_side=side,
    )
    return driver, serial_port


def test_identity_and_telemetry():
    driver, serial_port = make_driver()
    driver.open()
    info = driver.identify()
    assert info.freedom == 6
    assert info.direction == "R"
    assert info.serial_number == "123"
    assert info.hardware_version == "1.0.0"
    assert info.software_version == "2.0.0"
    assert info.mechanical_version == "3.0.0"
    assert "O6 R hand" in info.summary()
    assert driver.read_angles() == [10, 20, 30, 40, 50, 60]
    assert driver.read_torques() == [1, 2, 3, 4, 5, 6]
    assert driver.read_speeds() == [11, 12, 13, 14, 15, 16]
    assert driver.read_temperatures() == [31, 32, 33, 34, 35, 36]
    assert driver.read_faults() == [0, 0, 0, 0, 0, 0]
    driver.close()
    assert not serial_port.is_open


def test_wrong_hand_direction_is_rejected():
    driver, serial_port = make_driver(side="right")
    serial_port.direction = ord("L")
    driver.open()
    with pytest.raises(O6IdentityError):
        driver.identify(expected_side="right")
    driver.close()


def test_configure_motion_and_pose_writes():
    driver, serial_port = make_driver()
    driver.open()
    driver.configure_motion(speed=150, torque=100)
    assert serial_port.writes == [(6, [100] * 6), (12, [150] * 6)]

    driver.write_raw([255, 70, 255, 255, 255, 255])
    assert serial_port.writes[-1] == (0, [255, 70, 255, 255, 255, 255])

    with pytest.raises(ValueError):
        driver.write_raw([0] * 5)
    driver.close()


def test_modbus_exception_is_surfaced():
    driver, serial_port = make_driver()
    serial_port.exception_code = 0x02
    driver.open()
    with pytest.raises(ModbusExceptionError) as info:
        driver.read_angles()
    assert info.value.code == 0x02
    driver.close()


def test_read_timeout_is_reported():
    driver, serial_port = make_driver()
    serial_port.respond = False
    driver.open()
    from gesture_hand.protocol.modbus_rtu import ModbusTimeoutError

    with pytest.raises(ModbusTimeoutError):
        driver.read_angles()
    driver.close()
