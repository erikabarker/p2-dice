"""Generic ISO 9141-2 emissions snapshot, including mandated freeze frame zero."""

from collections.abc import Iterator
from contextlib import contextmanager
from time import monotonic

from p2_dice.engine import _BulkLink, _engine_session, _ReadTimeout, _Session
from p2_dice.engine_reply import (
    ShortObdFragment,
    UnrecognizedObdFrame,
    decode_iso9141_data,
    dtc_slots,
)


def _collect(
    session: _Session,
    channel: int,
    tag: int,
    request: bytes,
    *,
    rejected: list[UnrecognizedObdFrame] | None = None,
    allow_fragment_pair: bool = False,
) -> tuple[list[bytes], set[int]]:
    stage = f"OBD request {request.hex(' ')}"
    session.require_quiet(stage)
    payload = bytes.fromhex("68 6a f1") + request
    body = bytes((0x84, channel, len(payload) + 4, 0)) + tag.to_bytes(2, "little") + payload
    deadline = monotonic() + 2.0
    session.send(body)
    confirmed = False
    replies: list[bytes] = []
    pending: set[int] = set()
    for _ in range(128):
        until = (
            min(deadline, monotonic() + 0.2) if confirmed and replies and not pending else deadline
        )
        try:
            event = session.frame(until, stage)
        except _ReadTimeout:
            if not confirmed or session.buffer:
                raise
            return replies, pending
        if session.confirmed(event, channel, tag):
            confirmed = True
            continue
        try:
            frame = decode_iso9141_data(event, channel)
        except ValueError as error:
            preview = event[:32].hex(" ")
            if len(event) > 32:
                preview += " ..."
            error.add_note(f"{stage}: rejected DiCE event ({len(event)} bytes): {preview}")
            if rejected is None or not isinstance(error, UnrecognizedObdFrame):
                raise
            if rejected and not (
                allow_fragment_pair
                and len(rejected) == 1
                and isinstance(rejected[0], ShortObdFragment)
                and isinstance(error, ShortObdFragment)
            ):
                raise
            rejected.append(error)
            continue
        if frame is None:
            continue
        obd = frame[3:-1]
        if obd[:2] == bytes((0x7F, request[0])):
            if len(obd) != 3:
                raise ValueError(f"Malformed negative reply to {stage}")
            if obd[2] == 0x78:
                pending.add(frame[2])
            else:
                pending.discard(frame[2])
        elif obd.startswith(bytes((request[0] + 0x40,)) + request[1:]):
            pending.discard(frame[2])
        else:
            continue
        replies.append(frame)
    raise TimeoutError(f"{stage}: too many USB events")


def _readiness(data: bytes) -> dict[str, object]:
    if len(data) != 4:
        raise ValueError("Readiness PID requires four data bytes")
    mil, continuous, supported, incomplete = data
    names = (
        "catalyst",
        "heated_catalyst",
        "evap",
        "secondary_air",
        "ac_refrigerant",
        "oxygen_sensor",
        "oxygen_sensor_heater",
        "egr",
    )
    if continuous & 8:
        names = (
            "nmhc_catalyst",
            "nox_scr",
            "",
            "boost_pressure",
            "",
            "exhaust_gas_sensor",
            "particulate_filter",
            "egr",
        )
    monitors = {}
    for mask, unfinished, labels in (
        (continuous, continuous >> 4, ("misfire", "fuel_system", "components")),
        (supported, incomplete, names),
    ):
        for bit, label in enumerate(labels):
            if label:
                monitors[label] = (
                    "unsupported"
                    if not mask & (1 << bit)
                    else "incomplete"
                    if unfinished & (1 << bit)
                    else "complete"
                )
    return {"mil_on": bool(mil & 128), "dtc_count": mil & 127, "monitors": monitors}


def _response(frame: bytes, request: bytes) -> dict[str, object]:
    source = f"0x{frame[2]:02X}"
    result: dict[str, object] = {"source_address": source, "raw_frame": frame.hex(" ")}
    if frame[3] == 0x7F:
        status = "unsupported" if frame[5] in (0x11, 0x12) else "negative_response"
        result.update(
            status="response_pending" if frame[5] == 0x78 else status,
            response_code=f"0x{frame[5]:02X}",
        )
        return result
    result["status"] = "replied"
    if request[0] in (3, 7):
        result["dtcs"] = dtc_slots(frame, request[0])
        return result
    data = frame[3 + len(request) : -1]
    result["data_hex"] = data.hex(" ")
    if request[0] == 1:
        result.update(_readiness(data))
    elif not request[1] % 32:
        if len(data) != 4:
            raise ValueError("Freeze-frame support bitmap requires four data bytes")
        result["supported_pids"] = [f"{pid:02X}" for pid in _pids(request[1], data)]
    elif request[1] == 2:
        if len(data) != 2:
            raise ValueError("Freeze-frame trigger PID requires two DTC bytes")
        high, low = data
        result["trigger_dtc"] = (
            f"{'PCBU'[high >> 6]}{high & 63:02X}{low:02X}" if any(data) else None
        )
        result["frame_present"] = bool(any(data))
    elif not data:
        raise ValueError("Empty freeze-frame PID data")
    return result


def _pids(base: int, bitmap: bytes) -> list[int]:
    bits = int.from_bytes(bitmap, "big")
    return [base + i for i in range(1, 33) if base + i < 255 and bits & (1 << (32 - i))]


@contextmanager
def _snapshot_session(link: _BulkLink, report: dict[str, object]) -> Iterator[tuple[_Session, int]]:
    collected = False
    try:
        with _engine_session(link) as channel:
            yield channel
            collected = True
    except OSError as error:
        if not collected:
            raise
        report.update(status="partial", cleanup_error=str(error))
        report.setdefault("error", str(error))


def read_snapshot(link: _BulkLink) -> dict[str, object]:
    """Collect observed OBD replies to each read, preserving ECU addresses and raw frames."""
    freeze: dict[str, object] = {}
    report: dict[str, object] = {
        "status": "complete",
        "freeze_frame": {"number": 0, "pids": freeze},
    }
    for name in ("stored", "pending", "readiness"):
        report[name] = {"status": "not_requested", "responses": []}
    with _snapshot_session(link, report) as (session, channel):
        deadline = monotonic() + 60
        tag = 0

        def query(
            request: bytes, target: dict[str, object], key: str, expected: set[int]
        ) -> list[bytes]:
            nonlocal tag
            if monotonic() >= deadline:
                raise TimeoutError("Snapshot query budget exhausted")
            target[key] = {"status": "read_failed", "responses": []}
            frames, pending = _collect(session, channel, tag, request)
            tag += 1
            responses = [_response(frame, request) for frame in frames]
            outcomes = {str(response["status"]) for response in responses} - {"response_pending"}
            if pending:
                outcomes.add("response_pending")
            status = (
                next(iter(outcomes))
                if len(outcomes) == 1
                else ("mixed" if outcomes else "no_reply")
            )
            missing = expected.difference(frame[2] for frame in frames)
            target[key] = {
                "status": status,
                "responses": responses,
                "missing_sources": [f"0x{source:02X}" for source in sorted(missing)],
            }
            if pending:
                raise TimeoutError(
                    f"No final response from {', '.join(f'0x{s:02X}' for s in sorted(pending))} for {request.hex(' ')}"
                )
            unsupported_freeze = request == b"\x02\0\0" and status == "unsupported"
            if missing or (status != "replied" and not unsupported_freeze):
                report["status"] = "partial"
            return [frame for frame in frames if frame[3] != 0x7F]

        try:
            stored = query(b"\x03", report, "stored", set())
            query(b"\x07", report, "pending", set())
            readiness = query(b"\x01\x01", report, "readiness", set())
            counts: dict[int, set[str]] = {}
            for frame in stored:
                counts.setdefault(frame[2], set()).update(dtc_slots(frame, 3))
            mismatches: dict[str, dict[str, int]] = {}
            for frame in readiness:
                reported = frame[5] & 0x7F
                observed = len(counts.get(frame[2], set()))
                if observed != reported:
                    report["status"] = "partial"
                    mismatches[f"0x{frame[2]:02X}"] = {"reported": reported, "observed": observed}
            if mismatches:
                report["stored_count_mismatches"] = mismatches

            available: dict[int, set[int]] = {0: set()}
            for page in range(0, 255, 32):
                if page not in available:
                    break
                frames = query(bytes((2, page, 0)), freeze, f"{page:02X}", available[page])
                for frame in frames:
                    for pid in _pids(page, frame[6:-1]):
                        available.setdefault(pid, set()).add(frame[2])

            no_frame: set[int] = set()
            if 2 in available:
                triggers = query(b"\x02\x02\x00", freeze, "02", available[2])
                no_frame.update(frame[2] for frame in triggers if frame[6:-1] == b"\0\0")
            for pid, sources in sorted(available.items()):
                if pid == 2 or pid % 32 == 0:
                    continue
                expected = sources - no_frame
                if expected:
                    query(bytes((2, pid, 0)), freeze, f"{pid:02X}", expected)
                else:
                    freeze[f"{pid:02X}"] = {"status": "no_freeze_frame", "responses": []}
        except (ValueError, OSError) as error:
            report.update(status="partial", error=str(error))
    return report
