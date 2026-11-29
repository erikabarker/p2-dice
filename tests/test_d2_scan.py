import hashlib
import json
from pathlib import Path

import pytest
from test_cem import END, MIDDLE, REQUEST, START
from test_ecm import PAIR, QUERY

from p2_dice.d2_scan import import_d2_scan

ECM_REQUEST = f"CAN_HS ---> ID=000ffffe data={QUERY}"
ECM_REPLY = f"CAN_HS <--- ID=00800021 data={PAIR}"
UNSUPPORTED = "CAN_HS ---> ID=000ffffe data=cb 51 b9 f0 00 00 00 00"


def scan(tmp_path: Path, *lines: str) -> dict:
    path = tmp_path / "scan"
    path.write_bytes("\r\n".join(lines).encode())
    return json.loads(json.dumps(import_d2_scan(path)))


def test_interleaved_reads_preserve_order_and_share_digest_of_exact_file(tmp_path: Path) -> None:
    unrelated = "CAN_HS <--- ID=01000003 data=cd 50 e6 10 00 11 00 00"
    report = scan(
        tmp_path,
        ECM_REPLY,
        REQUEST,
        START,
        UNSUPPORTED,
        ECM_REQUEST,
        ECM_REPLY,
        MIDDLE,
        END,
        unrelated,
        ECM_REQUEST,
    )
    items = report["transactions"]
    assert report["record_count"] == 10
    assert report["trace_sha256"] == hashlib.sha256((tmp_path / "scan").read_bytes()).hexdigest()
    assert [item["request_record"] for item in items] == [2, 4, 5, 10]
    assert [item["status"] for item in items] == ["replied", "unsupported", "replied", "unanswered"]
    assert [item["reply_records"] for item in items] == [[3, 7, 8], [], [6], []]
    assert items[0]["result"]["identification"] == {"hardware_part_number": "1234567"}
    assert items[2]["result"]["dtcs"] == ["ECM-1234", "ECM-5678"]
    assert (
        items[2]["result"]["trace_sha256"]
        == items[0]["result"]["trace_sha256"]
        == report["trace_sha256"]
    )
    assert all("result" not in items[i] for i in (1, 3))


def test_repeated_request_after_missing_reply_cannot_claim_late_data(tmp_path: Path) -> None:
    report = scan(tmp_path, ECM_REQUEST, ECM_REQUEST, ECM_REPLY)
    first, repeated = report["transactions"]
    assert first["status"] == "unanswered"
    assert repeated["status"] == "ambiguous"
    assert repeated["reply_records"] == [3]
    assert "result" not in repeated


def test_separate_completed_requests_to_same_ecu_are_both_reported(tmp_path: Path) -> None:
    report = scan(tmp_path, ECM_REQUEST, ECM_REPLY, ECM_REQUEST, ECM_REPLY)
    assert [item["status"] for item in report["transactions"]] == ["replied", "replied"]


def test_unknown_request_to_same_target_interrupts_partial_reply(tmp_path: Path) -> None:
    other_request = REQUEST.replace("b9 f0", "b9 f1")
    report = scan(tmp_path, REQUEST, START, other_request, MIDDLE, END)
    first, other = report["transactions"]
    assert first["status"] == "invalid_reply"
    assert first["reply_records"] == [2]
    assert other["status"] == "unsupported"
    assert "result" not in first
    assert "result" not in other


@pytest.mark.parametrize(
    "reply", [ECM_REPLY.replace("ee 11", "7f ae"), ECM_REPLY.replace("12 34", "ff ff")]
)
def test_invalid_or_negative_reply_is_not_a_success(tmp_path: Path, reply: str) -> None:
    item = scan(tmp_path, ECM_REQUEST, reply)["transactions"][0]
    assert item["status"] == "invalid_reply"
    assert item["reply_records"] == [2]
    assert "result" not in item


def test_unsupported_variant_cannot_supply_late_reply_for_supported_read(tmp_path: Path) -> None:
    variant = REQUEST[:-2] + "01"
    batches = scan(tmp_path, variant, REQUEST, START, MIDDLE, END)["transactions"]
    assert [item["status"] for item in batches] == ["unsupported", "ambiguous"]


def test_ambient_frames_never_create_a_request_or_establish_presence(tmp_path: Path) -> None:
    assert scan(tmp_path, ECM_REPLY, START, MIDDLE, END)["transactions"] == []
    assert scan(tmp_path)["record_count"] == 0


def test_malformed_mixed_trace_is_rejected_without_partial_success(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="trace format"):
        scan(tmp_path, ECM_REQUEST, ECM_REPLY, "truncated")


@pytest.mark.parametrize("early", [True, False])
def test_overlapping_fragmented_reads_cannot_borrow_another_selectors_tail(
    tmp_path: Path, early: bool
) -> None:
    other_request = REQUEST.replace("b9 f0", "b9 f1")
    other_start = START.replace("f9 f0", "f9 f1")
    lines = (
        [other_request, other_start, REQUEST, START]
        if early
        else [other_request, REQUEST, START, other_start]
    )
    other, supported = scan(tmp_path, *lines, MIDDLE, END)["transactions"]
    assert other["status"] == "unsupported"
    assert supported["status"] == "ambiguous"
    assert "result" not in supported


def test_completed_unrelated_stream_allows_clean_identification(tmp_path: Path) -> None:
    lines = (REQUEST.replace("b9 f0", "b9 f1"), START.replace("f9 f0", "f9 f1"), MIDDLE, END)
    items = scan(tmp_path, *lines, REQUEST, START, MIDDLE, END)["transactions"]
    assert [item["status"] for item in items] == ["unsupported", "replied"]


@pytest.mark.parametrize(
    ("first", "retry"),
    [
        (ECM_REPLY.replace("ee 11 12", "7f ae 22"), "replied"),
        (ECM_REPLY.replace("ee 11 12", "7f ae 78"), "ambiguous"),
        (ECM_REPLY.replace("12 34", "ff ff"), "replied"),
    ],
)
def test_terminal_response_retires_request_even_if_payload_is_rejected(
    tmp_path: Path, first: str, retry: str
) -> None:
    items = scan(tmp_path, ECM_REQUEST, first, ECM_REQUEST, ECM_REPLY)["transactions"]
    assert [item["status"] for item in items] == ["invalid_reply", retry]


@pytest.mark.parametrize(
    ("other", "query", "negative", "late"),
    [
        (
            REQUEST.replace("b9 f0", "b9 f1"),
            REQUEST,
            START.replace("8f 50 f9 f0 00", "cc 50 7f b9 22"),
            (START, MIDDLE, END),
        ),
        (
            ECM_REQUEST.replace("ae 11", "ae 12"),
            ECM_REQUEST,
            ECM_REPLY.replace("ee 11 12", "7f ae 22"),
            (ECM_REPLY,),
        ),
    ],
)
def test_selectorless_negative_cannot_retire_overlapping_same_service_request(
    tmp_path: Path, other: str, query: str, negative: str, late: tuple[str, ...]
) -> None:
    items = scan(tmp_path, other, query, negative, query, *late)["transactions"]
    assert [item["status"] for item in items] == ["unsupported", "ambiguous", "ambiguous"]
    assert all("result" not in item for item in items)


def test_terminal_negative_after_different_service_allows_positive_retry(tmp_path: Path) -> None:
    other_service = ECM_REQUEST.replace("ae 11", "b9 f0")
    negative = ECM_REPLY.replace("ee 11 12", "7f ae 22")
    items = scan(tmp_path, other_service, ECM_REQUEST, negative, ECM_REQUEST, ECM_REPLY)[
        "transactions"
    ]
    assert [item["status"] for item in items] == ["unsupported", "invalid_reply", "replied"]


def test_final_fragment_dtc_words_can_contain_negative_header_bytes(tmp_path: Path) -> None:
    other = ECM_REQUEST.replace("ae 11", "ae 12")
    start = ECM_REPLY.replace("cf 7a", "8f 7a")
    end = "CAN_HS <--- ID=00800021 data=4c 7a 7f ae 11 00 00 00"
    supported = scan(tmp_path, other, ECM_REQUEST, start, end)["transactions"][1]
    assert supported["status"] == "replied"
    assert supported["result"]["dtcs"] == ["ECM-1234", "ECM-5678", "ECM-7A7F", "ECM-AE11"]


@pytest.mark.parametrize(
    ("second", "error"),
    [
        ("(1.000001) can1 00800021#CF7AEE1112345678", "more than one"),
        ("(0.999999999) can0 00800021#CF7AEE1112345678", "chronological"),
        ("(1.000001) can0 00800021#CF7AEE11", "eight data bytes"),
        ("(1.000001) can0 123#1122_F", "eight data bytes"),
        ("(1.000001) can0 123#0011223344556677_8", "classic CAN"),
        ("(1.000001) can0 800#12", "identifier"),
        ("(1.000001) can0 20000000#00", "identifier"),
        ("(1.000001) can0 00800021##0CF7AEE1112345678", "classic CAN"),
        ("(1.000001) can0 00800021#R8", "classic CAN"),
        ("(1.000001) can0 00800021#CF7AEE1112345678 T", "locally transmitted"),
        ("DROPCOUNT: dropped 1 CAN frame on 'can0' socket", "classic CAN"),
    ],
)
def test_candump_rejects_ambiguous_or_incomplete_evidence(tmp_path: Path, second: str, error: str):
    with pytest.raises(ValueError, match=error):
        scan(tmp_path, "(1.000000) can0 000FFFFE#CB7AAE1100000000", second)


TCM_QUERY = "CAN_HS ---> ID=000ffffe data=cb 6e b9 f0 00 00 00 00"


def tcm_frame(payload: str) -> str:
    return "CAN_HS <--- ID=00800005 data=" + payload


@pytest.mark.parametrize(
    "frames",
    [
        ["cc 6e f9 f0 01 ff ff ff"],
        ["cf 6e f9 f0 01 02 03 04"],
        ["8f 6e f9 f0 01 02 03 04", "49 fe ff ff ff ff ff ff"],
        [
            "8f 6e f9 f0 01 02 03 04",
            *(f"{8 + (i % 8):02x} aa aa aa aa aa aa aa" for i in range(1, 31)),
            "4f 01 02 03 04 05 06 07",
        ],
    ],
)
def test_tcm_identification_proves_a_reply_without_inventing_part_or_faults(
    tmp_path: Path, frames: list[str]
) -> None:
    outcome = scan(tmp_path, TCM_QUERY, *map(tcm_frame, frames))["transactions"][0]
    assert outcome["operation"] == "tcm_identification"
    assert outcome["status"] == "replied"
    assert outcome["reply_records"] == list(range(2, len(frames) + 2))
    result = outcome["result"]
    assert result["module"] == "TCM"
    assert result["status"] == "identification_reply"
    assert result["response_can_id"] == "0x00800005"
    assert result["identification"] is None
    assert result["dtcs"] is None


@pytest.mark.parametrize(
    "frames",
    [
        ["cb 6e f9 f0 00 00 00 00"],
        ["8f 6e f9 f0 01 02 03 04"],
        ["8f 6e f9 f0 01 02 03 04", "0a 01 02 03 04 05 06 07", "49 01 00 00 00 00 00 00"],
        ["8f 6e f9 f0 01 02 03 04", "48 00 00 00 00 00 00 00"],
        [
            "8f 6e f9 f0 01 02 03 04",
            *(f"{8 + (i % 8):02x} aa aa aa aa aa aa aa" for i in range(1, 32)),
            "49 00 00 00 00 00 00 00",
        ],
    ],
)
def test_incomplete_or_malformed_tcm_fragment_fails(tmp_path: Path, frames: list[str]) -> None:
    item = scan(tmp_path, TCM_QUERY, *map(tcm_frame, frames))["transactions"][0]
    assert item["status"] == "invalid_reply"
    assert "result" not in item


def test_tcm_trace_requires_direction_target_and_selector(tmp_path: Path) -> None:
    answer = tcm_frame("cc 6e f9 f0 01 00 00 00")
    other_ecu = answer.replace("00800005", "00800007")
    other_block = answer.replace("6e f9 f0", "6e f9 f1")
    assert scan(tmp_path, answer)["transactions"] == []
    row = scan(tmp_path, TCM_QUERY, other_ecu, other_block)["transactions"][0]
    assert row["status"] == "unanswered"
    with pytest.raises(ValueError, match="locally transmitted"):
        scan(
            tmp_path,
            "(2.000000) hs0 000FFFFE#CB6EB9F000000000",
            "(2.000001) hs0 00800005#CC6EF9F001000000 T",
        )
    with pytest.raises(ValueError, match="eight data bytes"):
        scan(tmp_path, "(2.000000) hs0 00800005#CC6EF9F001")


TCM_FAULT_QUERY = TCM_QUERY.replace("b9 f0", "ae 11")
TCM_FAULT_RESPONSE = tcm_frame("cb 6e ee 11 de ad be ef")
TCM_ID_RESPONSE = tcm_frame("cc 6e f9 f0 01 ff ff ff")
TCM_PENDING = tcm_frame("cc 6e 7f ae 78 00 00 00")
TCM_DECLINED = tcm_frame("cc 6e 7f ae 22 00 00 00")


@pytest.mark.parametrize(
    ("queries", "responses", "status"),
    [
        ([TCM_QUERY, TCM_FAULT_QUERY], [TCM_FAULT_RESPONSE], ["unanswered", "replied"]),
        ([TCM_FAULT_QUERY, TCM_QUERY], [TCM_ID_RESPONSE], ["unanswered", "replied"]),
        (
            [TCM_QUERY, TCM_FAULT_QUERY],
            [TCM_FAULT_RESPONSE, TCM_ID_RESPONSE],
            ["replied", "replied"],
        ),
        ([TCM_FAULT_QUERY], [TCM_PENDING, TCM_FAULT_RESPONSE], ["replied"]),
        ([TCM_FAULT_QUERY], [TCM_PENDING], ["reply_pending"]),
        ([TCM_QUERY, TCM_FAULT_QUERY], [TCM_DECLINED], ["unanswered", "negative_reply"]),
        ([TCM_FAULT_QUERY], [TCM_PENDING, TCM_DECLINED], ["negative_reply"]),
        ([TCM_FAULT_QUERY], [tcm_frame("ca 6e ee 11 00 00 00 00")], ["invalid_reply"]),
        ([TCM_FAULT_QUERY], [TCM_ID_RESPONSE], ["unanswered"]),
        ([TCM_FAULT_QUERY, TCM_FAULT_QUERY], [TCM_FAULT_RESPONSE], ["unanswered", "ambiguous"]),
        (
            [TCM_FAULT_QUERY],
            [tcm_frame("8f 6e ee 11 ab cd 12 78"), tcm_frame("4a 00 55 de ad be ef ff")],
            ["replied"],
        ),
    ],
)
def test_tcm_fault_outcomes_preserve_service_and_never_infer_codes(
    tmp_path: Path, queries: list[str], responses: list[str], status: list[str]
) -> None:
    report = scan(tmp_path, *queries, *responses)
    items = report["transactions"]
    assert [item["status"] for item in items] == status
    for item in items:
        if item["status"] == "replied" and item["operation"] == "tcm_fault_list":
            assert item["result"]["status"] == "fault_reply_unverified"
            assert item["result"]["dtcs"] is None
        if item["status"] == "negative_reply":
            assert item["negative_code"] == 0x22
            assert "result" not in item
    if len(queries) == 1 and status[0] != "unanswered":
        assert items[0]["reply_records"] == list(range(2, 2 + len(responses)))


def test_overlapping_tcm_fragment_streams_cannot_exchange_tails(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        TCM_QUERY,
        TCM_FAULT_QUERY,
        tcm_frame("8f 6e f9 f0 00 00 00 00"),
        tcm_frame("8f 6e ee 11 00 00 00 00"),
        tcm_frame("49 00 00 00 00 00 00 00"),
    )["transactions"]
    assert [row["status"] for row in rows] == ["ambiguous", "ambiguous"]
