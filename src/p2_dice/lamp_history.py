"""Timestamped visual lamp checks saved by the operator in the case archive."""

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from p2_dice.lighting import Lamp

WARNINGS = {
    "low-beam": "Low-beam bulb warning",
    "position": "Position-light bulb warning",
    "stop": "Stop-lamp bulb warning",
    "unspecified": "Bulb failure warning",
}

_LABELS = {"lit": "Seen lit", "out": "Seen out", "intermittent": "Seen intermittent"}


def record_observation(
    archive: Path, lamps: list[Lamp], code: str | None, condition: str | None
) -> None:
    if code not in {row["code"] for row in lamps} or condition not in _LABELS:
        raise ValueError("Choose a catalog lamp and a visual observation")
    report = {
        "source": "visual",
        "lamp": code,
        "condition": condition,
        "observed_at": datetime.now(UTC).isoformat(),
    }
    _store(archive, "lamp", report)


def record_warning(archive: Path, category: str | None) -> None:
    if category not in WARNINGS:
        raise ValueError("Unrecognized dashboard warning")
    _store(archive, "cluster", {"category": category, "imported_at": datetime.now(UTC).isoformat()})


def warning_history(archive: Path) -> list[dict]:
    history = []
    for path in sorted(archive.glob("cluster-*.json")):
        record = json.loads(path.read_bytes())
        if not isinstance(record, dict) or record.get("category") not in WARNINGS:
            raise ValueError(f"Invalid dashboard warning in {path.name}")
        when = datetime.fromisoformat(record["imported_at"])
        if when.utcoffset() is None:
            raise ValueError(f"Missing import timezone in {path.name}")
        category = record["category"]
        history.append(
            {
                "category": category,
                "label": WARNINGS[category],
                "imported_at": when.astimezone(UTC).isoformat(),
            }
        )
    return sorted(history, key=lambda row: row["imported_at"], reverse=True)


def _store(archive: Path, prefix: str, report: dict) -> None:
    with tempfile.TemporaryDirectory(dir=archive) as tmp:
        path = Path(tmp) / "observation.json"
        path.write_text(json.dumps(report) + "\n")
        path.chmod(0o600)
        os.replace(path, archive / f"{prefix}-{uuid4()}.json")


def apply_observations(archive: Path, lamps: list[Lamp]) -> None:
    indexed = {row["code"]: row for row in lamps}
    observations = []
    for path in sorted(archive.glob("lamp-*.json")):
        record = json.loads(path.read_bytes())
        if (
            not isinstance(record, dict)
            or record.get("source") != "visual"
            or record.get("lamp") not in indexed
            or record.get("condition") not in _LABELS
        ):
            raise ValueError(f"Invalid visual lamp observation in {path.name}")
        when = datetime.fromisoformat(record["observed_at"])
        if when.utcoffset() is None:
            raise ValueError(f"Missing observation timezone in {path.name}")
        observations.append((when, record["lamp"], record["condition"]))
    for when, code, condition in sorted(observations, key=lambda item: item[0], reverse=True):
        row = indexed[code]
        if not row["evidence"]:
            row["status"] = _LABELS[condition]
        row["evidence"].append(
            f"{when.astimezone(UTC):%Y-%m-%d %H:%M:%S} UTC · Visual check · {_LABELS[condition]}"
        )
