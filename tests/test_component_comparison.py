import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="checks the native Mac component comparison")
def test_compares_component_signals_only_when_source_units_and_timing_match(tmp_path: Path) -> None:
    tests = Path(__file__).parent
    source = tests.parent / "src/p2_dice/macos"
    binary = tmp_path / "component-comparison-check"
    subprocess.run(
        [
            "/usr/bin/xcrun",
            "swiftc",
            "-parse-as-library",
            source / "AdapterConnection.swift",
            source / "TripLive.swift",
            source / "CaseData.swift",
            source / "ComponentComparison.swift",
            tests / "macos/ComponentComparisonCheck.swift",
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run([binary], check=True)
