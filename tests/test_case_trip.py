import csv
import fcntl
import io
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from test_console import embedded
from test_engine import _RELEASE, ScriptedLink
from test_snapshot import response, snapshot_script
from test_trip_recorder import sample, support

from p2_dice.case_app import refresh
from p2_dice.case_trip import _stop_on_input, main, record_case


def settings(tmp_path: Path) -> Path:
    path = tmp_path / "case.json"
    path.write_text(json.dumps({"archive": "archive"}))
    return path


def test_fuel_diagnostic_stream_and_evidence_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = settings(tmp_path)
    stop = Event()
    link = snapshot_script(
        [
            ("01 00", response("41 00 2e 00 00 01")),
            ("01 03", response("41 03 02 00 00 00")),
            ("01 05", response("41 05 78")),
            ("01 06", response("41 06 70")),
            ("01 07", response("41 07 90")),
        ]
    )
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(link))
    )

    class Stream(io.StringIO):
        def write(self, value: str) -> int:
            if json.loads(value)["status"] == "ok":
                stop.set()
            return super().write(value)

    stream = Stream()
    assert record_case(case, 0x12, stop, stream, fuel_diagnostics=True) == 0
    evidence = list((tmp_path / "archive" / "fuel-diagnostics").glob("*.csv*"))
    assert len(evidence) == 1
    assert evidence[0].suffix == ".csv"
    assert evidence[0].stat().st_mode & 0o777 == 0o600
    with evidence[0].open(newline="") as saved:
        support, row = list(csv.DictReader(saved))
    assert json.loads(support["raw_json"])["00"]["raw_frames"]
    assert json.loads(row["raw_json"])["03"]["zero_fill_bytes"] == 2
    latest = json.loads(stream.getvalue().splitlines()[-1])
    assert latest["status"] == "ok"
    assert latest["fuel_system_1"] == row["fuel_system_1"] == "Closed loop · oxygen sensor feedback"
    assert latest["fuel_system_2"] == "Not reported"
    assert latest["coolant_c"] == 80
    assert latest["short_trim_b1_pct"] == -12.5
    assert latest["long_trim_b1_pct"] == 12.5
    assert "speed_kph" not in row
    assert not link.steps
    assert link.writes[-4:] == _RELEASE
    page, status = refresh(case, "refresh")
    assert status == 0
    assert embedded(page)["trips"] == []


@pytest.mark.parametrize("direct_fuel", [True, False])
def test_combined_profile_archives_road_and_mixture_in_the_same_polling_cycles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, direct_fuel: bool
) -> None:
    case = settings(tmp_path)
    stop = Event()
    queries = [
        ("01 00", response("41 00 3e 1b 88 01")),
        ("01 20", response("41 20 00 00 10 01")),
        ("01 40", response("41 40 00 00 00 04" if direct_fuel else "41 40 00 00 00 00")),
    ]
    for short_trim in (response("41 06 78"), b""):
        queries.extend(
            [
                *sample(fuel=direct_fuel),
                ("01 03", response("41 03 02 00")),
                ("01 05", response("41 05 78")),
                ("01 06", short_trim),
                ("01 07", response("41 07 90")),
                ("01 0f", response("41 0f 44")),
                ("01 11", response("41 11 33")),
                ("01 15", response("41 15 80 ff") + response("41 15 80 fe")),
                ("01 34", response("41 34 80 00 7f ff") + response("41 34 80 00 80 00")),
            ]
        )
    link = snapshot_script(queries)
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(link))
    )
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", lambda seconds: None)

    class Stream(io.StringIO):
        def write(self, value: str) -> int:
            if json.loads(value).get("signal_status", {}).get("06") == "no_reply":
                stop.set()
            return super().write(value)

    stream = Stream()
    assert record_case(case, 0x12, stop, stream, combined=True) == 0
    (path,) = (tmp_path / "archive").glob("trip-*.csv")
    with path.open(newline="") as saved:
        _, first, second = list(csv.DictReader(saved))
    assert first["status"] == ("ok" if direct_fuel else "partial")
    assert first["speed_kph"] == "100.0"
    assert first["maf_gps"] == "12.34"
    assert first["rpm"] == "2000.0"
    assert float(first["load_pct"]) == pytest.approx(12800 / 255)
    assert first["fuel_rate_lph"] == ("10.0" if direct_fuel else "")
    assert first["fuel_system_1"] == "Closed loop · oxygen sensor feedback"
    assert first["coolant_c"] == "80.0"
    assert first["short_trim_b1_pct"] == "-6.25"
    assert first["long_trim_b1_pct"] == "12.5"
    assert first["intake_c"] == "28.0"
    assert first["throttle_pct"] == "20.0"
    assert first["oxygen_2_voltage_v"] == "0.64"
    assert first["oxygen_1_equivalence_ratio"] == "1.0"
    assert second["status"] == "partial"
    assert second["short_trim_b1_pct"] == ""
    detail = json.loads(second["raw_json"])
    assert detail["06"]["status"] == "no_reply"
    assert detail["0D"]["elapsed_s"] < detail["34"]["elapsed_s"] <= float(second["elapsed_s"])
    latest = json.loads(stream.getvalue().splitlines()[-1])
    assert latest["speed_elapsed_s"] == detail["0D"]["elapsed_s"]
    assert latest["speed_kph"] == 100
    assert latest["oxygen_2_voltage_v"] == 0.64
    assert "short_trim_b1_pct" not in latest
    page, status = refresh(case, "refresh")
    assert status == 0
    (trip,) = embedded(page)["trips"]
    assert trip["summary"]["samples"] == 2
    assert (trip["summary"]["us_mpg"] is not None) == direct_fuel
    assert not link.steps
    assert link.writes[-4:] == _RELEASE


def test_saved_and_unfinished_trips_share_capture_order(tmp_path: Path) -> None:
    case = settings(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    names = ["trip-20260115.csv.partial", "trip-20260116.csv", "trip-20260117.csv.partial"]
    for name in reversed(names):
        (archive / name).write_text("elapsed_s,speed_kph,fuel_rate_lph\n0,60,3\n1,60,3\n")
    page, _ = refresh(case, "refresh")
    assert [entry["name"] for entry in embedded(page)["trips"]] == names


def install_link(monkeypatch: pytest.MonkeyPatch, link: ScriptedLink, stop: Event) -> None:
    def write(data: bytes) -> None:
        link.write(data)
        body = link.writes[-1]
        if body[0] == 0x84 and body[10] == 0x0D:
            stop.set()

    boundary = SimpleNamespace(write=write, read=link.read)
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(boundary))
    )


def test_stop_during_cycle_saves_all_signals_then_releases_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = settings(tmp_path)
    stop = Event()
    link = snapshot_script(support() + sample())
    install_link(monkeypatch, link, stop)
    stream = io.StringIO()
    assert record_case(case, 0x12, stop, stream) == 0
    messages = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert [row["status"] for row in messages] == ["support", "ok"]
    assert messages[1]["speed_kph"] == 100
    assert messages[1]["fuel_rate_lph"] == 10
    assert messages[1]["load_pct"] == pytest.approx(12800 / 255)
    assert "raw_json" not in messages[1]
    assert messages[1]["timestamp_utc"].endswith("+00:00")
    assert messages[1]["elapsed_s"] >= messages[0]["elapsed_s"]
    path = next((tmp_path / "archive").glob("trip-*.csv*"))
    assert path.stat().st_mode & 0o777 == 0o600
    with path.open(newline="") as saved:
        rows = list(csv.DictReader(saved))
    assert [row["status"] for row in rows] == ["support", "ok"]
    assert rows[1]["source_address"] == "0x12"
    assert json.loads(rows[1]["raw_json"])["04"]["status"] == "replied"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_missing_fuel_stays_partial_and_is_never_inferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = Event()
    link = snapshot_script(support(fuel=False) + sample(fuel=False))
    install_link(monkeypatch, link, stop)
    stream = io.StringIO()
    assert record_case(settings(tmp_path), 0x12, stop, stream) == 0
    row = json.loads(stream.getvalue().splitlines()[-1])
    assert row["status"] == "partial"
    assert row["maf_gps"] == 12.34
    assert "fuel_rate_lph" not in row


def test_hardware_error_retains_failed_csv_and_refresh_still_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = settings(tmp_path)
    stop = Event()
    link = snapshot_script([*support(), ("01 0d", response("41 0d 00 01"))])
    install_link(monkeypatch, link, stop)
    stream = io.StringIO()
    assert record_case(case, 0x12, stop, stream) == 2
    assert json.loads(stream.getvalue().splitlines()[-1])["status"] == "error"
    path = next((tmp_path / "archive").glob("trip-*.csv*"))
    original = path.read_bytes()
    page, status = refresh(case, "refresh")
    assert status == 0
    trip = embedded(page)["trips"][0]
    assert trip["summary"]["recording_incomplete"] is True
    assert trip["summary"]["covered_s"] == 0
    assert trip["summary"]["us_mpg"] is None
    assert path.read_bytes() == original
    assert link.writes[-4:] == _RELEASE


def test_absent_interface_emits_error_without_an_empty_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def absent() -> None:
        raise OSError("No DiCE interface")

    monkeypatch.setitem(sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=absent))
    stream = io.StringIO()
    assert record_case(settings(tmp_path), 0x12, Event(), stream) == 2
    assert json.loads(stream.getvalue())["status"] == "error"
    assert not list((tmp_path / "archive").glob("trip-*.csv*"))


def test_case_operations_fail_fast_on_shared_archive_lock(tmp_path: Path) -> None:
    case = settings(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    with (archive / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stream = io.StringIO()
        assert record_case(case, 0x12, Event(), stream) == 2
        assert "Another case operation" in json.loads(stream.getvalue())["message"]
        with pytest.raises(BlockingIOError):
            refresh(case, "discover")
    assert not list(archive.glob("trip-*.csv*"))


@pytest.mark.parametrize("command", ["STOP\n", ""])
def test_input_stop_and_eof_request_graceful_cycle_completion(command: str) -> None:
    stop = Event()
    thread = Thread(target=_stop_on_input, args=(io.StringIO(command), stop))
    thread.start()
    thread.join(timeout=1)
    assert stop.is_set()


def test_explicit_source_is_required_before_device_access(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        main([str(settings(tmp_path))])
    assert error.value.code == 2


def test_refresh_deduplicates_configured_trip_and_archive_glob(tmp_path: Path) -> None:
    case = settings(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    trip = archive / "trip-one.csv"
    trip.write_text("elapsed_s,speed_kph,fuel_rate_lph\n0,10,2\n1,10,2\n")
    case.write_text(
        json.dumps({"archive": "archive", "trips": ["archive/../archive/trip-one.csv"]})
    )
    page, status = refresh(case, "refresh")
    assert status == 0
    reports = embedded(page)["trips"]
    assert len(reports) == 1
    assert reports[0]["summary"]["us_mpg"] > 0


def test_normal_stop_preserves_valid_efficiency_and_unique_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", lambda seconds: None)
    case = settings(tmp_path)
    for _ in range(2):
        stop = Event()

        class Stream(io.StringIO):
            def __init__(self, stop: Event) -> None:
                super().__init__()
                self.stop = stop
                self.samples = 0

            def write(self, value: str) -> int:
                if json.loads(value)["status"] == "ok":
                    self.samples += 1
                    if self.samples == 2:
                        self.stop.set()
                return super().write(value)

        link = snapshot_script(support() + sample() + sample())
        monkeypatch.setitem(
            sys.modules,
            "p2_dice._iokit",
            SimpleNamespace(trip_link=lambda current=link: nullcontext(current)),
        )
        assert record_case(case, 0x12, stop, Stream(stop)) == 0
        assert not link.steps
    page, _ = refresh(case, "refresh")
    trips = embedded(page)["trips"]
    assert len(trips) == 2
    assert all(trip["summary"]["us_mpg"] > 0 for trip in trips)
    assert all(trip["summary"]["recording_incomplete"] is False for trip in trips)


def test_real_interrupt_is_not_a_successful_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("p2_dice.trip_recorder.sleep", interrupt)
    link = snapshot_script(support() + sample())
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(link))
    )
    stream = io.StringIO()
    assert record_case(settings(tmp_path), 0x12, Event(), stream) == 130
    assert [json.loads(line)["status"] for line in stream.getvalue().splitlines()] == [
        "support",
        "ok",
        "interrupted",
    ]
    assert link.writes[-4:] == _RELEASE


@pytest.mark.parametrize("tail", ["", "3,10,"])
def test_abandoned_partial_preserves_distance_without_claiming_mpg(
    tmp_path: Path, tail: str
) -> None:
    case = settings(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    path = archive / "trip-crashed.csv.partial"
    original = "elapsed_s,speed_kph,fuel_rate_lph\n0,36,2\n1,36,2\n2,36,2\n" + tail
    path.write_text(original)
    page, status = refresh(case, "refresh")
    assert status == 0
    summary = embedded(page)["trips"][0]["summary"]
    assert summary["samples"] == 3
    assert summary["covered_s"] == 2
    assert summary["distance_km"] == pytest.approx(0.02)
    assert summary["us_mpg"] is None
    assert summary["recording_incomplete"] is True
    assert path.read_text() == original


def test_outer_usb_close_failure_leaves_capture_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = Event()
    link = snapshot_script(support() + sample())

    class Stream(io.StringIO):
        def write(self, value: str) -> int:
            if json.loads(value)["status"] == "ok":
                stop.set()
            return super().write(value)

    @contextmanager
    def failing_close() -> Iterator[ScriptedLink]:
        yield link
        raise OSError("USB close failed")

    monkeypatch.setitem(sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=failing_close))
    case = settings(tmp_path)
    stream = Stream()
    assert record_case(case, 0x12, stop, stream) == 2
    assert json.loads(stream.getvalue().splitlines()[-1])["status"] == "error"
    archive = tmp_path / "archive"
    assert len(list(archive.glob("trip-*.csv.partial"))) == 1
    assert not list(archive.glob("trip-*.csv"))
    page, _ = refresh(case, "refresh")
    assert embedded(page)["trips"][0]["summary"]["recording_incomplete"] is True
    assert link.writes[-4:] == _RELEASE


def test_empty_abandoned_partial_does_not_block_case_refresh(tmp_path: Path) -> None:
    case = settings(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "trip-before-header.csv.partial").touch()
    page, status = refresh(case, "refresh")
    assert status == 0
    summary = embedded(page)["trips"][0]["summary"]
    assert summary["samples"] == 0
    assert summary["us_mpg"] is None
    assert summary["recording_incomplete"] is True
