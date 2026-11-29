"""Archive a single emissions clear and its read-only evidence."""

import fcntl
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from p2_dice.emissions_clear import clear_emissions_codes
from p2_dice.parked import capture, outcome


def clear_case(settings: Path) -> int:
    case = json.loads(settings.read_text())
    archive = settings.resolve().parent / case["archive"]
    archive.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (archive / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=archive) as scratch:
            report = _clear(archive, Path(scratch))
    print(json.dumps(report))
    return int(report["status"] != "confirmed")


def _clear(archive: Path, scratch: Path) -> dict[str, object]:
    started = datetime.now(UTC)
    name = f"emissions-clear-{started:%Y%m%dT%H%M%S%fZ}-{uuid4().hex[:8]}.json"
    target = archive / name
    report: dict[str, object] = {
        "time": started.isoformat(),
        "file": name,
        "status": "incomplete",
        "summary": "Clear was not started.",
    }

    def save() -> None:
        stage = scratch / "emissions-clear.json"
        stage.write_text(json.dumps(report, indent=2) + "\n")
        stage.chmod(0o600)
        stage.replace(target)

    save()
    try:
        before = capture(archive, scratch)
        before_status = outcome(before)
        report["before"] = before_status | {"file": before.name}
    except (ImportError, OSError, ValueError) as error:
        report["summary"] = f"Clear was skipped. The before capture could not be saved: {error}"
        save()
        return report
    if before_status["status"] != "complete":
        report["summary"] = "Clear was skipped because the before capture was incomplete."
        save()
        return report

    report["summary"] = (
        "Clear outcome is unknown. Read the emissions data before deciding what to do next."
    )
    save()
    source = None
    try:
        from p2_dice._iokit import clear_emissions_link

        with clear_emissions_link() as link:
            source = f"0x{clear_emissions_codes(link):02X}"
            report["ack"] = {"time": datetime.now(UTC).isoformat(), "source": source}
            report["summary"] = f"{source} acknowledged the clear. The after read is unverified."
            save()
    except (ImportError, OSError, ValueError) as error:
        report["clear_error"] = str(error)

    try:
        after = capture(archive, scratch)
        report["after"] = outcome(after) | {"file": after.name}
        data = json.loads(after.read_text())
    except (OSError, ValueError) as error:
        report["summary"] = f"The after capture could not be saved or read: {error}"
    else:
        if source is None:
            report["summary"] = "The clear acknowledgement was not verified. See the after capture."
        elif _verified_empty(data, source):
            report.update(
                status="confirmed",
                summary=f"{source} acknowledged the clear and reported zero stored and pending emissions codes.",
            )
        else:
            report["summary"] = (
                f"{source} acknowledged the clear. The after capture did not verify empty "
                "stored and pending code lists from that responder."
            )
    save()
    return report


def _verified_empty(data: dict, source: str) -> bool:
    if data["status"] != "complete":
        return False
    for mode in ("stored", "pending"):
        replies = [
            reply
            for reply in data[mode]["responses"]
            if reply["source_address"] == source and reply["status"] == "replied"
        ]
        if not replies or any(reply["dtcs"] for reply in replies):
            return False
    return True
