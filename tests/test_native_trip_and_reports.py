import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="native macOS workbench checks")
@pytest.mark.parametrize(
    ("model", "check"),
    [
        ("TripLive", "TripLiveCheck"),
        ("ReportArchive", "ScanReportsCheck"),
        ("RepairArchive", "RepairArchiveCheck"),
        ("MapFinding", "MapFindingCheck"),
    ],
)
def test_native_model(tmp_path: Path, model: str, check: str) -> None:
    tests = Path(__file__).resolve().parent
    binary = tmp_path / check
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-parse-as-library",
            tests.parent / "src/p2_dice/macos" / f"{model}.swift",
            tests / "macos" / f"{check}.swift",
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run([binary], check=True)
