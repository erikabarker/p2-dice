import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest
from test_cem import END, MIDDLE, REQUEST, START
from test_console import embedded
from test_d2_scan import ECM_REPLY, ECM_REQUEST

from p2_dice.case_app import install, refresh
from p2_dice.wiring import DIGEST


@pytest.mark.parametrize(
    "contents",
    [
        "\n".join([REQUEST, START, ECM_REQUEST, ECM_REPLY, MIDDLE, END]),
        """(1.000000) can0 000FFFFE#CB50B9F000000000
(1.000001) can0 01000003#8F50F9F000012345 R
(1.000002) can0 237#0011223344556677_F
(1.000003) can0 000FFFFE#CB7AAE1100000000 T
(1.000004) can0 00800021#CF7AEE1112345678_9 R
(1.000005) can0 01000003#0967000000000000
(1.000006) can0 01000003#4C00000000000000""",
    ],
)
def test_case_reopens_mixed_trace_once_and_keeps_failed_import_out(
    tmp_path: Path, contents: str
) -> None:
    case = tmp_path / "case.json"
    archive = tmp_path / "local-scans"
    case.write_text(json.dumps({"archive": str(archive)}))
    trace = tmp_path / "source.txt"
    trace.write_text(contents)
    page, status = refresh(case, "import", trace)
    assert status == 0
    refresh(case, "import", trace)
    refresh(case, "open")
    model = embedded(page)
    assert len(model["scan_batches"]) == 1
    assert [c["module"] for c in model["captures"]] == ["CEM", "ECM"]
    assert model["discoveries"] == []
    assert len(model["modules"]) == 22
    existing = page.read_bytes()
    trace.write_text("malformed text")
    with pytest.raises(ValueError, match="CAN trace"):
        refresh(case, "import", trace)
    assert page.read_bytes() == existing
    assert len(list(archive.glob("*.trace"))) == 1


def test_relative_case_paths_and_native_archive_match_export(tmp_path: Path) -> None:
    root = tmp_path / "private-case"
    root.mkdir()
    settings = root / "workbench-case.json"
    settings.write_text(json.dumps({"archive": "scans"}))
    page, status = refresh(settings, "refresh")
    native = root / "dashboard-data.json"
    assert status == 0
    assert (root / "scans").is_dir()
    assert json.loads(native.read_text()) == embedded(page)
    assert native.stat().st_mode & 0o077 == 0


def test_empty_probe_does_not_erase_previous_source_evidence(tmp_path: Path) -> None:
    case = tmp_path / "case.json"
    archive = tmp_path / "captures"
    archive.mkdir()
    case.write_text(json.dumps({"archive": str(archive)}))
    signals = dict.fromkeys(["speed_kph", "fuel_rate_lph", "maf_gps", "rpm", "load_pct"], "unknown")
    signals["speed_kph"] = "advertised"
    source = {"source_address": "0x12", "signals": signals}
    report = {
        "kind": "obd-capabilities",
        "time": "2026-01-01T00:00:00Z",
        "status": "partial",
        "sources": [source],
    }
    (archive / "obd-1.json").write_text(json.dumps(report))
    (archive / "obd-2.json").write_text(json.dumps({**report, "sources": []}))
    page, _ = refresh(case, "open")
    result = embedded(page)
    assert [r["data"]["sources"] for r in result["discoveries"]] == [[source], []]
    assert result["captures"] == []


def test_replay_retains_import_order_after_reopening(tmp_path: Path) -> None:
    settings = tmp_path / "case.json"
    settings.write_text(json.dumps({"archive": "archive"}))
    archive = tmp_path / "archive"
    archive.mkdir()
    for name, stamp in [("d2-ffff.trace", 1), ("d2-aaaa.trace", 2)]:
        trace = archive / name
        trace.write_text(ECM_REQUEST + "\n" + ECM_REPLY)
        os.utime(trace, (stamp, stamp))
    page, _ = refresh(settings, "refresh")
    assert [row["name"] for row in embedded(page)["scan_batches"]] == [
        "d2-ffff.trace",
        "d2-aaaa.trace",
    ]


@pytest.mark.skipif(sys.platform != "darwin", reason="builds a SwiftUI Mac app")
def test_install_builds_a_signed_native_bundle_with_an_openable_case(tmp_path: Path) -> None:
    settings = tmp_path / "case.json"
    settings.write_text(json.dumps({"archive": "scans"}))
    app = tmp_path / "XC70 Workbench.app"
    install(settings, app)
    contents = app / "Contents"
    with (contents / "Info.plist").open("rb") as stream:
        plist = plistlib.load(stream)
    binary = contents / "MacOS" / plist["CFBundleExecutable"]
    assert os.access(binary, os.X_OK)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(app)], check=True)
    resources = contents / "Resources"
    assert (resources / "xc70-plan.webp").is_file()
    assert not (resources / "parked-bridge").exists()
    assert (resources / "case-path.txt").read_text() == str(settings.resolve())
    assert (resources / "python-path.txt").read_text() == sys.executable
    assert json.loads((tmp_path / "dashboard-data.json").read_text())["modules"]


def test_visual_lamp_history_survives_reopen_without_attributing_a_cluster_warning(
    tmp_path: Path,
) -> None:
    case = tmp_path / "case.json"
    case.write_text(json.dumps({"archive": "scans"}))
    page, _ = refresh(case, "refresh")
    original = embedded(page)["lighting"]
    first, second = original[0]["code"], original[1]["code"]
    refresh(case, "lamp", lamp=first, condition="out")
    refresh(case, "lamp", lamp=first, condition="lit")
    refresh(case, "lamp-warning", warning="low-beam")
    page, _ = refresh(case, "refresh")
    model = embedded(page)
    lamps = {row["code"]: row for row in model["lighting"]}
    assert lamps[first]["status"] == "Seen lit"
    assert [row.rsplit(" · ", 1)[1] for row in lamps[first]["evidence"]] == ["Seen lit", "Seen out"]
    assert lamps[second]["status"] == "Unknown"
    assert not lamps[second]["evidence"]
    assert [row["category"] for row in model["lamp_warnings"]] == ["low-beam"]
    with pytest.raises(ValueError, match="Choose a catalog lamp"):
        refresh(case, "lamp", lamp="unknown-lamp", condition="out")
    with pytest.raises(ValueError, match="Unrecognized dashboard warning"):
        refresh(case, "lamp-warning", warning="unrecognized")
    assert len(list((tmp_path / "scans").glob("lamp-*.json"))) == 2
    assert len(list((tmp_path / "scans").glob("cluster-*.json"))) == 1


def test_unassigned_symptom_persists_without_blaming_any_component(tmp_path: Path) -> None:
    case = tmp_path / "workbench-case.json"
    case.write_text(json.dumps({"archive": "scans"}))
    refresh(case, "symptom", symptom="Airflow occasionally stops.")
    page, _ = refresh(case, "refresh")
    report = embedded(page)
    assert report["case_observations"][0].endswith(" · Reported · Airflow occasionally stops.")
    assert not list((tmp_path / "scans").glob("component-*.json"))
    assert not report["captures"]


def test_findings_stay_with_their_designation_across_reopens(tmp_path: Path) -> None:
    settings = tmp_path / "case.json"
    settings.write_text(json.dumps({"archive": "scans", "wiring": "index.json"}))
    index = {
        "source": {
            "url": "https://example.org/index.pdf",
            "title": "Test",
            "page_count": 265,
            "sha256": DIGEST,
        },
        "components": [
            {"designation": key, "description": name, "pages": [1]}
            for key, name in [("1/1", "Battery"), ("6/28", "Passenger compartment fan")]
        ],
    }
    (tmp_path / "index.json").write_text(json.dumps(index))
    refresh(settings, "component", finding=("6/28", "tested", "Synthetic bench observation"))
    refresh(settings, "component", finding=("6/28", "part-number", "FIXTURE-123"))
    page, _ = refresh(settings, "refresh")
    report = embedded(page)["component_cases"]
    assert report["6/28"]["part_number"] == "FIXTURE-123"
    assert len(report["6/28"]["observations"]) == 2
    assert not report["1/1"]["observations"]
    with pytest.raises(ValueError, match="absent from the selected index"):
        refresh(settings, "component", finding=("6/99", "tested", "Synthetic"))
