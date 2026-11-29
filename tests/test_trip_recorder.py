import csv
import io
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_engine import _RELEASE
from test_snapshot import response, snapshot_script

from p2_dice.trip_recorder import main, record_trip


def support(*, fuel: bool = True) -> list[tuple[str, bytes]]:
    if not fuel:
        return [("01 00", response("41 00 10 19 00 00"))]
    return [
        ("01 00", response("41 00 10 19 00 01")),
        ("01 20", response("41 20 00 00 00 01")),
        ("01 40", response("41 40 00 00 00 04")),
    ]


def sample(*, fuel: bool = True, speed: bytes | None = None) -> list[tuple[str, bytes]]:
    queries = [("01 0d", response("41 0d 64") if speed is None else speed)]
    if fuel:
        queries.append(("01 5e", response("41 5e 00 c8")))
    return [
        *queries,
        ("01 10", response("41 10 04 d2")),
        ("01 0c", response("41 0c 1f 40")),
        ("01 04", response("41 04 80")),
    ]


def rows(output: io.StringIO) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(output.getvalue())))


def test_records_standard_units_raw_replies_and_only_selected_source() -> None:
    mixed = response("41 0d 01", 0x13) + response("41 0d 64")
    link = snapshot_script(support() + sample(speed=mixed))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    metadata, row = rows(output)
    assert metadata["status"] == "support"
    assert row["source_address"] == "0x12"
    assert row["status"] == "ok"
    assert float(row["speed_kph"]) == 100
    assert float(row["fuel_rate_lph"]) == 10
    assert float(row["maf_gps"]) == 12.34
    assert float(row["rpm"]) == 2000
    assert float(row["load_pct"]) == pytest.approx(12800 / 255)
    raw = json.loads(row["raw_json"])
    assert len(raw["0D"]["raw_frames"]) == 2
    assert raw["0D"]["elapsed_s"] <= float(row["elapsed_s"])
    assert all(body[9] == 1 for body in link.writes if body[0] == 0x84)
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_unsupported_fuel_remains_blank_without_maf_estimation() -> None:
    link = snapshot_script(support(fuel=False) + sample(fuel=False))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    row = rows(output)[1]
    assert row["status"] == "partial"
    assert row["fuel_rate_lph"] == ""
    assert row["maf_gps"] == "12.34"
    assert json.loads(row["raw_json"])["5E"]["status"] == "unsupported"
    assert not link.steps


@pytest.mark.parametrize("missing", [b"", response("41 0d 07", 0x13), response("7f 01 12")])
def test_missing_foreign_or_negative_speed_retains_gap_and_later_sample(
    missing: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", lambda seconds: None)
    link = snapshot_script(support() + sample(speed=missing) + sample())
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=2)
    first, second = rows(output)[1:]
    assert first["speed_kph"] == ""
    assert first["fuel_rate_lph"] == "10.0"
    assert first["status"] == "partial"
    assert second["speed_kph"] == "100.0"
    assert float(first["elapsed_s"]) < float(second["elapsed_s"])
    assert not link.steps


def test_does_not_use_another_ecus_supported_pid_map() -> None:
    link = snapshot_script([("01 00", response("41 00 ff ff ff ff", 0x13))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="selected ECU"):
        record_trip(link, output, source=0x12, samples=1)
    assert rows(output)[0]["status"] == "error"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_corrupt_signal_stops_without_losing_prior_rows() -> None:
    link = snapshot_script([*support(), ("01 0d", response("41 0d 00 01"))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="requires 1"):
        record_trip(link, output, source=0x12, samples=1)
    assert [row["status"] for row in rows(output)] == ["support", "error"]
    assert json.loads(rows(output)[-1]["raw_json"])["0D"]["raw_frames"]
    assert link.writes[-4:] == _RELEASE


def test_interrupt_keeps_csv_and_releases_filter_channel_and_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("p2_dice.trip_recorder.sleep", interrupt)
    link = snapshot_script(support() + sample())
    output = io.StringIO()
    with pytest.raises(KeyboardInterrupt):
        record_trip(link, output, source=0x12, samples=2)
    assert [row["status"] for row in rows(output)] == ["support", "ok", "interrupted"]
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize(
    "arguments",
    [["--samples", "0"], ["--samples", "10001"], ["--interval", "nan"], ["--interval", "0"]],
)
def test_invalid_limits_are_rejected_before_opening_any_device(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(["unused.csv", "--source", "0x12", *arguments])
    assert error.value.code == 2


def test_completed_pending_reply_supplies_the_final_measurement() -> None:
    link = snapshot_script(support() + sample(speed=response("7f 01 78") + response("41 0d 64")))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    row = rows(output)[1]
    assert row["speed_kph"] == "100.0"
    assert row["status"] == "ok"
    assert len(json.loads(row["raw_json"])["0D"]["raw_frames"]) == 2


def test_cli_creates_private_csv_and_preserves_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = snapshot_script(support() + sample())
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(link))
    )
    path = tmp_path / "trip.csv"
    arguments = [str(path), "--source", "0x12", "--samples", "1"]
    assert main(arguments) == 0
    assert path.stat().st_mode & 0o777 == 0o600
    original = path.read_bytes()
    assert main(arguments) == 2
    assert path.read_bytes() == original


def test_absent_interface_leaves_no_empty_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def absent() -> None:
        raise OSError("No DiCE interface")

    monkeypatch.setitem(sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=absent))
    path = tmp_path / "trip.csv"
    assert main([str(path), "--source", "0x12"]) == 2
    assert not path.exists()
