"""Messages, outcomes, and codes (specification sections 6 and 7.4 to 7.5).

spec/ncp2-rules.json states the same codes as data; scripts/check_ncp2_rules.py keeps this module
equal to it.
"""

from __future__ import annotations

import enum
import re
from typing import Any, TypeGuard

from . import frame as F
from .frame import FrameError

PROTOCOL = 2
OUTCOMES = ("ok", "declined", "rejected", "ended")
MAX_NAME = 64
MAX_RUN = 256
MAX_DETAIL = 256
MAX_FEATURES = 32

# Codes of a rejected frame: the owner did not admit it.
REJECTION_CODES = frozenset(
    {
        "wrong_protocol",
        "not_open",
        "wrong_session",
        "seq_conflict",
        "seq_stale",
        "seq_gap",
        "session_ended",
        "ack_missing",
        "ack_mismatch",
        "already_open",
        # in reply to open
        "body_invalid",
        "contract_mismatch",
        "bound_unacceptable",
        "refused",
    }
)
# Codes of a declined request: admitted, not executed, never executed.
DECLINE_CODES = frozenset({"unknown_op", "body_invalid", "conflict"})
# The codes with which an application declines a request (rule 7.3.12): no state of the owner
# accepts the body, or the owner's current state does not permit the request.
APPLICATION_DECLINE_CODES = ("body_invalid", "conflict")
# The member of a response body that names a reason for programs (section 7.5).
REASON = "ncp.reason"
# Codes of an ending response, with whether the request executed.
ENDING_CODES = {
    "result_too_large": "yes",
    "owner_failure": "unknown",
    "session_expired": "unknown",
    "shutdown": "no",
    "bad_frame": "no",
}
# Codes that a client reports for local events (spec/ncp2-rules.json, local_codes).
LOCAL_CODES = frozenset({"local.timeout", "local.closed", "local.protocol", "local.bad_frame"})

_SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
_NAME = re.compile(r"[a-z][a-z0-9_.-]{0,63}\Z")
_IDENTITY = re.compile(r"[0-9a-f]{64}\Z")
_NONCE = re.compile(r"[0-9a-f]{32}\Z")
_CODE = re.compile(r"[a-z_]{1,64}\Z")
_STREAM = re.compile(r"[A-Za-z0-9_./-]{1,256}\Z")
_SESSION_MATCH = _SESSION.match
_NAME_MATCH = _NAME.match
_IDENTITY_MATCH = _IDENTITY.match
_NONCE_MATCH = _NONCE.match
_CODE_MATCH = _CODE.match
_STREAM_MATCH = _STREAM.match
_REQUEST_MEMBERS = frozenset({"ncp", "session", "seq", "op", "ack", "body"})
_REQUEST_MEMBERS_ATT = frozenset({"ncp", "session", "seq", "op", "ack", "body", "att"})
_RESPONSE_MEMBERS = frozenset({"ncp", "session", "seq", "request", "outcome", "code", "body"})
_RESPONSE_MEMBERS_ATT = frozenset({"ncp", "session", "seq", "request", "outcome", "code", "body", "att"})
_STREAM_MEMBERS = frozenset({"ncp", "stream", "seq", "prev", "contract", "body"})
_STREAM_MEMBERS_ATT = frozenset({"ncp", "stream", "seq", "prev", "contract", "body", "att"})
_OUTCOMES_SET = frozenset(OUTCOMES)


class CallError(Exception):
    """A call that returned no result: `Declined`, `Rejected`, or `Ended`. `code` is the owner's
    code, or a local code of spec/ncp2-rules.json; `body` is the response body, if any."""

    code: str
    body: Any


class ProtocolError(Exception):
    """A peer broke a rule of a profile or of a contract, outside the exchange rules of section 7:
    for example a round record that does not list the agent's request."""


class Executed(enum.StrEnum):
    """Whether a request executed, as far as the client can know (spec section 7.7, property 7)."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


def executed(code: str) -> Executed:
    """Whether the request named by an `ended` response executed. A code that this version does
    not know gives UNKNOWN (spec section 7.5)."""
    return Executed(ENDING_CODES.get(code, "unknown"))


def is_identity(value: Any) -> TypeGuard[str]:
    return type(value) is str and len(value) == 64 and _IDENTITY_MATCH(value) is not None


def is_session(value: Any) -> TypeGuard[str]:
    return type(value) is str and len(value) == 36 and _SESSION_MATCH(value) is not None


def is_name(value: Any) -> TypeGuard[str]:
    """An operation name, feature name, or stream type name (spec section 6)."""
    return type(value) is str and _NAME_MATCH(value) is not None


def reason_of(body: Any) -> str | None:
    """The reason that a response body names in its member `ncp.reason` (section 7.5), or None if
    it names none. A value that is not a name is no reason: the client then acts on the code alone."""
    value = body.get(REASON) if type(body) is dict else None
    return value if is_name(value) else None


def is_nonce(value: Any) -> TypeGuard[str]:
    return type(value) is str and len(value) == 32 and _NONCE_MATCH(value) is not None


def feature_of(op: str) -> str | None:
    """The feature that a feature operation belongs to (section 15, rule 3): `F` for an operation
    `F.N` whose `F` starts with `ncp.` and whose `N` has no `.`; otherwise None. `ncp.ping` is no
    feature operation."""
    feature, dot, name = op.rpartition(".")
    return feature if dot and name and feature.startswith("ncp.") else None


def is_code(value: Any) -> TypeGuard[str]:
    return type(value) is str and _CODE_MATCH(value) is not None


def is_stream(value: Any) -> TypeGuard[str]:
    return type(value) is str and _STREAM_MATCH(value) is not None


def _counter(value: Any) -> bool:
    """A non-negative integer: JSON's integers decode to int, and bool is not one."""
    return type(value) is int and value >= 0


def foreign(message: dict[str, Any]) -> bool:
    """Whether a message is a request of another protocol version (section 6.1): `ncp` is a
    non-negative integer other than 2, `session` is a session identifier, and `seq` is a sequence
    number. It is not a bad frame, whatever its other members: the owner rejects it with
    `wrong_protocol` (rule 7.3.2)."""
    ncp = message.get("ncp")
    return (
        type(ncp) is int
        and ncp >= 0
        and ncp != PROTOCOL
        and is_session(message.get("session"))
        and _counter(message.get("seq"))
    )


def check_request(
    message: dict[str, Any],
    *,
    known_session: str | None = None,
    known_ack: str | None = None,
    known_ops: frozenset[str] | None = None,
) -> None:
    """Raise FrameError unless the message has the request form of section 6.1."""
    keys = message.keys()
    n = len(keys)
    if not ((n == 6 and keys == _REQUEST_MEMBERS) or (n == 7 and keys == _REQUEST_MEMBERS_ATT)):
        raise FrameError("request members")
    ncp_v = message["ncp"]
    seq = message["seq"]
    session = message["session"]
    op = message["op"]
    ack = message["ack"]
    if not (
        type(ncp_v) is int
        and ncp_v >= 0
        and type(seq) is int
        and seq >= 0
        and (
            (known_session is not None and session == known_session)
            or (type(session) is str and len(session) == 36 and _SESSION_MATCH(session) is not None)
        )
        and (
            (known_ops is not None and type(op) is str and op in known_ops)
            or (type(op) is str and _NAME_MATCH(op) is not None)
        )
        and (
            ack is None
            or (known_ack is not None and ack == known_ack)
            or (type(ack) is str and len(ack) == 64 and _IDENTITY_MATCH(ack) is not None)
        )
    ):
        raise FrameError("request member types")


def check_response(
    message: dict[str, Any],
    *,
    known_session: str | None = None,
    known_request: str | None = None,
) -> None:
    """Raise FrameError unless the message has the response form of section 6.2."""
    keys = message.keys()
    n = len(keys)
    if not ((n == 7 and keys == _RESPONSE_MEMBERS) or (n == 8 and keys == _RESPONSE_MEMBERS_ATT)):
        raise FrameError("response members")
    ncp_v = message["ncp"]
    outcome = message["outcome"]
    if type(ncp_v) is not int or ncp_v < 0 or type(outcome) is not str or outcome not in _OUTCOMES_SET:
        raise FrameError("response member types")
    code = message["code"]
    session = message["session"]
    seq = message["seq"]
    req = message["request"]
    names = (
        type(seq) is int
        and seq >= 0
        and (
            (known_session is not None and session == known_session)
            or (type(session) is str and len(session) == 36 and _SESSION_MATCH(session) is not None)
        )
        and (
            (known_request is not None and req == known_request)
            or (type(req) is str and len(req) == 64 and _IDENTITY_MATCH(req) is not None)
        )
    )
    if outcome == "ok":
        valid = code is None and names
    elif outcome == "ended":
        nameless = session is None and seq is None and req is None
        valid = (
            type(code) is str
            and _CODE_MATCH(code) is not None
            and type(message["body"]) is dict
            and (names or nameless)
        )
    else:
        valid = (type(code) is str and _CODE_MATCH(code) is not None) and type(message["body"]) is dict and names
    if not valid:
        raise FrameError("response member types")


def check_stream_message(message: dict[str, Any]) -> None:
    """Raise FrameError unless the message has the stream form of section 6.3."""
    keys = message.keys()
    n = len(keys)
    if not ((n == 6 and keys == _STREAM_MEMBERS) or (n == 7 and keys == _STREAM_MEMBERS_ATT)):
        raise FrameError("stream message members")
    seq, prev = message["seq"], message["prev"]
    if not (
        type(message["ncp"]) is int
        and message["ncp"] == PROTOCOL
        and is_stream(message["stream"])
        and type(seq) is int
        and seq >= 1
        and is_identity(message["contract"])
        and ((seq == 1 and prev is None) or (seq > 1 and is_identity(prev)))
    ):
        raise FrameError("stream message member types")


def kind(message: dict[str, Any]) -> str:
    """"request", "response", "stream", or "other", from the members of a decoded message."""
    keys = message.keys() - {"att"}
    if keys == _REQUEST_MEMBERS:
        return "request"
    if keys == _RESPONSE_MEMBERS:
        return "response"
    if keys == _STREAM_MEMBERS:
        return "stream"
    return "other"


def detail(text: Any) -> str:
    """A detail member for a response body: at most 256 characters, always encodable as UTF-8.
    A text that a frame cannot carry, such as one with an unpaired surrogate, never stops the
    response."""
    rendered = str(text)
    return rendered.encode("utf-8", "replace").decode("utf-8")[:MAX_DETAIL]


def nameless_response(
    code: str, *, key: bytes | None = None, session: str | None = None, kept: str | None = None
) -> bytes:
    """The response of the byte-stream binding that names no request (section 6.2): the bad-frame
    response (rule 9.1.3) and the shutdown response (rule 9.1.9). Its body binds it to the
    owner's chain: the session that the owner holds and the identity of its kept response, or an
    empty object when the owner holds no session."""
    body = {"session": session, "kept": kept} if session is not None and kept is not None else {}
    return F.encode(
        {
            "ncp": PROTOCOL,
            "session": None,
            "seq": None,
            "request": None,
            "outcome": "ended",
            "code": code,
            "body": body,
        },
        key=key,
    )


def bad_frame_response(*, key: bytes | None = None, session: str | None = None, kept: str | None = None) -> bytes:
    """The response a byte-stream owner sends for a bad frame before it closes (rule 9.1.3)."""
    return nameless_response("bad_frame", key=key, session=session, kept=kept)


def shutdown_response(*, key: bytes | None = None, session: str | None = None, kept: str | None = None) -> bytes:
    """The response a byte-stream owner sends when it stops a session (rule 9.1.9)."""
    return nameless_response("shutdown", key=key, session=session, kept=kept)


def nameless_binding(session: str | None, kept: str | None) -> dict[str, str]:
    """The members that bind a nameless response to an owner's chain, as keyword arguments."""
    return {"session": session, "kept": kept} if session is not None and kept is not None else {}
