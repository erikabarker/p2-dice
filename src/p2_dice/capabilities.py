"""MY04 XC70 controller references and owner-operated candidates."""

from typing import TypedDict

from p2_dice.modules import MODULES


class Candidate(TypedDict):
    title: str
    detail: str
    source: str


class Capabilities(TypedDict):
    diagnostic_inputs: tuple[str, ...]
    source: str
    app_reads: tuple[str, ...]
    owner_preferences: tuple[Candidate, ...]
    maintenance: tuple[Candidate, ...]
    experiments: tuple[Candidate, ...]
    qualification: str


_OWNER = (
    "https://s3cf792cad773e861.jimcontent.com/download/version/1612695433/module/"
    "15689033522/name/Volvo%2520V70%2520XC70%2520Owner%2527s%2520Manual.pdf"
)
_MODEL = "https://www.volvocars.com/us/media/press-releases/CDEBB93AF7C09AE5/"
_CATALOG = {module["code"]: module for module in MODULES}

_READS = {
    "ECM": (
        "Live generic emissions codes, readiness and freeze-frame queries, subject to ECU support.",
        "Live trip recorder for advertised speed, fuel rate, airflow, RPM and calculated load.",
        "Saved compatible Volvo petrol ECM fault-code exchange import.",
    ),
    "CEM": ("Saved compatible CEM hardware part-number exchange import.",),
    "TCM": (
        "Import compatible transmission identification and fault-list replies. Transmission fault codes are undecoded.",
    ),
}

_PREFERENCES: dict[str, tuple[Candidate, ...]] = {
    "TCM": (
        {
            "title": "Driver-selected Geartronic mode",
            "detail": "Volvo lists a five-speed Geartronic with automatic and manual selection for the US model. Select modes with the gear lever.",
            "source": _MODEL,
        },
    ),
    "CCM": (
        {
            "title": "Climate AUTO and temperature",
            "detail": "On cars with ECC, the driver and passenger select temperatures. AUTO regulates fan, air distribution and cooling. Owner manual, p. 50.",
            "source": _OWNER,
        },
    ),
    "DIM": (
        {
            "title": "Trip computer display",
            "detail": "If fitted, select trip computer readings using the stalk. Owner manual, p. 33.",
            "source": _OWNER,
        },
    ),
    "REM": (
        {
            "title": "Rear wiper when reversing",
            "detail": "With front wipers active, reverse can start intermittent rear wiping. Volvo lists workshop disablement. REM operates the rear wiper; the manual does not identify which controller stores the setting. Owner manual, p. 38.",
            "source": _OWNER,
        },
    ),
    "UEM": (
        {
            "title": "Approach-light duration",
            "detail": "The remote activates approach lighting. Volvo lists workshop-selectable durations of 30, 60 or 90 seconds. UEM receives the remote input; the manual does not identify where the setting is stored. Owner manual, remote control section.",
            "source": _OWNER,
        },
    ),
    "PSM": (
        {
            "title": "Power seat memory",
            "detail": "Store a driving position using the fitted seat memory controls. Owner manual, p. 60.",
            "source": _OWNER,
        },
    ),
    "AUM": (
        {
            "title": "Radio presets",
            "detail": "Store a preferred station using the fitted head unit. Owner manual, radio functions.",
            "source": _OWNER,
        },
    ),
}

_MAINTENANCE: dict[str, tuple[Candidate, ...]] = {
    "DEM": (
        {
            "title": "Check the four AWD tires",
            "detail": "Record tire sizes, specifications and cold pressures against the vehicle placard. Volvo describes matched tires for AWD. Owner manual, pp. 90, 96 and 109.",
            "source": _OWNER,
        },
    ),
}

_EXPERIMENTS: dict[str, tuple[Candidate, ...]] = {
    "ECM": (
        {
            "title": "Compare two highway cruising speeds",
            "detail": "Repeat the same route and direction at two legal speeds suited to traffic. Match load and weather; compare complete-trip US MPG and elapsed time. A slower run can take longer.",
            "source": "https://www.fueleconomy.gov/feg/driveHabits.jsp",
        },
    ),
    "CCM": (
        {
            "title": "Compare two comfortable AUTO settings",
            "detail": "Alternate two comfortable temperatures on similar trips with comparable heat, sun and traffic. Record the setting manually. Compare complete-trip US MPG and cabin comfort; use defogging whenever visibility requires it.",
            "source": "https://fueleconomy.gov/feg/hotweather.shtml",
        },
    ),
}


def controller_capabilities(code: str) -> Capabilities:
    module = _CATALOG[code]
    return {
        "diagnostic_inputs": module["reads"],
        "source": module["source"],
        "qualification": module["qualification"],
        "app_reads": _READS.get(code, ()),
        "owner_preferences": _PREFERENCES.get(code, ()),
        "maintenance": _MAINTENANCE.get(code, ()),
        "experiments": _EXPERIMENTS.get(code, ()),
    }
