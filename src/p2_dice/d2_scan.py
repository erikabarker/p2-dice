"""Correlate captured D2 reads by module and request order on a single CAN bus."""

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from p2_dice.cem import CEM_IDENTIFICATION_REQUEST, decode_cem_identification
from p2_dice.d2_trace import read_excerpt, records
from p2_dice.ecm import ECM_DTCS_REQUEST, decode_ecm_dtcs
from p2_dice.tcm import (
    TCM_FAULT_REQUEST,
    TCM_IDENTIFICATION_REQUEST,
    TCM_REPLY_ID,
    decode_tcm_fault_list,
    decode_tcm_identification,
)

type Frame = tuple[bool, int, bytes]


@dataclass(frozen=True)
class _Operation:
    name: str
    request: bytes
    reply_id: int
    positive: bytes
    decode: Callable[[Iterable[Frame], str], dict[str, object]]


_CEM = _Operation(
    "cem_identification",
    CEM_IDENTIFICATION_REQUEST,
    0x01000003,
    b"\x50\xf9\xf0",
    decode_cem_identification,
)
_ECM = _Operation("ecm_dtcs", ECM_DTCS_REQUEST, 0x00800021, b"\x7a\xee\x11", decode_ecm_dtcs)
_TCM = _Operation(
    "tcm_identification",
    TCM_IDENTIFICATION_REQUEST,
    TCM_REPLY_ID,
    b"\x6e\xf9\xf0",
    decode_tcm_identification,
)
_TCM_FAULTS = _Operation(
    "tcm_fault_list", TCM_FAULT_REQUEST, TCM_REPLY_ID, b"\x6e\xee\x11", decode_tcm_fault_list
)
_OPERATIONS = (_CEM, _ECM, _TCM, _TCM_FAULTS)
_BY_REQUEST = {op.request: op for op in _OPERATIONS}
_REPLY_IDS = {op.reply_id for op in _OPERATIONS}


@dataclass
class _Transaction:
    operation: _Operation
    report: dict[str, object]
    repeated: bool
    replies: list[tuple[int, Frame]] = field(default_factory=list)

    def finish(self, digest: str) -> bool:
        """Return whether this request can be retired without a late-reply ambiguity."""
        if not self.replies:
            return False
        self.report["reply_records"] = [number for number, _ in self.replies]
        if self.repeated:
            self.report["status"] = "ambiguous"
            return False
        responses = [frame for _, frame in self.replies]
        if self.operation is _TCM_FAULTS:
            while responses and responses[0][2][:5] == bytes.fromhex("cc 6e 7f ae 78"):
                responses.pop(0)
            if not responses:
                self.report["status"] = "reply_pending"
                return False
            if len(responses) == 1 and responses[0][2][:4] == bytes.fromhex("cc 6e 7f ae"):
                self.report.update(status="negative_reply", negative_code=responses[0][2][4])
                return True
        frames = [(True, 0x000FFFFE, self.operation.request), *responses]
        try:
            result = self.operation.decode(frames, digest)
        except ValueError as error:
            self.report.update(status="invalid_reply", error=str(error))
            if len(self.replies) == 1:
                _, (_, _, data) = self.replies[0]
                if data[1:4] == bytes((self.operation.request[1], 0x7F, self.operation.request[2])):
                    return data[0] & 0xC0 == 0xC0 and (data[0] & 7) >= 4 and data[4] != 0x78
                # The complete single-frame ECM response can contain an unknown DTC word.
                return self.operation is _ECM and data[0] in (0xCD, 0xCF)
            return False
        self.report.update(status="replied", result=result)
        return True


class ScanReport(TypedDict):
    protocol: str
    evidence: str
    trace_sha256: str
    record_count: int
    transactions: list[dict[str, object]]


def import_d2_scan(path: Path) -> ScanReport:
    """Import an ordered trace and report each diagnostic request once."""
    raw = read_excerpt(path)
    digest = hashlib.sha256(raw).hexdigest()
    transactions: list[dict[str, object]] = []
    active: dict[_Operation, _Transaction] = {}
    unresolved: set[_Operation] = set()
    open_streams: dict[int, int] = {}
    unsupported_same_service: set[_Operation] = set()
    number = 0
    for number, frame in enumerate(records(raw), 1):
        sending, identifier, data = frame
        if sending:
            if identifier != 0x000FFFFE:
                continue
            target = data[1]
            op = _BY_REQUEST.get(data)
            for previous_op in tuple(active):
                superseded = previous_op is op or (op is None and previous_op.request[1] == target)
                if superseded and not active.pop(previous_op).finish(digest):
                    unresolved.add(previous_op)
            item: dict[str, object] = {
                "request_record": number,
                "operation": None,
                "status": "unsupported",
                "reply_records": [],
            }
            transactions.append(item)
            if op is not None:
                item.update(operation=op.name, status="unanswered")
                active[op] = _Transaction(op, item, op in unresolved)
            else:
                for candidate in _OPERATIONS:
                    if data[1:3] == candidate.request[1:3]:
                        unsupported_same_service.add(candidate)
                        if data[3] == candidate.request[3]:
                            unresolved.add(candidate)
        else:
            if identifier not in _REPLY_IDS:
                continue
            kind = data[0] & 0xC0
            open_before = open_streams.get(identifier, 0)
            if kind == 0x80:
                open_streams[identifier] = open_before + 1
            elif kind == 0x40 and open_before:
                open_streams[identifier] = open_before - 1
            for op, transaction in active.items():
                if op.reply_id != identifier:
                    continue
                opener = bool(kind & 0x80)
                negative = opener and data[1:4] == bytes((op.request[1], 0x7F, op.request[2]))
                if negative and op in unsupported_same_service:
                    # Negatives echo the service but omit the selector.
                    transaction.repeated = True
                matches = negative or (opener and data[1:4] == op.positive)
                last_data = transaction.replies[-1][1][2] if transaction.replies else b""
                continuing = bool(last_data) and not last_data[0] & 0x40
                if kind == 0x80 and open_before and (matches or continuing):
                    # Continuations carry no selector and now have two possible origins.
                    transaction.repeated = True
                if matches or (continuing and not opener):
                    transaction.replies.append((number, frame))
    for transaction in active.values():
        transaction.finish(digest)
    return {
        "protocol": "volvo_d2",
        "evidence": "imported_trace",
        "trace_sha256": digest,
        "record_count": number,
        "transactions": transactions,
    }
