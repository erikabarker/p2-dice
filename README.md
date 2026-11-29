# p2-dice

A macOS diagnostic workbench for the 2004 Volvo XC70 on the P2 platform. Browse electrical drawings, inspect controller functions, import supported Volvo D2 diagnostic exchanges, and compare recorded emissions snapshots. The native DiCE connection supports ISO 9141-2 emissions reads and a separate explicit emissions clear.

## Open the electrical workbench

Open the native SwiftUI app from Finder to explore the vehicle plan, inspect a controller and replay saved activity. The app can import Volvo traces or check standard OBD signals through a parked DiCE. Named Volvo replies, anonymous emissions sources and the factory catalog each have their own evidence. [Set up the Mac app](docs/mac-workbench.md)

Generate a local HTML file, then open it in a browser. Arguments are optional after the output path. Supply snapshots in chronological order for the readiness comparison. The output must be a new file and includes private diagnostic data and local links when supplied.

```sh
uv run --locked p2-dice module-console case.html --wiring wiring-index.json --manual manual.pdf --snapshot before.json --snapshot after.json
open case.html
```

The workbench opens on the factory vehicle network. Select a controller to inspect its readings, functions and captured replies. **Trip efficiency** compares recorded driving and fuel receipts. Supply one `--trip drive.csv` for each trip. Use `--fills receipts.csv` for an independent full-to-full mileage calculation. Receipt columns are `odometer_mi,us_gallons,fill`. Enter all purchases in increasing odometer order. Use `full` for a full tank, `partial` for a partial fill, and `restart` for the first full tank after missing receipts. Opening and trailing partial intervals stay out of the result.

**Repair findings** follows a reported P0456 across stored codes, pending codes and EVAP readiness at the same reporting address.

The controller catalog describes factory-documented inputs and functions. Select a controller to see its qualifications and matched V70/XC70 wiring references. Drawing sheets link back to the indexed components. Only the verified local PDF can be embedded. Component designations also cover other models in the shared manual and do not establish installation on an individual car.

To add a recorded diagnostic exchange, supply `--cem-trace PATH` or `--ecm-trace PATH`. The parsers correlate the request and reply before reporting a CEM hardware part number or manufacturer-specific ECM fault codes. They can also run independently with `import-cem-identification` and `import-ecm-dtcs`. Trace ownership must be established separately. These import operations do not connect to the car. [CEM capture format](docs/cem-identification.md) · [ECM capture format](docs/ecm-dtc-traces.md)

## Inspect an adapter

On macOS, install the Xcode Command Line Tools and [uv](https://docs.astral.sh/uv/). The compiler builds the small IOKit extension when uv installs the package. Connect the adapter to the Mac. If a virtual machine has captured it, release the adapter to macOS first.

```sh
brew install uv
uv sync --locked
uv run --locked p2-dice inventory
```

Run the last two commands from this checkout. The inventory looks for USB vendor ID `17aa` and product ID `d1ce` and lists each matching device's configurations, interfaces, alternate settings and endpoints. Endpoint direction is relative to the host. An IN endpoint carries data from the adapter to the Mac. The command reads the configuration descriptors macOS cached during USB enumeration. See [Apple’s USB device interface reference](https://developer.apple.com/documentation/iokit/iousbdeviceinterface942/2977148-getconfigurationdescriptorptr).

The command exits with status 0 on success, 1 when no matching adapter is present, or 2 on an inventory error. A failed read prints its diagnostic to standard error.

## Read the RFC interface version

`uv run --locked p2-dice rfc-version` queries the adapter's RFC protocol version. This operation is experimental. On one powered DiCE adapter, the native macOS command returned RFC version `1.1.24` with the engine and ignition off.

The command selects a single matching adapter and checks its active USB configuration. If the adapter is unconfigured, it opens the device without seizing it, verifies that it advertises configuration 1, selects that configuration once and releases the device. It then opens interface 0 and sends the fixed version request once. It reports a version only after the command identifier, status, length and checksums validate. The RFC version identifies the protocol spoken by the adapter. The native CLI does not yet implement the separate firmware-version query.

## Read stored emissions codes

The experimental command is `uv run --locked p2-dice read-stored-codes`. Connect one powered DiCE over USB to a parked ISO 9141-2 vehicle with the ignition on and engine off. The command asks for stored emissions codes once and reports the first validated reply and its source address. A successful response can contain zero codes. Silence, invalid data and an incomplete transaction produce an error. Additional replies, pending codes, freeze frames and other Volvo modules fall outside this command's coverage.

## Save and clear emissions data

`uv run --locked p2-dice emissions-snapshot` reads stored and pending emissions codes, monitor readiness, and available freeze-frame data. With the car parked, ignition on and engine off, save the JSON output privately before clearing anything. The report identifies missing responses and data the car does not support.

`uv run --locked p2-dice clear-emissions-codes` sends one standard emissions clear. It clears the emissions fault memory and associated freeze-frame data, and the readiness monitors will have to run again. The ECU chooses which entries are erased. A positive reply identifies the responding ECU. Run a fresh emissions snapshot afterward to check the result. If the clear command reports a communication error, read back the codes before deciding what to do next.

## Import a saved engine capture

`uv run --locked p2-dice import-engine-capture PATH` decodes the JSON log written by the separate Windows engine reader, which ran the official J2534 driver. It reads the file offline and opens no device. The command reports the generic stored (mode 03) and pending (mode 07) emission codes. Each reply keeps its source address, host time, adapter timestamp and raw frame. It validates every received frame's ISO 9141-2 header, length and checksum.

Each mode has one status. `replied` with an empty `dtcs` list means the module confirmed no codes. `no_reply`, `write_failed` and `read_failed` mean the read did not establish a code list, and `not_requested` means the reader never sent that mode. A negative response counts as a read failure. Failures outside the code queries, such as a failed open, initialization or cleanup, appear in `session_errors`. The command exits with status 3 and prints no result on malformed or unsupported input. Keep real captures and their decoded output outside this repository.

## Support

| Operation | Evidence |
| --- | --- |
| Identify a USB device advertising `17aa:d1ce` | Observed by macOS on one adapter. These IDs alone cannot establish authenticity. |
| Inventory configurations, interfaces and endpoints | The packaged CLI on Apple silicon read configuration 1, interface 0, alternate setting 0 on one adapter. Bulk endpoints were IN `0x81` and OUT `0x01`, both with a 512-byte maximum packet. |
| Read adapter RFC protocol version | On Apple silicon, the packaged CLI received a valid `1.1.24` reply from one adapter. |
| Decode a saved adapter firmware-version reply | Offline parser tested with synthetic command `0x04` frames. No native firmware reply captured. |
| Read adapter firmware version | The native macOS command is unimplemented. |
| Decode a saved Windows ISO 9141-2 engine-code capture | One real capture decoded offline. Its result matched the separately saved baseline. |
| Read a vehicle ECU natively from macOS | On one P2 vehicle, the CLI completed a live ISO 9141-2 stored-code request, validated the ECU reply and received all four cleanup acknowledgements. |
| Capture emissions data, clear emissions codes and verify by reading again | On one parked P2 vehicle, the Mac retrieved stored and pending codes, readiness and recorded fault conditions. A separate service 04 transaction received a positive reply. A fresh read verified zero stored and pending codes and a change in monitor readiness. |

The USB device release field (`bcdDevice`) is vendor-defined. Reporting that field does not establish the installed DiCE firmware version. The inventory reads USB descriptors without opening a vehicle-network channel.

## Development direction

The target is independent module diagnostics and customization: a complete controller and sensor/output map, live readings, fault clearing, learned adaptations, configuration, service routines, firmware reading/programming and custom calibration or code. These are development targets; implemented and observed support is listed above. Each module and software version needs its own verified operation. Factory software packages and update availability are separate from diagnostic protocol access.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development commands and instructions for reporting hardware observations. The project uses the [GNU General Public License, version 2 only](LICENSE).

### Factory wiring references

For a private local copy of Volvo's 2004 *Wiring Diagram V70/XC70/V70R/XC90*
(TP 3971202), generate its component index with
`uv run --locked --extra wiring python -m p2_dice.wiring MANUAL.pdf`.
The command writes JSON to standard output. Keep the PDF and generated JSON in
private local data. It verifies the archival copy's SHA-256 before applying its
physical page map. The index identifies schematic, location and reference pages
and retains alternative descriptions with their source pages. The manual covers
several models and equipment packages. A component entry does not establish
installation on a particular vehicle.

### Offline trip efficiency

The [native trip recorder](docs/trip-recorder.md) reads the available speed, fuel rate, RPM, airflow and load signals from a selected OBD source. Validate the available signals while parked before collecting a driving baseline.

Run `uv run p2-dice trip-efficiency trip.csv` with a UTF-8 CSV containing
`elapsed_s,speed_kph,fuel_rate_lph` (extra columns are allowed). Supply
numeric elapsed seconds, vehicle speed in km/h and actual fuel rate in
liters/hour. A logger must supply all three. Estimated fuel flow, throttle,
engine load and instantaneous MPG are unsuitable substitutes.

The command integrates linearly between consecutive samples and reports distance
in km, fuel in liters for covered intervals, plus US MPG for a complete recording. Fuel burned
while stationary counts toward combined MPG. Idle time and idle fuel include
intervals with zero speed at both ends. Zero total fuel yields null MPG.
Intervals over five seconds are omitted from all totals and reported as gaps
with skipped seconds. Set `--max-gap-s` to match the logger cadence. Missing speed at either end excludes the interval. Missing direct fuel rate preserves
distance and leaves trip MPG null. Fuel liters cover only intervals with both speed
and fuel endpoints; `fuel_covered_s` gives their duration. Any gap or terminal
error/interruption also leaves trip MPG null. Recorder rows group sequential PID
readings at one elapsed timestamp, so integration approximates synchronized
samples. Mixed source addresses, malformed measurements, non-increasing sample
timestamps and logs with no usable speed interval fail.

In the native workbench, open **Scan reports… → Import PDF…** to archive an original vendor printout. Reopen a dated report in the same panel. Identical PDFs share one copy.
