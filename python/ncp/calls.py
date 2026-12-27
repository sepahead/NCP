"""Optional checked calls over one ordinary exchange, not section 8 publications.

The owner grants a short, nonrenewable opening lease. The final owner clock read
admits one application callback. It cannot bound scheduling or completion time.
See docs/design/checked-calls.md for the experiment and its limits.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Lock
from time import monotonic_ns
from typing import Any

from . import frame
from .client import Channel, Client, Ended, Result, UsageError
from .contract import Contract
from .messages import PROTOCOL, Executed
from .owner import Declined, OpenInfo, Refused, Request

FEATURE = "sepahead.calls"
MAX_LEASE_MS = 60_000
MAX_CALLS = 65_536


class Unsupported(UsageError):
    """No usable contract or grant. No application request was sent."""


class Full(UsageError):
    """Backpressure. No ticket was issued."""


class ResultMismatch(ValueError):
    """An accepted OK has the wrong result type. Execution is still known."""

    def __init__(self, result: Result, mismatch: str) -> None:
        super().__init__(mismatch)
        self.result = result


def _positive(value: Any, maximum: int) -> bool:
    return type(value) is int and 1 <= value <= maximum


def _typed(contract: Contract) -> bool:
    return bool(contract.operations) and all(
        schema is not None and ("type" in schema or "ncp.array" in schema)
        for op in contract.operations
        for schema in (contract.schema(op, "request"), contract.schema(op, "result"))
    )


def _lease(features: Mapping[str, Any], *, offer: bool) -> int | None:
    params = features.get(FEATURE)
    if len(features) != 1 or type(params) is not dict or params.keys() != {"rev", "lease_ms"}:
        return None
    rev = params["rev"]
    if offer:
        if type(rev) is not list or len(rev) != 1:
            return None
        rev = rev[0]
    if type(rev) is not int or rev != 1 or not _positive(params["lease_ms"], MAX_LEASE_MS):
        return None
    return int(params["lease_ms"])


@dataclass(frozen=True, slots=True)
class _Grant:
    session: str
    nonce: str
    lease_ms: int
    issued_ns: int


def _result(value: Any, depth: int = 2) -> Any:
    """Snapshot the exact types checked below, without implicit encoder conversions."""
    if value is None or type(value) in (str, int, float, bool):
        return value
    if depth > frame.MAX_DEPTH:
        raise ValueError("result nesting depth")
    if type(value) is frame.Array:
        # Freeze the metadata. The owner retains the buffer until encoding
        # finishes, and the core applies its bound before copying the bytes.
        return frame.Array(value.dtype, value.shape, value.data)
    if type(value) is list:
        return [_result(item, depth + 1) for item in value]
    if type(value) is dict and all(type(key) is str for key in value):
        return {key: _result(item, depth + 1) for key, item in value.items()}
    raise ValueError("expected plain JSON values or ncp.Array")


class CheckedOwner:
    """One handler per owner. Supply a synchronous function, not another profile.

    The core checks the request schema before validate. The callback owns its
    result until encoding finishes. Return plain JSON values and ncp.Array.
    """

    def __init__(self, execute: Callable[[Request], Any], *, max_lease_ms: int) -> None:
        if not callable(execute) or not _positive(max_lease_ms, MAX_LEASE_MS):
            raise ValueError("expected a callback and a lease cap of 1 to 60000 ms")
        self._execute = execute
        self._cap = max_lease_ms
        self._grant: _Grant | None = None

    def open(self, info: OpenInfo) -> dict[str, Any]:
        lease = _lease(info.features, offer=True)
        if self._grant is not None or lease is None or not _typed(info.contract):
            raise Refused("checked calls require a dedicated opening, typed contract and revision 1 offer")
        lease = min(lease, self._cap)
        self._grant = _Grant(info.session, info.nonce, lease, monotonic_ns())
        return {FEATURE: {"rev": 1, "lease_ms": lease}}

    def close(self, reason: str) -> None:
        self._grant = None

    def _live(self, request: Request) -> bool:
        grant = self._grant
        if (
            grant is None
            or grant.session != request.session
            or grant.nonce != request.nonce
            or _lease(request.features, offer=False) != grant.lease_ms
        ):
            return False
        return 0 <= monotonic_ns() - grant.issued_ns < grant.lease_ms * 1_000_000

    def validate(self, request: Request) -> None:
        if not self._live(request):
            raise Declined("no live opening lease", code="conflict")

    def execute(self, request: Request) -> Any:
        # A scheduling delay after validation counts. The core has entered
        # execute now, so an error here must not become a late decline.
        if not self._live(request):
            raise RuntimeError("opening lease expired after validation")
        result = _result(self._execute(request))
        mismatch = request.contract.check_result(request.op, result)
        if mismatch is not None:
            raise ValueError(mismatch)
        return result


@dataclass(frozen=True, slots=True, eq=False)
class Ticket:
    """Local token. Its ordinal is not an exchange sequence number."""

    ordinal: int


@dataclass(frozen=True, slots=True)
class Completion:
    """A dispatched ticket. Only a checked OK supplies a result."""

    ticket: Ticket
    executed: Executed
    result: Result | None = None
    error: Exception | None = None


class CallQueue:
    """Thread-safe producer handle. One CallStream drives this queue."""

    def __init__(self, contract: Contract, bound: int, max_calls: int, max_bytes: int) -> None:
        if not _positive(max_calls, MAX_CALLS) or not _positive(max_bytes, frame.MAX_BOUND):
            raise UsageError("expected 1 to 65536 calls and 1 to 67108864 bytes")
        if not _positive(bound, frame.MAX_BOUND) or bound < frame.HANDSHAKE_BOUND or not _typed(contract):
            raise Unsupported("expected typed operations and a valid frame bound")
        self._contract, self._bound = contract, bound
        self._max_calls, self._max_bytes = max_calls, max_bytes
        self._waiting: deque[tuple[Ticket, bytes]] = deque()
        self._unsent: tuple[Ticket, ...] = ()
        self._active: Ticket | None = None
        self._bytes = self._last = 0
        self._sealed = False
        self._lock, self._encoder = Lock(), Lock()

    @property
    def usage(self) -> tuple[int, int]:
        """Outstanding tickets and charged bytes, including the active call."""
        with self._lock:
            return len(self._waiting) + int(self._active is not None), self._bytes

    @property
    def unsent(self) -> tuple[Ticket, ...]:
        """Waiting tickets canceled by close or a terminal result."""
        with self._lock:
            return self._unsent

    def submit(self, op: str, body: Any) -> Ticket:
        """Snapshot one request, or raise UsageError without adding it.

        Full also reports contention for the one staging buffer. No queue
        lock is held across channel I/O or application callbacks.
        """
        if type(op) is not str or op not in self._contract.operations:
            raise UsageError("not an operation of this contract")
        if not self._encoder.acquire(blocking=False):
            raise Full("another producer is encoding")
        try:
            with self._lock:
                if self._sealed:
                    raise UsageError("the queue is sealed")
                if len(self._waiting) + int(self._active is not None) >= self._max_calls:
                    raise Full("call limit")
                remaining = self._max_bytes - self._bytes
            # Charge the longest sequence and a full acknowledgment. The
            # placeholder is deliberately not a valid wire request.
            envelope = {
                "ncp": PROTOCOL,
                "session": "-" * 36,
                "seq": frame.MAX_INTEGER,
                "op": op,
                "ack": "-" * 64,
                "body": body,
            }
            try:
                raw = frame.encode(envelope, limit=min(self._bound, remaining))
                snapshot = frame.decode(raw, self._bound).message["body"]
            except frame.TooLarge as error:
                if not error.json and error.size > remaining:
                    raise Full("byte limit") from error
                raise UsageError(str(error)) from error
            except frame.FrameError as error:
                raise UsageError(str(error)) from error
            mismatch = self._contract.check_request(op, snapshot)
            if mismatch is not None:
                raise UsageError(mismatch)
            with self._lock:
                # Only this producer can increase the count or charged bytes.
                if self._sealed:
                    raise UsageError("the queue is sealed")
                self._last += 1
                ticket = Ticket(self._last)
                self._waiting.append((ticket, raw))
                self._bytes += len(raw)
                return ticket
        finally:
            self._encoder.release()

    def cancel(self, ticket: Ticket) -> bool:
        """True only if this call removed a waiting ticket before dispatch."""
        with self._lock:
            for index, (item, raw) in enumerate(self._waiting):
                if item is ticket:
                    del self._waiting[index]
                    self._bytes -= len(raw)
                    return True
            return False

    def seal(self) -> None:
        """Stop submissions. The driver can finish every accepted call."""
        with self._lock:
            self._sealed = True

    def _take(self) -> tuple[Ticket, bytes] | None:
        with self._lock:
            if not self._waiting:
                return None
            item = self._waiting.popleft()
            self._active = item[0]
            return item

    def _release(self, size: int, terminal: bool) -> None:
        with self._lock:
            self._active = None
            self._bytes -= size
            if terminal:
                self._sealed = True
                if self._waiting:
                    self._unsent = tuple(item for item, _ in self._waiting)
                    self._waiting.clear()
                self._bytes = 0


class CallStream:
    """One driver for one opening. Share queue with producers, not the channel."""

    def __init__(
        self,
        channel: Channel,
        contract: Contract,
        *,
        lease_ms: int,
        max_calls: int,
        max_bytes: int,
        bound: int = frame.DEFAULT_BOUND,
        timeout: float | None = None,
        retries: int = 3,
        key: bytes | None = None,
        run: str | None = None,
    ) -> None:
        if not _positive(lease_ms, MAX_LEASE_MS):
            raise Unsupported("expected a lease of 1 to 60000 ms")
        queue = CallQueue(contract, bound, max_calls, max_bytes)
        self._driver = Lock()
        self._closed = False
        self.cleanup_error: Exception | None = None
        self._client = Client(
            channel,
            contract,
            bound=bound,
            key=key,
            timeout=timeout,
            retries=retries,
            run=run,
            features={FEATURE: {"rev": [1], "lease_ms": lease_ms}},
        )
        try:
            self._client.open()
            granted = _lease(self._client.enabled, offer=False)
            if granted is None or granted > lease_ms:
                raise Unsupported("owner did not grant checked calls with the requested limits")
        except BaseException as error:
            self._abort()
            if self.cleanup_error is not None:
                error.add_note("Channel cleanup also failed")
            raise
        self.lease_ms = granted
        queue._bound = self._client.bound  # Apply the negotiated bound before exposing the queue.
        self._queue = queue

    @property
    def queue(self) -> CallQueue:
        """The producer handle for this opening."""
        return self._queue

    def _call(self, ticket: Ticket, raw: bytes) -> Completion:
        message = frame.decode(raw, self._client.bound).message
        op = message["op"]
        try:
            result = self._client.call(op, message["body"])
        except (Declined, Ended, UsageError) as error:
            # A channel throwing a similarly named exception is not a verdict.
            if self._client.state.pending is not None:
                raise
            executed = error.executed if isinstance(error, Ended) else Executed.NO
            return Completion(ticket, executed, error=error)
        mismatch = self._client.contract.check_result(op, result.body)
        if mismatch is not None:
            return Completion(ticket, Executed.YES, error=ResultMismatch(result, mismatch))
        return Completion(ticket, Executed.YES, result=result)

    def advance(self) -> Completion | None:
        """Run one queued exchange. None means no queued work at this instant."""
        if not self._driver.acquire(blocking=False):
            raise UsageError("the driver is busy")
        try:
            item = self.queue._take()
            if item is None:
                return None
            ticket, raw = item
            terminal = True
            try:
                result = self._call(ticket, raw)
                terminal = result.error is not None and not isinstance(result.error, Declined)
                return result
            except Exception as error:
                # A nonstandard channel may fail after handing off a request.
                return Completion(ticket, Executed.UNKNOWN, error=error)
            finally:
                self.queue._release(len(raw), terminal)
                if terminal:
                    self._abort()
        finally:
            self._driver.release()

    def _abort(self) -> None:
        self._closed = True
        try:
            self._client.__exit__(Exception, None, None)
        except Exception as error:
            # Never replace the execution verdict with a cleanup failure.
            self.cleanup_error = error

    def close(self) -> None:
        """Cancel the waiting suffix and close. Use seal and advance to drain first."""
        if not self._driver.acquire(blocking=False):
            raise UsageError("the driver is busy")
        try:
            if not self._closed:
                self.queue._release(0, True)
                self._closed = True
                self._client.close()
        finally:
            self._driver.release()

    def __enter__(self) -> CallStream:
        return self

    def __exit__(self, kind: Any, error: Any, traceback: Any) -> None:
        self.close()
