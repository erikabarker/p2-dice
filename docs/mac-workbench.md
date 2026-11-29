# XC70 Workbench for Mac

Open the app from Finder. The vehicle plan shows 11 controller locations from the 2004 factory wiring manual. Select a pin to see the controller's function, read capabilities, archived replies and factory location drawing. The colored lines show how controllers share the high- and low-speed networks. Use the manual to find the physical harness. The searchable catalog includes 22 controller references across vehicle configurations.

**Replay archive** displays saved diagnostic activity. **Import trace** accepts a supported [D2 text trace](d2-scan.md) recorded from the case vehicle. Compact single-bus candump logs are accepted directly. A matching request and validated reply can identify CEM hardware or report ME7 faults. Reimporting identical bytes preserves one copy of the original trace.

**Parked signal check** reads the standard OBD signals advertised by each responding source. The program keeps partial replies and unknowns. Confirming the installed Volvo controller inventory still requires manufacturer-specific replies from the vehicle.

**Repairs** lists open work by urgency. Select a task to see the reason and source, mark it done or attach an original receipt photo. Completed repairs retain the time they were marked done and can receive a photo later.

Keep the list in `repairs.json` inside the private case's configured archive. Each entry needs a stable lowercase kebab-case ID, a title, and a priority of `urgent`, `soon` or `can_wait`. The optional `detail` and `source` fields are plain text. Opening or refreshing Repairs picks up changes to pending work. The app preserves the original completed entry and receipt in `repair-history/`.

```json
[{"id":"check-air-filter","title":"Inspect air filter","priority":"can_wait","source":"Service notes"}]
```

**Ask agent** sends a question and selected diagnostic context through the chosen local Codex or Claude command-line client. It requires that client's supported subscription sign-in. A question can consume plan usage. Reading the archive, browsing controller diagrams and importing traces work offline.

## Build for a private case

Install the Xcode command-line tools and run `uv sync --locked` in this checkout. In a private folder, save a file named `workbench-case.json`. A minimal case starts with:

```json
{"archive": "scans"}
```

Optional `snapshots` and `trips` contain ordered lists of files. Optional `wiring`, `manual` and `fills` each name one file. Relative paths resolve from the case folder. Keep the case, its archives and its exported report outside the source checkout.

```sh
uv run --locked python -m p2_dice.case_app /absolute/private/workbench-case.json install '/absolute/private/XC70 Workbench.app'
```

If this Mac already has a prepared Windows DiCE bridge, add
`--parked-bridge /absolute/private/bridge-directory` to the install command.
The installer includes the owner-selected `parked_bridge.py` and
`import_parked_read.py` in the signed app. **Read CEM ID & ECM faults…** runs
one parked attempt after confirmation. The Activity panel shows the outcome
and Scan results shows any module replies the importer could verify.

A bridge that also supports the Mac handoff supplies an owned plain file named
`parked-baseline-v1` containing `1` and a newline. That installation offers
**Read parked baseline…**. After the controller requests, the bridge returns
DiCE to the Mac for an emissions snapshot and supported-signal check.
**Collect previous results** uses the bridge’s recovery command without
starting another read.

Installation compiles a local SwiftUI/AppKit executable, prepares the case and signs the bundle for local use. The app uses the Python environment and case file selected at build time. Keep both at their original paths or rebuild the app for their new locations. The native **Trips** view displays observed distance, signal coverage, trip MPG where measured and full-to-full receipt intervals. The adjacent `dashboard-data.json` feeds the native window. The standalone `electrical-workbench.html` also includes trip and fuel-receipt analysis.

The vehicle illustration was generated for this project. The pin locations use the local factory manual, TP 3971202, PDF pages 215 and 217–220. Each pin links to its own source page when the case contains the indexed manual.

## Components, lights and replacement parts

**Components** searches the factory wiring index by designation or description. Drawing titles and model coverage identify the relevant circuit. For **Lighting**, each catalog position has a monitoring description and a practical service check. Record a visual inspection to build the history for one lamp. **Read dash photo** uses Apple Vision on a selected photo and asks before recording a recognized English bulb warning. It saves the warning category and import time. The source photo stays at its original location. A shared-circuit warning can leave several possible causes. Bulb remaining life and live per-lamp ECU status are unknown.

**Parts** compares dated package prices for selected replacements. The shortlist covers a standard halogen low beam, outer stop/reverse lamps and the standard turbo engine air filter. **Check current prices** reads public retailer product pages using only the catalog product URLs. If a retailer declines a request or publishes no verifiable USD price for the exact item, its earlier price keeps its original date. Shipping, tax and local stock are checked at the store. Each button opens a product page for checkout. Other factory components offer model-and-description searches.

The North American [2004 XC70 owner’s manual](https://manuals.plus/m/8a580807e8463c0bbbc247debd9d31bb5bb44d26c3d461df0335e4e44ea38142.pdf) specifies the lamp technology, power and sockets. The engine filter listings cross-reference Volvo 9454647. Inspect the fitted airbox or lamp, particularly on cars with optional equipment or past modifications. [MANN filter listing](https://www.fcpeuro.com/products/volvo-air-filter-v70-s80-s60-xc70) · [MAHLE filter listing](https://store.voluparts.com/01-07-volvo-xc70-air-filter-oem/)

## Where to find a whole-car readout

The module comparison in **Scan results** puts each module’s dated shop fault counts and the latest parked hardware-ID and fault-read outcomes in one row. Expand a dated count to see the codes, descriptions and source. A missing reply and a check that was never requested have separate labels. Only modules with case evidence appear.

**Historical shop scans by source** lists each shop report by source and
date. Expand a controller to read its reported faults. An explicit empty list
means the shop recorded zero codes. The unlisted group identifies catalog
controllers the report did not cover. These observations stay separate from the
named D2 reply count.

To transcribe a report, save `shop-scan.json` in the private case's configured
archive. Enter the report date, source, and only the modules it actually lists.

```json
{"reports":[{"date":"2000-01-01","source":"Example shop scan","modules":[{"module":"CEM","codes":[{"code":"CEM-1234","description":"Example fault"}]},{"module":"TCM","codes":[]}]}]}
```

**Vehicle plan → Scan results** shows named replies from imported Volvo D2
traces. This version decodes central electronics (CEM) identification and
the supported petrol engine controller (ECM) trouble-code reply. It can also recognize an early-P2 transmission controller (TCM) identification reply. Its part number and faults remain unread. A missing
reply leaves that module's installation and fault status unresolved.

For broader coverage with this DiCE, the free personal VDASH tier includes
basic diagnostics in Windows and requires internet access. For a parked scan,
let VDASH own the adapter and save the service-session printout as a PDF.
**Scan reports… → Import PDF…** keeps an original you can reopen in the Mac
app. A PDF stays a vendor report. Its contents do not populate the D2 map.
Individual-module coverage depends on what the scan actually returns.
[VDASH diagnostic coverage](https://d5t5.com/wiki/vdash/article-vdash-volvo-diagnostic)
and [subscription tiers](https://d5t5.com/article/subscription-types-prices).

## Start with a symptom

Use **Add symptom** in Activity to save what happened before choosing a cause. In Components, ordinary search terms and factory drawing titles narrow the reference list. A search hit identifies a candidate to examine. For an indexed designation, record a measurement, test, repair or part number when there is evidence for that component. Each entry stays in the private case. A component's documented inputs, physical proximity on a drawing and supported Mac read operations are displayed separately.

The next hardware acceptance check is a named, read-only response from a non-emissions controller on the target car with its raw evidence retained, followed by a repeatable readback. Until then, factory references describe applicable equipment and the saved standard OBD addresses retain their anonymous scope.

## Vehicle recognition

With one DiCE already attached at launch or newly connected, the app makes one short read-only check. On ISO 9141-2 it requests the 17-character VIN from a responding ECU. A private case can point `vehicle_identity` to a relative JSON file containing a `vin` field. Workbench compares the five ordered VIN fragments and North American check digit locally and displays the match status. Recognition does not save, print or send a VIN to a service. A 2004 ECU may omit the VIN service. A valid emissions reply can confirm an awake vehicle while its identity remains unknown. With no ECU answer the status describes only the USB connection. A busy diagnostic session or bridge handoff never queues a second attempt. [SAE J1979, April 2002, service 09](https://www.pgmfi.org/files/sae_obdii_j1979_200204.pdf) · [VIN check digit](https://www.govinfo.gov/content/pkg/CFR-2024-title49-vol6/xhtml/CFR-2024-title49-vol6-part565.html).

## Read once on the next DiCE connection

With the Mac awake and the app open, select **Read emissions on connection** while DiCE is disconnected. On a parked XC70, connect DiCE to the diagnostic socket, turn the key to position II with the engine off, and attach USB to the Mac last. A transition from zero to exactly one matching USB device consumes the setting and starts one emissions snapshot. USB presence alone confirms the adapter. The app saves replies by reporting address, or records why the attempt was incomplete. **Read emissions now** retries after correcting a connection or late ignition. Signal-support discovery remains available separately. The latest parked attempt, its time and its scope are visible in Activity.
