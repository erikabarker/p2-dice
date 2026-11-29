"""Recognize one North American vehicle privately from its ISO 9141-2 VIN reply."""

import argparse
import fcntl
import json
from pathlib import Path

from p2_dice.engine import _BulkLink, _engine_session
from p2_dice.engine_reply import validate_obd_frame
from p2_dice.snapshot import _collect

_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
_VALUES = {
    char: number
    for number, chars in enumerate(
        ("0", "1AJ", "2BKS", "3CLT", "4DMU", "5ENV", "6FW", "7GPX", "8HY", "9RZ")
    )
    for char in chars
}


def valid_vin(value: str) -> bool:
    if len(value) != 17 or any(char not in _VALUES for char in value):
        return False
    total = sum(_VALUES[char] * weight for char, weight in zip(value, _WEIGHTS, strict=True))
    return value[8] == "0123456789X"[total % 11]


def vin_outcome(frames: list[bytes], expected: str | None) -> str:
    by_source: dict[int, list[bytes]] = {}
    answered = False
    for frame in frames:
        validate_obd_frame(frame)
        payload = frame[3:-1]
        if frame[2] == 0xF1:
            continue
        if len(payload) == 3 and payload[:2] == b"\x7f\x09":
            answered = True
        elif len(payload) == 7 and payload[:2] == b"\x49\x02":
            answered = True
            by_source.setdefault(frame[2], []).append(payload[2:])
    vins = set()
    for parts in by_source.values():
        if [piece[0] for piece in parts] != [1, 2, 3, 4, 5] or parts[0][1:4] != b"\0\0\0":
            continue
        raw = b"".join(piece[1:] for piece in parts)[3:]
        if raw.isascii() and valid_vin(value := raw.decode("ascii")):
            vins.add(value)
    if len(vins) == 1 and expected and valid_vin(expected):
        return "matched" if expected in vins else "different_vehicle"
    return "vehicle_replied" if answered else "no_reply"


def recognize(link: _BulkLink, expected: str | None) -> str:
    with _engine_session(link) as (session, channel):
        frames, _ = _collect(session, channel, 0, b"\x09\x02")
        status = vin_outcome(frames, expected)
        if status == "no_reply":
            frames, _ = _collect(session, channel, 1, b"\x01\x00")
            if any(
                (len(f) == 10 and f[3:5] == b"\x41\x00") or (len(f) == 7 and f[3:5] == b"\x7f\x01")
                for f in frames
            ):
                status = "vehicle_replied"
        return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    args = parser.parse_args(argv)
    try:
        from p2_dice._iokit import identity_link

        config = json.loads(args.case.read_text())
        base = args.case.resolve().parent
        expected = None
        if identity := config.get("vehicle_identity"):
            record = (base / identity).resolve()
            if not record.is_relative_to(base):
                raise ValueError("Identity file outside the case")
            expected = json.loads(record.read_text()).get("vin")
            if not isinstance(expected, str):
                expected = None
        with (base / config["archive"] / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with identity_link() as link:
                outcome = recognize(link, expected)
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        outcome = "unavailable"
    print(outcome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
