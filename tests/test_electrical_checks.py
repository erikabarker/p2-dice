import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="native macOS electrical checks")
def test_fuse_lookup_and_dated_shop_codes(tmp_path: Path) -> None:
    settings = tmp_path / "case.json"
    settings.write_text(json.dumps({"archive": "."}))
    report = {
        "date": "2020-01-02",
        "source": "Synthetic workshop",
        "modules": [
            {
                "module": "UEM",
                "codes": [{"code": "UEM-0080", "description": "Rain sensor signal missing"}],
            },
            {"module": "DIM", "codes": []},
        ],
    }
    (tmp_path / "shop-scan.json").write_text(json.dumps({"reports": [report]}))
    tests = Path(__file__).resolve().parent
    mac = tests.parent / "src/p2_dice/macos"
    binary = tmp_path / "electrical-check"
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-parse-as-library",
            mac / "ElectricalReference.swift",
            mac / "ReportArchive.swift",
            tests / "macos/ElectricalCheck.swift",
            "-o",
            binary,
        ],
        check=True,
    )
    result = subprocess.run([binary, settings], check=True, capture_output=True, text=True)
    assert "71 fuse references; 1 dated shop-code entries" in result.stdout
