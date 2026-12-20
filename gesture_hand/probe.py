"""Read-only probe for a real Linker Hand O6 on RS485.

This never writes target poses, torque or speed.  It opens the serial port,
reads the identity block, checks the model/side, and prints telemetry.  Use it
to confirm the port and slave id before arming the demo with real hardware.

    python -m gesture_hand.probe --list-ports
    python -m gesture_hand.probe --port /dev/cu.usbserial-XXXX
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Dict, Optional, Sequence

from .config import ConfigError, load_config
from .hand.o6_rs485 import O6RS485Driver, O6Error
from .protocol.modbus_rtu import ModbusError

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gesture_hand.probe",
        description="Read-only identity and telemetry probe for a Linker Hand O6.",
    )
    parser.add_argument("--port", metavar="DEVICE", help="serial device; overrides hand.port and O6_PORT")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "default.yaml"))
    parser.add_argument("--list-ports", action="store_true", help="list serial ports and exit")
    parser.add_argument("--baudrate", type=int, help="override hand.baudrate")
    parser.add_argument("--slave-id", type=lambda text: int(text, 0), help="override hand.slave_id")
    parser.add_argument(
        "--side",
        choices=("left", "right", "any"),
        help="override hand.side; 'any' skips the direction check",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


def list_serial_ports(json_output: bool = False) -> int:
    try:
        from serial.tools import list_ports
    except ImportError:
        print("pyserial is not installed", file=sys.stderr)
        return 1
    ports = list(list_ports.comports())
    if json_output:
        print(
            json.dumps(
                [
                    {
                        "device": port.device,
                        "description": port.description,
                        "hwid": port.hwid,
                    }
                    for port in ports
                ],
                indent=2,
                ensure_ascii=False,
            )
        )
    elif not ports:
        print("No serial ports found.")
    else:
        for port in ports:
            print(f"{port.device}\t{port.description}\t{port.hwid}")
    return 0


def _read_telemetry(driver: O6RS485Driver) -> Dict[str, object]:
    telemetry: Dict[str, object] = {}
    readers = {
        "angles": driver.read_angles,
        "torque": driver.read_torques,
        "speed": driver.read_speeds,
        "temperature": driver.read_temperatures,
        "faults": driver.read_faults,
    }
    for name, reader in readers.items():
        try:
            telemetry[name] = reader()
        except (ModbusError, O6Error) as exc:
            telemetry[name] = {"error": str(exc)}
    return telemetry


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_ports:
        return list_serial_ports(json_output=args.json)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2

    port = args.port or os.environ.get("O6_PORT") or config.hand.port
    if not port:
        print(
            "No serial port given.  Pass --port DEVICE, set O6_PORT, or set "
            "hand.port in the config.  Use --list-ports to see candidates.",
            file=sys.stderr,
        )
        return 2

    baudrate = int(args.baudrate if args.baudrate is not None else config.hand.baudrate)
    slave_id = int(args.slave_id if args.slave_id is not None else config.hand.slave_id)
    side = args.side if args.side is not None else config.hand.side
    expected_side = None if side == "any" else side

    driver = O6RS485Driver(
        port=port,
        slave_id=slave_id,
        baudrate=baudrate,
        timeout=config.hand.timeout,
        frame_gap=config.hand.frame_gap,
        expected_side=expected_side,
    )
    try:
        driver.open()
        info = driver.identify(expected_side=expected_side)
    except (O6Error, ModbusError, ValueError, OSError) as exc:
        print(f"probe failed: {exc}", file=sys.stderr)
        if args.verbose:
            import traceback

            traceback.print_exc()
        driver.close()
        return 1

    telemetry = _read_telemetry(driver)
    driver.close()

    payload = {"port": port, "device": asdict(info), "telemetry": telemetry}
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print(info.summary())
    print(f"port={port} baud={baudrate} slave=0x{slave_id:02X} side={side}")
    for name, values in telemetry.items():
        print(f"{name}: {values}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
