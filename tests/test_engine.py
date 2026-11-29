import json
import sys
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from p2_dice.cli import main
from p2_dice.engine import read_stored_codes

_CHANNEL = 0x4B
_REQUEST = bytes.fromhex("84 4b 08 00 00 00 68 6a f1 03")
_RELEASE = [bytes.fromhex(raw) for raw in ("3c 4b 75", "33 4b", "31 4b", "51")]


def packet(body: bytes) -> bytes:
    prefix = bytes((0xB5, len(body) + 1, 0))
    return prefix + bytes([(sum(prefix) + 105) % 256]) + body + bytes([(sum(body) + 105) % 256])


def event(data: bytes, *, confirm: bool = False, tag: int = 0) -> bytes:
    return (
        bytes((0x85, 0, len(data) + 10, 0, tag, 0, _CHANNEL, 4 if confirm else 0)) + bytes(4) + data
    )


class ScriptedLink:
    def __init__(
        self, steps: list[tuple[bytes, bytes]], *, after_init: bytes | None = None
    ) -> None:
        self.after_init = after_init
        self.steps = deque(steps)
        self.pending: deque[bytes] = deque()
        self.writes: list[bytes] = []

    def write(self, data: bytes) -> None:
        expected, response = self.steps.popleft()
        assert data == packet(expected)
        self.writes.append(expected)
        if response:
            # Split the length and checksum across USB reads, including coalesced events.
            self.pending.extend((response[:2], response[2:]))

        if expected[0] == 0x86 and self.after_init is not None:
            self.pending.append(self.after_init)

    def read(self, timeout_ms: int) -> bytes:
        assert 0 < timeout_ms <= 6000
        if not self.pending:
            raise TimeoutError("No further USB data")
        return self.pending.popleft()


def script(events: bytes) -> list[tuple[bytes, bytes]]:
    commands = [
        ("00", "00 00 01 01 18"),
        ("50", "50 00"),
        ("30 00", "30 00 4b"),
        ("34 4b 00 a0 28 00 00", "34 00"),
        ("34 4b 04 01 00 00 00", "34 00"),
        ("34 4b 02 01 00 00 00", "34 00"),
        ("34 4b 01 01 00 00 00", "34 00"),
        ("34 4b 1a 00 00 00 00", "34 00"),
        ("32 4b", "32 00"),
        ("37 4b", "37 00 10 00"),
        ("3b 4b 01" + " 00" * 24, "3b 00 75"),
        ("86 4b 33", "86 00 00 08 08"),
    ]
    return (
        [(bytes.fromhex(req), packet(bytes.fromhex(resp))) for req, resp in commands]
        + [(_REQUEST, events)]
        + [(req, packet(bytes((req[0], 0)))) for req in _RELEASE]
    )


def ecu_reply() -> bytes:
    payload = bytes.fromhex("48 6b 12 43 01 23 00 00 00 00")
    return packet(event(payload + bytes([sum(payload) % 256])))


@pytest.mark.parametrize("response_first", [True, False])
def test_requires_an_ecu_reply_and_a_matching_transmit_confirmation(response_first: bool) -> None:
    confirmation = packet(event(b"", confirm=True))
    reply = ecu_reply()
    link = ScriptedLink(script(reply + confirmation if response_first else confirmation + reply))
    assert read_stored_codes(link) == (0x12, ["P0123"])
    assert link.writes.count(_REQUEST) == 1
    assert not link.steps


@pytest.mark.parametrize(
    "events",
    [
        b"",
        packet(event(b"", confirm=True)),
        ecu_reply(),
        packet(event(b"", confirm=True, tag=1)) + ecu_reply(),
    ],
)
def test_missing_result_never_repeats_the_vehicle_request(events: bytes) -> None:
    link = ScriptedLink(script(events))
    with pytest.raises(TimeoutError):
        read_stored_codes(link)
    assert link.writes.count(_REQUEST) == 1
    assert link.writes[-4:] == _RELEASE


@pytest.mark.parametrize(
    ("request_body", "response", "release"),
    [
        (bytes.fromhex("30 00"), bytes.fromhex("30 01 00"), _RELEASE[3:]),
        (bytes.fromhex("34 4b 00 a0 28 00 00"), bytes.fromhex("34 09"), _RELEASE[2:]),
        (bytes.fromhex("37 4b"), bytes.fromhex("37 00 00 00"), _RELEASE[1:]),
        (bytes.fromhex("86 4b 33"), bytes.fromhex("86 01 00 00 00"), _RELEASE),
    ],
)
def test_failed_setup_releases_acquired_resources_without_querying_car(
    request_body: bytes, response: bytes, release: list[bytes]
) -> None:
    steps = script(b"")
    index = next(i for i, (req, _) in enumerate(steps) if req == request_body)
    steps[index:] = [(request_body, packet(response))] + [
        (r, packet(bytes((r[0], 0)))) for r in release
    ]
    link = ScriptedLink(steps)
    with pytest.raises(OSError, match="DiCE"):
        read_stored_codes(link)
    assert _REQUEST not in link.writes
    assert not link.steps


def test_corrupt_vehicle_reply_fails_and_still_closes_the_session() -> None:
    reply = bytearray(ecu_reply())
    reply[-1] ^= 1
    link = ScriptedLink(script(bytes(reply)))
    with pytest.raises(ValueError, match="checksum"):
        read_stored_codes(link)
    assert link.writes[-4:] == _RELEASE


def test_malformed_confirmation_length_invalidates_transaction() -> None:
    confirmation = bytearray(event(b"", confirm=True))
    confirmation[2:4] = b"\xff\xff"
    link = ScriptedLink(script(packet(bytes(confirmation)) + ecu_reply()))
    with pytest.raises(ValueError, match="transmit confirmation"):
        read_stored_codes(link)
    assert link.writes[-4:] == _RELEASE


def test_optional_interpreter_status_allows_normal_iso9141_read() -> None:
    steps = script(packet(event(b"", confirm=True)) + ecu_reply())
    req, _ = steps[7]
    steps[7] = (req, packet(bytes((0x34, 1))))
    link = ScriptedLink(steps)
    assert read_stored_codes(link) == (0x12, ["P0123"])
    assert not link.steps


def test_session_deadline_stops_even_if_the_link_returns_a_valid_late_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from p2_dice import engine

    now = 0.0

    class LateLink(ScriptedLink):
        def read(self, timeout_ms: int) -> bytes:
            nonlocal now
            now += 3.0
            return super().read(timeout_ms)

    monkeypatch.setattr(engine, "monotonic", lambda: now)
    link = LateLink(script(b""))
    with pytest.raises(TimeoutError, match="deadline"):
        read_stored_codes(link)
    assert link.writes == [bytes([0])]


def test_cleanup_continues_after_an_adapter_rejects_filter_removal() -> None:
    steps = script(packet(event(b"", confirm=True)) + ecu_reply())
    req, _ = steps[-4]
    steps[-4] = (req, packet(bytes((0x3C, 2))))
    link = ScriptedLink(steps)
    with pytest.raises(OSError, match="0x3c returned status"):
        read_stored_codes(link)
    assert link.writes[-4:] == _RELEASE


def test_stop_error_skips_free_closes_protocol_and_preserves_original_failure() -> None:
    steps = script(b"")
    stop, _ = steps[-3]
    steps[-3:-1] = [(stop, packet(bytes((0x33, 3))))]
    link = ScriptedLink(steps)
    with pytest.raises(TimeoutError, match=r"Mode 03.*cleanup unconfirmed.*0x33 returned status"):
        read_stored_codes(link)
    assert link.writes[-3:] == [_RELEASE[0], stop, _RELEASE[-1]]
    assert not link.steps


@pytest.mark.parametrize("has_response", [True, False])
def test_cli_reports_only_a_verified_stored_code(
    has_response: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    confirmation = packet(event(b"", confirm=True))
    link = ScriptedLink(script(confirmation + (ecu_reply() if has_response else b"")))
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(engine_link=lambda: nullcontext(link))
    )

    status = main(["read-stored-codes"])
    output = capsys.readouterr()
    if has_response:
        assert status == 0
        report = json.loads(output.out)
        assert report["source_address"] == "0x12"
        assert report["dtcs"] == ["P0123"]
        assert output.err == ""
    else:
        assert status == 2
        assert output.out == ""
        assert "Mode 03" in output.err
    assert not link.steps


@pytest.mark.parametrize("prefix_length", [1, len(ecu_reply())])
def test_event_buffered_before_mode03_aborts_without_querying_car(prefix_length: int) -> None:
    steps = script(b"")
    query = next(i for i, (req, _) in enumerate(steps) if req == _REQUEST)
    del steps[query]
    init, ack = steps[query - 1]
    remove, removed = steps[query]
    stale = ecu_reply()
    steps[query - 1] = (init, ack + stale[:prefix_length])
    steps[query] = (remove, stale[prefix_length:] + removed)
    link = ScriptedLink(steps)
    with pytest.raises(ValueError, match="buffered before Mode 03"):
        read_stored_codes(link)
    assert _REQUEST not in link.writes
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize("queued", [ecu_reply(), b""])
def test_separate_pre_request_usb_packet_prevents_transmission(queued: bytes) -> None:
    steps = [(req, resp) for req, resp in script(b"") if req != _REQUEST]
    link = ScriptedLink(steps, after_init=queued)
    with pytest.raises(ValueError, match="endpoint was active before Mode 03"):
        read_stored_codes(link)
    assert _REQUEST not in link.writes
    assert link.writes[-4:] == _RELEASE
    assert not link.steps


@pytest.mark.parametrize(("command", "release"), [(0x50, _RELEASE[3:]), (0x32, _RELEASE[1:])])
def test_lost_setup_ack_releases_possibly_acquired_resource(
    command: int, release: list[bytes]
) -> None:
    steps = script(b"")
    index = next(i for i, (req, _) in enumerate(steps) if req[0] == command)
    steps[index:] = [(steps[index][0], b"")] + [
        (req, packet(bytes((req[0], 0)))) for req in release
    ]
    link = ScriptedLink(steps)
    with pytest.raises(TimeoutError, match=f"0x{command:02x}"):
        read_stored_codes(link)
    assert link.writes[-len(release) :] == release
    assert not link.steps
