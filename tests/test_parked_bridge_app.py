import json
import subprocess
import sys
from pathlib import Path

import pytest

from p2_dice.case_app import install, main, refresh


def test_install_rejects_symlinked_bridge_source(tmp_path: Path) -> None:
    settings = tmp_path / "case.json"
    settings.write_text('{"archive":"scans"}')
    (tmp_path / "elsewhere.py").write_text("raise AssertionError")
    (tmp_path / "parked_bridge.py").symlink_to(tmp_path / "elsewhere.py")
    with pytest.raises(ValueError, match="missing owned file"):
        install(settings, tmp_path / "Test.app", tmp_path)


@pytest.mark.skipif(sys.platform != "darwin", reason="exercises the native Mac dispatcher")
def test_parked_read_uses_configured_bridge_once_and_loads_partial_result(tmp_path: Path) -> None:
    settings = tmp_path / "private case.json"
    settings.write_text(json.dumps({"archive": "scans"}))
    refresh(settings, "open")
    bridge = tmp_path / "owner bridge"
    bridge.mkdir()
    (bridge / "import_parked_read.py").write_text('SUMMARY = "ECM did not reply"\n')
    (bridge / "parked_bridge.py").write_text(
        "import json, pathlib, sys\n"
        "from import_parked_read import SUMMARY\n"
        "case, flag = sys.argv[1:]\n"
        "assert flag == '--parked-engine-off'\n"
        "with pathlib.Path(case).with_suffix('.calls').open('a') as f: f.write(case+'\\n')\n"
        "receipt = {'started_at':'2001-01-01T00:00:00Z','operations':["
        "{'module':'CEM','status':'send_timeout','summary':'CEM send timed out.'},"
        "{'module':'ECM','status':'not_attempted','summary':'ECM was never attempted.'}], 'replies':[]}\n"
        "pathlib.Path(case).with_name('last-controller-read.json').write_text(json.dumps(receipt))\n"
        "print(json.dumps({'status':'partial', 'summary': SUMMARY}))\n"
        "sys.exit(1)\n"
    )
    app = tmp_path / "Test.app"
    assert main([str(settings), "install", str(app), "--parked-bridge", str(bridge)]) == 0
    assert not settings.with_suffix(".calls").exists()
    binary = app / "Contents/MacOS/XC70Workbench"
    source = Path(__file__).resolve().parents[1] / "src/p2_dice/macos"
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-parse-as-library",
            source / "AdapterConnection.swift",
            source / "TripLive.swift",
            source / "CaseData.swift",
            Path(__file__).parent / "macos/ParkedBridgeCheck.swift",
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run([binary], check=True, timeout=20)
    assert settings.with_suffix(".calls").read_text().splitlines() == [str(settings)]
    assert not (app / "Contents/Resources/parked-bridge/__pycache__").exists()
