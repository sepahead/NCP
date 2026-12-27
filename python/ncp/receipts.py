"""Optional application contract for bounded Rounds receipt reconciliation.

Use a trusted owner-side channel mapping, not the member name supplied by a client.
A committed receipt records a successful batch return in this process. It does not
establish output delivery, external effects, or persistence through a restart.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from . import frame as F
from .client import Client, Pending, UsageError
from .contract import Contract
from .messages import CallError, ProtocolError, is_identity, is_name, is_nonce
from .owner import Declined, OpenInfo, Refused

FEATURE = "round.receipts"
OP = "reconcile"
VERSION = 1
MAX_ROWS = 65536
MAX_WINDOW = 1024


def _member(value: Any) -> bool:
    return type(value) is str and 1 <= len(value) <= 128


def _round(value: Any) -> bool:
    return type(value) is int and 1 <= value <= F.MAX_INTEGER


def _limits(window: Any, size: Any, members: int) -> bool:
    return (
        type(window) is int
        and 1 <= window <= MAX_WINDOW
        and type(size) is int
        and 0 <= size <= F.MAX_BOUND
        and (window + 1) * members <= MAX_ROWS
        and (window + 1) * members * size <= F.MAX_BOUND
    )


@dataclass(frozen=True, slots=True)
class Policy:
    """Keep the last `window` successful batches with up to `result_bytes` per member.

    Zero stores evidence only. The coordinator checks the aggregate bound including
    one staging batch. Construct a separate contract with the `reconcile` operation.
    """

    window: int
    result_bytes: int

    def __post_init__(self) -> None:
        if not _limits(self.window, self.result_bytes, 1):
            raise ValueError("invalid receipt retention limits")


@dataclass(frozen=True, slots=True)
class Ticket:
    """Save this key before waiting for the original response."""

    contract: str
    history: str
    member: str
    round: int
    request: str


@dataclass(frozen=True, slots=True)
class Receipt:
    """The prior command's evidence, not a verdict on the lookup exchange itself."""

    status: Literal["pending", "committed", "unknown"]
    retained: bool = False
    result: dict[str, Any] | None = None


def features(member: str) -> dict[str, Any]:
    """Ask for both capabilities; this name is an expectation, not authorization."""
    from . import rounds

    if not _member(member):
        raise UsageError("expected a member name")
    return {rounds.FEATURE: {"rev": [rounds.REVISION]}, FEATURE: {"version": VERSION, "member": member}}


def _grant(client: Client, member: str) -> tuple[str, str, int]:
    from . import rounds

    if not client.opened or client.ended:
        raise UsageError("open a receipt session before sending a request")
    history = rounds.report(client)["history"]
    grant = client.enabled.get(FEATURE)
    if (
        type(grant) is not dict
        or grant.keys() != {"version", "member", "step", "window", "result_bytes"}
        or type(grant["version"]) is not int
        or grant["version"] != VERSION
        or not _member(member)
        or grant["member"] != member
        or not is_name(grant["step"])
        or grant["step"] in {OP, "open", "close"}
        or grant["step"].startswith("ncp.")
        or not _limits(grant["window"], grant["result_bytes"], 1)
    ):
        raise ProtocolError("missing or mismatched round receipt grant; no operation sent")
    return history, grant["step"], grant["result_bytes"]


def start(client: Client, member: str, op: str, number: int, body: dict[str, Any]) -> tuple[Pending, Ticket]:
    """Start a round only after checking both grants. Use `client.finish(pending)` as usual."""
    history, step, _ = _grant(client, member)
    if step != op or not _round(number) or type(body) is not dict or "ncp.round" in body:
        raise UsageError("expected the negotiated step, round number and body without ncp.round")
    pending = client.start(op, {**body, "ncp.round": {"agent": member, "round": number}})
    return pending, Ticket(client.state.contract, history, member, number, pending.identity)


def lookup(client: Client, ticket: Ticket, *, include_result: bool = False) -> Receipt:
    """Inspect the exact prior request without binding, clearing evidence or reapplying it.

    On failure or invalid evidence, do not infer a verdict for the prior command.
    `include_result` asks for the prior typed result with its checked round record.
    """
    if (
        ticket.contract != client.state.contract
        or not is_nonce(ticket.history)
        or not _member(ticket.member)
        or not _round(ticket.round)
        or not is_identity(ticket.request)
        or type(include_result) is not bool
    ):
        raise UsageError("invalid receipt ticket, contract or include_result flag")
    history, _, budget = _grant(client, ticket.member)
    response = client.call(
        OP,
        {
            "history": ticket.history,
            "member": ticket.member,
            "round": ticket.round,
            "request": ticket.request,
            "include_result": include_result,
        },
    )
    try:
        return _check(response.body, ticket, history, budget, include_result)
    except ProtocolError:
        try:
            client.close()
        except (CallError, OSError, ValueError):
            pass  # preserve the evidence error, not the failed close
        raise


def _check(body: Any, ticket: Ticket, history: str, budget: int, include_result: bool) -> Receipt:
    from .rounds import RoundRecord

    invalid = ProtocolError("invalid reconcile response; no verdict on the prior command")
    if type(body) is not dict or body.get("history") != history or body.get("member") != ticket.member:
        raise invalid
    keys = {"status", "history", "member"}
    if body.get("status") == "unknown" and body.keys() == keys:
        return Receipt("unknown")
    if (
        history != ticket.history
        or type(body.get("round")) is not int
        or body["round"] != ticket.round
        or body.get("request") != ticket.request
    ):
        raise invalid
    keys.update(("round", "request"))
    if body.get("status") == "pending" and body.keys() == keys:
        return Receipt("pending")
    if body.get("status") != "committed" or type(body.get("retained")) is not bool:
        raise invalid
    if body["retained"] and budget == 0:
        raise invalid
    keys.add("retained")
    if include_result and body["retained"]:
        keys.add("result")
        RoundRecord._check(body.get("result"), ticket.request, ticket.member, ticket.round)
    if body.keys() != keys:
        raise invalid
    return Receipt("committed", body["retained"], body.get("result"))


# The coordinator owns this journal. All transitions except snapshot encoding use its
# admission lock. A row stores the request identity from the reserved slot, never a query.
_Rows = dict[str, tuple[str, bytes | None]]


class _Journal:
    def __init__(self, contract: Contract, step: str, members: int, policy: Policy) -> None:
        meta = contract.document["operations"].get(OP, {}).get("round_receipts")
        if (
            not isinstance(meta, Mapping)
            or type(meta.get("version")) is not int
            or meta != {"version": VERSION, "step": step}
            or step == OP
        ):
            raise ValueError("the contract must dedicate reconcile to round_receipts for this step")
        if type(policy) is not Policy or not _limits(policy.window, policy.result_bytes, members):
            raise ValueError("the roster and staging batch exceed the receipt limits")
        self.step, self.policy = step, policy
        self.pending: dict[str, tuple[int, str]] = {}
        self.batches: deque[tuple[int, _Rows]] = deque(maxlen=policy.window)

    def grant(self, info: OpenInfo, pin: str) -> dict[str, Any]:
        value = info.features.get(FEATURE)
        if (
            type(value) is not dict
            or type(value.get("version")) is not int
            or value != {"version": VERSION, "member": pin}
        ):
            raise Refused("this channel requires the matching round receipt feature")
        return {
            "version": VERSION,
            "member": pin,
            "step": self.step,
            "window": self.policy.window,
            "result_bytes": self.policy.result_bytes,
        }

    @staticmethod
    def validate(body: Any, pin: str) -> None:
        if (
            type(body) is not dict
            or body.keys() != {"history", "member", "round", "request", "include_result"}
            or body["member"] != pin
            or not is_nonce(body["history"])
            or not _round(body["round"])
            or not is_identity(body["request"])
            or type(body["include_result"]) is not bool
        ):
            raise Declined("reconcile needs the channel member and a complete receipt key")

    def snapshot(self, applied: list[tuple[str, Any]]) -> _Rows:
        rows: _Rows = {}
        for agent, slot in applied:
            try:
                data = F.encode({"body": slot.result}, limit=self.policy.result_bytes)
            except F.TooLarge:
                data = None
            if data is not None:
                # Send the same immutable values we journaled, not an alias of an
                # application's mutable output buffer that a later step could overwrite.
                slot.result = F.decode(data, len(data)).message["body"]
            rows[agent] = slot.request, data
        return rows

    def publish(self, number: int, rows: _Rows | None) -> None:
        if rows is not None:
            self.batches.append((number, rows))
        self.pending.clear()

    def read(self, history: str, member: str, query: dict[str, Any]) -> tuple[dict[str, Any], bytes | None]:
        base = {"history": history, "member": member}
        if history == query["history"]:
            pending = self.pending.get(member)
            if pending == (query["round"], query["request"]):
                return {**base, "status": "pending", "round": pending[0], "request": pending[1]}, None
            for number, rows in reversed(self.batches):
                if number == query["round"] and member in rows:
                    request, data = rows[member]
                    if query["request"] == request:
                        return (
                            {
                                **base,
                                "status": "committed",
                                "round": number,
                                "request": request,
                                "retained": data is not None,
                            },
                            data if query["include_result"] else None,
                        )
                    break
        return {**base, "status": "unknown"}, None
