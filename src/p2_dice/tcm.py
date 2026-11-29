"""Validate a recorded early-P2 transmission controller identification reply."""

from collections.abc import Iterable

TCM_IDENTIFICATION_REQUEST = bytes.fromhex("cb 6e b9 f0 00 00 00 00")
TCM_REPLY_ID = 0x00800005


def decode_tcm_identification(
    frames: Iterable[tuple[bool, int, bytes]], digest: str
) -> dict[str, object]:
    it = iter(frames)
    if next(it, None) != (True, 0x000FFFFE, TCM_IDENTIFICATION_REQUEST):
        raise ValueError("Expected a directed TCM identification request")
    complete = False
    for index, (sending, identifier, frame) in enumerate(it):
        if complete or sending or identifier != TCM_REPLY_ID or len(frame) != 8 or index >= 32:
            raise ValueError("Unexpected TCM identification frame")
        marker = frame[0]
        if index == 0:
            if frame[1:4] != b"\x6e\xf9\xf0" or not (marker == 0x8F or 0xCC <= marker <= 0xCF):
                raise ValueError("Invalid TCM identification reply header")
            complete = marker != 0x8F
        elif 0x49 <= marker <= 0x4F:
            complete = True
        elif marker != 0x08 | (index % 8):
            raise ValueError("Invalid TCM identification fragment sequence")
    if not complete:
        raise ValueError("Incomplete TCM identification reply")
    return {
        "module": "TCM",
        "protocol": "volvo_d2",
        "status": "identification_reply",
        "evidence": "imported_trace",
        "trace_sha256": digest,
        "response_can_id": f"0x{TCM_REPLY_ID:08X}",
        "identification": None,
        "dtcs": None,
    }
