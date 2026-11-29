import json
from contextlib import nullcontext
from pathlib import Path

import pytest
from test_console import embedded
from test_snapshot import response, snapshot_script

from p2_dice import _iokit
from p2_dice.case_app import main, refresh
from p2_dice.parked import outcome


def test_connection_session_archives_a_realistic_read_and_failed_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / "workbench-case.json"
    settings.write_text(json.dumps({"archive": "scans"}))
    link = snapshot_script(
        [
            ("03", response("43 01 23 00 00 00 00")),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 81 00 00 00")),
            ("02 00 00", response("7f 02 11")),
        ]
    )
    monkeypatch.setattr(_iokit, "preclear_link", lambda: nullcontext(link))
    assert main([str(settings), "native-session"]) == 0
    assert not link.steps
    sidecar = tmp_path / "dashboard-data.json"
    initial = json.loads(sidecar.read_bytes())
    summary = initial["last_parked_session"]["summary"]
    assert "0x12 · stored: P0123" in summary
    assert "0x12 · pending: 0 codes in reply" in summary
    assert "check-engine request on" in summary
    assert initial["sessions"][0]["data"]["stored"]["responses"][0]["raw_frame"]

    def unplugged():
        raise OSError("Adapter not ready")

    monkeypatch.setattr(_iokit, "preclear_link", unplugged)
    assert main([str(settings), "native-session"]) == 1
    page, _ = refresh(settings, "refresh")
    final = embedded(page)
    assert final["sessions"][0] == initial["sessions"][0]
    assert len(final["sessions"]) == 2
    assert final["last_parked_session"]["status"] == "partial"
    assert "No validated ECU reply" in final["last_parked_session"]["summary"]
    assert "0 codes" not in final["last_parked_session"]["summary"]
    assert len(list((tmp_path / "scans").glob("parked-*.json"))) == 2


def test_partial_freeze_query_identifies_the_missing_respondent(tmp_path: Path) -> None:
    path = tmp_path / "parked.json"
    row = {"source_address": "0x12", "status": "replied", "dtcs": []}
    report: dict[str, object] = {
        key: {"status": "replied", "responses": [row]} for key in ("stored", "pending")
    }
    report.update(
        time="2026-01-01T12:00:00Z",
        status="partial",
        readiness={"status": "no_reply", "responses": []},
        freeze_frame={
            "pids": {"05": {"status": "replied", "responses": [row], "missing_sources": ["0x13"]}}
        },
    )
    path.write_text(json.dumps(report))
    assert "Freeze frame PID 05: replied · missing 0x13" in outcome(path)["summary"]
