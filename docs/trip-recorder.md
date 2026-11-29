# Read-only OBD trip recorder

In the Mac app, open **Trips** with the car parked. Select an address from a
previous parked read. **Parked signal check** can distinguish the responders
that advertise speed, RPM, load, airflow or fuel rate. Start recording while
parked and check for fresh readings before driving. A passenger can switch
the live chart between speed, engine load and fuel rate, or change display
units. The recorder keeps collecting the same supported signals. After
parking, choose **Stop and save** to add the recording to the private case.

The highway comparison groups observed intervals from 50 to under 75 mph in
5 mph ranges. Both endpoint speeds must fall in the same range, at most five
seconds apart. Each row shows measured time, time-weighted calculated engine
load where available, and US gallons per 100 miles when direct fuel readings
cover those intervals. Large gaps and crossings between ranges are omitted.
Traffic, grade, wind and A/C can all change the comparison. Repeat the same
stretch in the same direction before attributing a difference to a change.

Build with `uv sync --locked`. First validate operation while parked. The recorder
has synthetic offline coverage; road recording and this car's telemetry PID support
have not been demonstrated. Choose one ECU source address established by an earlier
emissions snapshot. The synthetic address below is an example, not an ECU identity.

```sh
mkdir -p "$HOME/Data/p2-dice"
uv run --locked python -m p2_dice.trip_recorder "$HOME/Data/p2-dice/trip.csv" --source 0x12 --samples 60 --interval 1
```

Use a new path in your private local data directory. Files are created with owner-only mode 0600; existing files are preserved.
There is no arbitrary-request argument. The separate native trip link permits only
Mode 01 support bitmaps 00/20/40 and telemetry PIDs 0D/5E/10/0C/04. The selected ECU
must advertise a PID before it is requested. The recorder uses the existing ISO
9141-2 initialization and filter/channel/protocol cleanup. Ctrl-C attempts that
cleanup, flushes retained rows and exits 130. Communication errors stop recording,
retain prior rows and exit 2; they do not trigger automatic reinitialization.

The CSV columns are `timestamp_utc`, `elapsed_s`, `source_address`, `speed_kph`,
`fuel_rate_lph`, `maf_gps`, `rpm`, `load_pct`, `status` and `raw_json`. Times use
UTC plus monotonic elapsed seconds. Each row describes one sequential polling
cycle, not simultaneous readings. `raw_json` preserves each query's completion
elapsed time, status and validated ISO 9141 frames, including other responders;
only the selected address supplies numeric values. Repeated identical replies
are accepted, while conflicting selected-source values stop recording.

`support` marks the initial discovery-only row. Sample status is `ok` only when
both speed and direct fuel rate are present; otherwise it is `partial`. Missing,
unsupported and negatively answered signals stay blank. `error` and `interrupted`
mark terminal gaps. Every completed row is flushed. A cycle can take longer than
the requested interval, so use actual elapsed time and retain gaps in analysis.
The sample count is bounded to 1..10000 and interval to 1..4 seconds to avoid
deliberate sleeps beyond the ISO 9141-2 five-second P3 inactivity limit. The recorder stops on an unresolved pending
response instead of risking association of a delayed reply with a later request.

The [CSS Electronics standard PID table](https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979)
documents speed (0D, km/h), engine fuel rate (5E, L/h), MAF (10, g/s), RPM (0C)
and calculated load (04, percent). Fuel is reported only from direct PID 5E.
MAF, RPM and load remain separate observed signals, never silently converted into
fuel use. If 5E is unsupported, this recorder cannot establish measured MPG.
No proprietary PIDs, coding, resets, code clearing or firmware operations occur.
