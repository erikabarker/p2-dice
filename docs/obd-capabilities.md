# One standard OBD capability check

```sh
mkdir -p "$HOME/Data/p2-dice"
uv run --locked python -m p2_dice.discover "$HOME/Data/p2-dice/capabilities.json"
```

Use one parked ISO 9141-2 check with ignition on and engine off. The command has
o arbitrary-request argument. It requests Mode 01 page 00 once, then page 20
and page 40 only if a responding source advertises the continuation. It uses the
existing `trip_link` whitelist and engine-session initialization/cleanup. This
producer is tested offline with synthetic replies; discovery on a car is unverified.

The output is exclusively created with mode 0600. It records every responding
address anonymously; an address does not establish ECM, TCM or other module identity.
`kind` is `obd-capabilities`, with UTC `time`, overall `status`, `sources` and
`queries`. Each source has `source_address`, `status`, `signals` and `pages`.
The five signal names match trip-recorder columns: speed_kph, fuel_rate_lph,
maf_gps, rpm and load_pct. Their values are `advertised`, `not_advertised` or
`unknown`. Advertisement establishes neither actual telemetry nor fuel accuracy.

Pages 00/20/40 each retain `status`, `raw_frames` and `supported_pids`. Page statuses
are `replied`, `not_advertised`, `not_requested`, `missing`, `negative_response`,
`response_pending`, `invalid` or `read_failed`. Missing or failed bitmaps never
mean unsupported. Completed pending replies retain both frames; an unresolved
pending response stops further requests. Queries retain their PID, aggregate
status, raw frames, expected sources and missing sources. A source that first
responds on a later page retains a missing page 00 and incomplete status.

Overall `complete` means every observed source supplied the needed bitmaps and
cleanup reported no error. It is not a complete vehicle-module inventory. Silence,
missing/negative/invalid replies or failures produce `partial`. Errors and cleanup
failures retain prior results. Exit statuses are 0 complete, 1 partial, 2 output
failure and 130 interrupted. There are no telemetry polls, coding, code clears,
adaptation resets or firmware operations.

## Reading advertised signals

Choose **Sensors** in the native Workbench and select **Read sensors** with the car parked and the dash on. One connection checks the supported-PID pages and requests each supported measurement once across the bus. A reading belongs to the responding OBD address; an address alone does not identify the factory module. The view includes coolant and intake temperatures, short- and long-term bank 1 fuel trims, airflow, throttle position, commanded throttle actuator percentage, control module voltage, accelerator pedal positions D and E, oxygen sensor 2 voltage, oxygen sensor 1 measured equivalence ratio, engine load, fuel rate, speed and RPM when advertised.

Each private `sensors-*.json` stores the sample time, units, status, responder and original reply bytes. The UI distinguishes a missing response from an unadvertised channel and preserves the latest successful observation after an unsuccessful attempt. A more recent trip sample with original confirmed replies appears with its original timestamp. The small set of code-owned numeric conversions follows the [Mode 01 PID reference](https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979).
