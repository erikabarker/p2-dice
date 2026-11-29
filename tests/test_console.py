import hashlib
import json
import re
from pathlib import Path

import pytest

from p2_dice.cli import main


def embedded(path: Path) -> dict:
    match = re.search(
        r'<script type="application/json" id="case">(.*?)</script>', path.read_text(), re.S
    )
    assert match is not None
    return json.loads(match[1])


def test_console_uses_complete_fill_intervals_and_restarts_after_missing_receipts(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fills.csv"
    log.write_text(
        "odometer_mi,us_gallons,fill\n"
        "10,4,partial\n20,12,full\n100,4,partial\n220,6,full\n"
        "440,10,restart\n640,8,full\n700,3,partial\n"
    )
    page = tmp_path / "case.html"
    assert main(["module-console", str(page), "--fills", str(log)]) == 0
    assert [row["us_mpg"] for row in embedded(page)["fills"]] == [20.0, 25.0]


def test_console_rejects_out_of_order_receipts(tmp_path: Path) -> None:
    log = tmp_path / "fills.csv"
    log.write_text("odometer_mi,us_gallons,fill\n150,12,full\n120,10,full\n")
    page = tmp_path / "case.html"
    assert main(["module-console", str(page), "--fills", str(log)]) == 2
    assert not page.exists()


def test_console_builds_from_an_archived_snapshot_without_inventing_module_identity(
    tmp_path: Path,
) -> None:
    source = tmp_path / "before.json"
    report = {
        k: {"status": "no_reply", "responses": []} for k in ("stored", "pending", "readiness")
    }
    source.write_text(
        json.dumps({"status": "partial", **report, "error": "</script><script>alert(1)</script>"})
    )
    output = tmp_path / "console.html"
    assert main(["module-console", str(output), "--snapshot", str(source)]) == 0
    data = embedded(output)
    assert data["captures"] == []
    assert any(m["code"] == "CEM" for m in data["modules"])
    assert data["sessions"][0]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert data["sessions"][0]["data"]["status"] == "partial"
    assert "<script>alert(1)" not in output.read_text()
    assert main(["module-console", str(output)]) == 2


def test_manual_must_match_index_and_index_cannot_inject_a_local_url(tmp_path: Path) -> None:
    manual = tmp_path / "book.pdf"
    manual.write_bytes(b"synthetic manual bytes")
    index = tmp_path / "index.json"
    source = {
        "url": "https://example.org/book.pdf",
        "local_url": "javascript:alert(1)",
        "title": "Manual",
        "page_count": 10,
        "sha256": hashlib.sha256(manual.read_bytes()).hexdigest(),
    }
    index.write_text(
        json.dumps(
            {
                "components": [{"designation": "X", "description": "Example", "pages": [2]}],
                "source": source,
            }
        )
    )
    page = tmp_path / "offline.html"
    args = ["module-console", str(page), "--wiring", str(index)]
    assert main([*args, "--manual", str(manual)]) == 0
    assert embedded(page)["wiring"]["source"]["local_url"] == manual.as_uri()
    manual.write_bytes(b"different")
    assert (
        main(
            [
                "module-console",
                str(tmp_path / "bad.html"),
                "--wiring",
                str(index),
                "--manual",
                str(manual),
            ]
        )
        == 2
    )
    remote = tmp_path / "remote.html"
    assert main(["module-console", str(remote), "--wiring", str(index)]) == 0
    assert "local_url" not in embedded(remote)["wiring"]["source"]


def test_repair_followup_tracks_the_reporting_source_across_partial_scans(tmp_path: Path) -> None:
    def reply(source: str, **fields: object) -> dict:
        return {"source_address": source, "status": "replied", **fields}

    def scan(name: str, stored: list, pending: list, readiness: list) -> str:
        file = tmp_path / name
        file.write_text(
            json.dumps(
                {
                    "status": "partial",
                    "stored": {"responses": stored},
                    "pending": {"responses": pending},
                    "readiness": {"responses": readiness},
                }
            )
        )
        return str(file)

    before = scan("one.json", [], [reply("0x12", dtcs=["P0456"])], [])
    after = scan(
        "two.json",
        [reply("0x12", dtcs=[])],
        [reply("0x13", dtcs=[])],
        [
            reply("0x13", monitors={"evap": "complete"}),
            reply("0x12", monitors={"evap": "incomplete"}),
        ],
    )
    multipacket = scan(
        "three.json", [reply("0x12", dtcs=["P0123"]), reply("0x12", dtcs=["P0456"])], [], []
    )
    missing_packet = Path(scan("four.json", [reply("0x12", dtcs=["P0123"])], [], []))
    incomplete = json.loads(missing_packet.read_text())
    incomplete["stored_count_mismatches"] = {"0x12": {"reported": 2, "observed": 1}}
    missing_packet.write_text(json.dumps(incomplete))
    out = tmp_path / "case.html"
    assert (
        main(
            [
                "module-console",
                str(out),
                "--snapshot",
                before,
                "--snapshot",
                after,
                "--snapshot",
                multipacket,
                "--snapshot",
                str(missing_packet),
            ]
        )
        == 0
    )
    assert embedded(out)["evap_followup"] == [
        {
            "source": "0x12",
            "history": [
                {"session": 0, "stored": "unknown", "pending": "present", "readiness": "unknown"},
                {"session": 1, "stored": "absent", "pending": "unknown", "readiness": "incomplete"},
                {"session": 2, "stored": "present", "pending": "unknown", "readiness": "unknown"},
                {"session": 3, "stored": "unknown", "pending": "unknown", "readiness": "unknown"},
            ],
        }
    ]


@pytest.mark.parametrize("payload", [{}, {"status": "complete", "stored": 4}, []])
def test_invalid_snapshot_returns_error_without_creating_output(
    tmp_path: Path, payload: object
) -> None:
    raw = tmp_path / "log.json"
    raw.write_text(json.dumps(payload))
    output = tmp_path / "console.html"
    assert main(["module-console", str(output), "--snapshot", str(raw)]) == 2
    assert not output.exists()
