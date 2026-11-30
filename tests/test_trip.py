import csv
import json
from pathlib import Path

import pytest

from p2_dice.cli import main
from p2_dice.trip import trip_efficiency

HEADER = "elapsed_s,speed_kph,fuel_rate_lph\n"


@pytest.mark.parametrize(
    ("speed_times", "fuel_times", "covered", "fuel_liters"),
    [((1, 8), (2, 9), 0, None), ((3, 7), (3.5, 9.5), 4, None), ((3, 7), (4, 7), 4, 3 / 360)],
)
def test_combined_coverage_uses_real_query_completion_times(
    tmp_path: Path,
    speed_times: tuple[float, float],
    fuel_times: tuple[float, float],
    covered: int,
    fuel_liters: float | None,
) -> None:
    path = tmp_path / "trip.csv"
    with path.open("w", newline="") as file:
        out = csv.writer(file)
        out.writerow(
            [
                "elapsed_s",
                "speed_kph",
                "fuel_rate_lph",
                "status",
                "fuel_system_1",
                "raw_json",
                "timestamp_utc",
                "source_address",
                "short_trim_b1_pct",
                "maf_gps",
                "rpm",
                "load_pct",
            ]
        )
        for end, speed, fuel, load in zip((7, 10), speed_times, fuel_times, (3, 9), strict=True):
            raw = {"0D": {"elapsed_s": speed}, "5E": {"elapsed_s": fuel}, "04": {"elapsed_s": load}}
            out.writerow([end, 100, 10, "partial", "", json.dumps(raw), "", "0x12", "", "", "", 35])
    report = trip_efficiency(path, allow_incomplete=True)
    assert report["covered_s"] == covered
    assert report["distance_km"] == pytest.approx(100 * covered / 3600)
    if fuel_liters is None:
        assert report["us_mpg"] is None
        assert report["fuel_l"] is None
    else:
        assert report["fuel_l"] == pytest.approx(fuel_liters)
        assert report["fuel_covered_s"] == 3
        bands = report["speed_bands"]
        assert isinstance(bands, list)
        assert bands[0]["load_seconds"] == 0
        assert report["us_mpg"] == pytest.approx(10 * 3.785411784 / 1.609344)


def test_generic_csv_with_extra_columns_retains_its_own_timeline(tmp_path: Path) -> None:
    path = tmp_path / "trip.csv"
    path.write_text(
        "elapsed_s,speed_kph,fuel_rate_lph,status,fuel_system_1,raw_json\n"
        "1,50,5,ok,,vendor data\n3,50,5,ok,,vendor data\n"
    )
    assert trip_efficiency(path)["covered_s"] == 2


def test_highway_comparison_uses_only_observed_intervals_in_each_band(tmp_path: Path) -> None:
    path = tmp_path / "highway.csv"
    path.write_text(
        "elapsed_s,speed_kph,fuel_rate_lph,load_pct\n"
        "0,100,10,20\n2,100,10,40\n5,100,20,60\n"  # 60-65 mph
        "6,110,,40\n9,110,7,\n"  # cross into 65-70 mph, fuel then missing
        "40,110,20,90\n42,110,20,70\n"  # skip the 31-second gap
        "45,0,1,20\n"
    )
    bands = trip_efficiency(path)["speed_bands"]
    assert isinstance(bands, list)
    lower, higher = bands
    assert (lower["lower_mph"], lower["seconds"]) == (60, 5)
    assert lower["distance_km"] == pytest.approx(500 / 3600)
    assert lower["mean_load_pct"] == pytest.approx(42)
    assert lower["us_gal_per_100_mi"] == pytest.approx(13 * 1.609344 / 3.785411784)
    assert (higher["lower_mph"], higher["seconds"], higher["load_seconds"]) == (65, 5, 2)
    assert higher["mean_load_pct"] == 80
    assert higher["us_gal_per_100_mi"] is None


def test_trip_integrates_idle_and_motion_across_separate_segments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "trip.csv"
    path.write_text(HEADER + "0,0,2\n5,0,2\n100,36,4\n105,72,8\n")
    assert main(["trip-efficiency", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["covered_s"] == 10
    assert (result["gap_count"], result["skipped_s"]) == (1, 95)
    assert result["idle_s"] == 5
    assert result["idle_fuel_l"] == pytest.approx(10 / 3600)
    assert result["distance_km"] == pytest.approx(0.075)
    assert result["fuel_l"] == pytest.approx(40 / 3600)
    assert result["us_mpg"] is None


@pytest.mark.parametrize(
    "rows",
    ["0,0,1\n", "0,3,2\n6,3,2\n", "0,1,1\n0,1,1\n", "0,1,\n", "0,inf,1\n", "0,1,-1\n"],
)
def test_trip_rejects_unusable_samples(tmp_path: Path, rows: str) -> None:
    path = tmp_path / "trip.csv"
    path.write_text(HEADER + rows)
    assert main(["trip-efficiency", str(path)]) == 2


def test_zero_fuel_is_undefined_mpg(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "trip.csv"
    path.write_text(HEADER + "0,40,0\n10,40,0\n")
    assert main(["trip-efficiency", str(path), "--max-gap-s", "10"]) == 0
    assert json.loads(capsys.readouterr().out)["us_mpg"] is None


def test_complete_trip_converts_to_us_mpg(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "complete.csv"
    path.write_text(
        "elapsed_s,speed_kph,fuel_rate_lph,status\n0,,,support\n3.3,48.28032,3.785411784,ok\n8.3,48.28032,3.785411784,ok\n"
    )
    assert main(["trip-efficiency", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["us_mpg"] == pytest.approx(30)


def test_recorder_partial_fuel_retains_distance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "partial.csv"
    path.write_text(
        "elapsed_s,speed_kph,fuel_rate_lph,source_address,status\n"
        "0,36,,10,partial\n5,36,,10,partial\n10,,,,interrupted\n"
    )
    assert main(["trip-efficiency", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["distance_km"] == pytest.approx(0.05)
    assert result["fuel_l"] is None
    assert result["us_mpg"] is None
    assert result["fuel_covered_s"] == 0
    assert result["recording_incomplete"]


def test_configured_recording_keeps_its_first_timestamp(tmp_path: Path) -> None:
    path = tmp_path / "commute.csv"
    path.write_text(
        "timestamp_utc,elapsed_s,speed_kph,fuel_rate_lph\n"
        "2001-02-03T09:30:00Z,0,60,7\n"
        "2001-02-03T09:30:01Z,1,60,7\n"
    )
    assert trip_efficiency(path)["started_at"] == "2001-02-03T09:30:00Z"
