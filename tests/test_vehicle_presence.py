from contextlib import nullcontext
from pathlib import Path

import pytest
from test_snapshot import response, snapshot_script

from p2_dice import vehicle_presence
from p2_dice.vehicle_presence import recognize, valid_vin, vin_outcome

EXAMPLE = "1M8GDM9AXKP042788"
OTHER = "1HGCM82633A004352"


def fragments(vin: str = EXAMPLE, source: int = 0x12) -> list[bytes]:
    raw = bytes(3) + vin.encode()
    bodies = [
        bytes((0x48, 0x6B, source, 0x49, 2, i + 1)) + raw[i * 4 : i * 4 + 4] for i in range(5)
    ]
    return [b + bytes((sum(b) & 255,)) for b in bodies]


@pytest.mark.parametrize("bad", [EXAMPLE[:8] + "7" + EXAMPLE[9:], "I" * 17, "A" * 16, "VIN"])
def test_vin_validation_rejects_bad_digit_and_invalid_characters(bad: str) -> None:
    assert not valid_vin(bad)


def test_recognizes_checked_vin_without_outputting_it() -> None:
    pieces = fragments()
    assert vin_outcome(pieces, EXAMPLE) == "matched"
    assert vin_outcome(pieces, OTHER) == "different_vehicle"
    assert vin_outcome(pieces, None) == "vehicle_replied"
    assert vin_outcome(pieces[:4], EXAMPLE) == "vehicle_replied"
    assert vin_outcome([pieces[1], pieces[0], *pieces[2:]], EXAMPLE) == "vehicle_replied"
    assert vin_outcome([pieces[0], *fragments(source=0x14)[1:]], EXAMPLE) == "vehicle_replied"
    assert vin_outcome([*pieces, *fragments(OTHER, 0x14)], EXAMPLE) == "vehicle_replied"
    assert vin_outcome(fragments(source=0xF1), EXAMPLE) == "no_reply"
    with pytest.raises(ValueError, match="checksum"):
        vin_outcome([pieces[0][:-1] + bytes((pieces[0][-1] ^ 1,))], EXAMPLE)


def test_one_session_vin_and_optional_presence_fallback() -> None:
    events = b"".join(response(piece[3:-1].hex(" ")) for piece in fragments())
    for cases, status in [
        ([("09 02", events)], "matched"),
        ([("09 02", response("7f 09 12"))], "vehicle_replied"),
        ([("09 02", b""), ("01 00", response("41 00 80 00 00 01"))], "vehicle_replied"),
        ([("09 02", b""), ("01 00", b"")], "no_reply"),
    ]:
        link = snapshot_script(cases)
        assert recognize(link, EXAMPLE) == status
        assert not link.steps


def test_private_case_cli_never_prints_writes_or_logs_vin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys
    from types import SimpleNamespace

    settings = tmp_path / "case.json"
    settings.write_text('{"archive":".", "vehicle_identity":"identity.json"}')
    (tmp_path / "identity.json").write_text('{"vin":"' + EXAMPLE + '"}')
    events = b"".join(response(piece[3:-1].hex(" ")) for piece in fragments())
    link = snapshot_script([("09 02", events)])
    monkeypatch.setitem(
        sys.modules, "p2_dice._iokit", SimpleNamespace(identity_link=lambda: nullcontext(link))
    )
    assert vehicle_presence.main([str(settings)]) == 0
    assert capsys.readouterr().out == "matched\n"
    assert set(p.name for p in tmp_path.iterdir()) == {"case.json", "identity.json", ".lock"}
