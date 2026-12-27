"""The owner (specification sections 7.1 to 7.3).

`step` is the owner state machine: a function from an immutable `OwnerState` and one decoded
request to the new state and the response frame. It calls the application only through the
handler that it is given. The Lean model in formal/ states the same rules, and the gate compares
the two. `Owner` drives `step` for one session and keeps its state.
"""

from __future__ import annotations

import json
import secrets
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any, Protocol

from . import events as E
from . import frame as F
from .contract import RESERVED, Contract
from .frame import FrameError
from .messages import (
    APPLICATION_DECLINE_CODES,
    MAX_FEATURES,
    MAX_RUN,
    PROTOCOL,
    REASON,
    CallError,
    check_request,
    detail,
    feature_of,
    foreign,
    is_identity,
    is_name,
    reason_of,
)

IMPLEMENTATION = "ncp-python/2.0.0rc8"


class Declined(CallError):
    """A request that the owner admitted and did not execute (outcome `declined`).

    A handler raises it in `validate` to decline a request, and the request never executes
    (rule 7.3.12):

    - `raise ncp.Declined("why")`: no state of the owner accepts the body (code `body_invalid`).
    - `raise ncp.Declined("why", code="conflict", reason="world.busy")`: the body is valid, but the
      owner's current state does not permit the request.

    `reason` is a name for programs (section 7.5); `detail` is for people. A reason that does not
    start with `ncp.` belongs to the application, and its contract can list the reasons of each
    operation (section 11). A profile adds its facts as members of `body` whose names start with
    `ncp.`. A client raises it when its request was declined; `code`, `reason`, and `body` are the
    owner's, and `reason` is None if the owner named none.
    """

    def __init__(
        self, detail: str = "", *, code: str = "body_invalid", body: Any = None, reason: str | None = None
    ) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.detail, self.code = detail, code
        self.body = body if body is not None else ({"detail": detail} if detail else {})
        self.reason = reason if reason is not None else reason_of(self.body)


class Refused(Exception):
    """Raised by a handler's `open` to refuse a session: the owner rejects the `open` with
    the code `refused` (section 7.1, rule 4.4), and with `reason` in `ncp.reason` if given
    (section 7.5)."""

    def __init__(self, detail: str = "", *, reason: str | None = None) -> None:
        super().__init__(detail)
        self.detail, self.reason = detail, reason


@dataclass(frozen=True, slots=True)
class Kept:
    """The response to the last admitted request (section 7.2)."""

    request: str
    response: bytes = field(repr=False)
    identity: str


@dataclass(frozen=True, slots=True)
class OwnerState:
    """The state of an owner for one session (section 7.2), and what it agreed at `open`."""

    session: str | None = None
    bound: int = F.HANDSHAKE_BOUND
    high: int = 0
    kept: Kept | None = None
    ended: bool = False
    closed: bool = False
    stopping: bool = False
    contract: Contract | None = None
    run: str | None = None
    nonce: str | None = None
    features: Mapping[str, Any] = field(default_factory=dict, compare=False, hash=False)


# step builds the next state with the constructor, which takes the fields in this order.
assert [f.name for f in fields(OwnerState)] == [
    "session", "bound", "high", "kept", "ended", "closed", "stopping", "contract", "run", "nonce", "features"
]


@dataclass(frozen=True, slots=True)
class OpenInfo:
    """What the client asked for in its `open` request, and the nonce of the opening.

    `nonce` names this opening (section 7.1): a copy of the same `open` that opens the session
    again (rule 7.1.8) is another opening with another nonce. State that outlives a session, such
    as the holder of the lockstep profile, belongs to an opening, not to a session identifier."""

    session: str
    contract: Contract
    run: str | None
    features: Mapping[str, Any]
    nonce: str


@dataclass(frozen=True, slots=True)
class Request:
    """One admitted request, as the handler sees it. `nonce` names the opening of its session."""

    op: str
    body: Any
    arrays: list[F.Array]
    seq: int
    session: str
    identity: str
    contract: Contract
    run: str | None
    features: Mapping[str, Any]
    nonce: str


class Handler(Protocol):
    """The application side of an owner.

    `validate(request)` raises `Declined` to decline the request. It must not change any state.
    `execute(request)` executes the request and returns its result: a JSON value, with `Array`
    or numpy arrays anywhere in it. Any exception of either method ends the session with
    `owner_failure`.

    Two methods are optional. `open(info)` is called when the owner accepts an `open`; it returns
    the features that it enables, as {name: parameters}, or raises `Refused`. `close(reason)` is
    called once when the session ends: reason "closed", "ended", "lost", "shutdown", or "expired";
    and "refused" when the owner refuses an `open` after the handler's `open` granted features that
    cannot be sent (rule 7.1.5).
    """

    def validate(self, request: Request) -> None: ...

    def execute(self, request: Request) -> Any: ...


@dataclass(frozen=True)
class OwnerConfig:
    """What an owner knows before any session: its contracts, its limits, and its key."""

    contracts: tuple[Contract, ...]
    max_bound: int = F.DEFAULT_BOUND
    implementation: str = IMPLEMENTATION
    key: bytes | None = field(default=None, repr=False)
    nonce: Callable[[], str] = field(default=lambda: secrets.token_hex(16), compare=False)

    def __post_init__(self) -> None:
        if not self.contracts:
            raise ValueError("an owner needs at least one contract")
        if len({c.application for c in self.contracts}) != 1:
            raise ValueError("the contracts of one owner name one application")
        if not F.HANDSHAKE_BOUND <= self.max_bound <= F.MAX_BOUND:
            raise ValueError(f"max_bound must be from {F.HANDSHAKE_BOUND} to {F.MAX_BOUND}")
        F.check_key(self.key)


@dataclass(frozen=True, slots=True)
class Note:
    """What one step did, for observers and for the model check."""

    kind: str
    outcome: str | None = None
    code: str | None = None
    detail: str | None = None
    executed: bool = False  # the application's execute was called
    error: BaseException | None = None


def _decline_fault(code: Any, reason: Any, reasons: frozenset[str] | None, of_feature: bool = False) -> str | None:
    """Why NCP cannot send a decline of the application (rule 7.3.12 and section 11), or None. The
    profile of a feature also declines an operation of its feature that it does not define, with
    unknown_op."""
    if code not in APPLICATION_DECLINE_CODES and not (of_feature and code == "unknown_op"):
        return f"the application declined with the code {code!r}; it can give only body_invalid or conflict"
    if reason is not None and not is_name(reason):
        return "the application declined with a reason that is not a name (section 7.5)"
    if reason is not None and reasons is not None and not reason.startswith(RESERVED) and reason not in reasons:
        return f"the application declined with the reason {reason!r}, which the operation does not list in ncp.reasons"
    return None


def _plain_json(value: Any) -> bool:
    """Whether a value is plain JSON: no array attachment, and no number that JSON cannot carry."""
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return False
    return True


def _features(value: Any) -> bool:
    return (
        type(value) is dict
        and len(value) <= MAX_FEATURES
        and all(is_name(name) and type(params) is dict for name, params in value.items())
    )


_NOTE_OK = Note("admitted", "ok", executed=True)
_NOTE_ADMITTED_OK = Note("admitted", "ok")
_NOTE_REPEATED = Note("repeated")


def _encode_reply(
    session: str,
    seq: int,
    request_id: str,
    key: bytes | None,
    outcome: str,
    code: str | None,
    body: Any,
    limit: int | None = None,
) -> tuple[bytes, bytes]:
    message = {
        "ncp": PROTOCOL,
        "session": session,
        "seq": seq,
        "request": request_id,
        "outcome": outcome,
        "code": code,
        "body": body,
    }
    return F._encode_with_digest(message, key=key, limit=limit, check_body_only=True)


def _reject(
    state: OwnerState,
    session: str,
    seq: int,
    request_id: str,
    key: bytes | None,
    code: str,
    text: str = "",
    reason: str | None = None,
) -> tuple[OwnerState, bytes, Note]:
    body: dict[str, Any] = {"detail": detail(text)} if text else {}
    if reason is not None:
        body[REASON] = reason  # after "detail" in the order of the names
    return (
        state,
        _encode_reply(session, seq, request_id, key, "rejected", code, body)[0],
        Note("rejected", "rejected", code, text or None),
    )


class _OpeningLost(RuntimeError):
    """A binding must drop this opening without certifying a negative verdict."""


def step(
    config: OwnerConfig, state: OwnerState, decoded: F.Decoded, handler: Any
) -> tuple[OwnerState, bytes, Note]:
    """Apply rules 7.3.2 to 7.3.13 to one decoded frame.

    Raise FrameError if the frame is not a request (rule 7.3.1: the binding's bad-frame rule).
    Otherwise return the new state, the response frame, and a note of what happened.
    Drivers must serialize this transition through commit, and discard the opening if a
    transition fails after validation. Use Owner to enforce both conditions.
    """
    request = decoded.message
    kept = state.kept
    if request.get("ncp") == PROTOCOL or not foreign(request):
        check_request(
            request,
            known_session=state.session,
            known_ack=None if kept is None else kept.identity,
            known_ops=None if state.contract is None else state.contract.operations,
        )
    try:
        return _step_checked(config, state, decoded, handler)
    except Exception as error:  # noqa: BLE001 - even a FrameError here is not a bad request
        raise _OpeningLost("owner transition failed; opening lost") from error


def _step_checked(
    config: OwnerConfig, state: OwnerState, decoded: F.Decoded, handler: Any
) -> tuple[OwnerState, bytes, Note]:
    request = decoded.message
    kept = state.kept
    request_id = decoded.identity
    session, seq = request["session"], request["seq"]
    key = config.key

    if request["ncp"] != PROTOCOL:
        return _reject(state, session, seq, request_id, key, "wrong_protocol")
    op: str = request["op"]
    if state.session is None:
        if seq == 0 and op == "open":
            def reply(outcome: str, code: str | None, body: Any, limit: int | None = None) -> bytes:
                return _encode_reply(session, seq, request_id, key, outcome, code, body, limit)[0]

            def reject(code: str, text: str = "", reason: str | None = None) -> tuple[OwnerState, bytes, Note]:
                return _reject(state, session, seq, request_id, key, code, text, reason)

            return _open(config, state, request, request_id, reply, reject, handler)
        if seq == 0:
            return _reject(state, session, seq, request_id, key, "not_open")
        return (
            state,
            _encode_reply(session, seq, request_id, key, "ended", "session_expired", {})[0],
            Note("expired", "ended", "session_expired"),
        )
    if session != state.session:
        return _reject(state, session, seq, request_id, key, "wrong_session")
    if kept is not None and seq == state.high:
        if request_id == kept.request:
            return state, kept.response, _NOTE_REPEATED
        return _reject(state, session, seq, request_id, key, "seq_conflict")
    if seq <= state.high:
        return _reject(state, session, seq, request_id, key, "seq_stale")
    if seq > state.high + 1:
        return _reject(state, session, seq, request_id, key, "seq_gap")
    if state.ended:
        return _reject(state, session, seq, request_id, key, "session_ended")
    ack = request["ack"]
    if ack is None:
        return _reject(state, session, seq, request_id, key, "ack_missing")
    if kept is None or ack != kept.identity:
        return _reject(state, session, seq, request_id, key, "ack_mismatch")
    if op == "open":
        return _reject(state, session, seq, request_id, key, "already_open")
    if state.stopping:
        return (
            state,
            _encode_reply(session, seq, request_id, key, "ended", "shutdown", {})[0],
            Note("shutdown", "ended", "shutdown"),
        )
    # Rule 11: the request is admitted. Every response from here on is kept.
    note: Note
    ends = False
    if op == "close":
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ok", None, {})
        note, ends = _NOTE_ADMITTED_OK, True
    elif op == "ncp.ping":
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ok", None, {})
        note = _NOTE_ADMITTED_OK
    else:
        response, raw_digest, note = _call(config, state, decoded, op, session, seq, request_id, key, handler)
        ends = note.outcome == "ended"
    new_state = OwnerState(
        state.session,
        state.bound,
        seq,
        Kept(request_id, response, raw_digest.hex()),
        ends,
        op == "close",
        state.stopping,
        state.contract,
        state.run,
        state.nonce,
        state.features,
    )
    return new_state, response, note


def _call(
    config: OwnerConfig,
    state: OwnerState,
    decoded: F.Decoded,
    op: str,
    session: str,
    seq: int,
    request_id: str,
    key: bytes | None,
    handler: Any,
) -> tuple[bytes, bytes, Note]:
    """Rule 12 for an operation of the application."""
    message = decoded.message
    contract, nonce = state.contract, state.nonce
    assert contract is not None and nonce is not None
    # A feature operation of a feature that the session enabled belongs to the profile that
    # defines the feature: the handler serves it, and the contract and its schemas do not apply
    # (rule 12; section 15, rule 3). Any other operation outside the contract is unknown.
    of_feature = False
    if state.features and op.startswith(RESERVED):
        feature = feature_of(op)
        of_feature = feature is not None and feature in state.features
    if not of_feature and op not in contract.operations:
        response, raw_digest = _encode_reply(session, seq, request_id, key, "declined", "unknown_op", {})
        return response, raw_digest, Note("admitted", "declined", "unknown_op")
    body = message["body"]
    if not of_feature and contract._request_schemas:
        mismatch = contract.check_request(op, body)
        if mismatch is not None:
            text = detail(f"request schema: {mismatch}")
            response, raw_digest = _encode_reply(
                session, seq, request_id, key, "declined", "body_invalid", {"detail": text}
            )
            return response, raw_digest, Note("admitted", "declined", "body_invalid", text)
    request = Request(
        op,
        body,
        decoded.arrays,
        seq,
        session,
        request_id,
        contract,
        state.run,
        state.features,
        nonce,
    )
    try:
        handler.validate(request)
    except Declined as declined:
        code, reason = declined.code, declined.reason
        fault = _decline_fault(code, reason, None if of_feature else contract.reasons(op), of_feature)
        if fault is not None:
            # A decline that NCP cannot send is a defect of the application while it checked the
            # body (rule 12): the session ends, and the client learns nothing false.
            response, raw_digest = _encode_reply(session, seq, request_id, key, "ended", "owner_failure", {})
            return response, raw_digest, Note(
                "application_error", "ended", "owner_failure", fault, error=ValueError(fault)
            )
        text = detail(declined.detail)
        core: dict[str, Any] = {"detail": text} if text else {}
        if reason is not None:
            core[REASON] = reason
        # A profile can add its own members, whose names start with "ncp." (section 15, rule 2),
        # for example the term of a declined take of the lockstep profile.
        facts: dict[str, Any] = {}
        if type(declined.body) is dict:
            facts = {
                name: value
                for name, value in declined.body.items()
                if type(name) is str and name.startswith(RESERVED) and name != REASON and _plain_json(value)
            }
        try:
            # Members in the order of their names, as every NCP encoder writes them.
            response, raw_digest = _encode_reply(
                session,
                seq,
                request_id,
                key,
                "declined",
                code,
                dict(sorted({**facts, **core}.items())),
                limit=state.bound,
            )
        except Exception:  # noqa: BLE001 - members that cannot be sent leave the detail and the reason
            # Members that cannot be encoded, or that make the response larger than the session's
            # bound: decline with the detail and the reason alone, which always fit.
            response, raw_digest = _encode_reply(
                session, seq, request_id, key, "declined", code, dict(sorted(core.items()))
            )
        return response, raw_digest, Note("admitted", "declined", code, text or None)
    except Exception as error:  # noqa: BLE001 - a failure while checking ends the session (rule 12)
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ended", "owner_failure", {})
        return response, raw_digest, Note(
            "application_error",
            "ended",
            "owner_failure",
            "the application failed while it checked the body",
            error=error,
        )
    try:
        result = handler.execute(request)
    except Exception as error:  # noqa: BLE001 - any application failure ends the session
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ended", "owner_failure", {})
        return response, raw_digest, Note(
            "application_error", "ended", "owner_failure", "the application failed", True, error
        )
    try:
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ok", None, result, limit=state.bound)
        return response, raw_digest, _NOTE_OK
    except F.TooLarge as error:
        body_out = (
            {"json": error.size, "limit": error.limit} if error.json else {"size": error.size, "bound": state.bound}
        )
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ended", "result_too_large", body_out)
        return response, raw_digest, Note("admitted", "ended", "result_too_large", executed=True)
    except Exception as error:  # noqa: BLE001 - execution started; never retry a failed result conversion
        # A buffer provider or a user conversion can raise an arbitrary exception. Do not
        # call its __str__ or pass application data to the fallback encoder.
        text = "the result cannot be sent"
        response, raw_digest = _encode_reply(session, seq, request_id, key, "ended", "owner_failure", {"detail": text})
        return response, raw_digest, Note(
            "application_error", "ended", "owner_failure", text, True, error
        )


def _open(
    config: OwnerConfig,
    state: OwnerState,
    request: dict[str, Any],
    request_id: str,
    reply: Any,
    reject: Any,
    handler: Any,
) -> tuple[OwnerState, bytes, Note]:
    """Section 7.1 for an `open` request while no session is held."""

    def open_reject(code: str, text: str = "", reason: str | None = None) -> tuple[OwnerState, bytes, Note]:
        state_, response, note = reject(code, text, reason)
        return state_, response, replace(note, kind="open_rejected")

    body = request["body"]
    if request["ack"] is not None or type(body) is not dict:
        return open_reject("body_invalid", "open body")
    if not (
        {"application", "contract", "bound"}
        <= body.keys()
        <= {"application", "contract", "bound", "run", "features"}
    ):
        return open_reject("body_invalid", "open members")
    has_run = "run" in body
    run = body["run"] if has_run else None
    bound, features = body["bound"], body.get("features", {})
    if (
        type(body["application"]) is not str
        or not is_identity(body["contract"])
        or type(bound) is not int
        or (has_run and (type(run) is not str or len(run) > MAX_RUN))
        or not _features(features)
    ):
        return open_reject("body_invalid", "open member types")
    contract = next(
        (c for c in config.contracts if c.application == body["application"] and c.identity == body["contract"]),
        None,
    )
    if contract is None:
        return open_reject("contract_mismatch")
    if not F.HANDSHAKE_BOUND <= bound <= F.MAX_BOUND:
        return open_reject("bound_unacceptable")
    if state.stopping:
        return open_reject("refused", "the owner stops")
    enabled: Mapping[str, Any] = {}
    nonce = config.nonce()
    opener = getattr(handler, "open", None)
    if opener is not None:
        try:
            granted = opener(OpenInfo(request["session"], contract, run, features, nonce)) or {}
        except Refused as refusal:
            if refusal.reason is None or is_name(refusal.reason):
                return open_reject("refused", refusal.detail, refusal.reason)
            fault = ValueError("the application refused with a reason that is not a name (section 7.5)")
            state_, response, _ = open_reject("refused", "the application failed to open the session")
            return state_, response, Note(
                "application_error", "rejected", "refused", "the application failed to open the session", error=fault
            )
        except Exception as error:  # noqa: BLE001 - the owner cannot open; it says so
            state_, response, _ = open_reject("refused", "the application failed to open the session")
            return state_, response, Note(
                "application_error", "rejected", "refused", "the application failed to open the session", error=error
            )
        if not isinstance(granted, Mapping):
            return open_reject("refused", "the application returned features that are not an object")
        # Only features that the client asked for, each with parameters that are an object.
        enabled = {name: dict(params) for name, params in granted.items() if name in features and type(params) is dict}
    effective = min(bound, config.max_bound)
    try:
        # Feature parameters are plain JSON, and the client reads the `open` response with the
        # handshake bound (rule 7.1.3).
        enabled = json.loads(json.dumps(enabled, allow_nan=False))
        opened = {
            "bound": effective,
            "application": contract.application,
            "contract": contract.identity,
            "implementation": config.implementation,
            "nonce": nonce,
            "features": enabled,
        }
        response = reply("ok", None, opened, limit=F.HANDSHAKE_BOUND)
    except Exception as error:  # noqa: BLE001 - feature parameters that cannot be sent
        text = "the application granted features that cannot be sent"
        closer = getattr(handler, "close", None)
        if closer is not None:
            try:
                closer("refused")  # the application opened a session that the owner refuses
            except Exception:  # noqa: BLE001 - the session never opened
                pass
        state_, response, _ = open_reject("refused", text)
        return state_, response, Note("application_error", "rejected", "refused", text, error=error)
    new_state = OwnerState(
        session=request["session"],
        bound=effective,
        high=0,
        kept=Kept(request_id, response, F.identity(response)),
        contract=contract,
        run=run,
        nonce=nonce,
        features=enabled,
    )
    return new_state, response, Note("opened", "ok")


def refuse(config: OwnerConfig, decoded: F.Decoded, text: str = "") -> bytes:
    """The response of a server that cannot serve one more session: an `open` gets `rejected`
    with `refused`, and any other request of a session that the server does not hold gets the
    response of rule 7.3.3. Raise FrameError for a frame that is not a request."""

    class _Refusing:
        def open(self, info: OpenInfo) -> None:
            raise Refused(text or "the owner serves its largest number of sessions")

    _, response, _ = step(config, OwnerState(), decoded, _Refusing())
    return response


def _contracts(contract: Contract | Iterable[Contract]) -> tuple[Contract, ...]:
    if isinstance(contract, Contract):
        return (contract,)
    contracts = tuple(contract)
    if not all(isinstance(c, Contract) for c in contracts):
        raise TypeError("an owner takes a Contract or a sequence of Contracts")
    return contracts


class Owner:
    """The owner of one session: the state machine of `step`, its state, and an observer.

    `handle(frame)` takes one request frame and returns the response frame. It raises FrameError
    only for a bad frame, which the binding handles (section 9). Overlapping requests on
    this instance are serialized. A callback may stop, but not reenter, the owner. If even
    a terminal response cannot be kept, the owner retires and raises RuntimeError; the
    binding must discard this opening without sending a bad-frame or shutdown response.

    `contract` is a `Contract`, or several contracts of one application, for example two versions
    during an upgrade (section 7.1, rule 4.2). `check_digests=False` stops the comparison of each
    request's digest with its bytes; use it only on a pipe pair or a Unix domain socket with no
    other program between the endpoints (spec section 3, rule 5). `key` authenticates every frame
    (section 13.2). `nonce` returns a fresh nonce for each opening; tests pass a fixed source.
    """

    def __init__(
        self,
        contract: Contract | Iterable[Contract],
        handler: Any,
        *,
        max_bound: int = F.DEFAULT_BOUND,
        check_digests: bool = True,
        key: bytes | None = None,
        implementation: str = IMPLEMENTATION,
        nonce: Callable[[], str] | None = None,
        observer: Any = None,
    ) -> None:
        if key is not None and not check_digests:
            raise ValueError("an authenticated session always compares digests (section 13.2)")
        options: dict[str, Any] = {}
        if nonce is not None:
            options["nonce"] = nonce
        self.config = OwnerConfig(
            _contracts(contract),
            max_bound=max_bound,
            implementation=implementation,
            key=key,
            **options,
        )
        self.handler = handler
        self.check_digests = check_digests
        self.observer = observer if observer is not None else E.DEFAULT
        self.state = OwnerState()
        self._finished = False
        self._lock = threading.RLock()
        self._commit = threading.Lock()  # stop() must not wait for application code
        self._handling = False
        self._retired = False

    @property
    def retired(self) -> bool:
        """The opening was lost. Drop the transport; the old chain cannot certify a verdict."""
        return self._retired

    @property
    def contract(self) -> Contract:
        return self.config.contracts[0]

    @property
    def session(self) -> str | None:
        return self.state.session

    @property
    def bound(self) -> int:
        """The bound that the binding must apply to the next request."""
        return self.state.bound

    @property
    def ended(self) -> bool:
        return self._retired or self.state.ended

    @property
    def closed(self) -> bool:
        """Whether the session ended with an `ok` response to `close`."""
        return self.state.closed

    def decode(self, frame: bytes | bytearray | memoryview) -> F.Decoded:
        """Decode one request frame with the session's bound, digest rule, and key."""
        return F.decode(frame, self.state.bound, check_digest=self.check_digests, key=self.config.key)

    def handle(self, frame: bytes | bytearray | memoryview) -> bytes:
        """Handle one request frame and return the response frame."""
        with self._lock:
            if self._retired:
                raise _OpeningLost("the owner lost this opening")
            return self._handle(self.decode(frame))

    def handle_decoded(self, decoded: F.Decoded) -> bytes:
        """Handle one decoded request frame and return the response frame."""
        with self._lock:
            if self._retired:
                raise _OpeningLost("the owner lost this opening")
            return self._handle(decoded)

    def _handle(self, decoded: F.Decoded) -> bytes:
        # Serialize one opening, never all owners. A callback may stop this owner but must
        # not recursively start a second transition from the uncommitted state.
        if self._handling:
            raise RuntimeError("recursive owner transition")
        self._handling = True
        try:
            try:
                state, response, note = step(self.config, self.state, decoded, self.handler)
                with self._commit:
                    if self.state.stopping and not state.stopping:  # stop() during the callback
                        state = replace(state, stopping=True)
                    self.state = state
            except FrameError:  # bad request before admission
                raise
            except BaseException:
                # Even the terminal reply could not be committed. Never reopen admission
                # or let a binding announce bad_frame/shutdown from the pre-call chain.
                self._retired = True
                raise
            if self.observer is not E.DEFAULT or note.kind in E.REPORTED_BY_DEFAULT:
                self._observe(decoded, note)
            return response
        finally:
            self._handling = False

    def _observe(self, decoded: F.Decoded, note: Note) -> None:
        message = decoded.message
        try:
            self.observer.event(
                E.Event(
                    note.kind,
                    "owner",
                    message.get("session"),
                    message.get("seq"),
                    message.get("op"),
                    note.outcome,
                    note.code,
                    note.detail,
                    note.error,
                )
            )
        except Exception as error:  # noqa: BLE001 - diagnostics cannot change a committed response
            if self.observer is not E.DEFAULT:
                E.DEFAULT.event(
                    E.Event("application_error", "owner", self.session, detail="observer failed", error=error)
                )

    def stop(self) -> None:
        """Stop admitting requests: every later request that the owner would admit gets `ended`
        with `shutdown`, and an `open` gets `rejected` with `refused` (rules 7.3.10 and 9.2.9).
        This does not cancel or wait for a transition already in progress."""
        with self._commit:
            self.state = replace(self.state, stopping=True)

    def finish(self, reason: str = "lost") -> None:
        """Tell the handler, once, that the session ended. A binding calls it when the connection
        ends; the reason is "closed" or "ended" when the session ended by the protocol."""
        with self._lock:
            if self._finished or self.state.session is None:
                return
            if self._handling:
                raise RuntimeError("cannot finish during an owner transition")
            self._finished = True
            # A stopped opening still answers duplicates and named shutdown without
            # calling the application (rule 9.2.9). A lost live opening cannot do so.
            if not self.state.ended and not (self.state.stopping and reason == "shutdown"):
                self._retired = True
        if self.state.closed:
            reason = "closed"
        elif self.state.ended:
            reason = "ended"
        closer = getattr(self.handler, "close", None)
        if closer is None:
            return
        try:
            closer(reason)
        except Exception as error:  # noqa: BLE001 - reported, and the session is over anyway
            self.observer.event(
                E.Event("application_error", "owner", self.state.session, detail="close failed", error=error)
            )
