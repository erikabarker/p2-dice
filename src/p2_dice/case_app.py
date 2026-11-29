"""Finder launcher for a local vehicle case and its diagnostic archives."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from p2_dice.console import build_console
from p2_dice.d2_trace import read_excerpt


def refresh(settings: Path, action: str, trace: Path | None = None) -> tuple[Path, int]:
    case = json.loads(settings.read_text())
    archive = Path(case["archive"])
    archive.mkdir(parents=True, exist_ok=True, mode=0o700)
    output = settings.parent / "electrical-workbench.html"
    result = 0
    with (archive / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        discoveries = sorted(archive.glob("obd-*.json"))
        scans = sorted(archive.glob("d2-*.trace"))
        with tempfile.TemporaryDirectory(dir=archive) as scratch:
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
            with tempfile.TemporaryDirectory(dir=settings.parent) as staging:
                page = Path(staging) / "dashboard.html"
                build_console(
                    page,
                    [Path(s) for s in case.get("snapshots", [])],
                    Path(case["wiring"]) if case.get("wiring") else None,
                    Path(case["manual"]) if case.get("manual") else None,
                    trips=[Path(s) for s in case.get("trips", [])],
                    fills=Path(case["fills"]) if case.get("fills") else None,
                    discovery=discoveries,
                    scans=scans,
                )
                os.replace(page, output)
    return output, result


def install(settings: Path, app: Path) -> None:
    if app.exists() or app.suffix != ".app":
        raise ValueError("Choose a new .app destination")

    def literal(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    script = f"""
on run
    set options to {{"Open vehicle workbench", "Import Volvo trace from this car…", "Check OBD signals while parked…"}}
    set choice to choose from list options with title "XC70 Workbench" with prompt "Select an operation" default items {{item 1 of options}}
    if choice is false then return
    set selected to item 1 of choice
    set invocation to quoted form of {literal(sys.executable)} & " -m p2_dice.case_app " & quoted form of {literal(str(settings.resolve()))}
    if selected is item 2 of options then
        set inputFile to choose file with prompt "Select a diagnostic trace recorded from this case vehicle"
        set invocation to invocation & " import " & quoted form of POSIX path of inputFile
    else if selected is item 3 of options then
        display dialog "Connect DiCE to the parked car and Mac. Turn the key to position II with the engine off. This reads standard OBD signal availability." buttons {{"Cancel", "Read signals"}} default button "Cancel" with title "Parked signal check"
        set invocation to invocation & " discover"
    else
        set invocation to invocation & " open"
    end if
    try
        do shell script invocation
    on error errText
        display dialog errText buttons {{"OK"}} with title "XC70 Workbench"
    end try
end run
"""
    subprocess.run(
        ["/usr/bin/osacompile", "-o", str(app), "-"], input=script, text=True, check=True
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("open")
    actions.add_parser("discover")
    actions.add_parser("import").add_argument("trace", type=Path)
    actions.add_parser("install").add_argument("app", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "install":
            install(args.settings, args.app)
            return 0
        output, status = refresh(args.settings, args.action, getattr(args, "trace", None))
        subprocess.run(["/usr/bin/open", str(output)], check=True)
        if status:
            print("The parked OBD check was incomplete. See the saved report.", file=sys.stderr)
        return status
    except (OSError, ValueError, KeyError, csv.Error, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
