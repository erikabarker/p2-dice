import csv
import math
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


def trip_efficiency(path: Path, max_gap_s: float = 5) -> dict[str, float | int | None]:
    if not math.isfinite(max_gap_s) or max_gap_s <= 0:
        raise ValueError("max gap must be finite and positive")
    previous: tuple[float, float | None, float | None] | None = None
    distance = fuel = covered = fuel_covered = idle = idle_fuel = skipped = 0.0
    idle_fuel_complete = True
    support_seen = False
    terminal = False
    gaps = samples = 0
    source = ""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        required = {"elapsed_s", "speed_kph", "fuel_rate_lph"}
        if len(names) != len(set(names)) or not required.issubset(names):
            raise ValueError("expected unique columns including elapsed_s,speed_kph,fuel_rate_lph")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"line {reader.line_num}: wrong number of fields")
            if terminal:
                raise ValueError("rows after terminal recording status")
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
                    if rate is not None and start_rate is not None:
                        fuel_covered += dt
                        liters = (rate / 2 + start_rate / 2) * hours
                        fuel += liters
                        if stopped:
                            idle_fuel += liters
                    elif stopped:
                        idle_fuel_complete = False
            previous = timestamp, speed, rate
            samples += int(not terminal)
    if not covered:
        raise ValueError("need two speed readings within the maximum gap")
    complete = not gaps and not terminal and fuel_covered == covered
    mpg = distance / fuel * (3.785411784 / 1.609344) if fuel and complete else None
    if not all(math.isfinite(v) for v in (covered, skipped, distance, fuel, mpg or 0)):
        raise ValueError("samples exceed numerical range")
    return {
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
        "recording_incomplete": terminal,
    }
