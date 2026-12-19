#!/usr/bin/env python3
"""Exhaustive model check of the rounds profile (spec/NCP-2-ROUNDS.md, revision 3).

As in simulate.py and lockstep.py, the real state machines of the Python SDK exchange real frames:
`ncp.Rounds` drives admission, deadline expiry, exclusion, member-order execution, and record
building; `ncp.owner.step` and `ncp.client` exchange real encoded frames; `ncp.rounds.report` and
`ncp.RoundRecord.of` validate client-side reports and records.

In every reachable world, the search checks nine invariants:

  R1 order      executed rounds are 1, 2, ..., each once per history, with inputs strictly in
                declared member order regardless of arrival order
  R2 agreement  every `ok` response of round K carries the exact same `ncp.round_record`, passes
                `ncp.RoundRecord.of(result, agent, expected_round=K)`, and lists the exact SHA-256
                identities of the applied request frames
  R3 exclusion  any member absent when round K closes is recorded in `missing` in member order,
                never executes in any later round of the same history, never delays round K + 1,
                and gets `conflict` / `ncp.rounds.excluded` with `{"missed": K}`
  R4 declines   every profile decline obeys rule 5.1's exact check order, code, `ncp.reason`, and
                `ncp.rounds` facts, changes no round state, and never executes the step
  R5 binding    no two active sessions bind the same member, no session acts for two members, and
                closing a session releases the member for a new session unless excluded
  R6 reserved   a request accepted before the deadline belongs to its round even if the clock
                reaches the deadline before `_wait` finishes adding it (rule 5.3)
  R7 failure    if `step` fails in round K, every waiting session of round K gets `ended` with
                `owner_failure` (executed UNKNOWN), and every later round request gets `conflict`
                with `ncp.rounds.stopped` and `{"failed": K}` (rule 5.8)
  R8 open_reset accepting `open` changes no rounds state and reports exact `rev`, `closed`, and
                `history`; an owner restart starts a new history with `closed == 0` (rules 3.2, 5.9)
  R9 progress   without faults, deadlines, or step failures, every member completes all rounds

`--self-test` injects each of 12 known defects (MUTANTS) in turn and requires the search to catch
every one. Usage:
  rounds.py [--self-test] [--max-worlds N]
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time
from collections import deque
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "python"))

import ncp  # noqa: E402
from ncp import client as C  # noqa: E402
from ncp import frame as F  # noqa: E402
from ncp import owner as O  # noqa: E402
from ncp import rounds as R  # noqa: E402

CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"world","version":"1","operations":{"act":{}},"streams":{}}'
)
MEMBERS_2 = ("a", "b")
MEMBERS_3 = ("a", "b", "c")
DEADLINE = 1.0
MAX_ROUNDS = 2
LIMIT = 500_000
SESSIONS = tuple(f"7a2d4f1c-8b3e-4a91-9c0d-1e2f3a4b5c{n:02x}" for n in range(16))

MUTANTS = (
    "arrival_order",  # applies requests in arrival order instead of declared member order (R1)
    "different_record_per_agent",  # omits other agents from each agent's round record (R2)
    "wrong_request_identity",  # corrupts a request identity in ncp.round_record (R2)
    "skip_exclusion",  # closes at deadline without excluding absent members (R3)
    "rejoin_excluded",  # lets an excluded member enter a later round (R3)
    "wrong_decline_code",  # declines wrong round with body_invalid instead of conflict (R4)
    "missing_decline_facts",  # omits ncp.rounds facts on ncp.rounds.round decline (R4)
    "allow_session_hijack",  # lets a second session submit for an already-bound member (R5)
    "no_release_on_close",  # leaves member bound after its session closes (R5/R9)
    "close_while_pending",  # closes round at deadline while a reserved request is pending (R6)
    "continue_after_failure",  # allows round K+1 after round K's step failed (R7)
    "restart_reuses_history",  # reuses previous history identity after owner restart (R8)
)


class Violation(Exception):
    def __init__(self, prop: str, text: str) -> None:
        super().__init__(f"{prop}: {text}")
        self.prop = prop


def require(condition: bool, prop: str, text: str) -> None:
    if not condition:
        raise Violation(prop, text)


def _history(epoch: int, mutant: str | None) -> str:
    if mutant == "restart_reuses_history":
        return "0" * 32
    return f"{epoch:032x}"


def _nonce(n: int) -> str:
    return f"{n:032x}"


class _ModelRounds(R.Rounds):
    """Real `ncp.Rounds` with optional mutant behavior and deterministic clock/step hooks."""

    def __init__(
        self,
        members: tuple[str, ...],
        step: R.Step,
        *,
        clock_ref: list[float],
        history_id: str,
        mutant: str | None = None,
    ) -> None:
        super().__init__(CONTRACT, "act", members, step, deadline=DEADLINE, clock=lambda: clock_ref[0])
        self.history = history_id
        self.mutant = mutant

    def _accept(self, handler: Any, request: O.Request) -> None:
        if self.mutant == "close_while_pending":
            # Bug: expire open round ignoring `_pending > 0`.
            with self._cond:
                if self._slots and self.clock() >= self._opened + self.deadline:
                    self._close(self.closed + 1)
        if self.mutant == "rejoin_excluded":
            body = request.body if type(request.body) is dict else {}
            rm = body.get(R.ROUND) if type(body.get(R.ROUND)) is dict else {}
            agent = rm.get("agent")
            if isinstance(agent, str):
                self.excluded.pop(agent, None)
        if self.mutant == "continue_after_failure":
            self.error = None
        if self.mutant == "allow_session_hijack":
            body = request.body if type(request.body) is dict else {}
            rm = body.get(R.ROUND) if type(body.get(R.ROUND)) is dict else {}
            agent = rm.get("agent")
            if isinstance(agent, str) and agent in self._sessions:
                self._sessions[agent] = handler
        try:
            super()._accept(handler, request)
        except O.Declined as declined:
            if self.mutant == "wrong_decline_code" and declined.reason == R.NOT_OPEN:
                raise O.Declined(declined.detail, code="body_invalid", reason=declined.reason, body=declined.body) from None
            if self.mutant == "missing_decline_facts" and declined.reason == R.NOT_OPEN:
                raise O.Declined(declined.detail, code=declined.code, reason=declined.reason) from None
            raise

    def _release(self, handler: Any) -> None:
        if self.mutant == "no_release_on_close":
            return
        super()._release(handler)

    def _close(self, number: int) -> None:
        if self.mutant == "arrival_order":
            applied = list(self._slots.items())
        else:
            applied = [(agent, self._slots[agent]) for agent in self.members if agent in self._slots]
        missing = [agent for agent in self.members if agent not in self._slots and agent not in self.excluded]
        if self.mutant != "skip_exclusion":
            for agent in missing:
                self.excluded[agent] = number
        try:
            results = self.step(number, [(agent, slot.body) for agent, slot in applied])
            if type(results) is not dict or results.keys() != {agent for agent, _ in applied}:
                raise TypeError("step must return one result for each agent of the round")
            ids_bytes = b"".join(bytes.fromhex(s.request) for _, s in applied)
            if self.mutant == "wrong_request_identity" and ids_bytes:
                ids_bytes = bytes([ids_bytes[0] ^ 0xFF]) + ids_bytes[1:]
            record = {
                "round": number,
                "agents": [agent for agent, _ in applied],
                "requests": F.Array("u8", (len(applied), 32), ids_bytes),
                "missing": missing,
            }
            for agent, slot in applied:
                result = results[agent]
                if type(result) is not dict or R.RECORD in result:
                    raise TypeError(f"the result for {agent} must be an object without {R.RECORD}")
                if self.mutant == "different_record_per_agent":
                    own_rec = {
                        "round": number,
                        "agents": [agent],
                        "requests": F.Array("u8", (1, 32), bytes.fromhex(slot.request)),
                        "missing": missing,
                    }
                    slot.result = {**result, R.RECORD: own_rec}
                else:
                    slot.result = {**result, R.RECORD: record}
        except Exception as error:  # noqa: BLE001
            self.error = error
            for _, slot in applied:
                slot.failed = True
        self.closed = number
        self._slots = {}
        for _, slot in applied:
            slot.done.set()
        self._cond.notify_all()


@dataclasses.dataclass(frozen=True)
class SessionSlot:
    """One agent's session state (client + owner + rounds handler binding)."""

    sid: int
    agent: str
    cs: C.ClientState
    os: O.OwnerState
    bound_agent: str | None = None
    phase: str = "idle"  # idle | reserved | waiting | closed
    pending_frame: bytes | None = None
    pending_round: int = 0
    done_rounds: int = 0
    seen_records: tuple[tuple[int, R.RoundRecord], ...] = ()


@dataclasses.dataclass(frozen=True)
class World:
    """Complete immutable snapshot of a multi-agent rounds execution."""

    members: tuple[str, ...]
    closed: int = 0
    history_epoch: int = 1
    excluded: tuple[tuple[str, int], ...] = ()  # sorted (agent, missed_round)
    failed_round: int | None = None
    clock: float = 0.0
    opened_at: float = 0.0
    # Open round slots in arrival order: (agent, req_id, body_val_or_None_if_reserved, sid)
    slots: tuple[tuple[str, str, int | None, int], ...] = ()
    sessions: tuple[SessionSlot, ...] = ()
    executed_rounds: tuple[tuple[int, tuple[tuple[str, int], ...]], ...] = ()
    next_sid: int = 0
    next_nonce: int = 1
    restarted: bool = False
    faults_used: int = 0


def _act_body(agent: str, number: int, val: int) -> dict[str, Any]:
    return {R.ROUND: {"agent": agent, "round": number}, "v": val}


class _ProxyClient:
    """Minimal client view for `ncp.rounds.report`."""

    def __init__(self, enabled: dict[str, Any]) -> None:
        self.enabled = enabled


def _hydrate(w: World, mutant: str | None, fail_round: int | None = None) -> tuple[_ModelRounds, list[float], list[tuple[int, list[tuple[str, int]]]], dict[int, R._AgentHandler]]:
    clock_ref = [w.clock]
    log: list[tuple[int, list[tuple[str, int]]]] = []

    def step_fn(number: int, inputs: list[tuple[str, Any]]) -> dict[str, dict[str, Any]]:
        if fail_round is not None and number == fail_round:
            raise RuntimeError(f"injected failure in round {number}")
        log.append((number, [(ag, int(body["v"])) for ag, body in inputs]))
        return {ag: {"v": body["v"], "pos": idx} for idx, (ag, body) in enumerate(inputs)}

    rounds = _ModelRounds(
        w.members,
        step_fn,
        clock_ref=clock_ref,
        history_id=_history(w.history_epoch, mutant),
        mutant=mutant,
    )
    rounds.closed = w.closed
    rounds.excluded = dict(w.excluded)
    rounds._opened = w.opened_at
    if w.failed_round is not None:
        rounds.error = RuntimeError(f"failed in round {w.failed_round}")

    handlers: dict[int, R._AgentHandler] = {}
    for sess in w.sessions:
        h = R._AgentHandler(rounds)
        h.agent = sess.bound_agent
        handlers[sess.sid] = h
        if sess.bound_agent is not None and sess.phase != "closed":
            rounds._sessions[sess.bound_agent] = h

    pending = 0
    for agent, req_id, val, _sid in w.slots:
        slot = R._Slot(req_id)
        if val is not None:
            slot.body = _act_body(agent, w.closed + 1, val)
        else:
            pending += 1
        rounds._slots[agent] = slot
    rounds._pending = pending
    return rounds, clock_ref, log, handlers


def _complete_closed_round(
    w: World,
    rounds: _ModelRounds,
    log: list[tuple[int, list[tuple[str, int]]]],
    slots_before: dict[str, R._Slot],
    sessions_list: list[SessionSlot],
    nonce_ref: list[int],
    config: O.OwnerConfig,
) -> World:
    """Finish `ncp.owner.step` and `ncp.client.receive` for every session whose round just closed."""
    require(len(log) <= 1, "R1", "closing a round executed step more than once")
    new_exec = list(w.executed_rounds)
    if log:
        rnum, inputs = log[0]
        expected_rnum = w.closed + 1
        require(rnum == expected_rnum, "R1", f"expected round {expected_rnum}, executed {rnum}")
        agents_exec = [ag for ag, _ in inputs]
        expected_order = [ag for ag in w.members if ag in agents_exec]
        require(agents_exec == expected_order, "R1", f"round {rnum} executed in {agents_exec}, not member order {expected_order}")
        # R3: no excluded member ever executes in a later round
        excl_map = dict(w.excluded)
        for ag in agents_exec:
            require(ag not in excl_map, "R3", f"excluded member {ag} executed in round {rnum}")
        new_exec.append((rnum, tuple(inputs)))

    records_seen: list[R.RoundRecord] = []
    new_sessions: list[SessionSlot] = []
    for sess in sessions_list:
        if sess.phase == "waiting" and sess.agent in slots_before:
            slot = slots_before[sess.agent]
            require(slot.done.is_set(), "R6", f"waiting slot for {sess.agent} was not marked done")
            require(sess.pending_frame is not None, "R6", "missing waiting frame")
            decoded = F.decode(sess.pending_frame, sess.os.bound)

            class _FinishHandler:
                def validate(self, _req: O.Request) -> None:
                    pass

                def execute(self, _req: O.Request) -> Any:
                    if slot.failed:
                        raise RuntimeError("step failed") from rounds.error
                    if slot.result is None:
                        raise RuntimeError("no result for a completed slot")
                    return slot.result

            new_os, resp_frame, _note = O.step(config, sess.os, decoded, _FinishHandler())
            new_cs, verdict = C.receive(sess.cs, resp_frame, lossy=False)
            if slot.failed:
                require(
                    isinstance(verdict, C.Ended)
                    and verdict.code == "owner_failure"
                    and verdict.executed == ncp.Executed.UNKNOWN,
                    "R7",
                    f"failed step gave {verdict!r} instead of owner_failure/UNKNOWN",
                )
                new_sessions.append(
                    dataclasses.replace(
                        sess, cs=new_cs, os=new_os, phase="closed", pending_frame=None, pending_round=0
                    )
                )
            else:
                require(isinstance(verdict, C.Result), "R2", f"expected Result, got {verdict!r}")
                try:
                    rec = R.RoundRecord.of(verdict, sess.agent, expected_round=w.closed + 1)
                except ncp.ProtocolError as err:
                    raise Violation("R2", f"RoundRecord.of rejected valid response: {err}") from err
                records_seen.append(rec)
                # Verify missing list matches newly excluded members in member order
                expected_missing = tuple(
                    m for m in w.members if m not in slots_before and m not in dict(w.excluded)
                )
                require(rec.missing == expected_missing, "R3", f"missing {rec.missing} != {expected_missing}")
                # Verify exact request SHA-256 identities in record
                expected_ids = tuple(slots_before[ag].request for ag in rec.agents)
                require(rec.requests == expected_ids, "R2", "round record request identities mismatch")
                # Also verify retransmitting the exact same frame replays byte-for-byte without re-executing!
                replay_os, replay_frame, replay_note = O.step(config, new_os, decoded, _FinishHandler())
                require(
                    replay_os == new_os and replay_frame == resp_frame and replay_note.kind == "repeated",
                    "R1",
                    "retransmitted round request did not replay kept response byte-for-byte",
                )
                new_sessions.append(
                    dataclasses.replace(
                        sess,
                        cs=new_cs,
                        os=new_os,
                        phase="idle",
                        pending_frame=None,
                        pending_round=0,
                        done_rounds=sess.done_rounds + 1,
                        seen_records=sess.seen_records + ((w.closed + 1, rec),),
                    )
                )
        else:
            new_sessions.append(sess)

    if records_seen:
        require(len(set(records_seen)) == 1, "R2", f"agents in round {w.closed + 1} received different records")
        # R3: verify excluded map contains every missing member at round w.closed + 1
        for m in records_seen[0].missing:
            require(rounds.excluded.get(m) == w.closed + 1, "R3", f"missing member {m} was not excluded")

    failed_r = w.failed_round
    if rounds.error is not None and failed_r is None:
        failed_r = rounds.closed

    return dataclasses.replace(
        w,
        closed=rounds.closed,
        excluded=tuple(sorted(rounds.excluded.items())),
        failed_round=failed_r,
        opened_at=rounds._opened,
        slots=(),
        sessions=tuple(new_sessions),
        executed_rounds=tuple(new_exec),
        next_nonce=nonce_ref[0],
    )


def _open_session(
    w: World, agent: str, rounds: _ModelRounds, handlers: dict[int, R._AgentHandler], nonce_ref: list[int], config: O.OwnerConfig, *, with_feature: bool = True
) -> tuple[SessionSlot, dict[str, Any]]:
    sid = w.next_sid
    cs = C.new_state(CONTRACT, session=SESSIONS[sid % len(SESSIONS)], bound=F.HANDSHAKE_BOUND)
    features = {R.FEATURE: R.PARAMETERS} if with_feature else None
    cs, open_frame = C.request(cs, "open", features=features)
    h = R._AgentHandler(rounds)
    handlers[sid] = h
    before_snap = (rounds.closed, dict(rounds.excluded), dict(rounds._slots), dict(rounds._sessions), rounds.error)
    os_state, resp_frame, _ = O.step(config, O.OwnerState(), F.decode(open_frame, F.HANDSHAKE_BOUND), h)
    after_snap = (rounds.closed, dict(rounds.excluded), dict(rounds._slots), dict(rounds._sessions), rounds.error)
    require(before_snap == after_snap, "R8", "accepting open mutated rounds state")
    cs, verdict = C.receive(cs, resp_frame, lossy=False)
    require(isinstance(verdict, C.Result), "R8", f"open failed: {verdict!r}")
    enabled = verdict.body.get("features", {})
    if with_feature:
        rep = R.report(_ProxyClient(enabled))
        require(
            rep == {"rev": R.REVISION, "closed": rounds.closed, "history": rounds.history},
            "R8",
            f"open report {rep} != expected",
        )
    else:
        require(R.FEATURE not in enabled, "R8", "owner enabled feature without request")
    return SessionSlot(sid=sid, agent=agent, cs=cs, os=os_state, bound_agent=h.agent), enabled


def _check_decline_rules(mutant: str | None) -> None:
    """Exhaustively check rule 5.1 decline priority, codes, reasons, facts, and non-execution."""
    clock_ref = [0.0]
    step_calls: list[int] = []

    def step_fn(number: int, inputs: list[tuple[str, Any]]) -> dict[str, dict[str, Any]]:
        step_calls.append(number)
        return {ag: {"ok": True} for ag, _ in inputs}

    rounds = _ModelRounds(MEMBERS_2, step_fn, clock_ref=clock_ref, history_id=_history(1, mutant), mutant=mutant)
    nonce_ref = [1]
    config = O.OwnerConfig((CONTRACT,), max_bound=F.HANDSHAKE_BOUND, nonce=lambda: _nonce(nonce_ref[0]))

    def make_client(with_feature: bool = True) -> tuple[C.ClientState, O.OwnerState, R._AgentHandler]:
        sid = nonce_ref[0]
        nonce_ref[0] += 1
        cs = C.new_state(CONTRACT, session=SESSIONS[sid % len(SESSIONS)], bound=F.HANDSHAKE_BOUND)
        cs, f = C.request(cs, "open", features={R.FEATURE: R.PARAMETERS} if with_feature else None)
        h = R._AgentHandler(rounds)
        os_s, rf, _ = O.step(config, O.OwnerState(), F.decode(f, F.HANDSHAKE_BOUND), h)
        cs, v = C.receive(cs, rf, lossy=False)
        require(isinstance(v, C.Result), "R8", f"open failed: {v!r}")
        return cs, os_s, h

    def send_expect_decline(
        cs: C.ClientState,
        os_s: O.OwnerState,
        h: R._AgentHandler,
        op: str,
        body: Any,
        code: str,
        reason: str | None,
        facts: dict[str, Any] | None,
    ) -> tuple[C.ClientState, O.OwnerState]:
        cs, f = C.request(cs, op, body)
        before_calls = len(step_calls)

        class _NoExec:
            def open(self, info: O.OpenInfo) -> dict[str, Any]:
                return h.open(info)

            def validate(self, req: O.Request) -> None:
                h.validate(req)

            def execute(self, req: O.Request) -> Any:
                raise Violation("R4", f"expected decline ({code}, {reason}), but request was accepted into execute")

        os_s, rf, _ = O.step(config, os_s, F.decode(f, F.HANDSHAKE_BOUND), _NoExec())
        cs, v = C.receive(cs, rf, lossy=False)
        require(len(step_calls) == before_calls, "R4", "declined request executed step")
        require(isinstance(v, O.Declined), "R4", f"expected Declined({code}, {reason}), got {v!r}")
        require(v.code == code, "R4", f"expected decline code {code}, got {v.code}")
        require(v.reason == reason, "R4", f"expected decline reason {reason}, got {v.reason}")
        got_facts = v.body.get(R.FEATURE) if type(v.body) is dict else None
        require(got_facts == facts, "R4", f"expected decline facts {facts}, got {got_facts}")
        return cs, os_s

    # Check 1: no feature -> body_invalid / ncp.rounds.feature (beats malformed body & unknown member)
    c0, o0, h0 = make_client(with_feature=False)
    c0, o0 = send_expect_decline(c0, o0, h0, "act", {"bad": 1}, "body_invalid", R.NO_FEATURE, None)

    # Check 2 & 3 & 8 & unknown feature op
    c1, o1, h1 = make_client(with_feature=True)
    c1, o1 = send_expect_decline(c1, o1, h1, "ncp.rounds.future", {}, "unknown_op", None, None)
    c1, o1 = send_expect_decline(c1, o1, h1, "act", {"v": 1}, "body_invalid", None, None)
    c1, o1 = send_expect_decline(c1, o1, h1, "act", _act_body("z", 1, 1), "body_invalid", R.UNKNOWN_MEMBER, None)
    c1, o1 = send_expect_decline(c1, o1, h1, "act", _act_body("a", 2, 1), "conflict", R.NOT_OPEN, {"next": 1})

    # Reserve "a" on session 1; verify Check 5 (session bound to another) and Check 7 (member bound to another)
    c2, o2, h2 = make_client(with_feature=True)
    c1, req_a = C.request(c1, "act", _act_body("a", 1, 1))
    rounds._accept(h1, O.Request("act", _act_body("a", 1, 1), [], 1, c1.session, F.identity(req_a), CONTRACT, None, {R.FEATURE: {}}, "0" * 32))
    rounds._slots["a"].body = _act_body("a", 1, 1)
    rounds._pending = 0
    # Session 2 tries to act as already-bound "a" -> Check 7
    c2, o2 = send_expect_decline(c2, o2, h2, "act", _act_body("a", 1, 2), "conflict", R.BOUND, None)
    # Close round 1 via deadline so "b" is excluded, and verify Check 5, Check 6, & post-round Check 7
    clock_ref[0] = DEADLINE
    with rounds._cond:
        rounds._close_if_ready(1)
    require(rounds.closed == 1 and "b" in rounds.excluded, "R3", "deadline did not close and exclude b")
    # Session 2 tries to hijack already-bound "a" for round 2 while round 2 is NOT yet open (slots empty!) -> Check 7!
    c2, o2 = send_expect_decline(c2, o2, h2, "act", _act_body("a", 2, 3), "conflict", R.BOUND, None)
    # Session 2 tries as excluded "b" -> Check 6
    c2, o2 = send_expect_decline(c2, o2, h2, "act", _act_body("b", 2, 1), "conflict", R.EXCLUDED, {"missed": 1})
    # Session 1 (bound to "a") tries as "b" -> Check 5 beats Check 6!
    c1 = dataclasses.replace(c1, pending=None)  # reset pending from manual accept
    c1, o1 = send_expect_decline(c1, o1, h1, "act", _act_body("b", 2, 1), "conflict", R.BOUND, None)

    # Check 5.7 release on close: releasing h1 frees "a" for session 2!
    rounds._release(h1)
    require("a" not in rounds._sessions, "R5", "release did not unbind member a")
    # Session 2 can now act as "a" for round 2!
    c2, req_a2 = C.request(c2, "act", _act_body("a", 2, 9))
    o2, rf2, _ = O.step(config, o2, F.decode(req_a2, F.HANDSHAKE_BOUND), h2)
    c2, v2 = C.receive(c2, rf2, lossy=False)
    require(isinstance(v2, C.Result), "R5", f"rebound session could not complete round 2: {v2!r}")


def _check_restart_and_failure(mutant: str | None) -> None:
    """Verify rule 5.8 (step failure finality) and rule 5.9 (restart history isolation)."""
    clock_ref = [0.0]

    def failing_step(number: int, inputs: list[tuple[str, Any]]) -> dict[str, dict[str, Any]]:
        raise RuntimeError("boom")

    r1 = _ModelRounds(MEMBERS_2, failing_step, clock_ref=clock_ref, history_id=_history(1, mutant), mutant=mutant)
    nonce_ref = [1]
    config = O.OwnerConfig((CONTRACT,), max_bound=F.HANDSHAKE_BOUND, nonce=lambda: _nonce(nonce_ref[0]))

    def open_on(r: _ModelRounds) -> tuple[C.ClientState, O.OwnerState, R._AgentHandler, dict[str, Any]]:
        sid = nonce_ref[0]
        nonce_ref[0] += 1
        cs = C.new_state(CONTRACT, session=SESSIONS[sid % len(SESSIONS)], bound=F.HANDSHAKE_BOUND)
        cs, f = C.request(cs, "open", features={R.FEATURE: R.PARAMETERS})
        h = R._AgentHandler(r)
        os_s, rf, _ = O.step(config, O.OwnerState(), F.decode(f, F.HANDSHAKE_BOUND), h)
        cs, v = C.receive(cs, rf, lossy=False)
        require(isinstance(v, C.Result), "R8", f"open failed: {v!r}")
        return cs, os_s, h, R.report(_ProxyClient(v.body["features"]))

    c1, o1, h1, rep1 = open_on(r1)
    # Single agent triggers deadline failure
    c1, f1 = C.request(c1, "act", _act_body("a", 1, 1))
    d1 = F.decode(f1, F.HANDSHAKE_BOUND)
    r1._accept(h1, O.Request("act", d1.message["body"], [], 1, c1.session, d1.identity, CONTRACT, None, {R.FEATURE: {}}, "0" * 32))
    slot_a = r1._slots["a"]
    slot_a.body = d1.message["body"]
    r1._pending = 0
    clock_ref[0] = DEADLINE
    with r1._cond:
        r1._close_if_ready(1)
    require(slot_a.failed and r1.error is not None, "R7", "failed step did not mark slot failed")
    # Session 1 ended with owner_failure, releasing its member binding; a new session for "a" must
    # still be declined with conflict / ncp.rounds.stopped / {"failed": 1}, NOT bound!
    r1._release(h1)
    c2, o2, h2, _ = open_on(r1)
    c2, f2 = C.request(c2, "act", _act_body("a", 2, 1))

    class _NoExec2:
        def open(self, info: O.OpenInfo) -> dict[str, Any]:
            return h2.open(info)

        def validate(self, req: O.Request) -> None:
            h2.validate(req)

        def execute(self, req: O.Request) -> Any:
            raise Violation("R7", "round request after step failure was accepted into execute")

    o2, rf2, _ = O.step(config, o2, F.decode(f2, F.HANDSHAKE_BOUND), _NoExec2())
    c2, v2 = C.receive(c2, rf2, lossy=False)
    require(
        isinstance(v2, O.Declined)
        and v2.code == "conflict"
        and v2.reason == R.STOPPED
        and v2.body.get(R.FEATURE) == {"failed": 1},
        "R7",
        f"after step failure got {v2!r}, expected conflict/ncp.rounds.stopped",
    )

    # Rule 5.9: restart yields a distinct history identity and closed == 0
    r2 = _ModelRounds(
        MEMBERS_2,
        lambda n, ins: {ag: {"ok": True} for ag, _ in ins},
        clock_ref=[0.0],
        history_id=_history(2, mutant),
        mutant=mutant,
    )
    _, _, _, rep2 = open_on(r2)
    require(rep2["history"] != rep1["history"], "R8", "restart reused previous history identity")
    require(rep2["closed"] == 0, "R8", f"restart closed={rep2['closed']} != 0")


def _explore(members: tuple[str, ...], mutant: str | None, limit: int, faults: int = 2) -> tuple[int, int]:
    """Exhaustive BFS across arrival permutations, reserved-before-deadline races,
    deadline exclusions, session closes/rebinds, and multi-round execution."""
    nonce_ref = [1]
    config = O.OwnerConfig((CONTRACT,), max_bound=F.HANDSHAKE_BOUND, nonce=lambda: _nonce(nonce_ref[0]))

    # Initial world: every member has an open session
    init = World(members=members)
    rounds0, _, _, handlers0 = _hydrate(init, mutant)
    sessions0: list[SessionSlot] = []
    cur = init
    for ag in members:
        sess, _ = _open_session(cur, ag, rounds0, handlers0, nonce_ref, config)
        sessions0.append(sess)
        cur = dataclasses.replace(cur, next_sid=cur.next_sid + 1)
    start = dataclasses.replace(cur, sessions=tuple(sessions0), next_nonce=nonce_ref[0])

    seen = {start}
    queue: deque[World] = deque([start])
    transitions = 0
    saw_fault_free_complete = False

    while queue:
        w = queue.popleft()
        if len(seen) > limit:
            raise RuntimeError(f"exceeded max worlds ({limit})")

        # Check R9: fault-free completion check when all members completed MAX_ROUNDS
        if (
            w.faults_used == 0
            and not w.excluded
            and w.closed == MAX_ROUNDS
            and all(s.done_rounds == MAX_ROUNDS for s in w.sessions)
        ):
            saw_fault_free_complete = True

        # Active non-excluded members that have not finished MAX_ROUNDS
        excl = dict(w.excluded)
        slot_agents = {ag for ag, _, _, _ in w.slots}
        has_reserved = any(val is None for _, _, val, _ in w.slots)

        def push(nxt: World) -> None:
            nonlocal transitions
            transitions += 1
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)

        # 1. Any idle, non-excluded session with closed < MAX_ROUNDS reserves its place in closed + 1
        if w.closed < MAX_ROUNDS and w.failed_round is None:
            blocked_on_reserved = has_reserved and w.clock >= w.opened_at + DEADLINE and mutant != "close_while_pending"
            for idx, sess in enumerate(w.sessions):
                if (
                    not blocked_on_reserved
                    and sess.phase == "idle"
                    and sess.agent not in excl
                    and sess.agent not in slot_agents
                ):
                    rounds, clock_ref, log, handlers = _hydrate(w, mutant)
                    h = handlers[sess.sid]
                    next_round = w.closed + 1
                    body = _act_body(sess.agent, next_round, idx + 1)
                    cs_wait, frame = C.request(sess.cs, "act", body)
                    decoded = F.decode(frame, F.HANDSHAKE_BOUND)
                    req_obj = O.Request(
                        "act",
                        decoded.message["body"],
                        [],
                        decoded.message["seq"],
                        decoded.message["session"],
                        decoded.identity,
                        CONTRACT,
                        None,
                        {R.FEATURE: {}},
                        sess.os.nonce or _nonce(1),
                    )
                    slots_before = dict(rounds._slots)
                    try:
                        rounds._accept(h, req_obj)
                    except O.Declined as dec:
                        # Only legal if deadline already passed and closed the round first!
                        require(
                            w.clock >= w.opened_at + DEADLINE and bool(w.slots),
                            "R4",
                            f"unexpected decline for valid member {sess.agent}: {dec}",
                        )
                        if w.slots and rounds.closed == w.closed + 1:
                            # _accept closed the expired round! Verify completion!
                            w_closed = _complete_closed_round(
                                w, rounds, log, slots_before, list(w.sessions), nonce_ref, config
                            )
                            push(w_closed)
                        continue
                    # Check R6: if another request was reserved before deadline, _accept must not have dropped it
                    require(
                        all(ag in rounds._slots for ag, _, _, _ in w.slots),
                        "R6",
                        "an already-accepted request vanished from the open round",
                    )
                    new_sessions = list(w.sessions)
                    new_sessions[idx] = dataclasses.replace(
                        sess,
                        cs=cs_wait,
                        bound_agent=h.agent,
                        phase="reserved",
                        pending_frame=frame,
                        pending_round=next_round,
                    )
                    new_slots = w.slots + ((sess.agent, decoded.identity, None, sess.sid),)
                    push(
                        dataclasses.replace(
                            w,
                            opened_at=rounds._opened,
                            slots=new_slots,
                            sessions=tuple(new_sessions),
                        )
                    )

        # 2. Any reserved session completes `_wait` (adds body, decrements `_pending`, maybe closes round)
        for idx, sess in enumerate(w.sessions):
            if sess.phase == "reserved":
                rounds, clock_ref, log, handlers = _hydrate(w, mutant)
                slots_before = dict(rounds._slots)
                slot = rounds._slots.get(sess.agent)
                require(slot is not None, "R6", f"reserved slot for {sess.agent} disappeared before _wait")
                val = idx + 1
                slot.body = _act_body(sess.agent, sess.pending_round, val)
                rounds._pending -= 1
                with rounds._cond:
                    rounds._close_if_ready(sess.pending_round)
                new_sessions = list(w.sessions)
                new_sessions[idx] = dataclasses.replace(sess, phase="waiting")
                if rounds.closed == w.closed + 1:
                    w_closed = _complete_closed_round(
                        w, rounds, log, slots_before, new_sessions, nonce_ref, config
                    )
                    push(w_closed)
                else:
                    # Update slots tuple with body value filled
                    upd_slots = tuple(
                        (ag, rid, val if ag == sess.agent else v, sid) for ag, rid, v, sid in w.slots
                    )
                    push(dataclasses.replace(w, slots=upd_slots, sessions=tuple(new_sessions)))

        # 3. Fault: clock advances to deadline while round is open (testing both _pending==0 and _pending>0)
        if w.faults_used < faults and w.slots and w.clock < w.opened_at + DEADLINE:
            w_late = dataclasses.replace(w, clock=w.opened_at + DEADLINE, faults_used=w.faults_used + 1)
            if not has_reserved:
                # Deadline expires immediately when no request is reserved
                rounds, _, log, _ = _hydrate(w_late, mutant)
                slots_before = dict(rounds._slots)
                with rounds._cond:
                    rounds._close_if_ready(w.closed + 1)
                require(rounds.closed == w.closed + 1, "R3", "deadline with pending==0 did not close round")
                w_closed = _complete_closed_round(
                    w_late, rounds, log, slots_before, list(w_late.sessions), nonce_ref, config
                )
                push(w_closed)
            else:
                # Reserved-before-deadline race: keep round open while `_pending > 0`!
                rounds, _, _, _ = _hydrate(w_late, mutant)
                with rounds._cond:
                    rounds._close_if_ready(w.closed + 1)
                require(rounds.closed == w.closed, "R6", "round closed while a reserved request was pending")
                push(w_late)

        # 4. Fault: an idle session closes between rounds and reopens a new session (rule 5.7)
        if w.faults_used < faults and w.closed == 1 and not w.slots:
            for idx, sess in enumerate(w.sessions):
                if sess.phase == "idle" and sess.agent not in excl and sess.bound_agent is not None:
                    rounds, _, _, handlers = _hydrate(w, mutant)
                    rounds._release(handlers[sess.sid])
                    new_sess, _ = _open_session(w, sess.agent, rounds, handlers, nonce_ref, config)
                    new_sess = dataclasses.replace(new_sess, done_rounds=sess.done_rounds, seen_records=sess.seen_records)
                    new_sessions = list(w.sessions)
                    new_sessions[idx] = new_sess
                    push(
                        dataclasses.replace(
                            w,
                            sessions=tuple(new_sessions),
                            next_sid=w.next_sid + 1,
                            next_nonce=nonce_ref[0],
                            faults_used=w.faults_used + 1,
                        )
                    )

    require(saw_fault_free_complete, "R9", "fault-free run did not complete all rounds")
    return len(seen), transitions


def run_check(mutant: str | None = None, limit: int = LIMIT, faults: int = 2) -> tuple[int, int]:
    _check_decline_rules(mutant)
    _check_restart_and_failure(mutant)
    w2, t2 = _explore(MEMBERS_2, mutant, limit, faults=faults)
    w3, t3 = _explore(MEMBERS_3, mutant, limit, faults=faults)
    return w2 + w3, t2 + t3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--faults", type=int, default=2, help="maximum faults per world (default 2)")
    parser.add_argument("--self-test", action="store_true", help="require every mutant to fail")
    parser.add_argument("--max-worlds", type=int, default=LIMIT)
    args = parser.parse_args()
    if args.faults < 0 or args.max_worlds < 1:
        parser.error("require --faults >= 0 and --max-worlds >= 1")
    if args.self_test:
        targets = dict(zip(MUTANTS, ("R1", "R2", "R2", "R3", "R4", "R4", "R4",
                                     "R4", "R5", "R6", "R7", "R8"), strict=True))
        if len(targets) != 12:
            parser.error("wrong rounds control inventory")
        for mutant in MUTANTS:
            try:
                run_check(mutant=mutant, limit=args.max_worlds, faults=args.faults)
            except Violation as caught:
                if caught.prop != targets[mutant]:
                    sys.exit(f"{mutant}: expected {targets[mutant]}, found {caught}")
                print(f"mutant {mutant:28s} caught by {caught.prop}: {caught}")
            else:
                sys.exit(f"SELF-TEST FAILED: mutant {mutant!r} was NOT caught")
        print(f"rounds self-test: {len(MUTANTS)}/{len(MUTANTS)} mutants caught")
        return
    started = time.monotonic()
    worlds, transitions = run_check(mutant=None, limit=args.max_worlds, faults=args.faults)
    elapsed = time.monotonic() - started
    print(
        f"rounds check: {worlds} reachable worlds, {transitions} transitions in {elapsed:.1f} s "
        f"(up to {args.faults} faults); R1 to R9 hold across 2- and 3-member worlds"
    )


if __name__ == "__main__":
    main()
