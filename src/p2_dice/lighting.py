"""MY2004 XC70 exterior lamp reference. Circuit monitoring cannot predict remaining bulb life.

Pages are one-based PDF pages of Volvo TP 3971202. Equipment and market branches
require confirmation on the vehicle. Each call starts with no vehicle observations.
"""

from typing import TypedDict


class Lamp(TypedDict):
    code: str
    name: str
    region: str
    page: int
    monitoring: str
    monitor_source: str
    service_check: str
    sensors: list[str]
    status: str
    evidence: list[str]


_CEM = (
    "Volvo CEM design and function, https://static.nhtsa.gov/odi/inv/2010/INRD-PE10025-42436P.pdf"
)
_MANUAL = "2004 XC70 North American owner's manual"
_VISUAL = "Individual bulb-out warning coverage is unverified. Check the light visually."


def lighting_catalog() -> list[Lamp]:
    lamps: list[Lamp] = []

    def add(
        code: str,
        name: str,
        region: str,
        page: int,
        monitoring: str,
        source: str,
        check: str,
        *sensors: str,
    ) -> None:
        lamps.append(
            {
                "code": code,
                "name": name,
                "region": region,
                "page": page,
                "monitoring": monitoring,
                "monitor_source": f"Volvo TP 3971202, PDF p. {page}. {source}",
                "service_check": check,
                "sensors": list(sensors),
                "status": "Unknown",
                "evidence": [],
            }
        )

    for side, suffix, indicator_shunt, tail_shunt in (
        ("Left", "L", "20/32", "20/28"),
        ("Right", "R", "20/34", "20/33"),
    ):
        front, rear = f"Front {side.lower()}", f"Rear {side.lower()}"
        add(
            f"LOW_BEAM_{suffix}",
            f"{side} low beam",
            front,
            60,
            "The CEM monitors current on the shared low-beam feed. Low current can generate "
            "a warning in the driver display. Check both lamps to locate the fault.",
            _CEM,
            "With the car parked facing a wall, compare the two low-beam patterns. "
            "Record any flicker and the exact dash message.",
            "CEM low-beam current shunt 20/27",
        )
        add(
            f"HIGH_BEAM_{suffix}",
            f"{side} high beam",
            front,
            60,
            _VISUAL,
            "The normal high-beam relay 2/63 uses a separate feed. " + _CEM,
            "Compare both high beams against a wall. The blue dash indicator confirms selection only.",
        )
        add(
            f"FRONT_POSITION_{suffix}",
            f"{side} front position light",
            front,
            64,
            _VISUAL,
            "The front parking feed bypasses the rear lamp shunts. " + _CEM,
            "With parking lights selected, compare the small position lights in both headlamp housings.",
        )
        add(
            f"FRONT_MARKER_{suffix}",
            f"{side} front corner position light (market dependent)",
            front,
            64,
            _VISUAL,
            "The diagram shows two position-light elements in each front housing.",
            "With parking lights selected, look at the steady outer corner light from the side. "
            "Confirm which position elements are fitted.",
        )
        add(
            f"FRONT_FOG_{suffix}",
            f"{side} front fog light (optional)",
            front,
            62,
            _VISUAL,
            f"{_MANUAL}, p. 35. The front fog relay 2/34 is separate from the rear fog monitor.",
            "If fitted, select low beams and front fogs while parked. Compare both bumper lamps.",
        )
        turn_monitor = (
            "The CEM monitors total turn-signal current on this side. A faster dash arrow "
            "indicates a possible failed bulb somewhere on the same side."
        )
        for prefix, location in (("FRONT", front), ("REAR", rear)):
            add(
                f"TURN_{prefix}_{suffix}",
                f"{location} turn signal",
                location,
                74,
                turn_monitor,
                f"{_MANUAL}, p. 36. " + _CEM,
                "Select this side's turn signal while parked. Compare front and rear flashing "
                "and record the dash arrow cadence.",
                f"CEM indicator current shunt {indicator_shunt}",
            )
        add(
            f"TURN_SIDE_{suffix}",
            f"{side} fender repeater (market dependent)",
            f"{side} fender",
            74,
            "The diagram connects the EU/OS repeater to this side's turn circuit. "
            "Detection of a single small repeater outage is unverified.",
            f"{_MANUAL}, p. 125. The wiring marks the fender branch EU/OS.",
            "If a repeater is fitted, observe it while this side's turn signal flashes.",
            f"CEM indicator current shunt {indicator_shunt}",
        )
        tail_elements = ("10/51", "10/52") if suffix == "L" else ("10/44", "10/45")
        for number, element in enumerate(tail_elements, 1):
            add(
                f"TAIL_{number}_{suffix}",
                f"{side} tail light {number}",
                rear,
                64,
                "The REM monitors the two tail elements together on this side. "
                "A rear position-light warning requires a visual check of both elements.",
                f"Tail-light element {element}. " + _CEM,
                "With parking lights selected, compare both steady red elements on the "
                f"{side.lower()} with the opposite cluster.",
                f"REM rear position-light current shunt {tail_shunt}",
            )
        add(
            f"STOP_{suffix}",
            f"{side} stop light",
            rear,
            63,
            "The REM monitors the shared circuit supplying both outer stop lights. "
            "A circuit fault alone cannot identify which lamp failed.",
            "Relay 2/79 feeds both outer lamps through shunt 20/31.",
            "With the car parked, have a helper hold the brake pedal. Check that this lamp "
            "brightens above tail-light intensity and goes dim when the pedal is released.",
            "REM outer stop-light current shunt 20/31",
        )
        add(
            f"REVERSE_{suffix}",
            f"{side} reverse light",
            rear,
            67,
            _VISUAL,
            "The reversing-light diagram shows the two lamps on a common switched feed.",
            "Use a reflection or a helper standing to the side during a stationary reverse-light "
            "check. Keep the path behind the car clear.",
        )
        add(
            f"PLATE_{suffix}",
            f"{side} license plate light",
            "Tailgate",
            64,
            _VISUAL,
            "Both lamps in assembly 10/3 are fed upstream of the rear position shunts. " + _CEM,
            "With parking lights selected, look for illumination from each lamp above the plate.",
        )
        add(
            f"AUX_{suffix}",
            f"{side} auxiliary driving light (accessory)",
            front,
            73,
            _VISUAL,
            "The accessory diagram shows a pair of lamps supplied by relay 2/64.",
            "If accessory lamps are fitted, compare both beams against a wall while parked.",
        )
        add(
            f"MIRROR_{suffix}",
            f"{side} mirror approach light (if fitted)",
            f"{side} mirror",
            68,
            _VISUAL,
            "The safety-lighting diagram identifies lamps 10/148 and 10/149.",
            "During normal approach lighting, observe the pool of light under each fitted mirror.",
        )
    add(
        "STOP_CENTER",
        "High-mounted stop light",
        "Tailgate",
        63,
        "The center LED assembly has a separate REM output. Coverage by a center-lamp "
        "bulb-out message is unverified.",
        "REM output D:4 feeds 10/19 separately from the outer stop-light shunt.",
        "With the car parked and a helper holding the brake pedal, check the center strip for "
        "unlit sections as well as complete loss.",
    )
    add(
        "REAR_FOG_L",
        "Driver-side rear fog light",
        "Rear left",
        62,
        "The REM monitors the rear fog circuit. The fog indicator on the dash shows selection.",
        f"{_MANUAL}, pp. 29, 35. The North American layout uses one driver-side rear fog lamp.",
        "With the car parked and headlights on, compare the driver-side red lamp with rear fog "
        "off and on. The opposite side has no rear fog function on this layout.",
        "REM rear fog current shunt 20/29",
    )
    return lamps
