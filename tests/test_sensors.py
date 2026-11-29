import csv
import json
from pathlib import Path

from test_snapshot import response, snapshot_script

from p2_dice.sensors import read_sensors, recent_sensor_evidence


def test_single_session_reads_only_advertised_pids_once_per_bus_for_both_responders() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 0C 03 80 01") + response("41 00 08 00 00 00", 0x13)),
            ("01 20", response("41 20 00 00 00 01")),
            ("01 40", response("41 40 40 D0 00 00")),
            ("01 10", response("41 10 02 58")),
            ("01 05", response("41 05 50 00 00 00") + response("41 05 00", 0x13)),
            ("01 06", response("41 06 7C")),
            ("01 0F", response("41 0F 40")),
            ("01 11", response("41 11 33")),
            ("01 4C", response("41 4C 66")),
            ("01 42", response("41 42 36 B0")),
            ("01 49", response("41 49 33")),
            ("01 4A", response("41 4A 66")),
        ]
    )
    report = read_sensors(link)
    assert report["status"] == "complete"
    assert not link.steps
    values = {
        (r["source"], r["pid"]): (r.get("value"), r["unit"])
        for r in report["readings"]
        if "value" in r
    }
    assert values == {
        ("0x12", "10"): (6.0, "g/s"),
        ("0x12", "05"): (40.0, "°C"),
        ("0x13", "05"): (-40.0, "°C"),
        ("0x12", "06"): (-3.125, "%"),
        ("0x12", "0F"): (24.0, "°C"),
        ("0x12", "11"): (20, "%"),
        ("0x12", "4C"): (40, "%"),
        ("0x12", "42"): (14.0, "V"),
        ("0x12", "49"): (20, "%"),
        ("0x12", "4A"): (40, "%"),
    }
    assert all(r.get("raw") and r.get("time") for r in report["readings"] if "value" in r)
    assert all(r["status"] == "not_advertised" for r in report["readings"] if "value" not in r)


def test_oxygen_measurements_use_full_frame_but_only_the_specified_field() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 00 08 01")),
            ("01 20", response("41 20 00 00 10 00")),
            ("01 15", response("41 15 A0 FE")),
            ("01 34", response("41 34 80 00 FF FE")),
        ]
    )
    report = read_sensors(link)
    observed = {r["pid"]: r for r in report["readings"] if "value" in r}
    assert not link.steps
    assert report["status"] == "complete"
    assert (observed["15"].get("value"), observed["15"]["unit"]) == (0.8, "V")
    assert (observed["34"].get("value"), observed["34"]["unit"]) == (1.0, "ratio")
    assert "80 00 ff fe" in observed["34"].get("raw", [])[0]
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 00 08 01")),
            ("01 20", response("41 20 00 00 10 00")),
            ("01 15", response("41 15 A0")),
            ("01 34", response("41 34 80 00")),
        ]
    )
    rows = {r["pid"]: r for r in read_sensors(link)["readings"]}
    assert all(
        rows[pid]["status"] == "invalid_length" and "value" not in rows[pid] for pid in ("15", "34")
    )


def test_conflict_on_one_source_keeps_other_values_and_pending_stops_next_query() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 0E 00 00 00") + response("41 00 08 00 00 00", 0x13)),
            ("01 05", response("41 05 42") + response("41 05 43") + response("41 05 44", 0x13)),
            ("01 06", response("7F 01 78")),
        ]
    )
    report = read_sensors(link)
    rows = {(r["source"], r["pid"]): r for r in report["readings"]}
    assert report["status"] == "partial"
    assert not link.steps
    assert rows["0x12", "05"]["status"] == "conflicting_reply"
    assert rows["0x13", "05"].get("value") == 28.0
    assert rows["0x12", "06"]["status"] == "response_pending"
    assert rows["0x12", "07"]["status"] == "not_read"
    assert "value" not in rows["0x12", "07"]


def test_offline_empty_attempt_keeps_original_trip_measurement(tmp_path: Path) -> None:
    (tmp_path / "sensors-20200102.json").write_text(
        json.dumps({"status": "partial", "time": "2020-01-02T00:00:00Z", "readings": []})
    )
    trip = tmp_path / "trip-20200101.csv"
    sample = {
        "status": "partial",
        "timestamp_utc": "2020-01-01T00:01:00+00:00",
        "elapsed_s": "3",
        "source_address": "0x12",
        "rpm": "812",
        "raw_json": json.dumps(
            {"0C": {"status": "replied", "elapsed_s": 2.5, "raw_frames": ["test"]}}
        ),
    }
    with trip.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=sample)
        writer.writeheader()
        writer.writerow(sample)
        writer.writerow({**sample, "elapsed_s": "NaN"})
        out.write('partial,2020-01-02T00:00:00Z,3,0x12,1000,"{')
    attempt, old = recent_sensor_evidence(tmp_path, [trip])
    assert attempt["status"] == "partial"
    assert attempt["readings"] == []
    assert old.get("source_file") == trip.name
    assert old["readings"][0].get("value") == 812
    assert old["readings"][0].get("time") == "2020-01-01T00:00:59.500000+00:00"

    (tmp_path / "sensors-20191230.json").write_text(
        json.dumps(
            {"status": "complete", "time": "2019-12-30T00:00:00Z", "readings": [{"value": 1}]}
        )
    )
    assert recent_sensor_evidence(tmp_path, [trip]) == [attempt, old]


def test_native_case_action_archives_individual_replies(tmp_path: Path, monkeypatch) -> None:
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    import p2_dice
    from p2_dice.case_app import refresh

    link = snapshot_script(
        [("01 00", response("41 00 08 00 00 00")), ("01 05", response("41 05 65"))]
    )
    native = SimpleNamespace(trip_link=lambda: nullcontext(link))
    monkeypatch.setitem(sys.modules, "p2_dice._iokit", native)
    monkeypatch.setattr(p2_dice, "_iokit", native, raising=False)
    settings = tmp_path / "case.json"
    settings.write_text('{"archive":"archive"}')
    _, status = refresh(settings, "sensors")
    assert status == 0
    (archived,) = list((tmp_path / "archive").glob("sensors-*.json"))
    record = json.loads(archived.read_text())
    assert [r["value"] for r in record["readings"] if "value" in r] == [61]
    visible = json.loads((tmp_path / "dashboard-data.json").read_text())["sensor_evidence"]
    assert visible[0]["source_file"] == archived.name
    assert visible[0]["readings"] == record["readings"]
