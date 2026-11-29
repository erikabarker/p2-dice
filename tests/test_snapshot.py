import json

from test_engine import _CHANNEL, _RELEASE, ScriptedLink, event, packet, script

from p2_dice.snapshot import read_snapshot


def response(obd: str, source: int = 0x12) -> bytes:
    data = bytes((0x48, 0x6B, source)) + bytes.fromhex(obd)
    return packet(event(data + bytes((sum(data) % 256,))))


def snapshot_script(cases: list[tuple[str, bytes]]) -> ScriptedLink:
    lifecycle = script(b"")
    requests = []
    for tag, (raw, events) in enumerate(cases):
        data = bytes.fromhex("68 6a f1 " + raw)
        req = bytes((0x84, _CHANNEL, len(data) + 4, 0, tag, 0)) + data
        requests.append((req, events + packet(event(b"", confirm=True, tag=tag))))
    return ScriptedLink(lifecycle[:-5] + requests + lifecycle[-4:])


def test_multi_ecu_snapshot_reads_advertised_freeze_pids_and_preserves_dtc_packets() -> None:
    link = snapshot_script(
        [
            (
                "03",
                response("43 01 23 00 00 00 00")
                + response("43 00 00 00 00 00 00", 0x13)
                + response("43 01 24 00 00 00 00"),
            ),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 82 07 25 04")),
            ("02 00 00", response("42 00 00 48 00 00 01")),
            ("02 20 00", response("42 20 00 80 00 00 00")),
            ("02 02 00", response("42 02 00 01 23")),
            ("02 05 00", response("42 05 00 5A")),
            ("02 21 00", response("42 21 00 01 02")),
        ]
    )
    snapshot = json.loads(json.dumps(read_snapshot(link)))
    assert snapshot["status"] == "complete"
    assert [r["dtcs"] for r in snapshot["stored"]["responses"]] == [["P0123"], [], ["P0124"]]
    assert [r["source_address"] for r in snapshot["stored"]["responses"]] == [
        "0x12",
        "0x13",
        "0x12",
    ]
    assert snapshot["pending"]["responses"][0]["dtcs"] == []
    readiness = snapshot["readiness"]["responses"][0]
    assert (readiness["mil_on"], readiness["dtc_count"], readiness["monitors"]["evap"]) == (
        True,
        2,
        "incomplete",
    )
    freeze = snapshot["freeze_frame"]["pids"]
    assert freeze["02"]["responses"][0]["trigger_dtc"] == "P0123"
    assert freeze["05"]["responses"][0]["data_hex"] == "5a"
    assert freeze["21"]["responses"][0]["data_hex"] == "01 02"
    assert not link.steps


def test_silent_pending_and_explicit_negative_or_unsupported_are_distinct() -> None:
    link = snapshot_script(
        [
            ("03", response("43 00 00 00 00 00 00")),
            ("07", b""),
            ("01 01", response("7f 01 22")),
            ("02 00 00", response("7f 02 11")),
        ]
    )
    snapshot = json.loads(json.dumps(read_snapshot(link)))
    assert snapshot["status"] == "partial"
    assert snapshot["pending"]["status"] == "no_reply"
    assert snapshot["readiness"]["responses"][0]["response_code"] == "0x22"
    assert snapshot["readiness"]["status"] == "negative_response"
    assert snapshot["freeze_frame"]["pids"]["00"]["status"] == "unsupported"
    assert not link.steps


def test_zero_freeze_trigger_skips_measurement_for_that_ecu() -> None:
    link = snapshot_script(
        [
            ("03", response("43 00 00 00 00 00 00")),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 00 00 00 00")),
            ("02 00 00", response("42 00 00 48 00 00 00")),
            ("02 02 00", response("42 02 00 00 00")),
        ]
    )
    snapshot = json.loads(json.dumps(read_snapshot(link)))
    freeze = snapshot["freeze_frame"]["pids"]
    assert freeze["02"]["responses"][0]["frame_present"] is False
    assert freeze["05"]["status"] == "no_freeze_frame"
    assert not link.steps


def test_wrong_tag_cannot_confirm_valid_ecu_reply_and_teardown_still_runs() -> None:
    steps = list(snapshot_script([("03", b"")]).steps)
    request, _ = steps[-5]
    steps[-5] = (
        request,
        response("43 01 23 00 00 00 00") + packet(event(b"", confirm=True, tag=9)),
    )
    link = ScriptedLink(steps)
    snapshot = json.loads(json.dumps(read_snapshot(link)))
    assert snapshot["status"] == "partial"
    assert snapshot["stored"]["status"] == "read_failed"
    assert snapshot["pending"]["status"] == "not_requested"
    assert link.writes[-4:] == _RELEASE


def test_missing_advertising_ecu_is_recorded_for_partial_freeze_data() -> None:
    bitmap = "42 00 00 08 00 00 00"
    link = snapshot_script(
        [
            ("03", response("43 00 00 00 00 00 00")),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 00 00 00 00")),
            ("02 00 00", response(bitmap) + response(bitmap, 0x14)),
            ("02 05 00", response("42 05 00 70")),
        ]
    )
    snapshot = json.loads(json.dumps(read_snapshot(link)))
    assert snapshot["status"] == "partial"
    assert snapshot["freeze_frame"]["pids"]["05"]["missing_sources"] == ["0x14"]


def test_readiness_count_detects_unreceived_stored_code_packet() -> None:
    link = snapshot_script(
        [
            ("03", response("43 01 23 00 00 00 00")),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 82 07 25 04")),
            ("02 00 00", response("42 00 00 00 00 00 00")),
        ]
    )
    snapshot = read_snapshot(link)
    assert snapshot["status"] == "partial"
    assert snapshot["stored_count_mismatches"] == {"0x12": {"reported": 2, "observed": 1}}


def test_response_pending_followed_by_final_reply_keeps_both_frames_and_final_outcome() -> None:
    link = snapshot_script(
        [
            ("03", response("7f 03 78") + response("43 01 23 00 00 00 00")),
            ("07", response("47 00 00 00 00 00 00")),
            ("01 01", response("41 01 81 00 00 00")),
            ("02 00 00", response("42 00 00 00 00 00 00")),
        ]
    )
    result = json.loads(json.dumps(read_snapshot(link)))
    assert result["status"] == "complete"
    assert result["stored"]["status"] == "replied"
    assert [r["status"] for r in result["stored"]["responses"]] == ["response_pending", "replied"]


def test_unresolved_response_pending_preserves_received_frames_and_stops() -> None:
    link = snapshot_script([("03", response("7f 03 78"))])
    result = json.loads(json.dumps(read_snapshot(link)))
    assert result["status"] == "partial"
    assert result["stored"]["status"] == "response_pending"
    assert result["pending"]["status"] == "not_requested"
    assert not link.steps


def test_protocol_close_failure_preserves_collected_data_and_original_error() -> None:
    for pending in (False, True):
        stored = response("43 01 23 00 00 00 00")
        cases = [
            ("03", stored),
            ("07", response("7f 07 78") if pending else response("47 00 00 00 00 00 00")),
        ]
        if not pending:
            cases += [
                ("01 01", response("41 01 81 00 00 00")),
                ("02 00 00", response("42 00 00 00 00 00 00")),
            ]
        link = snapshot_script(cases)
        close, _ = link.steps.pop()
        link.steps.append((close, packet(bytes((0x51, 3)))))
        result = json.loads(json.dumps(read_snapshot(link)))
        assert result["status"] == "partial"
        assert result["stored"]["responses"][0]["dtcs"] == ["P0123"]
        assert "0x51 returned status 0x03" in result["cleanup_error"]
        if pending:
            assert "No final response" in result["error"]
        else:
            assert result["error"] == result["cleanup_error"]
        assert not link.steps
