"""Read a bounded excerpt of an extended-ID CAN transaction."""

import re
from collections.abc import Iterator
from pathlib import Path

_DATA = rb"([A-Fa-f0-9]{2}(?:[ \t]+[A-Fa-f0-9]{2}){7})"
_HS = re.compile(rb"CAN_HS[ \t]+(--->|<---)[ \t]+ID=([A-Fa-f0-9]{8})[ \t]+data=" + _DATA)
_EXT = re.compile(rb"(->|<-) E id = ([A-Fa-f0-9]{8}) len = 8 data =\s*" + _DATA)
_ID = re.compile(rb"ID = ([A-Fa-f0-9]{1,8})x")
_BYTES = re.compile(rb"Data = " + _DATA)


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
