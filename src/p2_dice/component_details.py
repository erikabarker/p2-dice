"""Reference relationships from TP 3971202. A shared sheet does not define a wire."""

import re
from collections import defaultdict
from typing import TypedDict

from p2_dice.capabilities import controller_capabilities
from p2_dice.modules import MODULES
from p2_dice.wiring import DIGEST


class ComponentDetail(TypedDict):
    systems: list[str]
    controllers: list[str]
    readings: list[str]
    functions: list[str]
    operations: list[str]
    checks: list[str]
    condition: str
    observations: list[str]


# TP 3971202, physical PDF page 11. These are designation families, not individual identities.
_FAMILIES = {
    "1": "Battery",
    "2": "Relay",
    "3": "Switch",
    "4": "Control module",
    "5": "Combined instrument panel",
    "6": "Electric motor",
    "7": "Sensor",
    "8": "Actuator",
    "9": "Heating element",
    "10": "Light",
    "11": "Fuse",
    "15": "Electrical distribution rail or box",
    "16": "Audio equipment",
    "17": "Service or diagnostic connection",
    "18": "Contact reel",
    "19": "Meter",
    "20": "Ignition component or shunt",
    "26": "Converter",
    "27": "Optics",
    "31": "Ground connection",
    "53": "Junction point",
    "54": "Connector",
}

# These connections were followed on the indicated sheets, independently of page co-occurrence.
_CIRCUITS = {
    "6/28": (
        139,
        "CCM",
        "The cabin blower is driven through fan regulator 4/31.",
        "",
        "During normal climate use, record which fan settings produce airflow.",
    ),
    "4/31": (
        139,
        "CCM",
        "The fan regulator sits between the CCM and blower 6/28.",
        "",
        "Note whether airflow changes when the displayed fan setting changes.",
    ),
    "3/71": (
        121,
        "TCM",
        "Gear-position contacts feed the AW55-50SN/AW50AWD controller.",
        "The selector contact pattern encodes gear position.",
        "Record the selector position and any disagreement with the normal gear display.",
    ),
    "7/61": (
        121,
        "TCM",
        "Transmission speed-sensor circuit SP2 feeds the TCM.",
        "Transmission speed signal SP2.",
        "Keep the gearbox model with any saved speed readings.",
    ),
    "7/62": (
        121,
        "TCM",
        "Transmission speed-sensor circuit SP1 feeds the TCM.",
        "Transmission speed signal SP1.",
        "Keep the gearbox model with any saved speed readings.",
    ),
    "11D/17": (
        124,
        "DEM",
        "This fused supply feeds the differential electronic module.",
        "",
        "Compare the cargo fuse-chart position with this AWD supply drawing.",
    ),
    "7/56": (
        125,
        "BCM",
        "The left rear wheel-speed sensor connects to the brake controller.",
        "Left rear wheel-speed signal.",
        "If a scan records wheel speeds, retain all four "
        "readings from the same moment for comparison.",
    ),
    "7/57": (
        125,
        "BCM",
        "The right rear wheel-speed sensor connects to the brake controller.",
        "Right rear wheel-speed signal.",
        "If a scan records wheel speeds, retain all four "
        "readings from the same moment for comparison.",
    ),
    "6/26": (
        58,
        "CEM",
        "The generator's L circuit runs to the central electronic module.",
        "",
        "Record when the charging warning appears relative to engine start.",
    ),
    "2/87": (
        128,
        "REM",
        "The tailgate unlocking relay is in the rear electronic module.",
        "",
        "Record whether the tailgate and the other doors respond during normal unlocking.",
    ),
}
_KNOWN = {module["code"] for module in MODULES}


def _sheets(wiring: dict) -> dict[int, str]:
    result = {}
    for sheet in wiring.get("page_catalog", []):
        if sheet["kind"] != "schematic" or not sheet["title"]:
            continue
        title = sheet["title"]
        if "XC70" in title:
            scope = "XC70 named; confirm the fitted option"
        elif re.search(r"\b(?:XC90|V70R?)\b", title):
            continue
        else:
            scope = "shared manual; match the model and equipment on the drawing"
        result[sheet["page"]] = f"{title} (PDF p. {sheet['page']}; {scope})"
    return result


def _legend(part: dict) -> list[str]:
    if "xc70_legend_codes" in part:
        return part["xc70_legend_codes"]
    names = {
        token
        for definition in part.get("descriptions", [])
        if 40 in definition["pages"]
        for token in re.findall(r"\b[A-Z]{2,4}\b", definition["text"])
    }
    return sorted(names)


def component_details(
    wiring: dict | None, modules: list[dict], captures: list[dict]
) -> dict[str, ComponentDetail]:
    """Build baseline reference rows. The case archive attaches observations separately."""
    if not wiring or wiring.get("source", {}).get("sha256") != DIGEST:
        return {}
    parts = wiring["components"]
    available = {module["code"]: module for module in modules if module["code"] in _KNOWN}
    sheets = _sheets(wiring)
    legend = {part["designation"]: _legend(part) for part in parts}
    on_sheet: dict[int, set[str]] = defaultdict(set)
    for part in parts:
        for page in part.get("schematic_pages", []):
            if page in sheets and legend[part["designation"]]:
                on_sheet[page].add("/".join(legend[part["designation"]]))

    details = {}
    for part in parts:
        code = part["designation"]
        identities = legend[code]
        pages = sorted(set(part.get("schematic_pages", [])) & sheets.keys())
        row: ComponentDetail = {
            "systems": [sheets[page] for page in pages],
            "controllers": [],
            "readings": [],
            "functions": [],
            "operations": [],
            "checks": [],
            "condition": "Unknown",
            "observations": [],
        }
        if identities:
            row["controllers"].append(
                "Factory controller legend, PDF p. 40: " + "/".join(identities)
            )
        if len(identities) == 1 and identities[0] in available:
            module = available[identities[0]]
            capability = controller_capabilities(identities[0])
            row["readings"].extend(capability["diagnostic_inputs"])
            row["functions"].extend(module.get("controls", ()))
            row["operations"].extend(capability["app_reads"])
            row["checks"].extend(item["detail"] for item in capability["maintenance"])
        elif len(identities) > 1:
            row["checks"].append(
                "Confirm steering side and door-module identity in the vehicle record."
            )
        else:
            family = code.partition("/")[0]
            if re.fullmatch(r"11[A-E]", family):
                family = "11"
            labels = dict.fromkeys(
                entry["text"]
                for entry in part.get("descriptions", [])
                if "XC90" not in entry["text"] or "XC70" in entry["text"]
            )
            for label in labels:
                row["functions"].append("Factory index label: " + label)
            if not labels and family in _FAMILIES and code not in _CIRCUITS:
                row["functions"].append(
                    "Factory designation family (PDF p. 11): " + _FAMILIES[family]
                )
            if family == "11":
                row["checks"].append(
                    "Compare the installed panel's fuse chart with the model-specific supply drawing."
                )
            elif family == "53":
                row["checks"].append(
                    "Use the factory junction listing to identify the branches at this callout."
                )
            elif family == "54":
                row["checks"].append(
                    "Match the printed connector identifier and housing to the connector drawing."
                )
            elif family == "31":
                row["checks"].append(
                    "Locate the named ground and note any visible corrosion or loose attachment."
                )

        circuit = _CIRCUITS.get(code)
        if circuit and circuit[0] in pages:
            page, controller, function, reading, check = circuit
            if controller in on_sheet[page]:
                row["controllers"].append(f"{controller}: traced circuit on PDF p. {page}")
                row["functions"].append(function)
                if reading:
                    row["readings"].append(reading)
                row["checks"].append(check)

        related: dict[str, list[int]] = defaultdict(list)
        for page in pages:
            for controller in on_sheet[page] - {"/".join(identities)}:
                if not circuit or (page, controller) != circuit[:2]:
                    related[controller].append(page)
        for controller, references in sorted(related.items()):
            row["controllers"].append(
                f"{controller} shares drawing(s): PDF pp. " + ", ".join(map(str, references))
            )

        if not row["checks"]:
            locations = part.get("location_pages", [])
            if locations:
                row["checks"].append(
                    f"Match {code} to the vehicle and options on location PDF p. {locations[0]}."
                )
            elif pages:
                row["checks"].append(
                    f"Match {code} and the equipment branch on PDF p. {pages[0]} before attributing a symptom."
                )
            else:
                row["checks"].append(
                    f"Confirm an XC70-specific drawing or equipment record for {code}."
                )
        details[code] = row
    return details
