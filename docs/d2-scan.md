# Importing a mixed D2 scan

`p2_dice.d2_scan.import_d2_scan(path)` reads one chronological, single-bus CAN trace of up to 64 KiB in compact candump format or any one of the [other supported text formats](ecm-dtc-traces.md). It returns a JSON-serializable report. The SHA-256 identifies the exact input bytes. Vehicle identity, time, equipment and capture conditions come from the operator's records.

Each transmission to the extended diagnostic request identifier starts a transaction. The report keeps request order and counts CAN records from one, regardless of the number of text lines in the recording. A [CEM hardware identification read](cem-identification.md) or [ME7 DTC read](ecm-dtc-traces.md) contributes a module result only when its directed request and complete response pass the same decoder as the single-transaction importer. Reads addressed to different controllers may interleave.

For the early-P2 TCM profile, a matching directed identification request and complete, ordered positive reply establish that the transmission controller answered. This importer preserves the original frame references. Its TCM result leaves the hardware number and fault count unknown. The request selector and reply address come from separate public observations. Compatibility with an individual car needs an actual reply. [Identification request reference](https://www.matthewsvolvosite.com/forums/viewtopic.php?start=710&t=85611) · [Early P2 reply identifier](https://github.com/Vaizer/DDFE/blob/4749c5f1223ff8d8a4848b41a409229b6c5c561f/DDFE_eng_commentary.ino#L95).

The transmission fault-list read has its own row. A matched positive reply leaves both code count and individual codes unknown, even if the payload has no apparent code bytes. Identification and fault-list replies on the same controller are correlated by service. [Read service reference](https://volscan.tech/blog/volvo-d2-protocol/).

| Transaction status | Meaning |
| --- | --- |
| `replied` | The recorded request and response passed the operation's decoder. The nested result contains the identity or DTCs. |
| `negative_reply` | The TCM declined a fault-list read. The response reason byte is preserved. |
| `reply_pending` | The TCM acknowledged the fault-list read and requested more time. The recording ended without a final reply. |
| `unanswered` | The trace contains a supported request with no matching response opener. |
| `unsupported` | The tester sent a diagnostic request outside the supported operations. |
| `invalid_reply` | A candidate response was incomplete, negative or failed decoding. The diagnostic error is retained. |
| `ambiguous` | A reply or its selectorless fragments could belong to overlapping reads of the same module. |

Diagnostic frames in this format have no transaction token. After an unresolved read, subsequent otherwise-matching replies for that operation remain ambiguous within the supplied trace. A complete terminal negative closes the earlier read when its service uniquely identifies the request. After an unsupported selector for that same service, the importer cannot attribute a selectorless negative. Supply a separately recorded, complete transaction if its provenance can be established. Ambient frames and unsupported requests do not establish that a controller is installed. Repeated successful reads are separate observations.

**SocketCAN recordings.** Use **Import trace** with an excerpt from a single
interface in the [can-utils candump](https://github.com/linux-can/can-utils/blob/master/candump.c)
compact log format (`-L` or `-l`, default absolute timestamps). For example,
`(1.000000) can0 123#ABCD` records a two-byte ordinary CAN frame. The
importer preserves file order, counts ambient frames, and recognizes tester
requests by the extended diagnostic request ID. The optional local Rx/Tx
markers from candump or [python-can](https://github.com/hardbyte/python-can/blob/main/can/io/canutils.py)
are supported. A controller reply marked as locally transmitted is rejected. Mixed interfaces,
backwards timestamps, recorded drops, remote and CAN FD frames are rejected.
A capture containing only ambient traffic yields no named diagnostic replies.
