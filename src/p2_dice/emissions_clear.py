from time import monotonic

from p2_dice.engine import _BulkLink, _engine_session
from p2_dice.engine_reply import decode_iso9141_data


def clear_emissions_codes(link: _BulkLink) -> int:
    """Send service 04 once and return the first ECU acknowledging the clear."""
    with _engine_session(link) as (session, channel):
        stage = "Waiting for the emissions clear response"
        session.require_quiet("Mode 04")
        deadline = monotonic() + 5.0
        session.send(bytes((0x84, channel)) + bytes.fromhex("08 00 00 00 68 6a f1 04"))
        confirmed = False
        source = None
        for _ in range(64):
            event = session.frame(deadline, stage)
            if session.confirmed(event, channel, 0):
                confirmed = True
            else:
                frame = decode_iso9141_data(event, channel)
                if frame is not None:
                    if frame[3:5] == b"\x7f\x04" and len(frame) == 7:
                        if frame[5] == 0x78:
                            continue
                        raise OSError(f"ECU 0x{frame[2]:02X} rejected clear (0x{frame[5]:02X})")
                    if frame[3:-1] != b"\x44" or frame[2] == 0xF1:
                        raise ValueError("Unexpected response to emissions clear")
                    if source is None:
                        source = frame[2]
            if confirmed and source is not None:
                return source
        raise TimeoutError("Missing emissions clear confirmation or ECU reply")
