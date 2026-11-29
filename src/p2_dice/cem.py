"""Import the early-P2 CEM hardware identification exchange documented by vtl."""

import hashlib
import re
from pathlib import Path

_RECORD = re.compile(
    rb"CAN_HS[ \t]+(--->|<---)[ \t]+ID=([A-Fa-f0-9]{8})[ \t]+data="
    rb"([A-Fa-f0-9]{2}(?:[ \t]+[A-Fa-f0-9]{2}){7})"
)
_REQUEST = bytes.fromhex("cb 50 b9 f0 00 00 00 00")


def import_cem_identification(path: Path) -> dict[str, object]:
    """Decode one request plus its ordered three-frame reply from a CAN_HS excerpt."""
    if not path.is_file():
        raise ValueError("Expected a regular CEM trace file")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("CEM trace excerpt exceeds 64 KiB")

    requested = False
    replies: list[bytes] = []
    for line_no, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        match = _RECORD.fullmatch(line.strip())
        if not match:
            raise ValueError(f"Invalid CAN_HS trace record on line {line_no}")
        direction, identifier, octets = match.groups()
        can_id = int(identifier, 16)
        data = bytes.fromhex(octets.decode("ascii"))
        if direction == b"--->":
            if requested or can_id != 0x000FFFFE or data != _REQUEST:
                raise ValueError("Expected a single CEM hardware identification request")
            requested = True
        elif can_id == 0x01000003:
            if not requested or len(replies) == 3:
                raise ValueError(f"Unexpected CEM reply on line {line_no}")
            expected = (b"\x8f\x50\xf9\xf0", b"\x09", b"\x4c")[len(replies)]
            if not data.startswith(expected):
                raise ValueError(f"Unexpected CEM reply service or fragment on line {line_no}")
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
        "trace_sha256": hashlib.sha256(raw).hexdigest(),
        "response_can_id": "0x01000003",
        "identification": {"hardware_part_number": digits.lstrip("0")},
        "dtcs": None,
    }
