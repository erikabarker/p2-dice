"""One ISO 9141 stored-code read on the observed DiCE RFC protocol."""

from collections.abc import Iterator
from contextlib import contextmanager
from math import ceil
from time import monotonic
from typing import Protocol

from p2_dice.engine_reply import decode_stored_event


class _BulkLink(Protocol):
    def write(self, data: bytes, /) -> None: ...

    def read(self, timeout_ms: int, /) -> bytes: ...


def _checksum(data: bytes | bytearray) -> int:
    return (0x69 + sum(data)) & 0xFF


class _ReadTimeout(TimeoutError):
    """The bulk IN transfer completed its idle wait."""


class _Session:
    def __init__(self, link: _BulkLink) -> None:
        self.link = link
        self.buffer = bytearray()

    def send(self, body: bytes) -> None:
        header = b"\xb5" + (len(body) + 1).to_bytes(2, "little")
        try:
            self.link.write(header + bytes([_checksum(header)]) + body + bytes([_checksum(body)]))
        except OSError as error:
            raise OSError(f"DiCE command 0x{body[0]:02x}: USB write failed: {error}") from error

    def frame(self, deadline: float, stage: str) -> bytes:
        for _ in range(128):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError(f"{stage}: reply deadline expired")
            buf = self.buffer
            if len(buf) >= 4:
                length = int.from_bytes(buf[1:3], "little")
                if buf[0] != 0xB5 or buf[3] != _checksum(buf[:3]) or not 2 <= length <= 0x106E - 4:
                    buf.clear()
                    raise ValueError("Invalid DiCE frame header")
                end = 4 + length
                if len(buf) >= end:
                    body = bytes(buf[4 : end - 1])
                    check = buf[end - 1]
                    del buf[:end]
                    if check != _checksum(body):
                        raise ValueError("Invalid DiCE body checksum")
                    return body
            try:
                chunk = self.link.read(ceil(remaining * 1000))
            except TimeoutError as error:
                raise _ReadTimeout(f"{stage}: USB read timed out") from error
            if len(chunk) > 512:
                raise ValueError("Unexpected DiCE bulk packet size")
            buf.extend(chunk)
        raise TimeoutError(f"{stage}: frame exceeded the USB read limit")

    def command(
        self, body: bytes, size: int, *, timeout: float = 2.0, optional_status: bool = False
    ) -> bytes:
        deadline = monotonic() + timeout
        self.send(body)
        for _ in range(64):
            reply = self.frame(deadline, f"DiCE command 0x{body[0]:02x}")
            if reply[0] == 0x85:
                continue
            if reply[0] != body[0] or len(reply) != size:
                raise ValueError(f"Unexpected reply to DiCE command 0x{body[0]:02x}")
            if reply[1] and not optional_status:
                raise OSError(f"DiCE command 0x{body[0]:02x} returned status 0x{reply[1]:02x}")
            return reply
        raise TimeoutError(f"No acknowledgement for DiCE command 0x{body[0]:02x}")

    def require_quiet(self, stage: str) -> None:
        if self.buffer:
            raise ValueError(f"DiCE data buffered before {stage}")
        try:
            queued = self.link.read(20)
        except TimeoutError:
            pass
        else:
            self.buffer.extend(queued)
            raise ValueError(f"DiCE IN endpoint was active before {stage}")

    @staticmethod
    def confirmed(event: bytes, channel: int, tag: int) -> bool:
        if len(event) < 8 or event[0] != 0x85 or event[6] != channel or not event[7] & 4:
            return False
        if len(event) != 12 or event[2:4] != b"\x0a\x00":
            raise ValueError("Malformed ISO 9141 transmit confirmation")
        if int.from_bytes(event[4:6], "little") != tag:
            return False
        if event[1]:
            raise OSError(f"DiCE transmission returned status 0x{event[1]:02x}")
        return True

    def stored(self, channel: int) -> tuple[int, list[str]]:
        self.require_quiet("Mode 03 request")
        # A freshly allocated channel starts at tag zero. This is its only transmission.
        deadline = monotonic() + 3.0
        self.send(bytes((0x84, channel)) + bytes.fromhex("08 00 00 00 68 6a f1 03"))
        confirmed = False
        result = None
        for _ in range(64):
            event = self.frame(deadline, "Waiting for Mode 03 confirmation and ECU reply")
            if self.confirmed(event, channel, 0):
                confirmed = True
            else:
                decoded = decode_stored_event(event, channel)
                if result is None:
                    result = decoded
            if confirmed and result is not None:
                return result
        raise TimeoutError("Missing transmit confirmation or stored-code reply")


@contextmanager
def _engine_session(link: _BulkLink) -> Iterator[tuple[_Session, int]]:
    session = _Session(link)
    open_attempted = start_attempted = False
    channel = filter_id = None
    primary = None
    errors: list[str] = []

    def release(body: bytes) -> bool:
        try:
            session.command(body, 2)
        except (OSError, ValueError) as error:
            errors.append(f"0x{body[0]:02x}: {error}")
            return False
        return True

    try:
        if session.command(b"\x00", 5)[2:] != bytes((1, 1, 24)):
            raise ValueError("Unsupported DiCE RFC version")
        open_attempted = True
        session.command(b"\x50", 2)
        channel = session.command(b"\x30\x00", 3)[2]
        for key, value in ((0, 10400), (4, 1), (2, 1), (1, 1), (0x1A, 0)):
            session.command(
                bytes((0x34, channel, key)) + value.to_bytes(4, "little"),
                2,
                optional_status=key == 0x1A,
            )
        start_attempted = True
        session.command(bytes((0x32, channel)), 2)
        if int.from_bytes(session.command(bytes((0x37, channel)), 4)[2:], "little") == 0:
            raise OSError("DiCE has no ISO 9141 transmit capacity")
        filter_id = session.command(bytes((0x3B, channel, 1)) + bytes(24), 3)[2]
        session.command(bytes((0x86, channel, 0x33)), 5, timeout=6.0)
        yield session, channel

    except BaseException as error:
        primary = error
        raise
    finally:
        if channel is not None:
            if filter_id is not None:
                release(bytes((0x3C, channel, filter_id)))
            if not start_attempted or release(bytes((0x33, channel))):
                release(bytes((0x31, channel)))
        if open_attempted:
            release(b"\x51")
        if errors:
            details = "DiCE cleanup unconfirmed (" + ", ".join(errors) + ")"
            if primary is None:
                raise OSError(details)
            if isinstance(primary, (ValueError, OSError)):
                combined = type(primary)(f"{primary}. {details}")
                for note in getattr(primary, "__notes__", []):
                    combined.add_note(note)
                raise combined from primary
            primary.add_note(details)


def read_stored_codes(link: _BulkLink) -> tuple[int, list[str]]:
    """Return the first confirmed Mode 03 response as ECU source and stored codes."""
    with _engine_session(link) as (session, channel):
        return session.stored(channel)
