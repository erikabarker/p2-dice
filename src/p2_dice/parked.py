"""One read-only parked emissions capture, archived even when the link is incomplete."""

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from p2_dice.snapshot import read_snapshot


def capture(archive: Path, scratch: Path) -> Path:
    from p2_dice._iokit import preclear_link

    started = datetime.now(UTC)
    report: dict | None = None
    try:
        with preclear_link() as link:
            report = read_snapshot(link)
    except (OSError, ValueError) as error:
        if report is None:
            report = {
                key: {"status": "not_requested", "responses": []}
                for key in ("stored", "pending", "readiness")
            }
            report.update(freeze_frame={"number": 0, "pids": {}}, error=str(error))
        else:
            report["usb_close_error"] = str(error)
        report["status"] = "partial"
    report["time"] = started.isoformat()
    staged = scratch / "parked.json"
    staged.write_text(json.dumps(report, indent=2) + "\n")
    staged.chmod(0o600)
    target = archive / f"parked-{started:%Y%m%dT%H%M%S%fZ}-{uuid4().hex[:8]}.json"
    staged.replace(target)
    return target


def outcome(path: Path) -> dict[str, str]:
    report = json.loads(path.read_bytes())
    lines = []
    any_reply = False
    for section in ("stored", "pending", "readiness"):
        data = report[section]
        groups = defaultdict(list)
        for row in data.get("responses", []):
            groups[row["source_address"]].append(row)
            any_reply = True
        if not groups:
            lines.append(f"{section.capitalize()}: {data['status'].replace('_', ' ')}")
        for source, rows in groups.items():
            values = [row for row in rows if row.get("status") == "replied"]
            statuses = {row["status"] for row in rows} - {"replied"}
            if values:
                statuses.discard("response_pending")
            if values and section == "readiness":
                for row in values:
                    mil = "on" if row.get("mil_on") else "off"
                    lines.append(
                        f"{source} · check-engine request {mil} · reported DTC count {row.get('dtc_count')}"
                    )
            elif values:
                codes = sorted({code for row in values for code in row.get("dtcs", [])})
                text = ", ".join(codes) if codes else "0 codes in reply"
                lines.append(f"{source} · {section}: {text}")
            if statuses:
                lines.append(
                    f"{source} · {section}: " + ", ".join(sorted(statuses)).replace("_", " ")
                )
    for pid, query in report.get("freeze_frame", {}).get("pids", {}).items():
        any_reply |= bool(query.get("responses"))
        status = query["status"]
        missing = query.get("missing_sources", [])
        if status not in ("replied", "no_freeze_frame") or missing:
            detail = status.replace("_", " ")
            if missing:
                detail += " · missing " + ", ".join(missing)
            lines.append(f"Freeze frame PID {pid}: {detail}")
    for source, counts in report.get("stored_count_mismatches", {}).items():
        lines.append(
            f"{source} · incomplete stored-code read: {counts['observed']} observed of {counts['reported']} reported"
        )
    errors = dict.fromkeys(
        str(report[key]) for key in ("error", "cleanup_error", "usb_close_error") if report.get(key)
    )
    if not any_reply:
        lines.insert(
            0,
            "No validated ECU reply. With the car parked, turn the key to II, leave the engine off and retry.",
        )
    lines.extend(errors)
    return {"time": report["time"], "status": report["status"], "summary": "\n".join(lines)}
