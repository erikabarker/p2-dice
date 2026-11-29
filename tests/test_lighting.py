from p2_dice.lighting import lighting_catalog


def test_shared_current_monitors_preserve_physical_lamp_distinctions() -> None:
    lamps = {row["code"]: row for row in lighting_catalog()}
    assert lamps["LOW_BEAM_L"]["sensors"] == lamps["LOW_BEAM_R"]["sensors"]
    assert lamps["HIGH_BEAM_L"]["sensors"] == []
    assert lamps["STOP_L"]["sensors"] == lamps["STOP_R"]["sensors"]
    assert lamps["STOP_CENTER"]["sensors"] == []
    assert lamps["TAIL_1_L"]["sensors"] == lamps["TAIL_2_L"]["sensors"]
    assert lamps["TAIL_1_L"]["sensors"] != lamps["TAIL_1_R"]["sensors"]
    assert lamps["PLATE_R"]["sensors"] == []


def test_north_american_fog_layout_and_market_dependent_repeater() -> None:
    lamps = {row["code"]: row for row in lighting_catalog()}
    assert lamps["REAR_FOG_L"]["page"] == 62
    assert "REAR_FOG_R" not in lamps
    assert "EU/OS" in lamps["TURN_SIDE_L"]["monitor_source"]
    assert lamps["TURN_FRONT_R"]["sensors"] == lamps["TURN_REAR_R"]["sensors"]


def test_reference_rows_are_independently_observable_and_initially_unknown() -> None:
    lamps = lighting_catalog()
    assert len({row["code"] for row in lamps}) == len(lamps)
    assert all(row["status"] == "Unknown" and not row["evidence"] for row in lamps)
    assert all(row["service_check"] and row["monitor_source"] for row in lamps)
    lamps[0]["evidence"].append("test observation")
    assert lamps[1]["evidence"] == []
    assert lighting_catalog()[0]["evidence"] == []
