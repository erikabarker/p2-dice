import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="compiles the native scan overview")
def test_native_overview_decodes_mixed_batches_and_individual_imports(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "src/p2_dice/macos"
    binary = tmp_path / "scan-check"
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-parse-as-library",
            str(source / "AdapterConnection.swift"),
            str(source / "TripLive.swift"),
            str(source / "CaseData.swift"),
            str(source / "ReportArchive.swift"),
            str(source / "ElectricalReference.swift"),
            str(source / "ModuleScanResults.swift"),
            str(source / "DriveOverview.swift"),
            str(Path(__file__).parent / "macos/ScanOverviewCheck.swift"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    common = {"protocol": "volvo_d2", "evidence": "imported_trace", "trace_sha256": "first"}
    cem = dict(
        common,
        module="CEM",
        status="identified",
        identification={"hardware_part_number": "1234567"},
    )
    ecm = dict(common, module="ECM", status="dtcs_reported", dtcs=["ECM-1234"])
    rows = [
        {
            "operation": "cem_identification",
            "status": "replied",
            "request_record": 2,
            "reply_records": [3, 5, 6],
            "result": cem,
        },
        {"operation": "ecm_dtcs", "status": "unanswered"},
        {"operation": "ecm_dtcs", "status": "ambiguous"},
        {"operation": "ecm_dtcs", "status": "invalid_reply", "error": "Bad fragment"},
        {"operation": None, "status": "unsupported"},
        {"operation": "ecm_dtcs", "status": "replied", "result": dict(ecm, dtcs=[])},
        {"operation": "ecm_dtcs", "status": "replied", "result": dict(ecm, dtcs=None)},
        {"operation": "ecm_dtcs", "status": "replied", "result": ecm},
    ]
    case = {
        "modules": [],
        "sessions": [],
        "discoveries": [],
        "fills": [],
        "trips": [],
        "captures": [cem, ecm, dict(ecm, trace_sha256="individual"), dict(ecm, protocol="obd")],
        "scan_batches": [
            {"name": "mixed.log", "data": {"trace_sha256": "first", "transactions": rows}},
            {"name": "empty.log", "data": {"transactions": []}},
        ],
    }
    newest = "trip-20010102T120000012345Z-sample.csv.partial"
    summary = dict(
        distance_km=1, covered_s=60, fuel_covered_s=0, skipped_s=0, recording_incomplete=True
    )
    case["trips"] = [
        {"name": name, "summary": summary}
        for name in [newest, "trip-19991231T123455000000Z-sample.csv", "legacy.csv"]
    ]
    case["trips"][2]["summary"] = {**summary, "started_at": "2002-01-02T12:00:00Z"}
    signals = dict(speed_kph="advertised", rpm="advertised", maf_gps="advertised")
    case["discoveries"] = [
        {
            "name": "test",
            "data": {
                "status": "partial",
                "sources": [
                    {"source_address": "0x12", "signals": signals},
                    {"source_address": "0x23", "signals": {"speed_kph": "advertised"}},
                ],
            },
        }
    ]
    case["drive_reports"] = {newest: "findings.pdf", "legacy.csv": "../outside.pdf"}
    directory = tmp_path / "case"
    directory.mkdir()
    path = directory / "case.json"
    path.write_text(json.dumps(case))
    subprocess.run([binary, path], check=True)
