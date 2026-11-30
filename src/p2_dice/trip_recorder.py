"""Record fixed standard Mode 01 signals; never derive fuel from airflow.

PID units/scales: https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979
Queries are sequential. A row is a polling cycle, not simultaneous measurements;
raw_json retains each query's host completion time, status and validated replies.
"""

import argparse
import csv
import json
import math
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from typing import TextIO

from p2_dice.engine import _BulkLink, _engine_session
from p2_dice.engine_reply import ShortObdFragment, UnrecognizedObdFrame
from p2_dice.snapshot import _collect, _pids

COLUMNS: tuple[str, ...] = (
    "timestamp_utc",
    "elapsed_s",
    "source_address",
    "speed_kph",
    "fuel_rate_lph",
    "maf_gps",
    "rpm",
    "load_pct",
    "status",
    "raw_json",
)
_SIGNALS = (
    (0x0D, "speed_kph", 1, 1.0, 0),
    (0x5E, "fuel_rate_lph", 2, 0.05, 0),
    (0x10, "maf_gps", 2, 0.01, 0),
    (0x0C, "rpm", 2, 0.25, 0),
    (0x04, "load_pct", 1, 100 / 255, 0),
)
_FUEL_SIGNALS = (
    (0x03, "fuel_system_1", 2, 1.0, 0),
    (0x05, "coolant_c", 1, 1.0, -40),
    (0x06, "short_trim_b1_pct", 1, 100 / 128, -100),
    (0x07, "long_trim_b1_pct", 1, 100 / 128, -100),
)
MIXTURE_SIGNALS = (
    (0x0F, "intake_c", 1, 1.0, -40),
    (0x11, "throttle_pct", 1, 100 / 255, 0),
    (0x15, "oxygen_2_voltage_v", 2, 0.005, 0),
    (0x34, "oxygen_1_equivalence_ratio", 4, 1 / 32768, 0),
)
FUEL_FIELDS = (
    "fuel_system_1",
    "fuel_system_2",
    "coolant_c",
    "short_trim_b1_pct",
    "long_trim_b1_pct",
)
_FUEL_STATES = {
    0: "Not reported",
    1: "Open loop · warming up",
    2: "Closed loop · oxygen sensor feedback",
    4: "Open loop · load or deceleration",
    8: "Open loop · system fault",
    16: "Closed loop · feedback fault",
}


def signal_payload(frames: list[bytes], width: int) -> tuple[str, bytes | None, bool]:
    if not frames:
        return "no_reply", None, False
    if any(frame[3] == 0x7F for frame in frames):
        status = (
            "negative_response"
            if all(frame[3] == 0x7F for frame in frames)
            else "conflicting_reply"
        )
        return status, None, False
    values: set[bytes] = set()
    padded = False
    for frame in frames:
        data = frame[5:-1]
        if width in (1, 2) and len(data) == 4 and not any(data[width:]):
            padded = True
            data = data[:width]
        if len(data) != width:
            return "invalid_length", None, padded
        values.add(data)
    if len(values) != 1:
        return "conflicting_reply", None, padded
    return "replied", values.pop(), padded


def scalar_value(pid: int, data: bytes, factor: float, offset: int) -> float:
    # The rear oxygen PID also carries trim, and the wideband PID also carries current.
    if pid == 0x15:
        data = data[:1]
    elif pid == 0x34:
        data = data[:2]
    return int.from_bytes(data, "big") * factor + offset


def record_trip(
    link: _BulkLink,
    output: TextIO,
    *,
    source: int,
    samples: int = 60,
    interval: float = 1.0,
    fuel_diagnostics: bool = False,
    combined: bool = False,
    stop: Callable[[], bool] | None = None,
    on_row: Callable[[dict[str, str | float]], None] | None = None,
) -> None:
    if not 0 <= source <= 255 or source == 0xF1:
        raise ValueError("source must be an ECU byte address other than tester 0xF1")
    if not 1 <= samples <= 10000 or not math.isfinite(interval) or not 1 <= interval <= 4:
        raise ValueError("samples must be 1..10000 and interval 1..4 seconds")
    if fuel_diagnostics and combined:
        raise ValueError("Choose only one recording profile")
    signals = _SIGNALS
    fields = COLUMNS[3:-2]
    required = ("speed_kph", "fuel_rate_lph")
    if fuel_diagnostics:
        signals = _FUEL_SIGNALS
        fields = required = FUEL_FIELDS
    elif combined:
        signals = (*_SIGNALS, *_FUEL_SIGNALS, *MIXTURE_SIGNALS)
        fields = required = (*fields, *FUEL_FIELDS, *(name for _, name, *_ in MIXTURE_SIGNALS))
    columns = (*COLUMNS[:3], *fields, *COLUMNS[-2:])
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    output.flush()
    started = monotonic()
    details: dict[str, object] = {}

    def row(status: str, values: dict[str, float | str]) -> None:
        entry: dict[str, str | float] = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "elapsed_s": monotonic() - started,
            "source_address": f"0x{source:02X}",
            "status": status,
            "raw_json": json.dumps(details, separators=(",", ":")),
            **values,
        }
        writer.writerow(entry)
        output.flush()
        if on_row is not None:
            on_row(entry)

    try:
        with _engine_session(link) as (session, channel):
            tag = 0

            def query(pid: int, size: int) -> bytes | None:
                nonlocal tag
                request = bytes((1, pid))
                rejected: list[UnrecognizedObdFrame] = []
                try:
                    frames, pending = _collect(
                        session,
                        channel,
                        tag,
                        request,
                        rejected=rejected if details["stage"] == "sample" else None,
                        allow_fragment_pair=True,
                    )
                finally:
                    if rejected:
                        details[f"rejected_{pid:02X}"] = [
                            note for error in rejected for note in error.__notes__
                        ]
                tag = (tag + 1) % 65536
                record: dict[str, object] = {
                    "elapsed_s": monotonic() - started,
                    "request": request.hex(" "),
                    "raw_frames": [frame.hex(" ") for frame in frames],
                    "status": "no_reply",
                }
                details[f"{pid:02X}"] = record
                selected = [
                    frame
                    for frame in frames
                    if frame[2] == source and not (frame[3] == 0x7F and frame[5] == 0x78)
                ]
                if pending and (source in pending or pid in (0x20, 0x40) or rejected):
                    record["status"] = "response_pending"
                    raise TimeoutError(f"PID {pid:02X}: ECU response remains pending")
                if rejected and not any(frame[3] == 0x41 for frame in selected):
                    if not all(isinstance(error, ShortObdFragment) for error in rejected):
                        raise rejected[0]
                    if not selected:
                        record["status"] = "invalid_reply"
                        return None
                status, data, padded = signal_payload(selected, size)
                record["status"] = status
                if padded:
                    record["zero_fill_bytes"] = 4 - size
                if status == "invalid_length":
                    raise ValueError(f"PID {pid:02X} requires {size} data bytes")
                if status == "conflicting_reply":
                    raise ValueError(f"Conflicting PID {pid:02X} replies from selected ECU")
                return data

            supported: set[int] = set()
            unknown_from: int | None = None
            details["stage"] = "support"
            for base in (0,) if fuel_diagnostics else (0, 0x20, 0x40):
                if base and base not in supported:
                    break
                bitmap = query(base, 4)
                if bitmap is None:
                    if base:
                        unknown_from = base + 1
                        details["support_unknown_from"] = f"0x{unknown_from:02X}"
                        break
                    raise ValueError(f"No supported-PID bitmap from selected ECU for {base:02X}")
                supported.update(_pids(base, bitmap))
            row("support", {})
            if (combined or fuel_diagnostics) and not any(pid in supported for pid, *_ in signals):
                if fuel_diagnostics:
                    raise ValueError("Selected ECU advertises none of the four fuel diagnostic PIDs")
                raise ValueError("No confirmed support for the combined road and fuel PIDs")
            for index in range(samples):
                if stop is not None and stop():
                    break
                sample_started = monotonic()
                details = {"stage": "sample"}
                values: dict[str, float | str] = {}
                for pid, name, size, factor, offset in signals:
                    if pid not in supported:
                        details[f"{pid:02X}"] = {
                            "status": "support_unknown"
                            if unknown_from is not None and pid >= unknown_from
                            else "unsupported"
                        }
                        continue
                    data = query(pid, size)
                    if data is None:
                        continue
                    if pid == 0x03:
                        for field, state in zip(
                            ("fuel_system_1", "fuel_system_2"), data, strict=True
                        ):
                            values[field] = _FUEL_STATES.get(state, f"Unrecognized (0x{state:02X})")
                    else:
                        values[name] = scalar_value(pid, data, factor, offset)
                row("ok" if all(key in values for key in required) else "partial", values)
                if stop is not None and stop():
                    break
                if index + 1 < samples:
                    sleep(max(0, interval - (monotonic() - sample_started)))
    except (OSError, ValueError, KeyboardInterrupt) as error:
        details["error"] = str(error)
        details["notes"] = getattr(error, "__notes__", [])
        row("interrupted" if isinstance(error, KeyboardInterrupt) else "error", {})
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record fixed read-only OBD signals to a new CSV.")
    parser.add_argument(
        "output", type=Path, help="new private CSV path; existing files are preserved"
    )
    parser.add_argument(
        "--source",
        required=True,
        type=lambda text: int(text, 0),
        help="selected ECU address, e.g. 0x12",
    )
    parser.add_argument("--samples", type=int, default=60)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument(
        "--combined", action="store_true", help="record road and mixture signals together"
    )
    profile.add_argument(
        "--fuel-diagnostics",
        action="store_true",
        help="record fuel-system status, coolant and bank 1 trims",
    )
    parser.add_argument(
        "--interval", type=float, default=1.0, help="minimum polling-cycle interval in seconds"
    )
    args = parser.parse_args(argv)
    if not 0 <= args.source <= 255 or args.source == 0xF1:
        parser.error("--source must be an ECU byte address other than tester 0xF1")
    if (
        not 1 <= args.samples <= 10000
        or not math.isfinite(args.interval)
        or not 1 <= args.interval <= 4
    ):
        parser.error("--samples must be 1..10000 and --interval 1..4 seconds")
    try:
        from p2_dice._iokit import trip_link

        with (
            trip_link() as link,
            os.fdopen(
                os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                "w",
                newline="",
                encoding="utf-8",
            ) as output,
        ):
            record_trip(
                link,
                output,
                source=args.source,
                samples=args.samples,
                interval=args.interval,
                fuel_diagnostics=args.fuel_diagnostics,
                combined=args.combined,
            )
    except KeyboardInterrupt:
        print("Trip recording interrupted; existing rows retained.", file=sys.stderr)
        return 130
    except (ImportError, OSError, ValueError) as error:
        print(f"Trip recording incomplete: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
