# Native live trip process

Run once per explicit Start action, passing the selected **observed** anonymous
OBD responder. No address is assumed to be an ECM or TCM.

```sh
uv run --locked python -m p2_dice.case_trip /path/to/case.json --source 0x12
```

Keep stdin open while recording. Send `STOP\n` or close stdin to finish the
current polling cycle and release the filter, channel and adapter. Normal stop
exits 0 and adds no interrupted CSV row. A signal interruption exits 130; a
transport, protocol or cleanup failure exits 2. Nothing starts automatically.
There is a bounded maximum of 10,000 cycles per process.

Each stdout line is one JSON object with `status`, UTC `timestamp_utc` and
numeric `elapsed_s`. Status is `support`, `ok`, `partial`, `error` or
`interrupted`. Available measurements are `speed_kph`, `fuel_rate_lph`, `maf_gps`,
`rpm` and `load_pct`. Missing/unsupported measurements are omitted. Terminal
failures include `message`; human diagnostics also go to stderr. The support row
contains no measurements. A normal stop is indicated by process exit, not a
synthetic sample. Fuel is never estimated from MAF.

The existing fixed Mode 01 transport rereads the selected source's support pages
before sampling. Samples retain only that source's measurements. Each cycle is
sequential, not simultaneous. All received replies and per-query timing stay in
the private CSV, not the live stream. The process exclusively creates a unique
0600 `trip-*.csv.partial` under the case archive, then atomically finalizes it to
`trip-*.csv` only after a clean adapter close. A killed process, power loss or
outer USB close failure leaves the partial capture marked incomplete with no MPG. It holds the same nonblocking archive
lock as case refresh, so competing workbench operations fail without opening a
second device session. Do not run other diagnostic tools concurrently.

Refresh automatically includes these CSVs and deduplicates configured paths.
Short or failed captures remain in the archive and appear as incomplete without
inventing distance or MPG. Corrupt files still report validation errors. Hardware
and road performance require a separately authorized observation; tests use only
synthetic USB replies. Configure recording before driving and leave interaction
to a passenger or a parked stop.
