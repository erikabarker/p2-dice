import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from p2_dice.capture import decode_engine_capture
from p2_dice.descriptors import configuration_lines
from p2_dice.rfc import RfcVersionReply


def import_engine_capture(path: Path) -> int:
    try:
        raw = path.read_bytes()
        capture = decode_engine_capture(json.loads(raw))
    except OSError as error:
        print(f"Cannot read engine capture: {error}", file=sys.stderr)
        return 2
    except (ValueError, RecursionError) as error:
        print(f"Invalid engine capture: {error}", file=sys.stderr)
        return 3
    result: dict[str, object] = {
        "source_file": str(path),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
    }
    result |= asdict(capture)
    print(json.dumps(result, indent=2))
    return 0


def rfc_version() -> int:
    from p2_dice._iokit import rfc_version_reply

    reply = RfcVersionReply()
    try:
        reply.feed(rfc_version_reply())
        major, minor, patch = reply.finish()
    except OSError as error:
        print(f"RFC version USB transfer failed: {error}", file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"Invalid RFC version reply: {error}", file=sys.stderr)
        return 3
    print(f"RFC version {major}.{minor}.{patch}")
    return 0


def read_stored_codes() -> int:
    from p2_dice._iokit import engine_link
    from p2_dice.engine import read_stored_codes as read

    try:
        with engine_link() as link:
            source, codes = read(link)
    except (OSError, ValueError) as error:
        print(f"Stored-code read incomplete: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "time": datetime.now().astimezone().isoformat(),
                "scope": "first stored emissions-code reply",
                "source_address": f"0x{source:02X}",
                "dtcs": codes,
            },
            indent=2,
        )
    )
    return 0


def emissions_snapshot() -> int:
    from p2_dice._iokit import preclear_link
    from p2_dice.snapshot import read_snapshot

    result = None
    try:
        with preclear_link() as link:
            result = read_snapshot(link)
    except OSError as error:
        if result is None:
            raise
        result.update(status="partial", usb_close_error=str(error))
    result["time"] = datetime.now().astimezone().isoformat()
    print(json.dumps(result, indent=2))
    if result["status"] == "partial":
        print("Incomplete emissions snapshot; see individual query results.", file=sys.stderr)
        return 1
    return 0


def emissions_clear() -> int:
    from p2_dice._iokit import clear_emissions_link
    from p2_dice.emissions_clear import clear_emissions_codes

    with clear_emissions_link() as link:
        source = clear_emissions_codes(link)
        print(
            json.dumps(
                {
                    "time": datetime.now().astimezone().isoformat(),
                    "operation": "clear emissions codes",
                    "acknowledged_by": f"0x{source:02X}",
                },
                indent=2,
            )
        )
    return 0


def inventory() -> int:
    from p2_dice._iokit import devices

    lines: list[str] = []
    try:
        for vendor, product, usb, release, bus, address, configs in devices():
            location = "".join(
                f" {name}={value}"
                for name, value in (("bus", bus), ("address", address))
                if value >= 0
            )
            lines.append(
                f"Device {vendor:04x}:{product:04x}{location} bcdUSB=0x{usb:04x} bcdDevice=0x{release:04x}"
            )
            for config in configs:
                lines.extend(configuration_lines(config))
    except (OSError, ValueError) as error:
        print(f"USB descriptor inventory failed: {error}", file=sys.stderr)
        return 2
    if not lines:
        print("No DiCE USB device found (17aa:d1ce).", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="p2-dice")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inventory", help="list DiCE USB descriptors")
    commands.add_parser("rfc-version", help="read the adapter RFC version")
    commands.add_parser("read-stored-codes", help="read the first stored emissions-code reply")
    commands.add_parser("emissions-snapshot", help="read codes, readiness and freeze-frame data")
    commands.add_parser(
        "clear-emissions-codes",
        help="clear emissions codes and freeze-frame data and reset emissions monitor readiness",
    )
    capture = commands.add_parser(
        "import-engine-capture", help="decode DTCs from a saved Windows engine-reader log"
    )
    capture.add_argument("path", type=Path)
    trip = commands.add_parser(
        "trip-efficiency", help="integrate measured speed and fuel rate from CSV"
    )
    trip.add_argument("path", type=Path)
    trip.add_argument(
        "--max-gap-s", type=float, default=5, help="exclude longer intervals (default 5 s)"
    )
    dashboard = commands.add_parser("module-console", help="build an offline electrical workbench")
    dashboard.add_argument("output", type=Path, help="new local HTML file")
    dashboard.add_argument("--snapshot", type=Path, action="append", default=[])
    dashboard.add_argument(
        "--trip", type=Path, action="append", default=[], help="driving telemetry CSV"
    )
    dashboard.add_argument("--fills", type=Path, help="odometer and fuel receipts CSV")
    dashboard.add_argument("--wiring", type=Path, help="factory component index JSON")
    dashboard.add_argument("--manual", type=Path, help="matching local wiring PDF")
    dashboard.add_argument("--cem-trace", type=Path, help="saved CEM identification exchange")
    dashboard.add_argument("--ecm-trace", type=Path, help="saved Volvo ECM fault-code exchange")
    dashboard.add_argument(
        "--d2-scan", type=Path, action="append", help="recorded mixed Volvo readout excerpt"
    )
    dashboard.add_argument("--discovery", type=Path, help="saved OBD capability report")
    for name in ("import-cem-identification", "import-ecm-dtcs"):
        commands.add_parser(name, help="decode a saved Volvo diagnostic trace").add_argument(
            "path", type=Path
        )
    args = parser.parse_args(argv)

    if args.command == "trip-efficiency":
        from p2_dice.trip import trip_efficiency

        try:
            print(json.dumps(trip_efficiency(args.path, args.max_gap_s), indent=2))
        except (OSError, ValueError, csv.Error) as error:
            print(f"trip-efficiency: {error}", file=sys.stderr)
            return 2
        return 0
    if args.command == "import-engine-capture":
        return import_engine_capture(args.path)
    if args.command in ("module-console", "import-cem-identification", "import-ecm-dtcs"):
        from p2_dice.cem import import_cem_identification
        from p2_dice.console import build_console
        from p2_dice.ecm import import_ecm_dtcs

        try:
            if args.command == "module-console":
                records = []
                if args.cem_trace:
                    records.append(import_cem_identification(args.cem_trace))
                if args.ecm_trace:
                    records.append(import_ecm_dtcs(args.ecm_trace))
                build_console(
                    args.output,
                    args.snapshot,
                    args.wiring,
                    args.manual,
                    records,
                    args.trip,
                    args.fills,
                    args.discovery,
                    args.d2_scan,
                )
                print(args.output.resolve())
            else:
                importer = (
                    import_ecm_dtcs
                    if args.command == "import-ecm-dtcs"
                    else import_cem_identification
                )
                print(json.dumps(importer(args.path), indent=2))
        except (OSError, ValueError, csv.Error, RecursionError) as error:
            print(f"{args.command}: {error}", file=sys.stderr)
            return 2
        return 0
    try:
        if args.command == "emissions-snapshot":
            return emissions_snapshot()
        if args.command == "clear-emissions-codes":
            return emissions_clear()
        if args.command == "read-stored-codes":
            return read_stored_codes()
        return rfc_version() if args.command == "rfc-version" else inventory()
    except ImportError:
        print(
            "The native IOKit extension is required. Build and run p2-dice on macOS.",
            file=sys.stderr,
        )
        return 2
    except (OSError, ValueError) as error:
        print(f"{args.command} incomplete: {error}", file=sys.stderr)
        return 2
