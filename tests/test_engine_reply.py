import pytest

from p2_dice.engine_reply import decode_stored_event


def event(payload: str, *, channel: int = 2, flags: int = 0) -> bytes:
    frame = bytes.fromhex(payload)
    data = frame + bytes([sum(frame) & 0xFF])
    return bytes([0x85, 0, len(data) + 10, 0, 0, 0, channel, flags, 0, 0, 0, 0]) + data


def test_decodes_three_slots_and_respects_declared_length() -> None:
    body = event("48 6B 10 43 03 01 00 00 C1 23")
    assert decode_stored_event(body + b"extra", 2) == (0x10, ["P0301", "U0123"])


def test_empty_reply_requires_a_valid_vehicle_frame() -> None:
    assert decode_stored_event(event("48 6B 10 43 00 00 00 00 00 00"), 2) == (0x10, [])


@pytest.mark.parametrize("body", [b"\x51\x00", event("", channel=3), event("", flags=4)])
def test_ignores_unrelated_events_and_transmit_ack(body: bytes) -> None:
    assert decode_stored_event(body, 2) is None


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (b"\x85", "truncated"),
        (b"\x85\x01" + event("")[2:], "receive status"),
        (b"\x85\x00\x09\x00" + event("")[4:], "payload length"),
        (b"\x85\x00\xff\xff" + event("")[4:], "payload length"),
        (event("48 6B 10 7F 03 12"), "negative response 0x12"),
        (event("48 6B 10 47 00 00 00 00 00 00"), "service 47"),
        (event("48 6B 10 43 00"), "three DTC slots"),
        (event("48 6B F1 43 00 00 00 00 00 00"), "tester source"),
        (event("48 6B 10 43 00 00 00 00 00 00")[:-1] + b"\0", "checksum"),
    ],
)
def test_rejects_invalid_receive_data(body: bytes, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        decode_stored_event(body, 2)
