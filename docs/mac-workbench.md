# Mac vehicle workbench

The Finder app uses the local project's Python environment. Build it once after `uv sync --locked`. The checkout and environment must stay at the same paths. Opening the archive and importing a trace both work away from the vehicle.

Create a private folder and save a JSON file named `workbench-case.json` there. Set `archive` to an absolute path for the case's raw capture directory. Optional `snapshots` and `trips` are arrays of absolute file paths. Optional `wiring`, `manual` and `fills` are individual paths. The adjacent `electrical-workbench.html` is generated on each use.

```sh
uv run --locked python -m p2_dice.case_app /absolute/private/workbench-case.json install '/absolute/private/XC70 Workbench.app'
```

- **Open vehicle workbench** rebuilds the dashboard from the case archive. It displays controller hardware identity, fault-code replies and the model reference separately. Controller pages distinguish available Mac operations, factory features, maintenance checks and proposed experiments.
- **Import Volvo trace from this car** accepts a supported [D2 text trace](d2-scan.md) from the selected car. The case stores the original bytes by digest. Reimporting identical bytes adds no duplicate. A CEM identification or ME7 fault-code result requires a matching request and validated response. An unanswered request can also be reviewed. Trace ownership is supplied by the operator.
- **Check OBD signals while parked** requires a connected DiCE and an explicit confirmation. The probe asks responding sources which standard signals they advertise and saves the responses, including partial checks. Standard OBD source addresses are kept separate from named Volvo identities. This operation does not enumerate body or transmission modules by name.

To build a standalone report directly, supply `--d2-scan EXCERPT` (repeatable) or `--discovery REPORT.json` to `p2-dice module-console`. The manufacturer-specific live network connection still needs verification on a target car. A controller's presence, an advertised diagnostic variable and a successful measurement are separate observations.
