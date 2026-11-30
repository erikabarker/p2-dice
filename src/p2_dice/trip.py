import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path


def _measurement(text: str, line: int) -> float | None:
    if not text.strip():
        return None
    try:
        value = float(text)
    except ValueError as error:
        raise ValueError(f"line {line}: expected numeric measurement") from error
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"line {line}: invalid measurement")
    return value


def _completion(raw: dict[str, object], pid: str, row_end: float) -> float | None:
    detail = raw.get(pid)
    if not isinstance(detail, dict):
        return None
    time = detail.get("elapsed_s")
    if isinstance(time, (int, float)) and 0 <= time <= row_end:
        return float(time)
    return None


def _overlap(
    start: float, end: float, other_start: float | None, other_end: float | None, max_gap: float
) -> tuple[float, float, float] | None:
    if other_start is None or other_end is None or other_end <= other_start:
        return None
    gap = other_end - other_start
    if gap - max_gap > max(math.ulp(other_start), math.ulp(other_end)):
        return None
    left, right = max(start, other_start), min(end, other_end)
    if right <= left:
        return None
    seconds = right - left
    # For linear interpolation, the midpoint gives the interval mean.
    return (
        seconds,
        (left - start + seconds / 2) / (end - start),
        (left - other_start + seconds / 2) / gap,
    )


@dataclass
class _SpeedBand:
    seconds: float = 0
    distance_km: float = 0
    paired_km: float = 0
    fuel_complete: bool = True
    fuel_l: float = 0
    load_seconds: float = 0
    load_sum: float = 0

    def report(self, mph: int) -> dict[str, float | None]:
        return {
            "lower_mph": mph,
            "seconds": self.seconds,
            "distance_km": self.distance_km,
            "us_gal_per_100_mi": 100 * self.fuel_l / self.paired_km * 1.609344 / 3.785411784
            if self.fuel_complete and self.paired_km
            else None,
            "mean_load_pct": self.load_sum / self.load_seconds if self.load_seconds else None,
            "load_seconds": self.load_seconds,
        }


def trip_efficiency(
    path: Path, max_gap_s: float = 5, *, allow_incomplete: bool = False
) -> dict[str, object]:
    if not math.isfinite(max_gap_s) or max_gap_s <= 0:
        raise ValueError("max gap must be finite and positive")
    capture_incomplete = path.name.endswith(".csv.partial")
    previous: tuple[float, float | None, float | None] | None = None
    previous_load: float | None = None
    previous_fuel_time: float | None = None
    previous_load_time: float | None = None
    previous_end: float | None = None
    bands: dict[int, _SpeedBand] = {}
    distance = fuel = covered = fuel_covered = idle = idle_fuel = skipped = 0.0
    paired_km = 0.0
    fuel_complete = idle_fuel_complete = True
    started_at = None
    support_seen = False
    terminal = False
    gaps = samples = 0
    source = ""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        lines = (line for line in stream if not capture_incomplete or line.endswith("\n"))
        reader = csv.DictReader(lines, strict=True)
        names = reader.fieldnames or []
        required = {"elapsed_s", "speed_kph", "fuel_rate_lph"}
        if (names or not capture_incomplete) and (
            len(names) != len(set(names)) or not required.issubset(names)
        ):
            raise ValueError("expected unique columns including elapsed_s,speed_kph,fuel_rate_lph")
        native_combined = {
            "source_address",
            "timestamp_utc",
            "fuel_system_1",
            "raw_json",
            "rpm",
            "maf_gps",
            "short_trim_b1_pct",
        }.issubset(names)
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"line {reader.line_num}: wrong number of fields")
            if terminal:
                raise ValueError("rows after terminal recording status")
            if started_at is None and row.get("timestamp_utc"):
                started_at = row["timestamp_utc"]
            status = row.get("status", "")
            if "status" in names and status not in {
                "ok",
                "partial",
                "error",
                "interrupted",
                "support",
            }:
                raise ValueError(f"line {reader.line_num}: unsupported status")
            terminal = status in {"error", "interrupted"}
            timestamp = _measurement(row["elapsed_s"], reader.line_num)
            speed = _measurement(row["speed_kph"], reader.line_num)
            rate = _measurement(row["fuel_rate_lph"], reader.line_num)
            load = _measurement(row.get("load_pct", ""), reader.line_num)
            if load is not None and load > 100:
                raise ValueError(f"line {reader.line_num}: engine load exceeds 100 percent")
            if terminal and (speed is not None or rate is not None):
                raise ValueError("terminal recording row contains measurements")
            if terminal and timestamp is None:
                continue
            if timestamp is None or (status == "ok" and (speed is None or rate is None)):
                raise ValueError(f"line {reader.line_num}: missing expected measurement")
            address = row.get("source_address", "").strip()
            if address:
                if source and address != source:
                    raise ValueError("multiple source addresses in recording")
                source = address
            if status == "support":
                if support_seen or previous is not None or speed is not None or rate is not None:
                    raise ValueError("expected one initial support row without measurements")
                support_seen = True
                continue
            if previous_end is not None and timestamp <= previous_end:
                raise ValueError(f"line {reader.line_num}: timestamps must increase")
            previous_end = timestamp
            load_time: float | None = timestamp
            fuel_time: float | None = timestamp
            if native_combined and status in ("ok", "partial"):
                raw = json.loads(row["raw_json"])
                if not isinstance(raw, dict):
                    raise ValueError(f"line {reader.line_num}: invalid combined timing evidence")
                speed_time = _completion(raw, "0D", timestamp)
                fuel_time = _completion(raw, "5E", timestamp)
                load_time = _completion(raw, "04", timestamp)
                if (speed is not None and speed_time is None) or (
                    rate is not None and fuel_time is None
                ):
                    raise ValueError(f"line {reader.line_num}: missing signal completion time")
                if speed_time is not None:
                    timestamp = speed_time
            if previous is not None:
                start, start_speed, start_rate = previous
                dt = timestamp - start
                if dt <= 0:
                    raise ValueError(f"line {reader.line_num}: timestamps must increase")
                beyond_gap = dt - max_gap_s > max(math.ulp(start), math.ulp(timestamp))
                if beyond_gap or start_speed is None or speed is None:
                    skipped += dt
                    gaps += 1
                else:
                    covered += dt
                    hours = dt / 3600
                    distance += (speed / 2 + start_speed / 2) * hours
                    stopped = speed == start_speed == 0
                    if stopped:
                        idle += dt
                    paired_seconds = 0.0
                    pair_km = liters = 0.0
                    window = _overlap(start, timestamp, previous_fuel_time, fuel_time, max_gap_s)
                    if rate is not None and start_rate is not None and window is not None:
                        paired_seconds, speed_weight, fuel_weight = window
                        pair_hours = paired_seconds / 3600
                        pair_km = (start_speed + (speed - start_speed) * speed_weight) * pair_hours
                        liters = (start_rate + (rate - start_rate) * fuel_weight) * pair_hours
                        paired_km += pair_km
                        fuel += liters
                        fuel_covered += paired_seconds
                    if not paired_seconds:
                        fuel_complete = False
                    if stopped:
                        idle_fuel += liters
                        if paired_seconds < dt:
                            idle_fuel_complete = False
                    # Crossing a boundary gives no measured time within either speed range.
                    for lower in range(50, 75, 5):
                        lo, hi = lower * 1.609344, (lower + 5) * 1.609344
                        if lo <= start_speed < hi and lo <= speed < hi:
                            band = bands.setdefault(lower, _SpeedBand())
                            band.seconds += dt
                            band.distance_km += (speed / 2 + start_speed / 2) * hours
                            band.paired_km += pair_km
                            band.fuel_l += liters
                            if not paired_seconds:
                                band.fuel_complete = False
                            load_window = _overlap(
                                start, timestamp, previous_load_time, load_time, max_gap_s
                            )
                            if (
                                previous_load is not None
                                and load is not None
                                and load_window is not None
                            ):
                                load_seconds, _, weight = load_window
                                band.load_sum += (
                                    previous_load + (load - previous_load) * weight
                                ) * load_seconds
                                band.load_seconds += load_seconds
                            break
            previous = timestamp, speed, rate
            previous_load = load
            previous_fuel_time = fuel_time
            previous_load_time = load_time
            samples += int(not terminal)
    if not covered and not allow_incomplete:
        raise ValueError("need two speed readings within the maximum gap")
    complete = (
        bool(covered) and not gaps and not terminal and not capture_incomplete and fuel_complete
    )
    mpg = paired_km / fuel * (3.785411784 / 1.609344) if fuel and complete else None
    if not all(math.isfinite(v) for v in (covered, skipped, distance, fuel, mpg or 0)):
        raise ValueError("samples exceed numerical range")
    return {
        **({"started_at": started_at} if started_at is not None else {}),
        "samples": samples,
        "max_gap_s": max_gap_s,
        "gap_count": gaps,
        "skipped_s": skipped,
        "covered_s": covered,
        "fuel_covered_s": fuel_covered,
        "idle_s": idle,
        "idle_fuel_l": idle_fuel if idle_fuel_complete else None,
        "distance_km": distance,
        "fuel_l": fuel if fuel_covered else None,
        "us_mpg": mpg,
        "recording_incomplete": terminal or capture_incomplete or not covered,
        "speed_bands": [band.report(mph) for mph, band in sorted(bands.items())],
    }
