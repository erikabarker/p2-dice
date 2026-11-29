"""Private findings attached to a factory wiring designation."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from p2_dice.wiring import DIGEST, IDENTIFIER

KINDS = {
    "observed": "Observation",
    "measured": "Measurement",
    "tested": "Test result",
    "repaired": "Repair",
    "part-number": "Recorded part reference",
}


def record_finding(
    archive: Path, scratch: Path, wiring: Path | None, designation: str, kind: str, note: str
) -> None:
    if not wiring or not re.fullmatch(IDENTIFIER, designation):
        raise ValueError("Choose an indexed component")
    index = json.loads(wiring.read_bytes())
    if index.get("source", {}).get("sha256") != DIGEST:
        raise ValueError("Choose the indexed 2004 XC70 wiring manual")
    if not any(part.get("designation") == designation for part in index["components"]):
        raise ValueError("Component is absent from the selected index")
    note = note.strip()
    if kind not in KINDS or not note or len(note) > (80 if kind == "part-number" else 600):
        raise ValueError("Choose a finding type and enter a short finding")
    if kind == "part-number" and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._/-]*", note):
        raise ValueError("Enter the manufacturer or part number as printed")
    report = {
        "component": designation,
        "kind": kind,
        "note": note,
        "time": datetime.now(UTC).isoformat(),
    }
    path = scratch / "finding.json"
    path.write_text(json.dumps(report) + "\n")
    path.chmod(0o600)
    path.replace(archive / f"component-{uuid4()}.json")


def record_symptom(archive: Path, scratch: Path, note: str) -> None:
    note = note.strip()
    if not 1 <= len(note) <= 600:
        raise ValueError("Describe the vehicle symptom in up to 600 characters")
    path = scratch / "symptom.json"
    path.write_text(json.dumps({"time": datetime.now(UTC).isoformat(), "note": note}) + "\n")
    path.chmod(0o600)
    path.replace(archive / f"symptom-{uuid4()}.json")


def symptoms(archive: Path) -> list[str]:
    records = [json.loads(path.read_bytes()) for path in sorted(archive.glob("symptom-*.json"))]
    return [
        f"{datetime.fromisoformat(row['time']).astimezone(UTC):%Y-%m-%d %H:%M UTC} · Reported · {row['note']}"
        for row in sorted(
            records, key=lambda item: datetime.fromisoformat(item["time"]), reverse=True
        )
    ]


def findings(archive: Path) -> list[dict]:
    return [json.loads(path.read_bytes()) for path in sorted(archive.glob("component-*.json"))]


def apply_findings(details: dict, records: list[dict]) -> None:
    for record in sorted(
        records, key=lambda row: datetime.fromisoformat(row["time"]), reverse=True
    ):
        row = details.get(record["component"])
        if row is None:
            continue
        kind, note = record["kind"], record["note"]
        when = datetime.fromisoformat(record["time"]).astimezone(UTC)
        row["observations"].append(f"{when:%Y-%m-%d %H:%M UTC} · {KINDS[kind]} · {note}")
        if kind == "part-number":
            row.setdefault("part_number", note)
