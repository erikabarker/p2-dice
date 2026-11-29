from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from test_engine import ScriptedLink, event, packet, script

from p2_dice.cli import main
from p2_dice.emissions_clear import clear_emissions_codes


def scripted_clear(events: bytes) -> ScriptedLink:
    steps = script(events)
    index = next(i for i, (request, _) in enumerate(steps) if request[0] == 0x84)
    original, reply = steps[index]
    steps[index] = (original[:-1] + b"\x04", reply)
    return ScriptedLink(steps)


def response(payload: str) -> bytes:
    data = bytes.fromhex(payload)
    return packet(event(data + bytes([sum(data) & 0xFF])))


def test_returns_ecu_source_only_after_a_valid_clear_reply_and_transmit_ack() -> None:
    link = scripted_clear(response("48 6b 12 44") + packet(event(b"", confirm=True)))
    assert clear_emissions_codes(link) == 0x12
    assert not link.steps


@pytest.mark.parametrize(
    "events",
    [
        packet(event(b"", confirm=True)),
        response("48 6b 12 44"),
        response("48 6b 12 7f 04 22"),
        response("48 6b 12 43 00 00 00 00 00 00"),
    ],
)
def test_incomplete_or_negative_clear_is_never_retried(events: bytes) -> None:
    link = scripted_clear(events)
    with pytest.raises((OSError, ValueError)):
        clear_emissions_codes(link)
    assert len([request for request in link.writes if request[0] == 0x84]) == 1
    assert not link.steps


def test_cli_clear_has_a_dedicated_usb_link(monkeypatch, capsys) -> None:
    import sys

    link = scripted_clear(packet(event(b"", confirm=True)) + response("48 6b 12 44"))
    monkeypatch.setitem(
        sys.modules,
        "p2_dice._iokit",
        SimpleNamespace(clear_emissions_link=lambda: nullcontext(link)),
    )
    assert main(["clear-emissions-codes"]) == 0
    assert '"acknowledged_by": "0x12"' in capsys.readouterr().out
