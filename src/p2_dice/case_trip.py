"""Stream fixed read-only OBD signals while preserving a private trip CSV."""

import argparse
import fcntl
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread
from time import monotonic
from typing import TextIO

from p2_dice.trip_recorder import FUEL_FIELDS, MIXTURE_SIGNALS, record_trip

_SIGNALS = ("speed_kph", "fuel_rate_lph", "maf_gps", "rpm", "load_pct")


def _stop_on_input(stream: TextIO, stop: Event) -> None:
    for line in stream:
        if line.strip() == "STOP":
            break
    stop.set()


def record_case(
    settings: Path,
    source: int,
    stop: Event,
    stream: TextIO,
    *,
    fuel_diagnostics: bool = False,
    combined: bool = False,
) -> int:
    started = monotonic()
    terminal = False
    fields = (
        "status",
        "timestamp_utc",
        "elapsed_s",
        *_SIGNALS,
        *FUEL_FIELDS,
        *(name for _, name, *_ in MIXTURE_SIGNALS),
    )

    def emit(row: dict[str, str | float]) -> None:
        nonlocal terminal
        event: dict[str, object] = {key: row[key] for key in fields if key in row}
        if (combined or fuel_diagnostics) and row["status"] in ("ok", "partial"):
            raw = json.loads(str(row["raw_json"]))
            if combined:
                for pid, field in (
                    ("0D", "speed_elapsed_s"),
                    ("0C", "rpm_elapsed_s"),
                    ("04", "load_elapsed_s"),
                    ("5E", "fuel_elapsed_s"),
                ):
                    if "elapsed_s" in raw[pid]:
                        event[field] = raw[pid]["elapsed_s"]
            if row["status"] == "partial":
                event["signal_status"] = {
                    key: value["status"] for key, value in raw.items() if isinstance(value, dict)
                }
        terminal = row["status"] in {"error", "interrupted"}
        if terminal:
            event["message"] = str(
                json.loads(str(row["raw_json"])).get("error", "Recording interrupted")
            )
        try:
            stream.write(json.dumps(event, allow_nan=False) + "\n")
            stream.flush()
        except BrokenPipeError:
            stop.set()

    def failure(status: str, message: str) -> None:
        if not terminal:
            emit(
                {
                    "status": status,
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                    "elapsed_s": monotonic() - started,
                    "raw_json": json.dumps({"error": message}),
                }
            )
        print(message, file=sys.stderr)

    try:
        if not 0 <= source <= 255 or source == 0xF1:
            raise ValueError("Select an observed ECU byte address other than tester 0xF1")
        case = json.loads(settings.read_text())
        archive = settings.resolve().parent / case["archive"]
        archive.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (archive / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise OSError(
                    "Another case operation is active; stop it before recording"
                ) from error
            if stop.is_set():
                return 0
            from p2_dice._iokit import trip_link

            with trip_link() as link:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
                directory = archive
                prefix = "trip"
                if fuel_diagnostics:
                    directory = archive / "fuel-diagnostics"
                    directory.mkdir(exist_ok=True, mode=0o700)
                    prefix = "fuel"
                descriptor, active = tempfile.mkstemp(
                    prefix=f"{prefix}-{stamp}-", suffix=".csv.partial", dir=directory
                )
                with os.fdopen(descriptor, "w", newline="", encoding="utf-8") as output:
                    record_trip(
                        link,
                        output,
                        source=source,
                        samples=10000,
                        stop=stop.is_set,
                        on_row=emit,
                        fuel_diagnostics=fuel_diagnostics,
                        combined=combined,
                    )
            Path(active).rename(Path(active).with_suffix(""))
    except KeyboardInterrupt:
        failure("interrupted", "Trip recording interrupted; saved rows retained")
        return 130
    except (ImportError, OSError, ValueError, KeyError, TypeError) as error:
        failure("error", f"Trip recording incomplete: {error}")
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--fuel-diagnostics", action="store_true")
    profile.add_argument("--combined", action="store_true")
    parser.add_argument(
        "--source",
        required=True,
        type=lambda text: int(text, 0),
        help="explicit source address from an observed OBD responder",
    )
    args = parser.parse_args(argv)
    if not 0 <= args.source <= 255 or args.source == 0xF1:
        parser.error("--source must be an observed ECU byte address other than tester 0xF1")
    stop = Event()
    Thread(target=_stop_on_input, args=(sys.stdin, stop), daemon=True).start()
    return record_case(
        args.settings,
        args.source,
        stop,
        sys.stdout,
        fuel_diagnostics=args.fuel_diagnostics,
        combined=args.combined,
    )


if __name__ == "__main__":
    raise SystemExit(main())
