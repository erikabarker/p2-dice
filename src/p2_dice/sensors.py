"""One read of advertised Mode 01 signals, retaining observations by responding address."""

import csv
import json
import math
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NotRequired, TypedDict

from p2_dice.discover import Capabilities, _discover
from p2_dice.engine import _BulkLink, _engine_session
from p2_dice.engine_reply import UnrecognizedObdFrame
from p2_dice.snapshot import _collect
from p2_dice.trip_recorder import _FUEL_SIGNALS, _SIGNALS, signal_payload

# Existing recorder definitions and standard SAE J1979 PID encodings.
# https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979
_CHANNELS = (
    *_SIGNALS,
    *_FUEL_SIGNALS[1:],
    (0x0F, "intake_c", 1, 1.0, -40),
    (0x11, "throttle_pct", 1, 100 / 255, 0),
    (0x4C, "commanded_throttle_pct", 1, 100 / 255, 0),
    (0x15, "oxygen_2_voltage_v", 2, 0.005, 0),
    (0x34, "oxygen_1_equivalence_ratio", 4, 1 / 32768, 0),
    (0x42, "module_voltage_v", 2, 0.001, 0),
    (0x49, "pedal_d_pct", 1, 100 / 255, 0),
    (0x4A, "pedal_e_pct", 1, 100 / 255, 0),
)
# These PIDs include a second field (trim or current) after the measured value.
_VALUE_BYTES = {0x15: 1, 0x34: 2}
_LABELS = {
    "oxygen_2_voltage_v": ("Oxygen sensor 2 voltage", "V"),
    "oxygen_1_equivalence_ratio": ("Oxygen sensor 1 measured equivalence ratio", "ratio"),
    "speed_kph": ("Vehicle speed", "km/h"),
    "rpm": ("Engine speed", "rpm"),
    "load_pct": ("Calculated engine load", "%"),
    "fuel_rate_lph": ("Fuel rate", "L/h"),
    "maf_gps": ("Mass airflow", "g/s"),
    "coolant_c": ("Coolant temperature", "°C"),
    "short_trim_b1_pct": ("Short-term fuel trim · bank 1", "%"),
    "long_trim_b1_pct": ("Long-term fuel trim · bank 1", "%"),
    "intake_c": ("Intake air temperature", "°C"),
    "throttle_pct": ("Throttle position", "%"),
    "commanded_throttle_pct": ("Commanded throttle actuator", "%"),
    "module_voltage_v": ("Control module voltage", "V"),
    "pedal_d_pct": ("Accelerator pedal position D", "%"),
    "pedal_e_pct": ("Accelerator pedal position E", "%"),
}


class Reading(TypedDict):
    source: str
    pid: str
    label: str
    unit: str
    status: str
    time: NotRequired[str]
    value: NotRequired[float]
    raw: NotRequired[list[str]]


class SensorReport(TypedDict):
    time: str
    status: str
    readings: list[Reading]
    capabilities: NotRequired[Capabilities]
    error: NotRequired[str]
    source_file: NotRequired[str]


def empty_report() -> SensorReport:
    return {"time": datetime.now(UTC).isoformat(), "status": "partial", "readings": []}


def read_sensors(link: _BulkLink) -> SensorReport:
    report = empty_report()
    try:
        with _engine_session(link) as (session, channel):
            support = _discover(nullcontext((session, channel)))
            report["capabilities"] = support
            targets: dict[int, list[Reading]] = {}
            for pid, name, _, _, _ in _CHANNELS:
                key = f"{pid:02X}"
                label, unit = _LABELS[name]
                for source in support["sources"]:
                    page = source["pages"][f"{32 * ((pid - 1) // 32):02X}"]
                    advertised = key in page["supported_pids"]
                    row: Reading = {
                        "source": source["source_address"],
                        "pid": key,
                        "label": label,
                        "unit": unit,
                        "status": "not_read"
                        if advertised
                        else "not_advertised"
                        if page["status"] in ("replied", "not_advertised")
                        else "support_unknown",
                    }
                    report["readings"].append(row)
                    if advertised:
                        targets.setdefault(pid, []).append(row)
            if "error" in support:
                raise OSError(support["error"])
            tag = len(support["queries"])
            for pid, _, width, factor, offset in _CHANNELS:
                if pid not in targets:
                    continue
                rejected: list[UnrecognizedObdFrame] = []
                frames, pending = _collect(
                    session, channel, tag, bytes((1, pid)), rejected=rejected
                )
                tag += 1
                timestamp = datetime.now(UTC).isoformat()
                for row in targets[pid]:
                    address = int(row["source"], 16)
                    selected = [frame for frame in frames if frame[2] == address]
                    row["time"] = timestamp
                    row["raw"] = [frame.hex(" ") for frame in selected]
                    finals = [frame for frame in selected if frame[3:6] != b"\x7f\x01\x78"]
                    if address in pending:
                        row["status"] = "response_pending"
                    elif not finals and rejected:
                        row["status"] = "invalid_reply"
                    else:
                        row["status"], data, _ = signal_payload(finals, width)
                        if data is not None:
                            value_bytes = data[: _VALUE_BYTES.get(pid, width)]
                            row["value"] = int.from_bytes(value_bytes, "big") * factor + offset
                if pending:
                    raise TimeoutError(
                        "A sensor reply remains pending. Remaining signals were not requested."
                    )
            if (
                support["status"] == "complete"
                and report["readings"]
                and all(
                    row["status"] in {"replied", "not_advertised"} for row in report["readings"]
                )
            ):
                report["status"] = "complete"
    except (OSError, ValueError) as error:
        report.update(status="partial", error=str(error))
    return report


def capture_sensors(archive: Path, scratch: Path) -> int:
    report = empty_report()
    try:
        from p2_dice import _iokit

        with _iokit.trip_link() as link:
            report = read_sensors(link)
    except (ImportError, OSError, ValueError) as error:
        report.update(status="partial", error=str(error))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    staged = scratch / f"sensors-{stamp}.json"
    staged.write_text(json.dumps(report, indent=2) + "\n")
    staged.chmod(0o600)
    staged.replace(archive / staged.name)
    return int(report["status"] != "complete")


def _trip_sample(sample: dict[str, str], path: Path) -> SensorReport | None:
    if sample.get("status") not in {"ok", "partial"} or not sample.get("source_address"):
        return None
    try:
        captured = datetime.fromisoformat(sample["timestamp_utc"])
        elapsed = float(sample["elapsed_s"])
        raw = json.loads(sample["raw_json"])
    except (KeyError, ValueError, TypeError):
        return None
    if captured.tzinfo is None or not math.isfinite(elapsed) or not isinstance(raw, dict):
        return None
    values: list[Reading] = []
    for pid, name, _, _, _ in _CHANNELS:
        key = f"{pid:02X}"
        detail = raw.get(key)
        if (
            not isinstance(detail, dict)
            or detail.get("status") != "replied"
            or not sample.get(name)
        ):
            continue
        frames = detail.get("raw_frames")
        if (
            not isinstance(frames, list)
            or not frames
            or not all(isinstance(f, str) for f in frames)
        ):
            continue
        try:
            value = float(sample[name])
            time = captured - timedelta(seconds=elapsed - float(detail["elapsed_s"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(value):
            label, unit = _LABELS[name]
            values.append(
                {
                    "source": sample["source_address"],
                    "pid": key,
                    "label": label,
                    "unit": unit,
                    "status": "replied",
                    "value": value,
                    "time": time.isoformat(),
                    "raw": frames,
                }
            )
    if not values:
        return None
    return {
        "time": captured.isoformat(),
        "status": "trip_sample",
        "readings": values,
        "source_file": path.name,
    }


def recent_sensor_evidence(archive: Path, trips: list[Path]) -> list[SensorReport]:
    """Keep the most recent parked attempt and latest measured sample available offline."""
    recent: list[SensorReport] = []
    measured: SensorReport | None = None
    for path in sorted(archive.glob("sensors-*.json"), reverse=True):
        report: SensorReport = json.loads(path.read_bytes())
        report["source_file"] = path.name
        if not recent:
            recent.append(report)
        if any("value" in row for row in report["readings"]):
            measured = report
            break
    latest = datetime.fromisoformat(measured["time"]) if measured else None
    for path in trips:
        with path.open(newline="") as stream:
            for row in csv.DictReader(stream):
                sample = _trip_sample(row, path)
                if sample:
                    captured = datetime.fromisoformat(sample["time"])
                    if latest is None or captured > latest:
                        latest, measured = captured, sample
    if measured and (not recent or measured is not recent[0]):
        recent.append(measured)
    return recent
