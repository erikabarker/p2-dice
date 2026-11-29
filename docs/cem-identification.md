# Importing a CEM hardware identification trace

The importer reads one high-speed CAN exchange for the Central Electronic Module (CEM). Give it a plain-text excerpt containing the tester's hardware part-number request and its three replies. Each line uses the original logger's `CAN_HS ---> ID=hhhhhhhh data=…` or `CAN_HS <--- ID=hhhhhhhh data=…` form, with eight data bytes in hexadecimal. Unrelated receive IDs can appear between those records. Use a separate excerpt for each request. The size limit is 64 KiB.

A successful import reports the part number, the observed reply ID and a SHA-256 digest of the exact file. The digest identifies the input bytes. Establish which vehicle produced the file from your own capture records. This operation reads a hardware identity. DTC coverage is unknown.

## Evidence and variants

On April 28, 2021, vtl published a high-speed CAN trace of a CEM hardware part-number read and identified the result as 8688513. The tester addressed module 50 with the identification service B9 and selector F0. The response used ID 01000003, the F9 positive service, and fragments 8F, 09 and 4C. The four packed decimal part-number bytes cross the first fragment boundary. This importer recognizes that specific exchange. The post establishes the controller part number; the author's vehicle profile alone cannot establish which vehicle produced the trace. [Original CEM exchange, vtl at 20:47](https://www.matthewsvolvosite.com/forums/viewtopic.php?t=85611&start=680)

XeMODeX lists this CEM family for the 2001–2004 XC70 and identifies hardware 8688513 on some 2004 models. A matching model year does not establish an individual vehicle's part number, CAN response identifier, or diagnostic-port routing. The importer makes no vehicle connection. [XeMODeX early P2 CEM coverage](https://xemodex.com/blog/deep-delve-central-electronic-module-cem-for-1999-2004-volvo-p2-platform-volvos/)

The implementation uses observed wire-format facts and independently written GPL-2.0-only code. The tests use synthetic part numbers and frames. No external software, trace file, or manufacturer data catalogue is distributed here.
