"""Import the early-P2 CEM hardware identification exchange documented by vtl."""

import hashlib
from collections.abc import Iterable
from pathlib import Path

from p2_dice.d2_trace import read_excerpt, records

CEM_IDENTIFICATION_REQUEST = bytes.fromhex("cb 50 b9 f0 00 00 00 00")


def import_cem_identification(path: Path) -> dict[str, object]:
    """Decode one request plus its ordered three-frame reply from a CAN_HS excerpt."""
    raw = read_excerpt(path)
    return decode_cem_identification(records(raw), hashlib.sha256(raw).hexdigest())


def decode_cem_identification(
    frames: Iterable[tuple[bool, int, bytes]], digest: str
) -> dict[str, object]:
    requested = False
    replies: list[bytes] = []
    for number, (sending, can_id, data) in enumerate(frames, 1):
        if sending:
            if requested or can_id != 0x000FFFFE or data != CEM_IDENTIFICATION_REQUEST:
                raise ValueError("Expected a single CEM hardware identification request")
            requested = True
        elif can_id == 0x01000003:
            if not requested or len(replies) == 3:
                raise ValueError(f"Unexpected CEM reply in record {number}")
            expected = (b"\x8f\x50\xf9\xf0\x00", b"\x09", b"\x4c")[len(replies)]
            if not data.startswith(expected):
                raise ValueError(f"Unexpected CEM reply service or fragment in record {number}")
            replies.append(data)
    if len(replies) != 3:
        raise ValueError("Incomplete CEM hardware identification exchange")

    digits = (replies[0][5:8] + replies[1][1:2]).hex()
    if not digits.isdigit() or int(digits) == 0:
        raise ValueError("Invalid decimal CEM hardware part number")
    return {
        "module": "CEM",
        "protocol": "volvo_d2",
        "status": "identified",
        "evidence": "imported_trace",
        "trace_sha256": digest,
        "response_can_id": "0x01000003",
        "identification": {"hardware_part_number": digits.lstrip("0")},
        "dtcs": None,
    }
