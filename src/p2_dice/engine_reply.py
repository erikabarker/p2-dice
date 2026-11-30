class UnrecognizedObdFrame(ValueError):
    """A receive event contained no recognizable OBD response header."""


class ShortObdFragment(UnrecognizedObdFrame):
    """A DiCE receive event carried just one or two OBD bytes."""


def validate_obd_frame(data: bytes) -> None:
    if len(data) in (1, 2):
        raise ShortObdFragment(f"{len(data)}-byte frame is outside ISO 9141-2 bounds")
    if not 5 <= len(data) <= 11:
        raise ValueError(f"{len(data)}-byte frame is outside ISO 9141-2 bounds")
    if data[:2] != b"\x48\x6b":
        raise UnrecognizedObdFrame("frame lacks the ISO 9141-2 OBD response header")
    if data[-1] != sum(data[:-1]) & 0xFF:
        raise ValueError("frame checksum mismatch")


def dtc_slots(data: bytes, mode: int) -> list[str]:
    if data[3] != mode + 0x40:
        raise ValueError(f"mode {mode:02x} request answered by service {data[3]:02x}")
    if len(data) != 11:
        raise ValueError(f"mode {mode:02x} reply must carry three DTC slots")
    codes = []
    for i in (4, 6, 8):
        high, low = data[i : i + 2]
        if high or low:
            codes.append(f"{'PCBU'[high >> 6]}{high >> 4 & 3}{high & 15:X}{low:02X}")
    return codes


def decode_iso9141_data(body: bytes, channel: int) -> bytes | None:
    """Extract the complete OBD frame from a checksummed DiCE receive event."""
    if body[:1] != b"\x85":
        return None
    if len(body) < 12:
        raise ValueError("truncated ISO 9141 event header")
    if body[6] != channel or body[7] & 0x04:
        return None
    if body[1]:
        raise ValueError(f"adapter reported receive status 0x{body[1]:02X}")
    size = int.from_bytes(body[2:4], "little") - 10
    if size < 0 or size > len(body) - 12:
        raise ValueError("invalid ISO 9141 event payload length")
    data = body[12 : 12 + size]
    validate_obd_frame(data)
    if data[2] == 0xF1:
        raise ValueError("response has tester source address")
    return data


def decode_stored_event(body: bytes, channel: int) -> tuple[int, list[str]] | None:
    data = decode_iso9141_data(body, channel)
    if data is None:
        return None
    if len(data) == 7 and data[3:5] == b"\x7f\x03":
        raise ValueError(f"negative response 0x{data[5]:02X} from 0x{data[2]:02X}")
    return data[2], dtc_slots(data, 3)
