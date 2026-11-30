import importlib.util
import subprocess
import sys
import sysconfig
from pathlib import Path
from types import ModuleType

import pytest

from p2_dice.cli import main

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="uses the macOS IOKit SDK")


@pytest.fixture(scope="module")
def native(tmp_path_factory: pytest.TempPathFactory) -> ModuleType:
    source = Path(__file__).with_name("rfc_transport_fixture.c")
    library = tmp_path_factory.mktemp("legacy_usb") / "_rfc_fixture.so"
    subprocess.run(
        [
            "clang",
            "-bundle",
            "-undefined",
            "dynamic_lookup",
            "-I",
            sysconfig.get_path("include"),
            "-framework",
            "IOKit",
            "-framework",
            "CoreFoundation",
            str(source),
            "-o",
            str(library),
        ],
        check=True,
    )
    spec = importlib.util.spec_from_file_location("_rfc_fixture", library)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_writes_fixed_getter_once_and_joins_two_reads(native: ModuleType) -> None:
    assert native.simulate("success") == bytes.fromhex("b5 06 00 24 00 00 02 03 04 72")
    assert native.counts() == (1, 1, 2, 1)


@pytest.mark.parametrize(
    ("scenario", "error", "counts"),
    [
        ("wrong-alt", OSError, (0, 0, 0, 0)),
        ("occupied", OSError, (1, 0, 0, 0)),
        ("changed-alt", OSError, (1, 0, 0, 1)),
        ("wrong-packet-size", OSError, (1, 0, 0, 1)),
        ("duplicate-out", OSError, (1, 0, 0, 1)),
        ("interrupt", OSError, (1, 0, 0, 1)),
        ("write-error", OSError, (1, 1, 0, 1)),
        ("read-error", OSError, (1, 1, 1, 1)),
        ("extra", ValueError, (1, 1, 1, 1)),
        ("deadline", TimeoutError, (1, 1, 1, 1)),
    ],
)
def test_native_failure_stops_and_releases_owned_interface(
    native: ModuleType, scenario: str, error: type[Exception], counts: tuple[int, int, int, int]
) -> None:
    with pytest.raises(error):
        native.simulate(scenario)
    assert native.counts() == counts


def test_native_bounds_empty_reads(native: ModuleType) -> None:
    assert native.simulate("empty") == b""
    assert native.counts() == (1, 1, 16, 1)


def test_matching_returns_only_the_selected_service(native: ModuleType) -> None:
    assert native.select_service("one") == 2
    assert native.release_counts() == (1, 1, 0, 1)


@pytest.mark.parametrize(
    ("scenario", "message", "released"),
    [
        ("none", "No matching", (1, 0, 0, 1)),
        ("two", "Multiple matching", (1, 1, 1, 1)),
        ("changed", "list changed", (1, 1, 0, 1)),
    ],
)
def test_matching_rejects_ambiguous_or_missing_devices_and_releases_references(
    native: ModuleType, scenario: str, message: str, released: tuple[int, int, int, int]
) -> None:
    with pytest.raises(OSError, match=message):
        native.select_service(scenario)
    assert native.release_counts() == released


@pytest.mark.parametrize(
    ("command", "exit_code", "message"),
    [
        ("inventory", 1, "No DiCE USB device found (17aa:d1ce)"),
        ("rfc-version", 2, "No matching DiCE USB device (17aa:d1ce)"),
    ],
)
def test_successful_iokit_lookup_without_an_iterator(
    native: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
    exit_code: int,
    message: str,
) -> None:
    monkeypatch.setitem(sys.modules, "p2_dice._iokit", native)
    assert main([command]) == exit_code
    output = capsys.readouterr()
    assert output.out == ""
    assert message in output.err


_SELECTION = "get open get count descriptor descriptor set close"


@pytest.mark.parametrize(
    ("scenario", "calls"),
    [
        ("unconfigured", f"{_SELECTION} iterator"),
        ("already", "get iterator"),
        ("became-active", "get open get close iterator"),
    ],
)
def test_active_interface_is_discovered_before_one_rfc_request(
    native: ModuleType, scenario: str, calls: str
) -> None:
    assert native.activate_and_exchange(scenario) == bytes.fromhex("b5 06 00 24 00 00 02 03 04 72")
    assert native.device_calls() == calls.split()
    assert native.counts() == (1, 1, 2, 1)


@pytest.mark.parametrize(
    ("scenario", "error", "calls"),
    [
        ("get-error", OSError, "get"),
        ("other", OSError, "get"),
        ("device-busy", OSError, "get open"),
        ("recheck-error", OSError, "get open get close"),
        ("became-other", OSError, "get open get close"),
        ("missing", OSError, "get open get count descriptor descriptor close"),
        ("bad-descriptor", ValueError, "get open get count descriptor close"),
        ("selection-error", OSError, _SELECTION),
        ("close-error", OSError, _SELECTION),
        ("iterator-error", OSError, f"{_SELECTION} iterator"),
        ("no-iterator", OSError, f"{_SELECTION} iterator"),
    ],
)
def test_configuration_failure_releases_device_and_stops_before_any_interface_transfer(
    native: ModuleType, scenario: str, error: type[Exception], calls: str
) -> None:
    with pytest.raises(error):
        native.activate_and_exchange(scenario)
    assert native.device_calls() == calls.split()
    assert native.counts() == (0, 0, 0, 0)


def test_engine_link_keeps_one_claim_and_releases_on_exit(native: ModuleType) -> None:
    with native.test_link("success") as link:
        link.write(bytes.fromhex("b5 02 00 20 00 69"))
        assert link.read(200) == bytes.fromhex("b5 06 00 24")
        assert link.read(200) == bytes.fromhex("00 00 02 03 04 72")
    assert native.counts() == (1, 1, 2, 1)
    assert native.reference_releases() == 1
    with pytest.raises(ValueError, match="closed"):
        link.read(200)


@pytest.mark.parametrize(
    ("scenario", "error", "calls"),
    [
        ("occupied", OSError, (1, 0, 0, 0)),
        ("changed-alt", OSError, (1, 0, 0, 1)),
        ("link-timeout", TimeoutError, (1, 0, 1, 1)),
        ("read-error", OSError, (1, 0, 1, 1)),
        ("link-close-error", OSError, (1, 0, 1, 1)),
    ],
)
def test_engine_link_releases_after_errors(
    native: ModuleType, scenario: str, error: type[Exception], calls: tuple[int, ...]
) -> None:
    with pytest.raises(error), native.test_link(scenario) as link:
        link.read(50)
    assert native.counts() == calls
    assert native.reference_releases() == 1


def test_engine_link_does_not_mask_body_exception(native: ModuleType) -> None:
    with pytest.raises(RuntimeError, match="body"), native.test_link("link-close-error"):
        raise RuntimeError("body")
    assert native.counts() == (1, 0, 0, 1)
    assert native.reference_releases() == 1


def test_engine_link_requires_finite_timeout(native: ModuleType) -> None:
    with native.test_link("success") as link, pytest.raises(ValueError, match="timeout_ms"):
        link.read(0)
    assert native.counts() == (1, 0, 0, 1)


@pytest.mark.parametrize(
    "body",
    [
        bytes.fromhex("84 00 08 00 00 00 68 6a f1 04"),
        bytes.fromhex("84 02 08 00 01 00 68 6a f1 03"),
        bytes.fromhex("34 01 00 80 25 00 00"),
        bytes.fromhex("86 01 55"),
        b"\x00\x01",
    ],
)
def test_engine_link_rejects_requests_outside_fixed_read(native: ModuleType, body: bytes) -> None:
    header = bytes((0xB5, len(body) + 1, 0))
    frame = header + bytes([(0x69 + sum(header)) % 256]) + body + bytes([(0x69 + sum(body)) % 256])
    with native.test_link("success") as link, pytest.raises(ValueError, match="stored-code"):
        link.write(frame)
    assert native.counts() == (1, 0, 0, 1)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (
            "unconfigured",
            "get open get count descriptor descriptor set retain iterator restore close release",
        ),
        ("already", "get iterator"),
        ("became-active", "get open get close iterator"),
    ],
)
def test_engine_link_restores_only_its_configuration(
    native: ModuleType, scenario: str, expected: str
) -> None:
    assert native.test_restore(scenario) == expected.split()


def test_engine_link_restores_after_failed_interface_discovery(native: ModuleType) -> None:
    with pytest.raises(OSError, match="Enumerating"):
        native.test_restore("iterator-error")
    assert native.device_calls()[-3:] == ["restore", "close", "release"]


def test_engine_link_accepts_stored_code_transaction(native: ModuleType) -> None:
    bodies = [
        "00",
        "50",
        "30 00",
        "34 12 00 a0 28 00 00",
        "34 12 04 01 00 00 00",
        "34 12 02 01 00 00 00",
        "34 12 01 01 00 00 00",
        "34 12 1a 00 00 00 00",
        "32 12",
        "37 12",
        "3b 12 01" + " 00" * 24,
        "86 12 33",
        "84 12 08 00 00 00 68 6a f1 03",
        "3c 12 78",
        "33 12",
        "31 12",
        "51",
    ]
    with native.test_link("permitted-writes") as link:
        for text in bodies:
            body = bytes.fromhex(text)
            header = bytes((0xB5, len(body) + 1, 0))
            link.write(
                header
                + bytes([(0x69 + sum(header)) % 256])
                + body
                + bytes([(0x69 + sum(body)) % 256])
            )
    assert native.counts() == (1, len(bodies), 0, 1)


def test_engine_link_requires_integer_timeout(native: ModuleType) -> None:
    class Convertible:
        def __index__(self) -> int:
            return 50

    with native.test_link("success") as link, pytest.raises(TypeError, match="integer"):
        link.read(Convertible())
    assert native.counts() == (1, 0, 0, 1)


def obd_frame(query: bytes, tag: int = 0) -> bytes:
    body = (
        bytes((0x84, 0x12, len(query) + 7, 0))
        + tag.to_bytes(2, "little")
        + bytes.fromhex("68 6a f1")
        + query
    )
    header = bytes((0xB5, len(body) + 1, 0))
    return header + bytes([(0x69 + sum(header)) % 256]) + body + bytes([(0x69 + sum(body)) % 256])


@pytest.mark.parametrize(
    ("query", "tag"),
    [(b"\x03", 0), (b"\x07", 1), (b"\x01\x01", 2), (b"\x02\x00\x00", 3), (b"\x02\xfe\x00", 257)],
)
def test_preclear_link_accepts_snapshot_queries(native: ModuleType, query: bytes, tag: int) -> None:
    with native.test_link("permitted-writes", "preclear") as link:
        link.write(obd_frame(query, tag))
    assert native.counts() == (1, 1, 0, 1)


@pytest.mark.parametrize(
    ("operation", "query", "tag"),
    [
        ("preclear", b"\x04", 0),
        ("preclear", b"\x03\x00", 0),
        ("preclear", b"\x01\x02", 0),
        ("preclear", b"\x02\xff\x00", 0),
        ("preclear", b"\x02\x00\x01", 0),
        ("preclear", b"\x02\x00\x00", 258),
        ("stored", b"\x04", 0),
        ("stored", b"\x07", 0),
        ("clear", b"\x04", 1),
        ("clear", b"\x04\x00", 0),
        ("clear", b"\x03", 0),
    ],
)
def test_transport_rejects_wrong_operation_or_shape(
    native: ModuleType, operation: str, query: bytes, tag: int
) -> None:
    with (
        native.test_link("permitted-writes", operation) as link,
        pytest.raises(ValueError, match="Unexpected"),
    ):
        link.write(obd_frame(query, tag))
    assert native.counts() == (1, 0, 0, 1)


@pytest.mark.parametrize("scenario", ["permitted-writes", "write-error"])
def test_clear_is_attempted_once_even_after_write_failure(
    native: ModuleType, scenario: str
) -> None:
    with native.test_link(scenario, "clear") as link:
        frame = obd_frame(b"\x04")
        if scenario == "write-error":
            with pytest.raises(OSError, match="OUT transfer"):
                link.write(frame)
        else:
            link.write(frame)
        with pytest.raises(ValueError, match="emissions clear"):
            link.write(frame)
    assert native.counts() == (1, 1, 0, 1)


def test_trip_transport_accepts_only_the_fixed_standard_pid_set(native: ModuleType) -> None:
    allowed = {
        0x00,
        0x20,
        0x40,
        0x03,
        0x04,
        0x05,
        0x06,
        0x07,
        0x0C,
        0x0D,
        0x0F,
        0x10,
        0x11,
        0x13,
        0x15,
        0x34,
        0x42,
        0x49,
        0x4A,
        0x4C,
        0x5E,
    }
    with native.test_link("permitted-writes", "trip") as link:
        for pid in range(256):
            frame = obd_frame(bytes((1, pid)), 0xFFFF)
            if pid in allowed:
                link.write(frame)
            else:
                with pytest.raises(ValueError, match="trip recording"):
                    link.write(frame)
        for query in (b"\x04", b"\x08", b"\x03", b"\x22\x00", b"\x01\x0d\x00"):
            with pytest.raises(ValueError, match="trip recording"):
                link.write(obd_frame(query))
    assert native.counts() == (1, len(allowed), 0, 1)
