"""Read a bounded excerpt of an extended-ID CAN transaction."""

import re
from collections.abc import Iterator
from itertools import chain
from pathlib import Path

from p2_dice.tcm import TCM_REPLY_ID

_DATA = rb"([A-Fa-f0-9]{2}(?:[ \t]+[A-Fa-f0-9]{2}){7})"
_HS = re.compile(rb"CAN_HS[ \t]+(--->|<---)[ \t]+ID=([A-Fa-f0-9]{8})[ \t]+data=" + _DATA)
_EXT = re.compile(rb"(->|<-) E id = ([A-Fa-f0-9]{8}) len = 8 data =\s*" + _DATA)
_ID = re.compile(rb"ID = ([A-Fa-f0-9]{1,8})x")
_BYTES = re.compile(rb"Data = " + _DATA)

_CANDUMP = re.compile(
    rb"\(([0-9]{1,12})\.([0-9]{6}(?:[0-9]{3})?)\)[ \t]+(\S+)[ \t]+"
    rb"([A-Fa-f0-9]{3}|[A-Fa-f0-9]{8})#((?:[A-Fa-f0-9]{2}){0,8})"
    rb"(?:_(?P<raw_dlc>[9A-Fa-f]))?(?:[ \t]+(?P<direction>[RT]))?"
)


def _candump_records(lines: Iterator[bytes]) -> Iterator[tuple[bool, int, bytes]]:
    interface = None
    previous = (0, 0)
    for line in lines:
        record = _CANDUMP.fullmatch(line)
        if not record:
            raise ValueError("Expected a classic CAN data frame in compact candump format")
        if interface is not None and record[3] != interface:
            raise ValueError("The candump excerpt contains more than one CAN interface")
        interface = record[3]
        timestamp = (int(record[1]), int(record[2].ljust(9, b"0")))
        if timestamp < previous:
            raise ValueError("The candump excerpt is out of chronological order")
        previous = timestamp
        identifier = int(record[4], 16)
        if identifier > (0x7FF if len(record[4]) == 3 else 0x1FFFFFFF):
            raise ValueError("Invalid candump CAN identifier")
        payload = bytes.fromhex(record[5].decode("ascii"))
        if record["raw_dlc"] and len(payload) != 8:
            raise ValueError("Expected eight data bytes before the raw DLC")
        if identifier in (0x000FFFFE, 0x01000003, 0x00800021, TCM_REPLY_ID) and len(payload) != 8:
            raise ValueError("Expected eight data bytes for a D2 diagnostic frame")
        if identifier in (0x01000003, 0x00800021, TCM_REPLY_ID) and record["direction"] == b"T":
            raise ValueError("Controller response marked as locally transmitted")
        yield identifier == 0x000FFFFE, identifier, payload


def read_excerpt(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError("Expected a regular trace file")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Trace excerpt exceeds 64 KiB")
    return raw


def records(raw: bytes) -> Iterator[tuple[bool, int, bytes]]:
    lines = iter(line.strip() for line in raw.splitlines() if line.strip())
    first = next(lines, b"")
    if first.startswith(b"("):
        yield from _candump_records(chain((first,), lines))
        return
    style = _HS if first.startswith(b"CAN_HS") else _ID if first.startswith(b"ID ") else _EXT
    line = first
    while line:
        record = style.fullmatch(line)
        if not record:
            raise ValueError("Invalid or mixed CAN trace format")
        if style is _ID:
            identifier = int(record[1], 16)
            data = _BYTES.fullmatch(next(lines, b""))
            if not data:
                raise ValueError("Expected eight data bytes after the extended CAN ID")
            sending = identifier == 0x000FFFFE
            octets = data[1]
        else:
            sending = record[1] in (b"->", b"--->")
            identifier = int(record[2], 16)
            octets = record[3]
        if identifier > 0x1FFFFFFF:
            raise ValueError("Invalid extended CAN ID")
        yield sending, identifier, bytes.fromhex(octets.decode("ascii"))
        line = next(lines, b"")
