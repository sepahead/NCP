"""The rounds profile, revision 3 (spec/NCP-2-ROUNDS.md): one owner applies the requests of many
agents in rounds, in a fixed order, and tells each agent which requests each round applied."""

from __future__ import annotations

import math
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from . import frame as F
from .client import Client, Result
from .contract import Contract
from .messages import ProtocolError, is_nonce
from .owner import Declined, OpenInfo, Owner, Request

FEATURE = "ncp.rounds"
ROUND = "ncp.round"
RECORD = "ncp.round_record"
MAX_NAME = 128
# The revision of the profile that this module speaks (specification, section 17, rule 1).
REVISION = 3
# The parameters with which a client asks for the profile in its `open` request:
# `ncp.Client(channel, contract, features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS})`.
PARAMETERS: dict[str, Any] = {"rev": [REVISION]}

# The reasons of the declines of the profile (profile, rule 4.1; specification, section 7.5).
NO_FEATURE = "ncp.rounds.feature"  # body_invalid: the session did not enable the profile
UNKNOWN_MEMBER = "ncp.rounds.member"  # body_invalid: the agent is not a member
STOPPED = "ncp.rounds.stopped"  # conflict; facts {"failed": K}
BOUND = "ncp.rounds.bound"  # conflict: the session or the member is bound to another
EXCLUDED = "ncp.rounds.excluded"  # conflict; facts {"missed": K}
NOT_OPEN = "ncp.rounds.round"  # conflict; facts {"next": K + 1}
DUPLICATE = "ncp.rounds.duplicate"  # conflict
REASONS = (NO_FEATURE, UNKNOWN_MEMBER, STOPPED, BOUND, EXCLUDED, NOT_OPEN, DUPLICATE)

Step = Callable[[int, list[tuple[str, Any]]], dict[str, dict[str, Any]]]


class _Slot:
    """One agent's request in the open round."""

    __slots__ = ("request", "body", "result", "failed", "done")

    def __init__(self, request: str) -> None:
        self.request = request  # the identity of the request
        self.body: Any = None
        self.result: dict[str, Any] | None = None
        self.failed = False
        self.done = threading.Event()  # set when the round has closed


class Rounds:
    """Serve many agents in rounds (spec/NCP-2-ROUNDS.md).

    Each agent has its own session. Each request of operation `op` names its agent and its round
    in the body member "ncp.round": {"agent": NAME, "round": K}. Round K opens when the owner
    accepts the first request for it. It closes when every member that is not excluded has a
    request in it, or `deadline` seconds after it opened. Then `step(K, inputs)` runs once:
    `inputs` lists (agent, body) for the requests of the round, in the order of `members`, and
    `step` returns a dict that maps each of these agents to its result, a JSON object. Each agent
    receives its result with the member "ncp.round_record": the round, the agents whose requests
    the round applied, the identities of those requests, and the members that missed the round.

    Each agent's client asks for the feature: `features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}`.
    The `open` response reports the revision, the last round that closed, and the history
    identity, which a restart changes.

    A member without a request in a round when it closes is excluded from every later round, so
    an agent that stops delays the others once, by at most one deadline. A request that breaks a
    rule of the profile is declined with a reason (profile, rule 4.1): it never runs, and the
    agent's session goes on. When an agent's session ends, the member is free for a new session.
    If `step` raises or returns a wrong result, every session of the round ends with
    `owner_failure`, the exception is kept in `error`, and every later request is declined.

    Serve the sessions with a server that runs each session in its own thread, for example
    `UnixServer(rounds.owner, path)`: a request waits in its session's thread until its round
    closes.
    """

    def __init__(
        self,
        contract: Contract,
        op: str,
        members: Iterable[str],
        step: Step,
        *,
        deadline: float,
        max_bound: int = F.DEFAULT_BOUND,
        check_digests: bool = True,
        key: bytes | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        names = tuple(members)
        if (
            not names
            or len(set(names)) != len(names)
            or not all(type(name) is str and 1 <= len(name) <= MAX_NAME for name in names)
        ):
            raise ValueError(f"members: one or more distinct names of 1 to {MAX_NAME} characters")
        if not (
            isinstance(deadline, (int, float))
            and not isinstance(deadline, bool)
            and math.isfinite(deadline)
            and deadline > 0
        ):
            raise ValueError("deadline must be a finite positive number")
        if op not in contract.operations:
            raise ValueError(f"the contract has no operation {op!r}")
        self.contract, self.op = contract, op
        self.members, self.step, self.deadline = names, step, deadline
        self.max_bound, self.check_digests, self.key, self.clock = max_bound, check_digests, key, clock
        self.closed = 0  # the last round that closed
        self.history = secrets.token_hex(16)  # new at every start (profile, rule 4.9)
        self.excluded: dict[str, int] = {}  # member -> the round that it missed
        self.error: BaseException | None = None  # set when a step failed; no later round runs
        self._members = frozenset(names)
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._sessions: dict[str, _AgentHandler] = {}
        self._slots: dict[str, _Slot] = {}  # the open round's requests, reserved or added
        self._pending = 0  # requests of the open round that are reserved but not yet added
        self._opened = 0.0  # clock() when round closed + 1 opened, if it has slots

    def owner(self) -> Owner:
        """A new owner for one agent's session."""
        return Owner(
            self.contract,
            _AgentHandler(self),
            max_bound=self.max_bound,
            check_digests=self.check_digests,
            key=self.key,
        )

    def _report(self, info: OpenInfo) -> dict[str, Any] | None:
        """The parameters of the feature for an `open` that asks for this revision (rule 3.2)."""
        parameters = info.features.get(FEATURE)
        revisions = parameters.get("rev") if type(parameters) is dict else None
        if type(revisions) is not list or not any(type(r) is int and r == REVISION for r in revisions):
            return None
        with self._lock:
            return {"rev": REVISION, "closed": self.closed, "history": self.history}

    def _accept(self, handler: _AgentHandler, request: Request) -> None:
        """Validate a request and reserve its place in the open round. The owner executes every
        request that it validated, so a reserved place is filled at once by `_wait`."""
        if request.op != self.op:
            if request.op.startswith(FEATURE + "."):
                raise Declined(f"operation: the rounds profile defines no operation {request.op}", code="unknown_op")
            raise Declined(f"operation: rounds handles only {self.op}", code="body_invalid")
        if FEATURE not in request.features:
            raise Declined(f"feature: the session did not enable {FEATURE}", reason=NO_FEATURE)
        body = request.body
        member = body.get(ROUND) if type(body) is dict else None
        if (
            type(member) is not dict
            or member.keys() != {"agent", "round"}
            or type(member["agent"]) is not str
            or type(member["round"]) is not int
            or member["round"] < 1
        ):
            raise Declined('member: the body needs "ncp.round": {"agent": NAME, "round": K}, K an integer from 1')
        agent, number = member["agent"], member["round"]
        if agent not in self._members:
            raise Declined("member: unknown agent", reason=UNKNOWN_MEMBER)
        with self._cond:
            # Decide expiry and new admission under one lock (profile, section 5): an open round
            # whose deadline has passed closes before any late caller can enter it, after any
            # request reserved before the deadline finishes entering `_wait`.
            while self._slots and self.clock() >= self._opened + self.deadline:
                if self._pending == 0:
                    self._close(self.closed + 1)
                else:
                    self._cond.wait()
            if self.error is not None:
                raise Declined(f"stopped: a step failed in round {self.closed}; the rounds have stopped",
                               code="conflict", reason=STOPPED, body={FEATURE: {"failed": self.closed}})
            if handler.agent is not None and handler.agent != agent:
                raise Declined("bound: this session belongs to another agent", code="conflict", reason=BOUND)
            if agent in self.excluded:
                missed = self.excluded[agent]
                raise Declined(f"excluded: the agent missed round {missed}", code="conflict", reason=EXCLUDED,
                               body={FEATURE: {"missed": missed}})
            if self._sessions.get(agent, handler) is not handler:
                raise Declined("bound: the agent has another session", code="conflict", reason=BOUND)
            if number != self.closed + 1:
                raise Declined(f"round: round {number} is not open; the next round is {self.closed + 1}",
                               code="conflict", reason=NOT_OPEN, body={FEATURE: {"next": self.closed + 1}})
            if agent in self._slots:  # unreachable: one session, one request at a time
                raise Declined("duplicate: the agent already has a request in this round", code="conflict",
                               reason=DUPLICATE)
            self._sessions[agent] = handler
            handler.agent = agent
            if not self._slots:
                self._opened = self.clock()
            self._slots[agent] = _Slot(request.identity)
            self._pending += 1

    def _wait(self, handler: _AgentHandler, body: Any) -> dict[str, Any]:
        """Add a validated request to its round, wait until the round closes, and return the
        agent's result with the record."""
        with self._cond:
            number = self.closed + 1
            slot = self._slots[handler.agent]  # type: ignore[index]
            slot.body = body
            self._pending -= 1
            self._close_if_ready(number)
            if self._pending == 0:
                self._cond.notify_all()
            deadline = self._opened + self.deadline
        # Each request waits on its own event, so that a closed round wakes its requests without
        # making them queue for the lock.
        while not slot.done.is_set():
            remaining = deadline - self.clock()
            if remaining > 0:
                slot.done.wait(remaining)
                continue
            with self._cond:
                if not slot.done.is_set():
                    self._close_if_ready(number)
            # After the deadline, a round stays open only while a reserved request is being
            # added, and the thread that adds it closes the round.
            slot.done.wait()
        if slot.failed:
            raise RuntimeError(f"the step of round {number} failed") from self.error
        assert slot.result is not None
        return slot.result

    def _release(self, handler: _AgentHandler) -> None:
        """The session of `handler` ended: its member may take a new session."""
        with self._lock:
            if handler.agent is not None and self._sessions.get(handler.agent) is handler:
                del self._sessions[handler.agent]

    def _close_if_ready(self, number: int) -> None:
        """Close round `number` if every member that is not excluded has a request in it, or if
        its deadline has passed; never while a reserved request is not yet added. Needs the lock."""
        if self._pending == 0 and (
            len(self._slots) + len(self.excluded) == len(self.members) or self.clock() >= self._opened + self.deadline
        ):
            self._close(number)

    def _close(self, number: int) -> None:
        applied = [(agent, self._slots[agent]) for agent in self.members if agent in self._slots]
        missing = [agent for agent in self.members if agent not in self._slots and agent not in self.excluded]
        for agent in missing:
            self.excluded[agent] = number
        try:
            results = self.step(number, [(agent, slot.body) for agent, slot in applied])
            if type(results) is not dict or results.keys() != {agent for agent, _ in applied}:
                raise TypeError("step must return one result for each agent of the round")
            record = {
                "round": number,
                "agents": [agent for agent, _ in applied],
                "requests": F.Array("u8", (len(applied), 32), b"".join(bytes.fromhex(s.request) for _, s in applied)),
                "missing": missing,
            }
            for agent, slot in applied:
                result = results[agent]
                if type(result) is not dict or RECORD in result:
                    raise TypeError(f"the result for {agent} must be an object without {RECORD}")
                slot.result = {**result, RECORD: record}  # the record is shared and never changed
        except Exception as error:  # noqa: BLE001 - any failure of the step stops the rounds
            self.error = error
            for _, slot in applied:
                slot.failed = True
        self.closed = number
        self._slots = {}
        for _, slot in applied:
            slot.done.set()
        self._cond.notify_all()


class _AgentHandler:
    """The handler of one agent's session."""

    def __init__(self, rounds: Rounds) -> None:
        self.rounds = rounds
        self.agent: str | None = None

    def open(self, info: OpenInfo) -> dict[str, Any]:
        report = self.rounds._report(info)
        return {} if report is None else {FEATURE: report}

    def validate(self, request: Request) -> None:
        self.rounds._accept(self, request)

    def execute(self, request: Request) -> Any:
        return self.rounds._wait(self, request.body)

    def close(self, reason: str) -> None:
        self.rounds._release(self)


def report(client: Client) -> dict[str, Any]:
    """The report of the `open` response (profile, rule 3.2): the revision, the last round that
    closed when the owner answered, and the history identity. Raise ProtocolError if the owner did
    not enable this revision of the profile."""
    granted = client.enabled.get(FEATURE)
    if (
        type(granted) is not dict
        or type(granted.get("rev")) is not int
        or granted["rev"] != REVISION
        or type(granted.get("closed")) is not int
        or granted["closed"] < 0
        or not is_nonce(granted.get("history"))
    ):
        raise ProtocolError(f"the owner did not enable {FEATURE} (revision {REVISION} of the profile)")
    return granted


@dataclass(frozen=True)
class RoundRecord:
    """The record of one round, as an agent received it (spec/NCP-2-ROUNDS.md)."""

    round: int
    agents: tuple[str, ...]
    requests: tuple[str, ...]  # the identities of the applied requests, in the order of agents
    missing: tuple[str, ...]

    @classmethod
    def of(cls, result: Result, agent: str, *, expected_round: int | None = None) -> RoundRecord:
        """Read the record of a round response, and check that it lists the request that
        `result` answers as the request of `agent`. Raise ProtocolError otherwise."""
        record = result.body.get(RECORD) if type(result.body) is dict else None
        if type(record) is not dict or record.keys() != {"round", "agents", "requests", "missing"}:
            raise ProtocolError("the response has no round record")
        number, agents, requests, missing = record["round"], record["agents"], record["requests"], record["missing"]
        if (
            type(number) is not int
            or number < 1
            or (expected_round is not None and number != expected_round)
            or type(agents) is not list
            or not all(type(name) is str and 1 <= len(name) <= MAX_NAME for name in agents)
            or len(set(agents)) != len(agents)
            or type(missing) is not list
            or not all(type(name) is str and 1 <= len(name) <= MAX_NAME for name in missing)
            or len(set(missing)) != len(missing)
            or set(agents) & set(missing)
            or not isinstance(requests, F.Array)
            or requests.dtype != "u8"
            or tuple(requests.shape) != (len(agents), 32)
        ):
            raise ProtocolError("bad round record")
        data = bytes(requests.data)
        identities = tuple(data[i : i + 32].hex() for i in range(0, len(data), 32))
        if agent not in agents or identities[agents.index(agent)] != result.request:
            raise ProtocolError("the round record does not list this request as the agent's")
        return cls(number, tuple(agents), identities, tuple(missing))
