from pathlib import Path

import pytest

from p2_dice.ecm import import_ecm_dtcs

QUERY = "cb 7a ae 11 00 00 00 00"
PAIR = "cf 7a ee 11 12 34 56 78"


@pytest.mark.parametrize(
    "form",
    [
        f"CAN_HS ---> ID=000ffffe data={QUERY}\nCAN_HS <--- ID=00800021 data={PAIR}",
        f"ID = FFFFEx\nData = {QUERY}\nID = 800021x\nData = {PAIR}",
        f"-> E id = 000FFFFE len = 8 data ={QUERY}\n<- E id = 00800021 len = 8 data ={PAIR}",
    ],
)
def test_imports_petrol_ecm_codes_from_supported_trace_notations(tmp_path: Path, form: str) -> None:
    path = tmp_path / "read.log"
    path.write_text(form)
    result = import_ecm_dtcs(path)
    assert result["dtcs"] == ["ECM-1234", "ECM-5678"]
    assert result["evidence"] == "imported_trace"


def test_reassembles_dtc_which_straddles_fragment_boundary(tmp_path: Path) -> None:
    path = tmp_path / "read.log"
    path.write_text(
        "\n".join(
            [
                f"-> E id = 000FFFFE len = 8 data ={QUERY}",
                "<- E id = 00800021 len = 8 data =8f 7a ee 11 11 11 22 22",
                "<- E id = 00800021 len = 8 data =09 33 33 44 44 55 55 66",
                "<- E id = 00800021 len = 8 data =4f 66 77 77 88 88 99 99",
            ]
        )
    )
    assert import_ecm_dtcs(path)["dtcs"] == [f"ECM-{i:04X}" for i in range(0x1111, 0xAAAA, 0x1111)]


@pytest.mark.parametrize(
    "parts",
    [
        [],
        ["8f 7a ee 11 11 22 33 44"],
        ["8f 7a ee 11 11 22 33 44", "0a 11 22 33 44 55 66 77"],
        [PAIR, PAIR],
        [PAIR.replace("ee 11", "ee 31")],
        [PAIR.replace("12 34", "ff ff")],
        ["8f 7a ee 11 11 22 33 44", "49 11 00 00 00 00 00 00"],
    ],
)
def test_incomplete_mismatched_or_ambiguous_ecm_evidence_is_rejected(
    tmp_path: Path, parts: list[str]
) -> None:
    path = tmp_path / "read.log"
    path.write_text(
        "\n".join([f"ID = FFFFEx\nData = {QUERY}"] + [f"ID = 800021x\nData = {p}" for p in parts])
    )
    with pytest.raises(ValueError, match=r"Incomplete|Invalid|Unsupported|Unexpected|Unverified"):
        import_ecm_dtcs(path)
