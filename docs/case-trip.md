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

## Scalar response compatibility

Trip recording accepts the defined one- or two-byte data for its fixed scalar
PIDs (04, 0C, 0D, 10, 5E). It also accepts exactly four data bytes when every byte
after that scalar's defined width is zero. This narrow compatibility tolerance
handles an observed zero-filled response; it is not a claim that arbitrary ISO
9141 replies may be padded. Support bitmaps still require exactly four bytes.
Other lengths, nonzero trailing bytes and conflicting scalar values stop the
recording. Equivalent short and zero-filled replies agree after normalization.
Raw frames remain unchanged; the per-query record notes `zero_fill_bytes`.

[SAE J1979 APR2002, public reproduction](https://www.pgmfi.org/files/sae_obdii_j1979_200204.pdf),
section 4.2.2.1 and table 17, defines PID-dependent ISO 9141 message lengths and
conditional data bytes. It does not establish this compatibility exception.
The [PID units table](https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979)
supplies the scalar widths and scales. These are metric signals; fuel remains
unavailable unless the selected responder supports and returns PID 5E.

A silent or negative optional support page (20 or 40) does not discard confirmed
earlier PIDs. The support row retains the failed query and first unknown PID;
later sample rows mark deeper unverified signals `support_unknown` and never
request them. A failed base page 00, pending response, malformed bitmap or
conflicting replies still aborts. A missing optional page cannot establish that
its deeper PIDs are unsupported.
