from pathlib import Path

import pytest

from p2_dice.wiring import Label, build_index, factory_text, index_pages


def test_named_component_keeps_circuit_location_and_variants_separate() -> None:
    pages: list[list[Label]] = [[] for _ in range(264)]
    pages[39] = [Label(1, 700, "XYZ 4/128 Example module", True)]
    pages[46] = [
        Label(1, 816, "Control modules", True),
        Label(1, 799, "Example circuit V70/XC70", True),
        Label(5, 120, "4/128A:7", False),
        Label(6, 121, "4/128", False),
    ]
    pages[203] = [Label(5, 800, "Component illustrations", True), Label(6, 100, "4/128", False)]
    pages[263] = [
        Label(5, 816, "List of components", True),
        Label(1, 400, "4/128 Example unit, XC90", True),
    ]
    result = index_pages(pages)
    (component,) = result["components"]
    assert component["pages"] == [40, 47, 204, 264]
    assert component["location_pages"] == [204]
    assert component["schematic_pages"] == [47]
    assert component["description_pages"] == [40, 264]
    assert component["descriptions"] == [
        {"text": "Example unit, XC90", "pages": [264]},
        {"text": "Example module", "pages": [40]},
    ]
    assert "XC70" in result["page_catalog"][46]["title"]


def test_converter_decodes_font_glyphs_and_refuses_other_editions(tmp_path: Path) -> None:
    assert factory_text("/G55/G51/G3/G20") == "TP 1"
    pdf = tmp_path / "other.pdf"
    pdf.write_bytes(b"synthetic alternate edition")
    with pytest.raises(ValueError, match="differs"):
        build_index(pdf)


def test_connector_table_preserves_two_independent_terminal_descriptions() -> None:
    pages: list[list[Label]] = [[] for _ in range(150)]
    pages[149] = [
        Label(10, 500, "5 7/182:1 Example sensor GN 4/123A:3 Example controller W-BN", True)
    ]
    rows = index_pages(pages)["components"]
    assert [(c["designation"], c["description"], c["description_pages"]) for c in rows] == [
        ("4/123", "Example controller", [150]),
        ("7/182", "Example sensor", [150]),
    ]


def test_tables_and_joined_drawing_labels_preserve_real_identifiers() -> None:
    pages: list[list[Label]] = [[] for _ in range(264)]
    pages[15] = [Label(2, 815, "Fuses", True), Label(4, 550, "22 6/25 Example motor 2/35 25", True)]
    pages[30] = [Label(2, 770, "31/1", True)]
    pages[50] = [Label(3, 700, "11B/511B/8", False)]
    pages[148] = [Label(2, 770, "54/3LA", True)]
    pages[154] = [Label(3, 580, "2 54/3LD:1 Connector Y 9/30 Example heater Y", True)]
    pages[263] = [
        Label(3, 816, "List of components", True),
        Label(3, 550, "2/31 15-feed example", True),
    ]
    rows = {r["designation"]: r for r in index_pages(pages)["components"]}
    assert rows["31/1"]["pages"] == [31]
    assert rows["54/3LA"]["pages"] == [149]
    assert rows["11B/5"]["schematic_pages"] == rows["11B/8"]["schematic_pages"] == [51]
    assert "11B/511" not in rows
    assert rows["54/3LD"]["description"] == "Connector"
    assert rows["9/30"]["description"] == "Example heater"
    assert rows["6/25"]["description"] == "Example motor"
    assert rows["2/31"]["description"] == "15-feed example"


def test_fuse_amperage_is_a_reference_without_a_factory_name() -> None:
    pages: list[list[Label]] = [[] for _ in range(16)]
    pages[15] = [Label(2, 815, "Fuses", True), Label(4, 550, "2/61 60", True)]
    (component,) = index_pages(pages)["components"]
    assert component["pages"] == [16]
    assert component["descriptions"] == []
