import hashlib
from pathlib import Path

import pytest

from p2_dice.cem import import_cem_identification

REQUEST = "CAN_HS ---> ID=000ffffe data=cb 50 b9 f0 00 00 00 00"
START = "CAN_HS <--- ID=01000003 data=8f 50 f9 f0 00 01 23 45"
MIDDLE = "CAN_HS <--- ID=01000003 data=09 67 00 00 00 00 00 00"
END = "CAN_HS <--- ID=01000003 data=4c 00 00 00 00 00 00 00"


def test_imports_part_number_from_correlated_trace_and_hashes_the_original_bytes(
    tmp_path: Path,
) -> None:
    traffic = "CAN_HS <--- ID=00001234 data=09 88 00 00 00 00 00 00"
    raw = "\r\n".join([REQUEST, START, traffic, MIDDLE, END, ""]).encode()
    path = tmp_path / "cem.log"
    path.write_bytes(raw)
    assert import_cem_identification(path) == {
        "module": "CEM",
        "protocol": "volvo_d2",
        "status": "identified",
        "evidence": "imported_trace",
        "trace_sha256": hashlib.sha256(raw).hexdigest(),
        "response_can_id": "0x01000003",
        "identification": {"hardware_part_number": "1234567"},
        "dtcs": None,
    }


@pytest.mark.parametrize(
    "lines",
    [
        [START, MIDDLE, END],
        [REQUEST, END],
        [REQUEST, START, END],
        [REQUEST, START.replace("f0 00", "f0 12"), MIDDLE, END],
        [REQUEST, START, MIDDLE],
        [REQUEST, START, REQUEST, MIDDLE, END],
        [REQUEST, START, MIDDLE, END, END],
        [REQUEST, START.replace("f9 f0", "f9 f1"), MIDDLE, END],
        [REQUEST, START, MIDDLE.replace("09 67", "09 fa"), END],
        [REQUEST, START.replace("01000003", "00400003"), MIDDLE, END],
        [REQUEST.replace("b9 f0", "b9 f7"), START, MIDDLE, END],
        [REQUEST, START, MIDDLE, END.replace("<---", "--->")],
        ["just a stamped dashboard result"],
    ],
)
def test_rejects_unmatched_incomplete_or_ambiguous_trace(tmp_path: Path, lines: list[str]) -> None:
    path = tmp_path / "input"
    path.write_text("\n".join(lines))
    with pytest.raises(ValueError, match=r"Invalid|Unexpected|Incomplete|Expected"):
        import_cem_identification(path)


def test_bounds_excerpt_size(tmp_path: Path) -> None:
    path = tmp_path / "long"
    path.write_bytes(b" " * 65537)
    with pytest.raises(ValueError, match="64 KiB"):
        import_cem_identification(path)
