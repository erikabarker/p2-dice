"""Documented MY2004 XC70 subsystems, not detected inventory or callable APIs.

Reads include documented inputs and diagnostic data; controls describe subsystem
functions, not available application commands or permission to actuate them.
CHARM is a third-party reproduction of Volvo service text. Equipment, market and
software variants require confirmation before attributing any entry to a car.
"""

from typing import TypedDict


class Module(TypedDict):
    code: str
    name: str
    system: str
    reads: tuple[str, ...]
    controls: tuple[str, ...]
    source: str
    qualification: str


_SERVICE = (
    "https://charm.li/Volvo/2004/"
    "XC70%20L5-2.5L%20Turbo%20VIN%2059%20B5254T2/Repair%20and%20Diagnosis/"
)
_BODY = _SERVICE + "Body%20and%20Frame/Body%20Control%20Systems/Description%20and%20Operation/"
_ENGINE = (
    "https://cdn.volvotechinfo.com/resources/mode06/MY04-05B5254TB5244TB6294TS-S60VXC70XC90.pdf"
)
_TRANSMISSION = (
    _SERVICE
    + "Powertrain%20Management/Transmission%20Control%20Systems/Description%20and%20Operation/"
    "Transmission%20Control%20Module%20%28TCM%29/Design/"
)
_DOORS = (
    _BODY
    + "Driver%20Door%20Module%20%28DDM%29%20%2F%20Passenger%20Door%20Module%20%28PDM%29/Design/"
)

MODULES: tuple[Module, ...] = (
    {
        "code": "ECM",
        "name": "Engine control module",
        "system": "Engine and emissions",
        "reads": (
            "Emissions DTCs and readiness",
            "Air, temperature, oxygen and engine-position sensing",
        ),
        "controls": (
            "Fuel and ignition",
            "Electronic throttle and boost",
            "Valve timing and EVAP purge",
        ),
        "source": _ENGINE,
        "qualification": "Official MY04-05 engine-family document; use B5254T2 applicability, not every engine variant.",
    },
    {
        "code": "TCM",
        "name": "Transmission control module",
        "system": "Automatic transmission",
        "reads": ("Transmission DTCs", "Shaft speeds, fluid temperature and selector state"),
        "controls": ("Gear shifts and hydraulic pressure", "Torque-converter lock-up"),
        "source": _TRANSMISSION,
        "qualification": "Automatic transmission only; gearbox and software variant must be confirmed.",
    },
    {
        "code": "CEM",
        "name": "Central electronic module",
        "system": "Body and network gateway",
        "reads": ("Body DTCs", "Switch inputs and network status"),
        "controls": (
            "High/low-speed CAN gateway",
            "Body electrical coordination and vehicle configuration",
        ),
        "source": _BODY + "Central%20Electronic%20Module%20%28CEM%29/System%20Overview/",
        "qualification": "Central P2 controller; configuration and attached equipment vary by car.",
    },
    {
        "code": "DIM",
        "name": "Driver information module",
        "system": "Instruments and driver messages",
        "reads": (
            "Network speed, engine speed and fuel level",
            "Outside temperature and warning requests",
        ),
        "controls": ("Gauges and warning indications", "Clock, trip display and driver messages"),
        "source": _SERVICE
        + "Instrument%20Panel%2C%20Gauges%20and%20Warning%20Indicators/Instrument%20Cluster%20%2F%20Carrier/Description%20and%20Operation/Function/",
        "qualification": "Display content, units and warning behavior depend on market and equipment.",
    },
    {
        "code": "BCM",
        "name": "Brake control module",
        "system": "ABS and traction control",
        "reads": ("Wheel-speed sensing", "Brake-system diagnostics"),
        "controls": (
            "ABS hydraulic pump and valves",
            "Traction/stability interventions when equipped",
        ),
        "source": _SERVICE
        + "Brakes%20and%20Traction%20Control/Description%20and%20Operation/Brake%20Control%20System/Design/",
        "qualification": "ABS controller; STC/DSTC equipment and intervention functions vary.",
    },
    {
        "code": "SAS",
        "name": "Steering wheel angle sensor module",
        "system": "Stability-control sensing",
        "reads": ("Steering angle",),
        "controls": ("Steering-angle signal to brake control",),
        "source": _SERVICE
        + "Brakes%20and%20Traction%20Control/Description%20and%20Operation/Steering%20Wheel%20Angle%20Sensor%20Control%20Module/Design/",
        "qualification": "DSTC-related equipment; do not infer installation from the model name.",
    },
    {
        "code": "SRS",
        "name": "Supplementary restraint system module",
        "system": "Occupant restraints",
        "reads": ("Collision and seat-belt inputs", "Restraint-system diagnostics"),
        "controls": ("Airbags, curtains and belt pretensioners", "Restraint warning requests"),
        "source": _SERVICE
        + "Restraints%20and%20Safety%20Systems/Air%20Bag%20Systems/Description%20and%20Operation/Supplementary%20Restraint%20System%20%28SRS%29/Design/",
        "qualification": "Describes protective operation, not an actuator-test capability; restraint variants differ.",
    },
    {
        "code": "CCM",
        "name": "Climate control module",
        "system": "Cabin climate",
        "reads": ("Climate DTCs and live/frozen values",),
        "controls": (
            "Climate customer adaptations",
            "Damper self-adjustment and climate component activation",
        ),
        "source": _SERVICE
        + "Heating%20and%20Air%20Conditioning/Description%20and%20Operation/Climate%20Control%20Module%20%28CCM%29/Diagnostic%20Functions/",
        "qualification": "Service-tool functions are documented, not implemented here; ECC/AQS and programmed options vary.",
    },
    {
        "code": "REM",
        "name": "Rear electronic module",
        "system": "Rear body electrical",
        "reads": ("Fuel-level senders", "Rear body inputs and diagnostics"),
        "controls": ("Rear lighting and wiper", "Rear-window heating and locking functions"),
        "source": _BODY + "Rear%20Electronic%20Module%20%28REM%29/Design/",
        "qualification": "Rear equipment and alarm/headlamp options vary; do not infer every output is fitted.",
    },
    {
        "code": "DEM",
        "name": "Differential electronic module",
        "system": "Active-on-demand AWD coupling",
        "reads": ("Coupling temperature/pressure sensing",),
        "controls": ("AWD coupling oil pump and valve",),
        "source": _SERVICE
        + "Transmission%20and%20Drivetrain/Transmission%20Control%20Systems/Relays%20and%20Modules%20-%20Transmission%20and%20Drivetrain/Relays%20and%20Modules%20-%20Differential/Control%20Unit/Service%20and%20Repair/",
        "qualification": "AWD coupling controller; source establishes hardware relationships, not a native diagnostic API.",
    },
    {
        "code": "DDM",
        "name": "Driver door module",
        "system": "Driver door and mirror",
        "reads": ("Door switches and window-position sensing", "Door diagnostics"),
        "controls": ("Door window, lock and mirror functions",),
        "source": _DOORS,
        "qualification": "Driver side depends on LHD/RHD; mirror memory and folding depend on equipment.",
    },
    {
        "code": "PDM",
        "name": "Passenger door module",
        "system": "Passenger door and mirror",
        "reads": ("Door switches and window-position sensing", "Door diagnostics"),
        "controls": ("Door window, lock and mirror functions",),
        "source": _DOORS,
        "qualification": "Passenger side depends on LHD/RHD; mirror memory and folding depend on equipment.",
    },
    {
        "code": "UEM",
        "name": "Upper electronic module",
        "system": "Roof, remote and alarm coordination",
        "reads": ("Remote-control and optional alarm/rain-sensor inputs", "UEM diagnostics"),
        "controls": ("Interior roof lighting", "Alarm and roof-function coordination"),
        "source": _BODY + "Upper%20Electronic%20Module%20%28UEM%29/Design/",
        "qualification": "Alarm sensors, rain sensor and power sunroof are equipment-dependent.",
    },
    {
        "code": "SWM",
        "name": "Steering wheel module",
        "system": "Stalk and steering-wheel controls",
        "reads": ("Stalk and steering-wheel button inputs",),
        "controls": ("Cruise, wiper, lighting and audio requests to other modules",),
        "source": _BODY + "Steering%20Wheel%20Module%20%28SWM%29/System%20Overview/",
        "qualification": "Routes requests; the controlled functions reside in other modules. Buttons/options vary.",
    },
    {
        "code": "PSM",
        "name": "Power seat module",
        "system": "Driver seat",
        "reads": ("Seat DTCs",),
        "controls": ("Power-seat movement", "Seat-position memory"),
        "source": _SERVICE
        + "Body%20and%20Frame/Seats/Description%20and%20Operation/System%20Overview/",
        "qualification": "Power driver's seat only; do not infer a matching networked passenger-seat module.",
    },
    {
        "code": "AUM",
        "name": "Audio module",
        "system": "Audio",
        "reads": ("Audio DTCs",),
        "controls": (
            "Radio and fitted media playback",
            "Audio output and external audio-device coordination",
        ),
        "source": _SERVICE
        + "Accessories%20and%20Optional%20Equipment/Description%20and%20Operation/Audio%20Module%20%28AUM%29/System%20Overview/",
        "qualification": "HU-series audio/media/amplifier configurations vary; verify fitted equipment.",
    },
    {
        "code": "PHM",
        "name": "Phone module",
        "system": "Legacy telephone and telematics",
        "reads": ("Phone-system DTCs",),
        "controls": ("Fitted telephone and Volvo On Call Plus functions",),
        "source": _SERVICE
        + "Accessories%20and%20Optional%20Equipment/Description%20and%20Operation/Phone%20Module%20%28PHM%29/System%20Overview/",
        "qualification": "Optional and market-dependent; historical cellular/service functions may no longer operate.",
    },
    {
        "code": "RTI",
        "name": "Road traffic information module",
        "system": "Navigation",
        "reads": ("GPS/navigation inputs", "Navigation DTCs"),
        "controls": ("Navigation display and route guidance",),
        "source": _BODY + "Road%20Traffic%20Information%20%28RTI%29%20System/System%20Overview/",
        "qualification": "Optional navigation; CD/DVD, map and regional traffic-receiver variants differ.",
    },
    {
        "code": "AEM",
        "name": "Accessory electronic module",
        "system": "Accessory integration",
        "reads": ("Accessory inputs and DTCs",),
        "controls": ("Installed accessory-to-CAN integration",),
        "source": _BODY + "Accessory%20Electronic%20Module%20%28AEM%29/System%20Overview/",
        "qualification": "Optional accessory module; behavior depends on installed accessories and configured software.",
    },
    {
        "code": "GSM",
        "name": "Gear selector module",
        "system": "Automatic transmission selector",
        "reads": (
            "Selector position and winter-mode input",
            "Selector faults reported through TCM",
        ),
        "controls": ("Selector indication and shift-lock coordination",),
        "source": _TRANSMISSION,
        "qualification": "Automatic only; subordinate selector electronics, not assumed a separate diagnostic endpoint.",
    },
    {
        "code": "LSM",
        "name": "Light switch module",
        "system": "Lighting controls",
        "reads": ("Lighting-switch inputs via CEM",),
        "controls": ("Exterior-light requests to CEM",),
        "source": _BODY + "Central%20Electronic%20Module%20%28CEM%29/Design/",
        "qualification": "Serial switch module; not assumed a separately addressable diagnostic controller.",
    },
    {
        "code": "SRM",
        "name": "Sun roof module",
        "system": "Power sunroof",
        "reads": ("Roof-position sensing",),
        "controls": ("Roof opening and tilt", "Pinch protection"),
        "source": _SERVICE
        + "Body%20and%20Frame/Roof%20and%20Associated%20Components/Sunroof%20%2F%20Moonroof/Description%20and%20Operation/Design/",
        "qualification": "Power sunroof only; not assumed a separately addressable diagnostic controller.",
    },
)
