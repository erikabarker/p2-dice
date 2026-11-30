"""One fixed Mode 01 capability check; source addresses do not identify modules."""

import argparse
import json
import os
import sys
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import NotRequired, TypedDict

from p2_dice.engine import _BulkLink, _engine_session, _Session
from p2_dice.engine_reply import UnrecognizedObdFrame
from p2_dice.snapshot import _collect, _pids
from p2_dice.trip_recorder import signal_payload

_SIGNALS = {
    "speed_kph": 0x0D,
    "fuel_rate_lph": 0x5E,
    "maf_gps": 0x10,
    "rpm": 0x0C,
    "load_pct": 0x04,
}


class Page(TypedDict):
    status: str
    raw_frames: list[str]
    supported_pids: list[str]


class Source(TypedDict):
    source_address: str
    status: str
    signals: dict[str, str]
    pages: dict[str, Page]


class Query(TypedDict):
    pid: str
    status: str
    raw_frames: list[str]
    expected_sources: list[str]
    missing_sources: list[str]


class OxygenPositionRead(TypedDict):
    source_address: str
    advertised: bool
    status: str
    positions: list[str]
    raw_frames: list[str]


class Capabilities(TypedDict):
    kind: str
    time: str
    status: str
    sources: list[Source]
    queries: list[Query]
    oxygen_positions: NotRequired[list[OxygenPositionRead]]
    oxygen_positions_error: NotRequired[str]
    oxygen_positions_rejected_events: NotRequired[list[str]]
    error: NotRequired[str]
    cleanup_error: NotRequired[str]
    usb_close_error: NotRequired[str]
    interrupted: NotRequired[bool]


def _report() -> Capabilities:
    return {
        "kind": "obd-capabilities",
        "time": datetime.now(UTC).isoformat(),
        "status": "partial",
        "sources": [],
        "queries": [],
    }


def _page(frames: list[bytes], base: int, pending: bool) -> Page:
    result: Page = {
        "status": "missing",
        "raw_frames": [frame.hex(" ") for frame in frames],
        "supported_pids": [],
    }
    if pending:
        result["status"] = "response_pending"
        return result
    final = [frame for frame in frames if not (frame[3] == 0x7F and frame[5] == 0x78)]
    if not final:
        return result
    negative = [frame for frame in final if frame[3] == 0x7F]
    if negative:
        result["status"] = "negative_response" if len(negative) == len(final) else "invalid"
        return result
    bitmaps = {frame[5:-1] for frame in final}
    if len(bitmaps) != 1 or any(len(bitmap) != 4 for bitmap in bitmaps):
        result["status"] = "invalid"
        return result
    result["status"] = "replied"
    result["supported_pids"] = [f"{pid:02X}" for pid in _pids(base, bitmaps.pop())]
    return result


def _oxygen_positions(
    report: Capabilities, session: _Session, channel: int, advertised: set[int]
) -> None:
    rejected: list[UnrecognizedObdFrame] = []
    try:
        frames, pending = _collect(
            session,
            channel,
            len(report["queries"]),
            b"\x01\x13",
            rejected=rejected,
            allow_fragment_pair=True,
        )
    except (OSError, ValueError) as error:
        report["oxygen_positions_error"] = "; ".join([str(error), *getattr(error, "__notes__", [])])
        frames, pending = [], set()
    if rejected:
        report["oxygen_positions_rejected_events"] = [
            "; ".join([str(item), *getattr(item, "__notes__", [])]) for item in rejected
        ]
    results: list[OxygenPositionRead] = []
    for address in sorted(advertised | {frame[2] for frame in frames} | pending):
        replies = [frame for frame in frames if frame[2] == address]
        final = [frame for frame in replies if frame[3:6] != b"\x7f\x01\x78"]
        status, value, _ = signal_payload(final, 1, 0x13)
        if "oxygen_positions_error" in report:
            status, value = "read_failed", None
        if address in pending:
            status, value = "response_pending", None
        if address not in advertised:
            status, value = "unexpected_source", None
        positions = (
            [
                f"Bank {bit // 4 + 1}, sensor {bit % 4 + 1}"
                for bit in range(8)
                if value[0] & (1 << bit)
            ]
            if value is not None
            else []
        )
        results.append(
            {
                "source_address": f"0x{address:02X}",
                "advertised": address in advertised,
                "status": status,
                "raw_frames": [frame.hex(" ") for frame in replies],
                "positions": positions,
            }
        )
    report["oxygen_positions"] = results


def read_capabilities(link: _BulkLink) -> Capabilities:
    return _discover(_engine_session(link), read_oxygen_positions=True)


def _discover(
    connection: AbstractContextManager[tuple[_Session, int]], *, read_oxygen_positions: bool = False
) -> Capabilities:
    report = _report()
    sources: dict[int, Source] = {}
    queried: set[int] = set()
    collected = False
    try:
        with connection as (session, channel):
            for tag, base in enumerate((0, 0x20, 0x40)):
                key = f"{base:02X}"
                previous = f"{base - 32:02X}"
                expected = {
                    address
                    for address, source in sources.items()
                    if base and key in source["pages"][previous]["supported_pids"]
                }
                if base and not expected:
                    break
                query: Query = {
                    "pid": key,
                    "status": "read_failed",
                    "raw_frames": [],
                    "expected_sources": [f"0x{address:02X}" for address in sorted(expected)],
                    "missing_sources": [],
                }
                report["queries"].append(query)
                for address in expected:
                    sources[address]["pages"][key]["status"] = "read_failed"
                frames, pending = _collect(session, channel, tag, bytes((1, base)))
                queried.add(base)
                query["raw_frames"] = [frame.hex(" ") for frame in frames]
                addresses = {frame[2] for frame in frames} | pending
                query["missing_sources"] = [
                    f"0x{address:02X}" for address in sorted(expected - addresses)
                ]
                for address in addresses | expected:
                    if address not in sources:
                        sources[address] = {
                            "source_address": f"0x{address:02X}",
                            "status": "partial",
                            "signals": {},
                            "pages": {
                                f"{page:02X}": {
                                    "status": "missing" if page in queried else "not_requested",
                                    "raw_frames": [],
                                    "supported_pids": [],
                                }
                                for page in (0, 0x20, 0x40)
                            },
                        }
                    sources[address]["pages"][key] = _page(
                        [frame for frame in frames if frame[2] == address], base, address in pending
                    )
                outcomes = {
                    sources[address]["pages"][key]["status"] for address in addresses | expected
                }
                query["status"] = (
                    next(iter(outcomes))
                    if len(outcomes) == 1
                    else "mixed"
                    if outcomes
                    else "no_reply"
                )
                if pending:
                    raise TimeoutError(
                        "Unresolved support-page response; stopped before the next request"
                    )
            if read_oxygen_positions:
                advertised = {
                    address
                    for address, source in sources.items()
                    if "13" in source["pages"]["00"]["supported_pids"]
                }
                if advertised:
                    _oxygen_positions(report, session, channel, advertised)
            collected = True
    except (OSError, ValueError) as error:
        report["cleanup_error" if collected else "error"] = str(error)
    except KeyboardInterrupt as error:
        report["error"] = "; ".join(
            ["Capability check interrupted", *getattr(error, "__notes__", [])]
        )
        report["interrupted"] = True
    for address in sorted(sources):
        source = sources[address]
        for base in (0x20, 0x40):
            page, prior = source["pages"][f"{base:02X}"], source["pages"][f"{base - 32:02X}"]
            if page["status"] == "not_requested" and (
                prior["status"] == "not_advertised"
                or (prior["status"] == "replied" and f"{base:02X}" not in prior["supported_pids"])
            ):
                page["status"] = "not_advertised"
        for name, pid in _SIGNALS.items():
            page = source["pages"][f"{(pid - 1) // 32 * 32:02X}"]
            source["signals"][name] = (
                "advertised"
                if f"{pid:02X}" in page["supported_pids"]
                else "not_advertised"
                if page["status"] in ("replied", "not_advertised")
                else "unknown"
            )
        if all(
            page["status"] in ("replied", "not_advertised") for page in source["pages"].values()
        ):
            source["status"] = "complete"
        report["sources"].append(source)
    if (
        sources
        and all(source["status"] == "complete" for source in sources.values())
        and not any(key in report for key in ("error", "cleanup_error"))
    ):
        report["status"] = "complete"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Save one parked read-only OBD support-page check."
    )
    parser.add_argument("output", type=Path, help="new private JSON path")
    args = parser.parse_args(argv)
    try:
        with os.fdopen(
            os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"
        ) as output:
            report = None
            try:
                from p2_dice._iokit import trip_link

                with trip_link() as link:
                    report = read_capabilities(link)
            except (ImportError, OSError, ValueError) as error:
                if report is None:
                    report = _report()
                    report["error"] = str(error)
                else:
                    report["usb_close_error"] = str(error)
                report["status"] = "partial"
            except KeyboardInterrupt:
                if report is None:
                    report = _report()
                report.update(
                    status="partial", error="Capability check interrupted", interrupted=True
                )
            json.dump(report, output, indent=2)
            output.write("\n")
    except OSError as error:
        print(f"Cannot save capability check: {error}", file=sys.stderr)
        return 2
    return 130 if report.get("interrupted") else 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
