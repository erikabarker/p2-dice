"""Fuel consumption between full refills, including intervening partial refills."""

import csv
import math
from pathlib import Path


def fill_intervals(path: Path) -> list[dict[str, float]]:
    intervals = []
    start = previous = None
    gallons = 0.0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        columns = {"odometer_mi", "us_gallons", "fill"}
        names = rows.fieldnames or []
        if not columns.issubset(names) or len(names) != len(set(names)):
            raise ValueError("Fuel log requires odometer_mi, us_gallons and fill")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError(f"Fuel log line {rows.line_num}: wrong number of fields")
            try:
                miles = float(row["odometer_mi"])
                amount = float(row["us_gallons"])
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"Fuel log line {rows.line_num}: invalid odometer or gallons"
                ) from error
            kind = row["fill"]
            if (
                not math.isfinite(miles)
                or miles < 0
                or not math.isfinite(amount)
                or amount <= 0
                or (previous is not None and miles <= previous)
                or kind not in ("full", "partial", "restart")
            ):
                raise ValueError(
                    f"Fuel log line {rows.line_num}: check odometer order, gallons and fill type"
                )
            previous = miles
            if start is not None and kind != "restart":
                gallons += amount
                if kind == "full":
                    intervals.append(
                        {
                            "start_mi": start,
                            "end_mi": miles,
                            "us_gallons": gallons,
                            "us_mpg": (miles - start) / gallons,
                        }
                    )
            if kind in ("full", "restart"):
                start, gallons = miles, 0.0
    return intervals
