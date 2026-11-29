from p2_dice.component_details import component_details
from p2_dice.modules import MODULES
from p2_dice.wiring import DIGEST, Label, index_pages


def part(code: str, pages: list[int], legend: str = "") -> dict:
    return {
        "designation": code,
        "description": "",
        "descriptions": [{"text": legend, "pages": [40]}] if legend else [],
        "schematic_pages": pages,
        "location_pages": [],
    }


def index(*parts: dict) -> dict:
    titles = {
        47: "Data communication V70/XC70",
        48: "Data communication XC90",
        121: "Automatic transmission, AW55-50SN/AW50AWD",
        125: "Brake Control Module (BCM)",
        139: "Electronic Climate Control (ECC)",
    }
    return {
        "source": {"sha256": DIGEST},
        "components": list(parts),
        "page_catalog": [
            {"page": p, "title": title, "kind": "schematic"} for p, title in titles.items()
        ],
    }


def test_only_exact_legend_identity_inherits_app_operations() -> None:
    wiring = index(
        part("4/46", [47], "Engine Control Module (ECM)"),
        part("54/99", [47, 48]),
        part("7/999", [48]),
    )
    captures = [{"module": "ECM", "dtcs": ["example"]}]
    details = component_details(wiring, [dict(m) for m in MODULES], captures)
    assert details["4/46"]["operations"]
    connector = details["54/99"]
    assert connector["controllers"] == ["ECM shares drawing(s): PDF pp. 47"]
    assert connector["operations"] == []
    assert connector["readings"] == []
    assert details["7/999"]["systems"] == []
    assert all(d["condition"] == "Unknown" and d["observations"] == [] for d in details.values())


def test_traced_input_and_sheet_only_relationships_remain_distinct() -> None:
    wiring = index(
        part("4/16", [125], "Brake Control Module (BCM)"),
        part("4/56", [125], "Central Electronic Module CEM"),
        part("7/56", [125]),
        part("7/998", [125]),
    )
    rows = component_details(wiring, [dict(m) for m in MODULES], [])
    assert rows["7/56"]["controllers"] == [
        "BCM: traced circuit on PDF p. 125",
        "CEM shares drawing(s): PDF pp. 125",
    ]
    assert rows["7/56"]["readings"] == ["Left rear wheel-speed signal."]
    assert rows["7/998"]["readings"] == []
    assert rows["7/998"]["operations"] == []


def test_handed_legend_is_ambiguous_even_if_catalog_only_contains_one_candidate() -> None:
    rows = component_details(
        index(part("3/126", [47], "Driver/Passenger Door Module (DDM/PDM)"), part("54/1", [47])),
        [{"code": "DDM"}],
        [],
    )
    assert rows["3/126"]["readings"] == []
    assert rows["3/126"]["operations"] == []
    assert rows["54/1"]["controllers"] == ["DDM/PDM shares drawing(s): PDF pp. 47"]


def test_no_factory_claims_from_absent_or_different_reference() -> None:
    other = index(part("7/56", [125]))
    other["source"]["sha256"] = "different"
    assert component_details(other, [], []) == {}
    assert component_details(None, [], []) == {}


def test_xc90_only_description_does_not_identify_an_xc70_transmission_sensor() -> None:
    sensor = part("7/62", [121])
    sensor.update(
        description="Output speed sensor, XC90",
        descriptions=[{"text": "Output speed sensor, XC90", "pages": [168]}],
    )
    rows = component_details(
        index(part("4/28", [121], "Transmission Control Module (TCM)"), sensor), [], []
    )
    assert rows["7/62"]["functions"] == ["Transmission speed-sensor circuit SP1 feeds the TCM."]


def test_generated_index_retains_leading_acronyms_and_excludes_the_xc90_legend() -> None:
    pages: list[list[Label]] = [[] for _ in range(125)]
    pages[39] = [
        Label(10, 500, "ECM 4/46 Engine control module", True),
        Label(10, 480, "BCM 4/16 Control module for ABS", True),
    ]
    pages[41] = [Label(10, 500, "TEST 4/46 Other vehicle controller", True)]
    pages[124] = [
        Label(10, 810, "Brake control system", True),
        Label(10, 500, "4/16", False),
        Label(30, 500, "7/56", False),
    ]
    wiring = {"source": {"sha256": DIGEST}, **index_pages(pages)}
    rows = component_details(wiring, [dict(m) for m in MODULES], [])
    assert rows["4/46"]["controllers"] == ["Factory controller legend, PDF p. 40: ECM"]
    assert rows["4/46"]["operations"]
    assert rows["4/16"]["controllers"] == ["Factory controller legend, PDF p. 40: BCM"]
    assert rows["7/56"]["controllers"] == ["BCM: traced circuit on PDF p. 125"]
