"""Finder launcher for a local vehicle case and its diagnostic archives."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

from p2_dice.console import build_console
from p2_dice.d2_trace import read_excerpt


def refresh(
    settings: Path,
    action: str,
    trace: Path | None = None,
    lamp: str | None = None,
    condition: str | None = None,
    warning: str | None = None,
    part: str | None = None,
    finding: tuple[str, str, str] | None = None,
    symptom: str | None = None,
) -> tuple[Path, int]:
    case = json.loads(settings.read_text())
    base = settings.resolve().parent
    archive = base / case["archive"]
    archive.mkdir(parents=True, exist_ok=True, mode=0o700)
    output = settings.parent / "electrical-workbench.html"
    result = 0
    with (archive / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        discoveries = sorted(archive.glob("obd-*.json"))
        scans = sorted(
            archive.glob("d2-*.trace"), key=lambda path: (path.stat().st_mtime_ns, path.name)
        )
        with tempfile.TemporaryDirectory(dir=archive) as scratch:
            from p2_dice.component_history import findings, record_finding, record_symptom, symptoms
            from p2_dice.lamp_history import (
                apply_observations,
                record_observation,
                record_warning,
                warning_history,
            )
            from p2_dice.lighting import lighting_catalog
            from p2_dice.parked import capture, outcome
            from p2_dice.prices import case_prices
            from p2_dice.sensors import capture_sensors, recent_sensor_evidence

            wiring = base / case["wiring"] if case.get("wiring") else None
            if action == "symptom":
                record_symptom(archive, Path(scratch), symptom or "")
            if action == "component":
                if finding is None:
                    raise ValueError("Supply the component, finding type and observation")
                record_finding(archive, Path(scratch), wiring, *finding)
            parked = sorted(archive.glob("parked-*.json"))
            if action == "sensors":
                result = capture_sensors(archive, Path(scratch))
            if action == "session":
                parked.append(capture(archive, Path(scratch)))
            latest_session = outcome(parked[-1]) if parked else None
            if action == "session" and latest_session:
                print(
                    "Parked emissions read · "
                    + latest_session["status"]
                    + "\n"
                    + latest_session["summary"]
                )
                result = int(latest_session["status"] != "complete")
            parts = case_prices(archive, Path(scratch), part if action == "prices" else None)
            lighting = lighting_catalog()
            if action == "lamp":
                record_observation(archive, lighting, lamp, condition)
            if action == "lamp-warning":
                record_warning(archive, warning)
            apply_observations(archive, lighting)
            if action == "import":
                from p2_dice.d2_scan import import_d2_scan

                if trace is None:
                    raise ValueError("Select a Volvo trace from this car")
                raw = read_excerpt(trace)
                staged = Path(scratch) / "import.trace"
                staged.write_bytes(raw)
                staged.chmod(0o600)
                import_d2_scan(staged)
                target = archive / f"d2-{hashlib.sha256(raw).hexdigest()}.trace"
                if target not in scans:
                    staged.replace(target)
                    scans.append(target)
            elif action == "discover":
                from p2_dice.discover import main as discover

                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
                target = archive / f"obd-{stamp}.json"
                result = discover([str(target)])
                if target.exists():
                    discoveries.append(target)
                elif result:
                    raise ValueError("The OBD check ended before a capability report was saved.")
            trips = list(
                dict.fromkeys(
                    path.resolve()
                    for path in [
                        *[base / name for name in case.get("trips", [])],
                        *sorted([*archive.glob("trip-*.csv"), *archive.glob("trip-*.csv.partial")]),
                    ]
                )
            )
            with tempfile.TemporaryDirectory(dir=settings.parent) as staging:
                page = Path(staging) / "dashboard.html"
                build_console(
                    page,
                    [base / s for s in case.get("snapshots", [])] + parked,
                    wiring,
                    base / case["manual"] if case.get("manual") else None,
                    trips=trips,
                    sensor_evidence=recent_sensor_evidence(archive, trips),
                    fills=base / case["fills"] if case.get("fills") else None,
                    discovery=discoveries,
                    scans=scans,
                    lighting=lighting,
                    parts=parts,
                    last_parked_session=latest_session,
                    component_findings=findings(archive),
                    case_observations=symptoms(archive),
                    lamp_warnings=warning_history(archive),
                    native_snapshot=Path(staging) / "dashboard-data.json",
                )
                os.replace(page, output)
                os.replace(Path(staging) / "dashboard-data.json", base / "dashboard-data.json")
    return output, result


def install(settings: Path, app: Path, parked_bridge: Path | None = None) -> None:
    if app.exists() or app.suffix != ".app":
        raise ValueError("Choose a new .app destination")

    if not settings.is_file():
        raise ValueError("Select an existing workbench case file")
    package = files("p2_dice")
    with tempfile.TemporaryDirectory(dir=app.parent) as temp:
        bundle = Path(temp) / app.name
        contents = bundle / "Contents"
        binary = contents / "MacOS" / "XC70Workbench"
        resources = contents / "Resources"
        binary.parent.mkdir(parents=True)
        resources.mkdir()
        if parked_bridge is not None:
            target_dir = resources / "parked-bridge"
            target_dir.mkdir()
            for name in ("parked_bridge.py", "import_parked_read.py"):
                source = parked_bridge / name
                if (
                    source.is_symlink()
                    or not source.is_file()
                    or source.stat().st_uid != os.getuid()
                ):
                    raise ValueError(
                        f"Select your installed parked bridge directory, missing owned file {name}"
                    )
                shutil.copyfile(source, target_dir / name)
            marker = parked_bridge / "parked-baseline-v1"
            if marker.exists() or marker.is_symlink():
                if (
                    marker.is_symlink()
                    or not marker.is_file()
                    or marker.stat().st_uid != os.getuid()
                    or marker.read_bytes() != b"1\n"
                ):
                    raise ValueError("Invalid parked baseline capability marker")
                shutil.copyfile(marker, target_dir / marker.name)
        swift = sorted(
            str(f) for f in package.joinpath("macos").iterdir() if f.name.endswith(".swift")
        )
        target = f"{platform.machine()}-apple-macos14.0"
        subprocess.run(
            [
                "/usr/bin/xcrun",
                "swiftc",
                "-target",
                target,
                "-O",
                "-parse-as-library",
                *swift,
                "-o",
                str(binary),
            ],
            check=True,
        )
        (contents / "Info.plist").write_bytes(
            plistlib.dumps(
                {
                    "CFBundleName": "XC70 Workbench",
                    "CFBundleIdentifier": "org.p2dice.xc70-workbench",
                    "CFBundleExecutable": binary.name,
                    "CFBundlePackageType": "APPL",
                    "CFBundleVersion": "1",
                    "CFBundleShortVersionString": "0.1",
                    "NSHighResolutionCapable": True,
                    "LSMinimumSystemVersion": "14.0",
                }
            )
        )
        shutil.copyfile(str(package.joinpath("xc70-plan.webp")), resources / "xc70-plan.webp")
        (resources / "case-path.txt").write_text(str(settings.resolve()))
        (resources / "python-path.txt").write_text(sys.executable)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(bundle)], check=True)
        refresh(settings, "refresh")
        bundle.rename(app)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("native-component").add_argument(
        "finding", nargs=3, metavar=("DESIGNATION", "KIND", "TEXT")
    )
    actions.add_parser("native-prices").add_argument("part")
    actions.add_parser("native-lamp-warning").add_argument("warning")
    observer = actions.add_parser(
        "native-lamp", help="Save a visual lamp check in the private case"
    )
    observer.add_argument("lamp")
    observer.add_argument("condition", choices=("lit", "out", "intermittent"))
    actions.add_parser("native-symptom").add_argument("symptom")
    actions.add_parser("native-session")
    actions.add_parser("native-clear-emissions")
    actions.add_parser("native-refresh")
    actions.add_parser("native-discover")
    actions.add_parser("native-sensors")
    actions.add_parser("native-import").add_argument("trace", type=Path)
    actions.add_parser("open")
    actions.add_parser("discover")
    actions.add_parser("import").add_argument("trace", type=Path)
    installer = actions.add_parser("install")
    installer.add_argument("app", type=Path)
    installer.add_argument("--parked-bridge", type=Path, metavar="DIRECTORY")
    args = parser.parse_args(argv)
    try:
        if args.action == "install":
            install(args.settings, args.app, args.parked_bridge)
            return 0
        if args.action == "native-clear-emissions":
            from p2_dice.case_clear import clear_case

            return clear_case(args.settings)
        action = args.action.removeprefix("native-")
        output, status = refresh(
            args.settings,
            action,
            getattr(args, "trace", None),
            getattr(args, "lamp", None),
            getattr(args, "condition", None),
            getattr(args, "warning", None),
            getattr(args, "part", None),
            tuple(args.finding) if hasattr(args, "finding") else None,
            getattr(args, "symptom", None),
        )
        if not args.action.startswith("native-"):
            subprocess.run(["/usr/bin/open", str(output)], check=True)
        if status and action == "discover":
            print("The parked OBD check was incomplete. See the saved report.", file=sys.stderr)
        return status
    except (OSError, ValueError, KeyError, csv.Error, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
