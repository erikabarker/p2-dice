"""Read Volvo ME7 two-byte trouble codes from a recorded D2 AE 11 exchange."""

import hashlib
from collections.abc import Iterable
from pathlib import Path

from p2_dice.d2_trace import read_excerpt, records

ECM_DTCS_REQUEST = bytes.fromhex("cb 7a ae 11 00 00 00 00")


def import_ecm_dtcs(path: Path) -> dict[str, object]:
    raw = read_excerpt(path)
    return decode_ecm_dtcs(records(raw), hashlib.sha256(raw).hexdigest())


def decode_ecm_dtcs(frames: Iterable[tuple[bool, int, bytes]], digest: str) -> dict[str, object]:
    requested = complete = False
    data = bytearray()
    sequence = 1
    for sending, identifier, frame in frames:
        if sending:
            if requested or identifier != 0x000FFFFE or frame != ECM_DTCS_REQUEST:
                raise ValueError("Expected one petrol ECM DTC request")
            requested = True
            continue
        if identifier != 0x00800021:
            continue
        if not requested or complete:
            raise ValueError("Unexpected ECM reply outside the requested exchange")
        marker = frame[0]
        if not data:
            if frame[1:4] != b"\x7a\xee\x11" or marker not in (0xCD, 0xCF, 0x8F):
                raise ValueError("Unsupported ECM DTC reply header or layout")
            end = 1 + (marker & 7)
            data.extend(frame[4:end])
            complete = marker != 0x8F
        elif marker == (0x08 | sequence):
            data.extend(frame[1:])
            sequence = (sequence + 1) % 8
        elif 0x49 <= marker <= 0x4F:
            data.extend(frame[1 : 1 + (marker & 7)])
            complete = True
        else:
            raise ValueError("Invalid ECM DTC fragment sequence")
    if not complete or len(data) % 2:
        raise ValueError("Incomplete ECM DTC reply")
    codes = []
    for i in range(0, len(data), 2):
        value = int.from_bytes(data[i : i + 2], "big")
        if value in (0, 0xFFFF):
            raise ValueError("Unverified empty or sentinel ECM DTC representation")
        codes.append(f"ECM-{value:04X}")
    return {
        "module": "ECM",
        "protocol": "volvo_d2",
        "status": "dtcs_reported",
        "evidence": "imported_trace",
        "trace_sha256": digest,
        "response_can_id": "0x00800021",
        "identification": None,
        "dtcs": codes,
    }
