import csv
import io
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_engine import _RELEASE, ScriptedLink, event, packet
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


def test_fuel_profile_retains_unknown_loop_status_and_missing_values() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 2a 00 00 00")),
            ("01 03", response("41 03 03 10")),
            ("01 05", response("41 05 60", 0x13)),
            ("01 07", response("7f 01 12")),
        ]
    )
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1, fuel_diagnostics=True)
    _, row = rows(output)
    detail = json.loads(row["raw_json"])
    assert row["status"] == "partial"
    assert row["fuel_system_1"] == "Unrecognized (0x03)"
    assert row["fuel_system_2"] == "Closed loop · feedback fault"
    assert row["short_trim_b1_pct"] == row["long_trim_b1_pct"] == row["coolant_c"] == ""
    assert [detail[k]["status"] for k in ("05", "06", "07")] == [
        "no_reply",
        "unsupported",
        "negative_response",
    ]
    assert not link.steps


def test_fuel_profile_stops_if_none_of_its_signals_are_supported() -> None:
    link = snapshot_script([("01 00", response("41 00 00 18 00 01"))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="none of the four"):
        record_trip(link, output, source=0x12, samples=1, fuel_diagnostics=True)
    assert [row["status"] for row in rows(output)] == ["support", "error"]
    assert not link.steps


def test_combined_profile_stops_when_no_requested_signals_are_advertised() -> None:
    link = snapshot_script([("01 00", response("41 00 80 00 00 00"))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="No confirmed support"):
        record_trip(link, output, source=0x12, samples=2, combined=True)
    assert [row["status"] for row in rows(output)] == ["support", "error"]
    assert not link.steps


def test_fragment_with_foreign_pending_reply_stops_before_continuing() -> None:
    mixed = packet(event(b"\x00")) + response("7f 01 78", 0x13)
    link = snapshot_script([*support(), ("01 0d", mixed)])
    output = io.StringIO()
    with pytest.raises(TimeoutError, match="response remains pending"):
        record_trip(link, output, source=0x12, samples=1)
    assert json.loads(rows(output)[-1]["raw_json"])["0D"]["status"] == "response_pending"
    assert not link.steps


@pytest.mark.parametrize("close_status", [0, 1])
def test_failed_sample_keeps_rejected_event_with_its_request(close_status: int) -> None:
    rejected = event(b"\xa5")
    link = snapshot_script([*support(fuel=False), ("01 0d", packet(rejected) * 3)])
    link.steps[-1] = (b"\x51", packet(bytes((0x51, close_status))))
    output = io.StringIO()
    with pytest.raises(ValueError, match="outside ISO 9141-2 bounds"):
        record_trip(link, output, source=0x12, samples=1)
    failure = rows(output)[-1]
    assert failure["status"] == "error"
    assert failure["speed_kph"] == ""
    assert (
        f"OBD request 01 0d: rejected DiCE event ({len(rejected)} bytes): {rejected.hex(' ')}"
        in json.loads(failure["raw_json"])["notes"]
    )


@pytest.mark.parametrize("noise", [b"\xa5", b"\xa5\x00", bytes.fromhex("45 00 00 00 45")])
def test_isolated_unrecognizable_frame_keeps_independent_speed_reply_and_next_cycle(
    noise: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", lambda seconds: None)
    mixed = packet(event(noise)) + response("41 0d 64")
    link = snapshot_script(support() + sample(speed=mixed) + sample())
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=2)
    first, second = rows(output)[1:]
    detail = json.loads(first["raw_json"])
    assert first["speed_kph"] == second["speed_kph"] == "100.0"
    assert detail["rejected_0D"] == [
        f"OBD request 01 0d: rejected DiCE event ({len(event(noise))} bytes): {event(noise).hex(' ')}"
    ]
    assert len(detail["0D"]["raw_frames"]) == 1
    assert not link.steps


@pytest.mark.parametrize(
    ("rpm_reply", "expected_rpm", "status"),
    [
        (b"", "", "invalid_reply"),
        (response("41 0c 1f 40", 0x13), "", "invalid_reply"),
        (response("7f 01 12"), "", "negative_response"),
        (response("41 0c 1f 40"), "2000.0", "replied"),
    ],
)
def test_two_short_fragments_at_rpm_keep_valid_siblings_and_next_cycle(
    rpm_reply: bytes, expected_rpm: str, status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", lambda seconds: None)
    requests = sample(fuel=False)
    fragments = packet(event(b"\x00")) + packet(event(b"\x01"))
    requests[2] = ("01 0c", fragments + rpm_reply)
    link = snapshot_script(support(fuel=False) + requests + sample(fuel=False))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=2)
    first, second = rows(output)[1:]
    assert first["rpm"] == expected_rpm
    detail = json.loads(first["raw_json"])
    assert detail["0C"]["status"] == status
    assert len(detail["rejected_0C"]) == 2
    assert first["speed_kph"] == "100.0"
    assert first["maf_gps"] == "12.34"
    assert first["load_pct"] == second["load_pct"]
    assert second["rpm"] == "2000.0"
    assert not link.steps


def test_unrecognized_full_header_without_selected_reply_stops() -> None:
    noise = packet(event(bytes.fromhex("45 00 00 00 45")))
    link = snapshot_script([*support(), ("01 0d", noise)])
    output = io.StringIO()
    with pytest.raises(ValueError, match="response header"):
        record_trip(link, output, source=0x12, samples=1)
    assert rows(output)[-1]["status"] == "error"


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
    detail = json.loads(rows(output)[-1]["raw_json"])["0D"]
    assert detail["raw_frames"]
    assert detail["status"] == "invalid_length"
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
    [
        ["--samples", "0"],
        ["--samples", "10001"],
        ["--interval", "nan"],
        ["--interval", "0"],
        ["--interval", "60"],
    ],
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


def test_unresolved_pending_stops_before_any_further_vehicle_request() -> None:
    link = snapshot_script([*support(), ("01 0d", response("7f 01 78"))])
    output = io.StringIO()
    with pytest.raises(TimeoutError, match="ECU response remains pending"):
        record_trip(link, output, source=0x12, samples=2)
    row = rows(output)[-1]
    assert row["status"] == "error"
    assert json.loads(row["raw_json"])["0D"]["status"] == "response_pending"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_slowest_supported_cadence_keeps_short_single_pid_request_gaps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    requests: list[float] = []

    class TimedLink(ScriptedLink):
        def write(self, data: bytes) -> None:
            if data[4] == 0x84:
                requests.append(clock[0])
            clock[0] += 0.05
            super().write(data)

        def read(self, timeout_ms: int) -> bytes:
            try:
                return super().read(timeout_ms)
            except TimeoutError:
                clock[0] += timeout_ms / 1000
                raise

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    for module in ("engine", "snapshot", "trip_recorder"):
        monkeypatch.setattr(f"p2_dice.{module}.monotonic", lambda: clock[0])
    monkeypatch.setattr("p2_dice.trip_recorder.sleep", sleep)
    queries = [
        ("01 00", response("41 00 00 08 00 00")),
        ("01 0d", response("41 0d 64")),
        ("01 0d", response("41 0d 64")),
    ]
    link = TimedLink(list(snapshot_script(queries).steps))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=2, interval=4)
    assert requests[-1] - requests[-2] == pytest.approx(4)
    assert requests[-1] - requests[-2] < 5
    assert [row["speed_kph"] for row in rows(output)[1:]] == ["100.0", "100.0"]
    assert not link.steps


@pytest.mark.parametrize(
    ("pid", "data", "name", "expected"),
    [
        (0x0D, "00", "speed_kph", 0),
        (0x0D, "32", "speed_kph", 50),
        (0x5E, "00 c8", "fuel_rate_lph", 10),
        (0x10, "04 d2", "maf_gps", 12.34),
        (0x0C, "1f 40", "rpm", 2000),
        (0x04, "80", "load_pct", 12800 / 255),
    ],
)
def test_known_scalars_accept_only_four_byte_zero_fill_and_keep_raw(
    pid: int, data: str, name: str, expected: float
) -> None:
    size = len(bytes.fromhex(data))
    obd = f"41 {pid:02x} {data}" + " 00" * (4 - size)
    queries = [
        (request, response(obd) if request == f"01 {pid:02x}" else reply)
        for request, reply in sample()
    ]
    link = snapshot_script(support() + queries)
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    row = rows(output)[1]
    assert float(row[name]) == pytest.approx(expected)
    detail = json.loads(row["raw_json"])[f"{pid:02X}"]
    assert detail["status"] == "replied"
    assert detail["zero_fill_bytes"] == 4 - size
    assert bytes.fromhex(detail["raw_frames"][0])[3:-1] == bytes.fromhex(obd)
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_equal_short_and_zero_filled_replies_agree_after_normalization() -> None:
    speed = response("41 0d 32") + response("41 0d 32 00 00 00")
    link = snapshot_script(support() + sample(speed=speed))
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    row = rows(output)[1]
    assert row["speed_kph"] == "50.0"
    assert len(json.loads(row["raw_json"])["0D"]["raw_frames"]) == 2
    assert not link.steps


@pytest.mark.parametrize(
    "data",
    ["", "01 00", "01 00 00", "01 00 00 01", "01 00 00 00 00"],
)
def test_other_scalar_lengths_or_nonzero_fill_remain_invalid(data: str) -> None:
    link = snapshot_script([*support(), ("01 0d", response("41 0d " + data))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="requires 1"):
        record_trip(link, output, source=0x12, samples=1)
    detail = json.loads(rows(output)[-1]["raw_json"])["0D"]
    assert detail["status"] == "invalid_length"
    assert detail["raw_frames"]
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_conflicting_short_and_padded_values_remain_invalid() -> None:
    speed = response("41 0d 32") + response("41 0d 33 00 00 00")
    link = snapshot_script([*support(), ("01 0d", speed)])
    output = io.StringIO()
    with pytest.raises(ValueError, match="Conflicting"):
        record_trip(link, output, source=0x12, samples=1)
    detail = json.loads(rows(output)[-1]["raw_json"])["0D"]
    assert detail["status"] == "conflicting_reply"
    assert len(detail["raw_frames"]) == 2
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize("bitmap", ["10 19 00", "10 19 00 00 00"])
def test_support_bitmap_keeps_exact_four_byte_requirement(bitmap: str) -> None:
    link = snapshot_script([("01 00", response("41 00 " + bitmap))])
    output = io.StringIO()
    with pytest.raises(ValueError, match="requires 4"):
        record_trip(link, output, source=0x12, samples=1)
    assert json.loads(rows(output)[-1]["raw_json"])["00"]["status"] == "invalid_length"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize("reply", [b"", response("7f 01 12"), response("41 20 ff ff ff ff", 0x13)])
def test_optional_page_failure_keeps_confirmed_lower_page_signals(reply: bytes) -> None:
    queries = [
        ("01 00", response("41 00 00 18 00 01")),
        ("01 20", reply),
        ("01 0d", response("41 0d 00 00 00 00")),
        ("01 0c", response("41 0c 00 00 00 00")),
    ]
    link = snapshot_script(queries)
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    metadata, row = rows(output)
    discovery = json.loads(metadata["raw_json"])
    assert discovery["20"]["raw_frames"] or discovery["20"]["status"] == "no_reply"
    assert discovery["support_unknown_from"] == "0x21"
    assert row["status"] == "partial"
    assert row["speed_kph"] == row["rpm"] == "0.0"
    details = json.loads(row["raw_json"])
    assert details["5E"]["status"] == "support_unknown"
    assert details["10"]["status"] == details["04"]["status"] == "unsupported"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_silent_page40_leaves_fuel_unknown_without_requesting_it() -> None:
    link = snapshot_script([*support()[:2], ("01 40", b""), *sample(fuel=False)])
    output = io.StringIO()
    record_trip(link, output, source=0x12, samples=1)
    metadata, row = rows(output)
    assert json.loads(metadata["raw_json"])["support_unknown_from"] == "0x41"
    assert json.loads(row["raw_json"])["5E"]["status"] == "support_unknown"
    assert row["fuel_rate_lph"] == ""
    assert row["speed_kph"] == "100.0"
    assert not link.steps


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (response("7f 01 78"), "response_pending"),
        (response("41 20 00 00 00"), "invalid_length"),
        (response("41 20 00 00 00 00") + response("41 20 00 00 00 01"), "conflicting_reply"),
        (response("41 20 00 00 00 00") + response("7f 01 12"), "conflicting_reply"),
    ],
)
def test_optional_page_pending_malformed_and_conflict_still_abort(
    reply: bytes, status: str
) -> None:
    link = snapshot_script([support()[0], ("01 20", reply)])
    output = io.StringIO()
    with pytest.raises((ValueError, TimeoutError)):
        record_trip(link, output, source=0x12, samples=1)
    row = rows(output)[0]
    assert row["status"] == "error"
    assert json.loads(row["raw_json"])["20"]["status"] == status
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_silent_base_page_still_aborts_before_sampling() -> None:
    link = snapshot_script([("01 00", b"")])
    output = io.StringIO()
    with pytest.raises(ValueError, match="No supported-PID bitmap"):
        record_trip(link, output, source=0x12, samples=1)
    assert rows(output)[0]["status"] == "error"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize("selected_reply", [b"", response("7f 01 12")])
def test_optional_page_does_not_continue_while_another_responder_is_pending(
    selected_reply: bytes,
) -> None:
    pending = response("7f 01 78", 0x13)
    link = snapshot_script([support()[0], ("01 20", pending + selected_reply)])
    output = io.StringIO()
    with pytest.raises(TimeoutError, match="ECU response remains pending"):
        record_trip(link, output, source=0x12, samples=1)
    detail = json.loads(rows(output)[0]["raw_json"])["20"]
    assert detail["status"] == "response_pending"
    assert link.writes[-4:] == _RELEASE
    assert not link.steps
