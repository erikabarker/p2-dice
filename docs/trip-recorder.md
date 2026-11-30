# Read-only OBD trip recorder

In the Mac app, open **Trips** with the car parked. Select an address from a
previous parked read. **Parked signal check** can distinguish the responders
that advertise speed, RPM, load, airflow or fuel rate. Start recording while
parked and check for fresh readings before driving. A passenger can switch
the live chart between speed, engine load and fuel rate, or change display
units. The recorder keeps collecting the same supported signals. After
parking, choose **Stop and save** to add the recording to the private case.

For a mixture check, select **Fuel diagnostics** in Trips before starting.
The app records fuel-system status (both reported systems), coolant temperature,
and the short- and long-term fuel corrections for bank 1. Positive trim means
the controller is adding fuel and negative trim means it is subtracting fuel.
Use the loop status and coolant temperature to distinguish warm closed-loop
operation from warm-up. A trim value alone does not identify a failing part.
**Show saved fuel recordings** opens the private case's `fuel-diagnostics`
directory. Its CSV files keep status labels, °C, signed percentages, raw replies
and elapsed times. A partial sample preserves each missing signal's reason.
The CLI accepts `--fuel-diagnostics` for the same four Mode 01 PIDs (03/05/06/07).
See the [OBD PID reference](https://help.emtronaustralia.com.au/emtune/Newtopic2.html).

Select **Road + fuel** (CLI `--combined`) to record both profiles in a single
trip CSV. This profile also reads advertised intake temperature, throttle
position, oxygen sensor 2 voltage and oxygen sensor 1 equivalence ratio.
Each signal keeps its own request completion time in `raw_json`. Reading more
signals can lengthen the interval between speed readings. Missing values stay
blank and a combined row is partial if any selected field is missing. Find it
with the other road recordings in Trips. The live distance and saved summaries
use the speed request's completion time to test gaps. Measured MPG also requires
direct fuel rate. Fuel coverage counts the time spanned by both signals in each
pair of cycles. MPG uses distance and fuel over those same intervals. Total
observed distance can cover more time when speed and fuel readings are offset.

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
There is no arbitrary-request argument. The trip recorder requests Mode 01 support bitmaps 00/20/40 and the fixed signals
for the selected profile. The selected ECU
must advertise a PID before it is requested. The recorder uses the existing ISO
9141-2 initialization and filter/channel/protocol cleanup. Ctrl-C attempts that
cleanup, flushes retained rows and exits 130.
During a scalar sample, the recorder retains up to two 1–2 byte OBD fragments
for that query in `raw_json`. Only a separate valid reply from the selected
ECU supplies a value. If the adapter confirmed the request and no such reply
arrives, the reading stays blank and the next signal is polled. A third fragment
stops the session. A longer unrecognized OBD header can be tolerated once if
a valid reply follows. Other communication errors stop recording,
retain prior rows and exit 2; they do not trigger automatic reinitialization.

The default road CSV columns are `timestamp_utc`, `elapsed_s`, `source_address`, `speed_kph`,
`fuel_rate_lph`, `maf_gps`, `rpm`, `load_pct`, `status` and `raw_json`. Times use
UTC plus monotonic elapsed seconds. Each row describes one sequential polling
cycle, not simultaneous readings. `raw_json` preserves each query's completion
elapsed time, status and validated ISO 9141 frames, including other responders;
only the selected address supplies numeric values. Repeated identical replies
are accepted, while conflicting selected-source values stop recording.

`support` marks the initial discovery-only row. For the default road profile, sample status is `ok` only when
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

**Parked oxygen-sensor inventory.** “Check supported signals” requests standard Mode 01 PID 13 once when a responder advertises it. The discovery report keeps each address’s bytes and the bank/sensor positions it reported. Other addresses and missing or ambiguous returns remain separately identified. These labels do not identify controller hardware or establish the condition of an oxygen sensor. Drive recording keeps its original polling schedule. [SAE J1979, April 2002, table B10](https://www.pgmfi.org/files/sae_obdii_j1979_200204.pdf#page=106)
