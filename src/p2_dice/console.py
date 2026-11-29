"""Build a self-contained, local case view from saved diagnostic records."""

import base64
import hashlib
import json
import os
import re
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from p2_dice.lighting import Lamp
from p2_dice.sensors import SensorReport


def _load(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data, hashlib.sha256(raw).hexdigest()


def _snapshot(path: Path) -> dict:
    data, digest = _load(path)
    if data.get("status") not in ("complete", "partial"):
        raise ValueError(f"{path.name} is not an emissions snapshot")
    for key in ("stored", "pending", "readiness"):
        item = data.get(key)
        if not isinstance(item, dict) or not isinstance(item.get("responses", []), list):
            raise ValueError(f"{path.name} has an invalid {key} section")
        if any(not isinstance(row, dict) for row in item.get("responses", [])):
            raise ValueError(f"{path.name} has invalid {key} response records")
    return {
        "name": path.name,
        "source_uri": path.resolve().as_uri(),
        "sha256": digest,
        "data": data,
    }


def _evap_followup(sessions: list[dict]) -> list[dict]:
    sources = {
        row["source_address"]
        for session in sessions
        for key in ("stored", "pending")
        for row in session["data"][key].get("responses", [])
        if row.get("status") == "replied"
        and isinstance(row.get("dtcs"), list)
        and "P0456" in row["dtcs"]
        and isinstance(row.get("source_address"), str)
    }
    results = []
    for source in sorted(sources):
        history = []
        for i, session in enumerate(sessions):
            data = session["data"]
            point: dict[str, str | int] = {"session": i}
            for key in ("stored", "pending", "readiness"):
                values = set()
                for row in data[key].get("responses", []):
                    if row.get("source_address") != source or row.get("status") != "replied":
                        continue
                    if key == "readiness":
                        monitors = row.get("monitors")
                        value = monitors.get("evap") if isinstance(monitors, dict) else None
                        if value in ("complete", "incomplete", "unsupported"):
                            values.add(value)
                    elif isinstance(row.get("dtcs"), list) and all(
                        isinstance(code, str) for code in row["dtcs"]
                    ):
                        values.add("present" if "P0456" in row["dtcs"] else "absent")
                value = (
                    values.pop()
                    if len(values) == 1
                    else ("present" if "present" in values else "unknown")
                )
                if (
                    value == "absent"
                    and key == "stored"
                    and source in data.get("stored_count_mismatches", {})
                ):
                    value = "unknown"
                point[key] = value
            history.append(point)
        results.append({"source": source, "history": history})
    return results


SIGNALS = {
    "speed_kph": "Road speed",
    "fuel_rate_lph": "Fuel rate",
    "maf_gps": "Airflow",
    "rpm": "Engine RPM",
    "load_pct": "Calculated load",
}


def _discovery(path: Path) -> dict:
    report, digest = _load(path)
    if (
        report.get("kind") != "obd-capabilities"
        or report.get("status") not in ("complete", "partial")
        or not isinstance(report.get("sources"), list)
    ):
        raise ValueError(f"{path.name}: expected an OBD capability report")
    seen = set()
    for row in report["sources"]:
        if not isinstance(row, dict):
            raise ValueError(f"{path.name}: invalid OBD source")
        address = row.get("source_address")
        signals = row.get("signals")
        if (
            not isinstance(address, str)
            or not re.fullmatch(r"0x[0-9A-F]{2}", address)
            or address in seen
            or not isinstance(signals, dict)
            or set(signals) != set(SIGNALS)
            or any(v not in ("advertised", "not_advertised", "unknown") for v in signals.values())
        ):
            raise ValueError(f"{path.name}: invalid OBD signal inventory")
        seen.add(address)
    return {
        "name": path.name,
        "source_uri": path.resolve().as_uri(),
        "sha256": digest,
        "data": report,
    }


def build_console(
    output: Path,
    snapshots: list[Path],
    wiring: Path | None = None,
    manual: Path | None = None,
    captures: list[dict] | None = None,
    trips: list[Path] | None = None,
    fills: Path | None = None,
    discovery: Path | list[Path] | None = None,
    scans: list[Path] | None = None,
    native_snapshot: Path | None = None,
    lighting: list[Lamp] | None = None,
    lamp_warnings: list[dict] | None = None,
    parts: list[dict] | None = None,
    component_findings: list[dict] | None = None,
    case_observations: list[str] | None = None,
    last_parked_session: dict[str, str] | None = None,
    sensor_evidence: list[SensorReport] | None = None,
) -> None:
    from p2_dice.capabilities import controller_capabilities
    from p2_dice.component_details import component_details
    from p2_dice.component_history import apply_findings
    from p2_dice.fill_log import fill_intervals
    from p2_dice.lighting import lighting_catalog
    from p2_dice.modules import MODULES

    index = None
    if manual and not wiring:
        raise ValueError("Supply a wiring index for the selected manual")
    if wiring:
        index, _ = _load(wiring)
        source = index.get("source")
        if not isinstance(source, dict) or not isinstance(index.get("components"), list):
            raise ValueError("Invalid wiring index")
        source.pop("local_url", None)
        url = urlsplit(str(source.get("url", "")))
        count = source.get("page_count")
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or type(count) is not int
            or count < 1
        ):
            raise ValueError("Invalid wiring manual source")
        for item in index["components"]:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(k), str) for k in ("designation", "description")
            ):
                raise ValueError("Invalid wiring component")
            pages = item.get("pages")
            if not isinstance(pages, list) or any(
                type(page) is not int or not 1 <= page <= count for page in pages
            ):
                raise ValueError("Invalid wiring page reference")
        if manual:
            with manual.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != source.get("sha256"):
                    raise ValueError("The PDF does not match the indexed manual")
            source["local_url"] = manual.resolve().as_uri()

    sessions = [_snapshot(path) for path in snapshots]
    trip_reports = []
    if trips:
        from p2_dice.trip import trip_efficiency

        trip_reports = [
            {"name": path.name, "summary": trip_efficiency(path, allow_incomplete=True)}
            for path in trips
        ]
    batches = []
    decoded = list(captures or [])
    if scans:
        from p2_dice.d2_scan import import_d2_scan

        for path in scans:
            batch = import_d2_scan(path)
            batches.append(
                {"name": path.name, "source_uri": path.resolve().as_uri(), "data": batch}
            )
            for transaction in batch["transactions"]:
                result = transaction.get("result")
                if transaction["status"] == "replied" and isinstance(result, dict):
                    decoded.append(result)
    modules = [dict(m, capability=controller_capabilities(m["code"])) for m in MODULES]
    details = component_details(index, modules, decoded)
    apply_findings(details, component_findings or [])
    payload = {
        "component_cases": details,
        "case_observations": case_observations or [],
        "last_parked_session": last_parked_session,
        "sensor_evidence": sensor_evidence or [],
        "parts": parts or [],
        "lamp_warnings": lamp_warnings or [],
        "lighting": lighting_catalog() if lighting is None else lighting,
        "scan_batches": batches,
        "signal_names": SIGNALS,
        "discoveries": [
            _discovery(path)
            for path in ([discovery] if isinstance(discovery, Path) else discovery or [])
        ],
        "trips": trip_reports,
        "fills": fill_intervals(fills) if fills else [],
        "modules": modules,
        "wiring": index,
        "captures": decoded,
        "sessions": sessions,
        "evap_followup": _evap_followup(sessions),
    }
    assets = files("p2_dice")
    template = assets.joinpath("console.html").read_text(encoding="utf-8")
    template = template.replace(
        "__VEHICLE_ART__",
        base64.b64encode(assets.joinpath("xc70-plan.webp").read_bytes()).decode("ascii"),
    )
    template = template.replace(
        "__MAP_SCRIPT__", assets.joinpath("console-map.js").read_text(encoding="utf-8")
    )
    template = template.replace(
        "__CONSOLE_STYLE__", assets.joinpath("console.css").read_text(encoding="utf-8")
    )
    template = template.replace(
        "__CONSOLE_SCRIPT__", assets.joinpath("console.js").read_text(encoding="utf-8")
    )
    encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    if native_snapshot:
        with native_snapshot.open("x", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(encoded)
    html = template.replace("__CASE_DATA__", encoded)
    with output.open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(html)
