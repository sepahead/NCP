"""Transcripts: records of the frames that one program sent and received (specification section 10).

A verified transcript is internally consistent: it shows which frames the recorder sent and
received, and in which order, as far as the file can be trusted. Without a key, anyone can write
a transcript that verifies. With a key (section 13.2), only a holder of the key can.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import struct
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Literal

from . import frame as F
from .frame import FrameError
from .messages import (
    PROTOCOL,
    check_request,
    check_response,
    check_stream_message,
    foreign,
    is_identity,
    is_nonce,
    is_session,
)
from .messages import kind as message_kind

MAGIC_V1 = b"NCPT\x00\x00\x00\x01"
MAGIC = b"NCPT\x00\x00\x00\x02"
FILE_MAGIC = MAGIC
RECORD = struct.Struct(">BQI")
LENGTH = struct.Struct(">I")
COUNT = struct.Struct(">Q")
SENT, RECEIVED, END = 1, 2, 3
MAX_HEADER = 4096
CHAIN_BYTES = 32


def _now_rfc3339() -> str:
    nanoseconds = time.time_ns()
    seconds, fraction = divmod(nanoseconds, 1_000_000_000)
    moment = datetime.datetime.fromtimestamp(seconds, tz=datetime.UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{fraction:09d}Z"


def _mac(key: bytes | None, *parts: bytes) -> bytes:
    digest = hashlib.sha256() if key is None else hmac.new(key, digestmod=hashlib.sha256)
    for part in parts:
        digest.update(part)
    return digest.digest()


class Tap:
    """Append every frame that a channel sends or receives to a transcript file (section 10).

    By default, each record goes to the operating system at once, so the transcript keeps every
    record up to a crash of this program. With `buffered=True`, records collect in a buffer of
    1 MiB: one system call fewer for each frame, but a crash loses the records in the buffer.
    A failure to write raises, so that a session never runs on without its record. `close()`
    writes the end record. With `key`, the chain uses HMAC-SHA-256 (section 13.2).
    """

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        recorder: str = "",
        buffered: bool = False,
        key: bytes | None = None,
        clock: Callable[[], int] = time.monotonic_ns,
        started: str | None = None,
    ) -> None:
        from .owner import IMPLEMENTATION

        self._key = F.check_key(key)
        header = json.dumps(
            {
                "recorder": recorder[:256],
                "implementation": IMPLEMENTATION,
                "started": started or _now_rfc3339(),
                "chain": "sha256" if key is None else "hmac-sha256",
            },
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        if len(header) > MAX_HEADER:
            raise ValueError("the transcript header exceeds 4096 bytes")
        self._file: BinaryIO = open(path, "xb", buffering=1 << 20)
        try:
            self._buffered, self._clock = buffered, clock
            self._lock = threading.Lock()
            start = MAGIC + LENGTH.pack(len(header)) + header
            self._file.write(start)
            if not buffered:
                self._file.flush()
            self._chain = _mac(self._key, start)
            self._origin = clock()
            self._last_time = 0
            self._count = 0
            self._closed = False
        except BaseException:
            self._file.close()
            raise

    def record(self, kind: int, frame: bytes | bytearray | memoryview) -> None:
        if kind not in (SENT, RECEIVED):
            raise ValueError("kind must be SENT or RECEIVED")
        with self._lock:
            if self._closed:
                raise ValueError("the transcript is closed")
            elapsed = max(self._last_time, self._clock() - self._origin)
            self._last_time = elapsed
            head = RECORD.pack(kind, elapsed, len(frame))
            self._chain = _mac(self._key, self._chain, head, bytes(frame[-F.DIGEST_BYTES :]))
            self._file.write(head)
            self._file.write(frame)
            self._file.write(self._chain)
            self._count += 1
            if not self._buffered:
                self._file.flush()

    def flush(self) -> None:
        with self._lock:
            self._file.flush()

    def close(self) -> None:
        """Write the end record and close the file."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                elapsed = max(self._last_time, self._clock() - self._origin)
                self._last_time = elapsed
                head = RECORD.pack(END, elapsed, 0)
                self._chain = _mac(self._key, self._chain, head, COUNT.pack(self._count))
                self._file.write(head + self._chain)
            finally:
                self._file.close()

    def __enter__(self) -> Tap:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass
class Record:
    kind: int
    time_ns: int
    frame: bytes
    chain: bytes | None = None


@dataclass
class Transcript:
    """A transcript file as read: its version, header, records, and how it ends."""

    version: int
    header: dict[str, Any] | None
    records: list[Record]
    closed: bool = False  # it ends with an end record (version 2)
    truncated_at: int | None = None  # the offset of a record that ends before its length
    chain_ok: bool | None = None  # None: version 1, or a keyed chain read without the key
    problems: list[str] = field(default_factory=list)


def _records(
    handle: BinaryIO, version: int, key: bytes | None, start: bytes, out: Transcript, check: bool
) -> Iterator[Record]:
    """The records of a transcript. With `check`, compare each chain value (version 2)."""
    chain = _mac(key, start) if version == 2 else b""
    count = 0
    last_time: int | None = None
    while True:
        offset = handle.tell()
        head = handle.read(RECORD.size)
        if not head:
            return
        if len(head) != RECORD.size:
            out.truncated_at = offset
            return
        kind, time_ns, length = RECORD.unpack(head)
        if kind == END and version == 2:
            end_chain = handle.read(CHAIN_BYTES)
            if length != 0 or len(end_chain) != CHAIN_BYTES:
                out.truncated_at = offset
                return
            if last_time is not None and time_ns < last_time:
                out.problems.append(f"record {count}: the end record's time is earlier than the record before it")
            if check:
                chain = _mac(key, chain, head, COUNT.pack(count))
                if not hmac.compare_digest(chain, end_chain):
                    out.chain_ok = False
                    out.problems.append(f"record {count}: the end record's chain value differs")
            out.closed = True
            if handle.read(1):
                out.problems.append("data after the end record")
            return
        if kind not in (SENT, RECEIVED):
            out.problems.append(f"record {count} at offset {offset}: unknown kind {kind}")
            out.truncated_at = offset
            return
        frame = handle.read(length)
        if len(frame) != length:
            out.truncated_at = offset
            return
        value: bytes | None = None
        if version == 2:
            value = handle.read(CHAIN_BYTES)
            if len(value) != CHAIN_BYTES:
                out.truncated_at = offset
                return
            if check:
                chain = _mac(key, chain, head, frame[-F.DIGEST_BYTES :])
                if not hmac.compare_digest(chain, value):
                    out.chain_ok = False
                    out.problems.append(f"record {count}: the chain value differs; the file changed at or before it")
                    chain = value  # report each break once, and go on from the recorded value
        last_time = time_ns
        count += 1
        yield Record(kind, time_ns, frame, value)


def iterate(path: str | os.PathLike[str], *, key: bytes | None = None) -> tuple[Transcript, Iterator[Record]]:
    """Open a transcript and return its description and an iterator of its records. The
    description's `closed`, `truncated_at`, `chain_ok`, and `problems` are final once the
    iterator is exhausted."""
    key = F.check_key(key)
    handle = open(path, "rb")
    try:
        magic = handle.read(8)
        if magic == MAGIC_V1:
            out = Transcript(1, None, [])
            if key is not None:
                out.problems.append("a key was given, but the transcript is not authenticated")
            records = _records(handle, 1, None, b"", out, False)
        elif magic == MAGIC:
            length = handle.read(LENGTH.size)
            if len(length) != LENGTH.size or LENGTH.unpack(length)[0] > MAX_HEADER:
                raise FrameError("transcript header length")
            text = handle.read(LENGTH.unpack(length)[0])
            try:
                header = F.loads(text)
            except FrameError as error:
                raise FrameError(f"transcript header: {error}") from error
            if type(header) is not dict or header.get("chain") not in ("sha256", "hmac-sha256"):
                raise FrameError("transcript header members")
            out = Transcript(2, header, [])
            keyed = header["chain"] == "hmac-sha256"
            if key is not None and not keyed:
                out.problems.append("a key was given, but the transcript is not authenticated")
            if keyed and key is None:
                out.problems.append("the chain and the frames are authenticated: verify them with the key")
                records = _records(handle, 2, None, magic + length + text, out, False)
            else:
                out.chain_ok = True
                records = _records(handle, 2, key if keyed else None, magic + length + text, out, True)
        else:
            raise FrameError("transcript magic")
    except BaseException:
        handle.close()
        raise

    def closing() -> Iterator[Record]:
        try:
            yield from records
        finally:
            handle.close()

    return out, closing()


def read(path: str | os.PathLike[str], *, key: bytes | None = None) -> Transcript:
    """Read a whole transcript into memory. For large files, use `iterate`."""
    out, records = iterate(path, key=key)
    out.records = list(records)
    return out


@dataclass
class SessionReport:
    session: str
    role: str  # "client" or "owner", from the direction of the first exchange record
    requests: int = 0  # distinct admissions, excluding late client observations
    declined: int = 0
    rejected: int = 0
    repeats: int = 0  # copies of a request, and copies of a response
    complete: bool = False
    ended: str | None = None  # no single ending code across multiple owner openings
    problems: list[str] = field(default_factory=list)


@dataclass
class StreamReport:
    stream: str
    accepted: int = 0
    lost: int = 0
    ended: bool = False
    problems: list[str] = field(default_factory=list)


@dataclass
class Report:
    """The verification of one transcript (section 10.3)."""

    version: int
    header: dict[str, Any] | None
    records: int = 0
    closed: bool = False
    truncated_at: int | None = None
    chain_ok: bool | None = None
    sessions: dict[str, SessionReport] = field(default_factory=dict)
    streams: dict[str, StreamReport] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """No problem in the file, in any session, or in any stream, and the chain checked."""
        return (
            not self.problems
            and self.truncated_at is None
            and self.chain_ok is not False
            and all(not s.problems for s in self.sessions.values())
            and all(not s.problems for s in self.streams.values())
        )


@dataclass(slots=True)
class OpeningReport:
    """Evidence for one distinct successful open, not a claim about a live connection.

    `status` is open (no end observed), closed (ok to close), ended, or unselected
    (a different opening observed by a client after it left the open exchange).
    `kept` is the last admitted response identity on this recorded chain.
    A missing `nonce` marks a historical version 1 recording. It gives no
    evidence that openings across restarts were distinct.
    """

    session: str
    root: str
    kept: str
    high: int = 0
    status: Literal["open", "closed", "ended", "unselected"] = "open"
    end_code: str | None = None  # includes a positive-sequence rejection at the client
    nonce: str | None = None

    def _end(self, code: str) -> None:
        if self.status == "open":
            self.status, self.end_code = "ended", code


@dataclass(slots=True)
class _Request:
    seq: int
    op: str
    ack: str | None
    foreign: bool
    owed: int = 0
    eligible: int = 0
    answered: bool = False  # positive-sequence admitted answer, never a rejection
    shutdown: bool = False

    def consume(self, needs_predecessor: bool) -> bool:
        # Copies can arrive on different connections. A non-admission can account for
        # an early copy; preserve later eligible copies for a possible admission.
        self.owed -= 1
        available = self.eligible > 0
        if needs_predecessor and available:
            self.eligible -= 1
        else:
            self.eligible = min(self.eligible, self.owed)
        return available


@dataclass(slots=True)
class _SessionState:
    requests: dict[str, _Request] = field(default_factory=dict)
    openings: list[OpeningReport] = field(default_factory=list)
    # Each selected opening has exactly one current response. A new admission
    # consumes its predecessor. Replays do not put a spent predecessor back.
    tips: dict[str, OpeningReport] = field(default_factory=dict)
    stopping: set[str] = field(default_factory=set)
    client_pending: str | None = None
    client_done: bool = False

    def follows(self, request: _Request, *, shutdown: bool = False) -> bool:
        if request.foreign:
            return False
        if request.seq == 0:
            return request.op == "open" and request.ack is None and not shutdown
        tip = self.tips.get(request.ack or "")
        return (
            tip is not None
            and (tip.status == "open" or (shutdown and tip.kept in self.stopping))
            and request.seq == tip.high + 1
            and request.op != "open"
        )


class _Verifier:
    """Stateful verifier for one transcript's exchange sessions and streams."""

    def __init__(self, version: int, header: dict[str, Any] | None) -> None:
        self.report = Report(version, header)
        self.sessions: dict[str, _SessionState] = {}
        self.responses: set[str] = set()
        self.nonces: set[str] = set()
        self.streams: dict[str, tuple[int, str, bool]] = {}

    def _session(self, session: str, role: str) -> tuple[SessionReport, _SessionState]:
        if session not in self.sessions:
            self.sessions[session] = _SessionState()
            self.report.sessions[session] = SessionReport(session, role)
        return self.report.sessions[session], self.sessions[session]

    @staticmethod
    def _check_response_direction(entry: SessionReport, index: int, record: Record) -> None:
        expected_kind = RECEIVED if entry.role == "client" else SENT
        if record.kind != expected_kind:
            entry.problems.append(f"record {index}: a response in the direction of the other role")

    def request(self, index: int, record: Record, decoded: F.Decoded) -> None:
        message, identity = decoded.message, decoded.identity
        role = "client" if record.kind == SENT else "owner"
        entry, state = self._session(message["session"], role)
        if role != entry.role:
            entry.problems.append(f"record {index}: a request in the direction of the other role")
            return
        seq = message["seq"]
        request = state.requests.get(identity)
        if request is None:
            # Section 6.1 puts no constraints on op or ack in a foreign request.
            request = state.requests[identity] = (
                _Request(seq, "", None, True) if message["ncp"] != PROTOCOL
                else _Request(seq, message["op"], message["ack"], False)
            )
        else:
            entry.repeats += 1
        if role == "client":
            if state.client_pending == identity:
                return  # one answer suffices for all retries while this request waits
            if state.client_pending is not None:
                entry.problems.append(f"seq {seq}: two different requests outstanding")
                return
            if state.client_done or (seq == 0 and state.tips) or not state.follows(request):
                entry.problems.append(f"seq {seq}: the client sent a request out of order")
            state.client_pending = identity
        request.owed += 1
        if request.answered or state.follows(request, shutdown=seq > 0):
            request.eligible += 1

    def _nameless_response(self, index: int, record: Record, message: dict[str, Any]) -> None:
        code, body = message["code"], message["body"]
        if code not in ("bad_frame", "shutdown"):
            self.report.problems.append(f"record {index}: invalid nameless response")
            return
        if not body:
            # No session or connection identifier: never use this to clear a request.
            if any(t.status == "open" for s in self.sessions.values() for t in s.tips.values()):
                self.report.problems.append(f"record {index}: an unbound {code} response while a session is open")
            elif len(self.report.sessions) == 1:
                self._check_response_direction(next(iter(self.report.sessions.values())), index, record)
            return
        session, kept = body.get("session"), body.get("kept")
        if not (is_session(session) and is_identity(kept)):
            self.report.problems.append(f"record {index}: a {code} response has an invalid session binding")
            return
        entry = self.report.sessions.get(session)
        if entry is None:
            self.report.problems.append(f"record {index}: a {code} response names an unknown session")
            return
        self._check_response_direction(entry, index, record)
        state = self.sessions[session]
        tip = state.tips.get(kept)
        if tip is None:
            entry.problems.append(f"record {index}: a {code} response does not name a current kept response")
            return
        if entry.role == "client":
            if state.client_pending is not None:
                pending = state.requests[state.client_pending]
                if pending.ack != kept:
                    entry.problems.append(f"record {index}: a {code} response does not bind to the request")
                    return
                pending.consume(False)
                state.client_pending = None
            state.client_done = True
        # A byte-stream owner must have answered every valid request it read (9.1.9).
        # A nameless response is not evidence that it answered another pending arrival.
        tip._end(code)
        del state.tips[kept]  # the byte-stream connection closes
        entry.ended = code

    def response(self, index: int, record: Record, decoded: F.Decoded) -> None:
        message, identity = decoded.message, decoded.identity
        session = message["session"]
        if session is None:
            self._nameless_response(index, record, message)
            return
        entry, state = self._session(session, "client" if record.kind == RECEIVED else "owner")
        self._check_response_direction(entry, index, record)
        seq, req_id = message["seq"], message["request"]
        request = state.requests.get(req_id)
        owner = entry.role == "owner"
        if request is None or (owner and not request.owed):
            entry.problems.append(f"seq {seq}: response without request")
            return
        if request.seq != seq:
            entry.problems.append(f"seq {seq}: response names another request")
            return
        outcome, code = message["outcome"], message["code"]
        if request.foreign != (outcome == "rejected" and code == "wrong_protocol"):
            entry.problems.append(f"seq {seq}: wrong protocol rejection does not match the request")
            return
        if (outcome == "ended" and (code == "bad_frame" or seq == 0)) or (
            request.op == "close" and outcome == "declined"
        ):
            entry.problems.append(f"seq {seq}: outcome does not match the request")
            return
        duplicate = identity in self.responses
        self.responses.add(identity)
        if duplicate:
            entry.repeats += 1
        waiting = request.owed > 0
        admitted = _admits(message)
        shutdown = outcome == "ended" and code == "shutdown"
        eligible = waiting and request.consume(admitted or shutdown)
        if not owner and waiting:
            state.client_pending = None
        if not admitted:
            if outcome == "rejected":
                entry.rejected += 1
            if shutdown:
                if request.answered or (owner and (not eligible or not state.follows(request, shutdown=True))):
                    entry.problems.append(f"seq {seq}: shutdown does not match an admissible request")
                    return
                request.shutdown = True
                if owner and request.ack is not None:
                    state.tips[request.ack]._end(code)
                    state.stopping.add(request.ack)
                    entry.ended = code
            if not owner and waiting and (outcome == "ended" or seq > 0):
                state.client_done = True
                for tip in state.tips.values():
                    tip._end(code)
                if outcome == "ended":
                    entry.ended = code
            return  # neither rejection nor expiry identifies an owner opening to retire

        if duplicate:
            if owner and (not eligible or identity not in state.tips):
                entry.problems.append(f"seq {seq}: replay of a response that is not kept")
            elif not owner and waiting and seq == 0:
                # A refused open can be sent again. A previously ignored reply
                # can then be the first matching answer to the new attempt.
                for tip in state.openings:
                    if tip.root == identity and tip.status == "unselected":
                        tip.status = "open"
                        state.tips[identity] = tip
                        entry.requests += 1
                        break
            return
        if seq == 0:
            body = message["body"]
            if outcome != "ok" or not state.follows(request) or type(body) is not dict:
                entry.problems.append("seq 0: invalid opening")
                return
            # Some version 1 files predate nonces. A missing member is not null.
            # Exact copies already returned above. Never mix roots with this exception.
            nonce = body.get("nonce")
            historical = "nonce" not in body and self.report.version == 1 and not state.openings
            if not historical:
                previous_legacy = state.openings and state.openings[0].nonce is None
                if previous_legacy or not is_nonce(nonce) or nonce in self.nonces:
                    entry.problems.append("seq 0: invalid opening or reused nonce")
                    return
                self.nonces.add(nonce)
            tip = OpeningReport(session, identity, identity, nonce=nonce)
            state.openings.append(tip)
            if not waiting:
                tip.status = "unselected"
                return  # a late reply never changes the client's chosen opening
            state.tips[identity] = tip
            entry.requests += 1
            return
        if request.answered or request.shutdown:
            entry.problems.append(f"seq {seq}: two different responses to one admitted request")
            return
        request.answered = True
        if not waiting:
            return  # delayed client observation, not the answer it accepted
        entry.requests += 1
        entry.declined += int(outcome == "declined")
        if not eligible or not state.follows(request) or request.ack is None:
            entry.problems.append(f"seq {seq}: admission out of order")
            return
        tip = state.tips.pop(request.ack)
        tip.kept, tip.high = identity, seq
        state.tips[identity] = tip
        if outcome == "ended":
            tip._end(code)
            entry.ended = code
        elif request.op == "close" and outcome == "ok":
            tip.status = "closed"
        if not owner and tip.status != "open":
            state.client_done = True

    def stream(self, decoded: F.Decoded) -> None:
        message = decoded.message
        name, seq = message["stream"], message["seq"]
        entry = self.report.streams.setdefault(name, StreamReport(name))
        end = type(message["body"]) is dict and "ncp.end" in message["body"]
        state = self.streams.get(name)
        if state is None:
            self.streams[name] = (seq, decoded.identity, end)
            entry.accepted += 1
            entry.ended = end
            return
        last_seq, last_identity, ended = state
        if seq <= last_seq:
            if seq == last_seq and decoded.identity != last_identity:
                entry.problems.append(f"seq {seq}: two different messages")
            return
        if ended:
            entry.problems.append(f"seq {seq}: a message after the end of the stream")
            return
        if seq == last_seq + 1 and message["prev"] != last_identity:
            entry.problems.append(f"seq {seq}: broken chain")
            return
        entry.lost += seq - last_seq - 1
        entry.accepted += 1
        entry.ended = end
        self.streams[name] = (seq, decoded.identity, end)

    def finalize(self, out: Transcript) -> None:
        report = self.report
        report.closed, report.truncated_at, report.chain_ok = out.closed, out.truncated_at, out.chain_ok
        report.problems.extend(out.problems)
        if out.version == 2 and not out.closed and out.truncated_at is None:
            report.problems.append("no end record: the recorder did not close the transcript")
        if out.truncated_at is not None:
            report.problems.append(f"the transcript is truncated at offset {out.truncated_at}")
        for session, entry in report.sessions.items():
            state = self.sessions[session]
            for request in state.requests.values():
                if request.owed:
                    entry.problems.extend([f"seq {request.seq}: no response"] * request.owed)
            if entry.role == "owner" and len(state.openings) > 1:
                entry.ended = None  # do not describe one opening's end as the end of all of them
            entry.complete = (
                not entry.problems
                and any(tip.status == "closed" for tip in state.openings)
                and all(tip.status in ("closed", "unselected") for tip in state.openings)
            )


def verify(path: str | os.PathLike[str], *, key: bytes | None = None) -> Report:
    """Verify every exchange session and stream of a transcript (section 10.3). With `key`, the
    transcript must be authenticated with it."""
    return _verify(path, key).report


def verify_with_openings(
    path: str | os.PathLike[str], *, key: bytes | None = None
) -> tuple[Report, list[OpeningReport]]:
    """Verify and return opening evidence in session order, then open-response order.

    Session completeness requires every owner opening to close but only the
    client's selected opening. A late reply alone cannot change that selection.
    Check `report.ok` separately: this file records neither connections nor starts.
    """
    verifier = _verify(path, key)
    return verifier.report, [tip for state in verifier.sessions.values() for tip in state.openings]


def _verify(path: str | os.PathLike[str], key: bytes | None) -> _Verifier:
    out, records = iterate(path, key=key)
    verifier = _Verifier(out.version, out.header)
    report = verifier.report
    keyed = _keyed(out)
    previous_time = -1
    for index, record in enumerate(records):
        report.records += 1
        if record.time_ns < previous_time:
            report.problems.append(f"record {index}: its time is earlier than the record before it")
        previous_time = record.time_ns
        try:
            if keyed:
                decoded = F.decode(record.frame, F.MAX_BOUND, key=key, check_digest=key is not None)
            else:
                decoded = F.decode(record.frame, F.MAX_BOUND)
        except FrameError as error:
            report.problems.append(f"record {index}: bad frame: {error}")
            continue
        message = decoded.message
        if foreign(message):
            verifier.request(index, record, decoded)
            continue
        what = message_kind(message)
        try:
            if what == "request":
                check_request(message)
            elif what == "response":
                check_response(message)
                if message["ncp"] != PROTOCOL:
                    raise FrameError("response protocol version")
            elif what == "stream":
                check_stream_message(message)
        except FrameError as error:
            report.problems.append(f"record {index}: {error}")
            continue
        if what == "request":
            verifier.request(index, record, decoded)
        elif what == "response":
            verifier.response(index, record, decoded)
        elif what == "stream":
            verifier.stream(decoded)
        else:
            report.problems.append(f"record {index}: not an NCP message")
    verifier.finalize(out)
    return verifier


def _keyed(out: Transcript) -> bool:
    return out.header is not None and out.header.get("chain") == "hmac-sha256"


def _admits(message: dict[str, Any]) -> bool:
    """Whether a response answers an admitted request, so that its owner keeps it: every outcome
    except `rejected`, and `ended` with `session_expired` (rule 7.3.3) or `shutdown` (rule
    7.3.10)."""
    if message["outcome"] == "rejected":
        return False
    return not (message["outcome"] == "ended" and message["code"] in ("session_expired", "shutdown"))
