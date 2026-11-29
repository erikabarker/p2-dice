# XC70 Workbench for Mac

Open the app from Finder. The vehicle plan shows 11 controller locations from the 2004 factory wiring manual. Select a pin to see the controller's function, read capabilities, archived replies and factory location drawing. The colored lines show how controllers share the high- and low-speed networks. Use the manual to find the physical harness. The searchable catalog includes 22 controller references across vehicle configurations.

**Replay archive** displays saved diagnostic activity. **Import trace** accepts a supported [D2 text trace](d2-scan.md) recorded from the case vehicle. A matching request and validated reply can identify CEM hardware or report ME7 faults. Reimporting identical bytes preserves one copy of the original trace.

**Parked signal check** reads the standard OBD signals advertised by each responding source. The program keeps partial replies and unknowns. Confirming the installed Volvo controller inventory still requires manufacturer-specific replies from the vehicle.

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

Installation compiles a local SwiftUI/AppKit executable, prepares the case and signs the bundle for local use. The app uses the Python environment and case file selected at build time. Keep both at their original paths or rebuild the app for their new locations. The native **Trips** view displays observed distance, signal coverage, trip MPG where measured and full-to-full receipt intervals. The adjacent `dashboard-data.json` feeds the native window. The standalone `electrical-workbench.html` also includes trip and fuel-receipt analysis.

The vehicle illustration was generated for this project. The pin locations use the local factory manual, TP 3971202, PDF pages 215 and 217–220. Each pin links to its own source page when the case contains the indexed manual.
