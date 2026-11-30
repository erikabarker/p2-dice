import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_engine import _RELEASE, ScriptedLink, event, packet
from test_snapshot import response, snapshot_script

from p2_dice.discover import main, read_capabilities


def test_keeps_every_source_anonymous_and_discovers_only_advertised_pages() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 00 00 01") + response("41 00 00 08 00 00", 0x13)),
            ("01 20", response("41 20 00 00 00 01")),
            ("01 40", response("41 40 00 00 00 04")),
        ]
    )
    result = read_capabilities(link)
    assert result["kind"] == "obd-capabilities"
    assert "oxygen_positions" not in result
    assert result["status"] == "complete"
    fuel, speed = result["sources"]
    assert [source["source_address"] for source in result["sources"]] == ["0x12", "0x13"]
    assert fuel["signals"]["fuel_rate_lph"] == "advertised"
    assert fuel["signals"]["speed_kph"] == "not_advertised"
    assert speed["signals"]["speed_kph"] == "advertised"
    assert speed["signals"]["fuel_rate_lph"] == "not_advertised"
    assert speed["pages"]["20"]["status"] == "not_advertised"
    assert result["queries"][1]["expected_sources"] == ["0x12"]
    assert len(result["queries"][0]["raw_frames"]) == 2
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_missing_source_on_required_page_stays_unknown_not_unsupported() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 00 00 01") + response("41 00 00 00 00 01", 0x13)),
            ("01 20", response("41 20 00 00 00 00")),
        ]
    )
    result = read_capabilities(link)
    assert result["status"] == "partial"
    assert result["queries"][1]["missing_sources"] == ["0x13"]
    assert result["sources"][0]["status"] == "complete"
    missing = result["sources"][1]
    assert missing["pages"]["20"]["status"] == "missing"
    assert missing["signals"]["fuel_rate_lph"] == "unknown"
    assert not link.steps


@pytest.mark.parametrize(
    ("first", "status"),
    [
        (response("7f 01 12"), "negative_response"),
        (response("41 00 00"), "invalid"),
        (response("41 00 00 08 00 00") + response("41 00 00 00 00 00"), "invalid"),
    ],
)
def test_invalid_or_negative_source_does_not_contaminate_other_capabilities(
    first: bytes, status: str
) -> None:
    link = snapshot_script([("01 00", first + response("41 00 00 08 00 00", 0x13))])
    result = read_capabilities(link)
    assert result["status"] == "partial"
    assert result["sources"][0]["pages"]["00"]["status"] == status
    assert set(result["sources"][0]["signals"].values()) == {"unknown"}
    assert result["sources"][1]["signals"]["speed_kph"] == "advertised"
    assert result["sources"][1]["status"] == "complete"


def test_completed_pending_keeps_raw_frames_and_uses_final_bitmap() -> None:
    link = snapshot_script([("01 00", response("7f 01 78") + response("41 00 00 08 00 00"))])
    result = read_capabilities(link)
    assert result["status"] == "complete"
    page = result["sources"][0]["pages"]["00"]
    assert page["status"] == "replied"
    assert len(page["raw_frames"]) == 2


def test_unresolved_pending_stops_before_page40_and_retains_prior_capabilities() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 08 00 01")),
            ("01 20", response("7f 01 78")),
        ]
    )
    result = read_capabilities(link)
    assert result["status"] == "partial"
    source = result["sources"][0]
    assert source["signals"]["speed_kph"] == "advertised"
    assert source["signals"]["fuel_rate_lph"] == "unknown"
    assert source["pages"]["20"]["status"] == "response_pending"
    assert source["pages"]["40"]["status"] == "not_requested"
    assert source["pages"]["20"]["raw_frames"]
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


def test_silence_is_not_a_complete_empty_source_inventory() -> None:
    link = snapshot_script([("01 00", b"")])
    result = read_capabilities(link)
    assert result["status"] == "partial"
    assert result["sources"] == []
    assert result["queries"][0]["status"] == "no_reply"
    assert not link.steps


def test_cleanup_failure_preserves_discovered_sources() -> None:
    link = snapshot_script([("01 00", response("41 00 00 08 00 00"))])
    link.steps[-1] = (b"\x51", packet(b"\x51\x03"))
    result = read_capabilities(link)
    assert result["status"] == "partial"
    assert "cleanup_error" in result
    assert "0x51" in result["cleanup_error"]
    assert result["sources"][0]["signals"]["speed_kph"] == "advertised"


def test_cli_creates_private_json_and_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = snapshot_script([("01 00", response("41 00 00 08 00 00"))])
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=lambda: nullcontext(link))
    )
    output = tmp_path / "capabilities.json"
    assert main([str(output)]) == 0
    assert output.stat().st_mode & 0o777 == 0o600
    original = output.read_bytes()
    assert main([str(output)]) == 2
    assert output.read_bytes() == original
    assert json.loads(original)["sources"][0]["signals"]["speed_kph"] == "advertised"


@pytest.mark.parametrize("error", [OSError("USB close failed"), KeyboardInterrupt()])
def test_native_close_failure_or_interrupt_does_not_discard_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    link = snapshot_script([("01 00", response("41 00 00 08 00 00"))])

    @contextmanager
    def native_link() -> Iterator[ScriptedLink]:
        yield link
        raise error

    monkeypatch.setitem(sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=native_link))
    output = tmp_path / "capabilities.json"
    assert main([str(output)]) == (130 if isinstance(error, KeyboardInterrupt) else 1)
    result = json.loads(output.read_text())
    assert result["status"] == "partial"
    assert result["sources"][0]["signals"]["speed_kph"] == "advertised"


def test_source_first_seen_on_later_page_keeps_missing_initial_bitmap() -> None:
    link = snapshot_script(
        [
            ("01 00", response("41 00 00 00 00 01")),
            ("01 20", response("41 20 00 00 00 00") + response("41 20 00 00 00 00", 0x13)),
        ]
    )
    result = read_capabilities(link)
    late = result["sources"][1]
    assert late["source_address"] == "0x13"
    assert late["status"] == "partial"
    assert late["pages"]["00"]["status"] == "missing"
    assert late["signals"]["speed_kph"] == "unknown"
    assert late["signals"]["fuel_rate_lph"] == "not_advertised"
    assert not link.steps


@pytest.mark.parametrize(
    "error", [ValueError("Invalid USB configuration descriptor"), OSError("No interface")]
)
def test_native_setup_failure_saves_partial_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def native_link() -> None:
        raise error

    monkeypatch.setitem(sys.modules, "p2_dice._iokit", SimpleNamespace(trip_link=native_link))
    output = tmp_path / "capabilities.json"
    assert main([str(output)]) == 1
    result = json.loads(output.read_text())
    assert result["status"] == "partial"
    assert result["error"] == str(error)
    assert result["sources"] == []
    assert output.stat().st_mode & 0o777 == 0o600


def test_parked_oxygen_positions_are_scoped_to_the_advertising_source() -> None:
    support = response("41 00 00 00 20 00") + response("41 00 00 00 20 00", 0x13)
    result = read_capabilities(
        snapshot_script(
            [
                ("01 00", support),
                (
                    "01 13",
                    packet(event(b"x"))
                    + response("7f 01 78")
                    + response("41 13 83")
                    + response("41 13 83 00 00 00")
                    + response("41 13 00", 0x17),
                ),
            ]
        )
    )
    assert "oxygen_positions" in result
    assert "oxygen_positions_rejected_events" in result
    assert len(result["oxygen_positions_rejected_events"]) == 1
    first, silent, unexpected = result["oxygen_positions"]
    assert result["status"] == "complete"
    assert (first["source_address"], first["status"], first["positions"]) == (
        "0x12",
        "replied",
        ["Bank 1, sensor 1", "Bank 1, sensor 2", "Bank 2, sensor 4"],
    )
    assert len(first["raw_frames"]) == 3
    assert (silent["source_address"], silent["status"], silent["raw_frames"]) == (
        "0x13",
        "no_reply",
        [],
    )
    assert unexpected["status"] == "unexpected_source"
    assert not unexpected["advertised"]
    assert not unexpected["positions"]
    assert len(unexpected["raw_frames"]) == 1


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (b"", "no_reply"),
        (response("7f 01 78"), "response_pending"),
        (response("7f 01 12"), "negative_response"),
        (response("41 13 01 00"), "invalid_length"),
        (response("41 13 03") + response("41 13 83"), "conflicting_reply"),
        (response("41 13 00"), "replied"),
    ],
)
def test_optional_position_evidence_does_not_invalidate_support_pages(
    reply: bytes, status: str
) -> None:
    link = snapshot_script([("01 00", response("41 00 00 00 20 00")), ("01 13", reply)])
    result = read_capabilities(link)
    assert result["status"] == "complete"
    assert "oxygen_positions" in result
    read = result["oxygen_positions"][0]
    assert (read["status"], read["positions"]) == (status, [])
    assert not link.steps


def test_rejected_optional_event_preserves_completed_capabilities() -> None:
    link = snapshot_script(
        [("01 00", response("41 00 00 00 20 00")), ("01 13", packet(event(b"xyz")))]
    )
    result = read_capabilities(link)
    assert result["status"] == "complete"
    assert "oxygen_positions_error" in result
    assert "rejected DiCE event" in result["oxygen_positions_error"]
    assert "oxygen_positions" in result
    (reading,) = result["oxygen_positions"]
    assert (reading["source_address"], reading["status"], reading["positions"]) == (
        "0x12",
        "read_failed",
        [],
    )
    assert result["sources"][0]["pages"]["00"]["supported_pids"] == ["13"]
    assert link.writes[-4:] == _RELEASE
