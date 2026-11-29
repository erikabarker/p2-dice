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
