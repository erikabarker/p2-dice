import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_emissions_clear import scripted_clear
from test_engine import ScriptedLink, event, packet
from test_snapshot import response, snapshot_script

from p2_dice.case_app import main


def snapshot(source: int = 0x12, *, with_code: bool = False, partial: bool = False) -> ScriptedLink:
    stored = "43 01 23 00 00 00 00" if with_code else "43 00 00 00 00 00 00"
    readiness = "41 01 81 07 25 04" if with_code else "41 01 00 07 25 04"
    return snapshot_script(
        [
            ("03", response(stored, source)),
            ("07", b"" if partial else response("47 00 00 00 00 00 00", source)),
            ("01 01", response(readiness, source)),
            ("02 00 00", response("42 00 00 00 00 00 00", source)),
        ]
    )


@pytest.mark.parametrize(
    ("with_ack", "after_source", "after_code", "before_partial", "expected", "sends"),
    [
        (True, 0x12, False, False, "confirmed", 1),
        (False, 0x12, False, False, "incomplete", 1),
        (True, 0x13, False, False, "incomplete", 1),
        (True, 0x12, True, False, "incomplete", 1),
        (True, 0x12, False, True, "incomplete", 0),
    ],
    ids=["confirmed", "ack-missing", "wrong-responder", "codes-remain", "before-incomplete"],
)
def test_archived_clear_uses_one_send_only_after_complete_evidence(
    tmp_path: Path,
    monkeypatch,
    capsys,
    with_ack: bool,
    after_source: int,
    after_code: bool,
    before_partial: bool,
    expected: str,
    sends: int,
) -> None:
    case = tmp_path / "case.json"
    case.write_text(json.dumps({"archive": "archive"}))
    archive = tmp_path / "archive"
    before = snapshot(with_code=True, partial=before_partial)
    after = snapshot(after_source, with_code=after_code)
    snapshots = iter([before, after])
    clear = scripted_clear(packet(event(b"", confirm=True)) + (response("44") if with_ack else b""))

    def open_clear():
        [receipt] = archive.glob("emissions-clear-*.json")
        assert json.loads(receipt.read_text())["before"]["status"] == "complete"
        return nullcontext(clear)

    monkeypatch.setitem(
        sys.modules,
        "p2_dice._iokit",
        SimpleNamespace(
            preclear_link=lambda: nullcontext(next(snapshots)), clear_emissions_link=open_clear
        ),
    )
    assert main([str(case), "native-clear-emissions"]) == int(expected != "confirmed")
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == expected
    assert json.loads((archive / report["file"]).read_text()) == report
    assert (archive / report["file"]).stat().st_mode & 0o777 == 0o600
    before_report = json.loads((archive / report["before"]["file"]).read_text())
    assert before_report["stored"]["responses"][0]["dtcs"] == ["P0123"]
    assert len([request for request in clear.writes if request[0] == 0x84]) == sends
    if sends:
        assert ("ack" in report) == with_ack
        assert (archive / report["after"]["file"]).is_file()
    else:
        assert "ack" not in report
        assert "after" not in report
