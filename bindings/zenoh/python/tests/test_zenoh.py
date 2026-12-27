"""Tests of the Zenoh binding (specification, section 9.2), with two Zenoh sessions in one process.

Needs eclipse-zenoh and the NCP 2 core package `ncp` (the repository's python/ directory is put on
the path). The TLS tests also need the `openssl` command.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE.parent), str(ROOT / "python"), str(ROOT / "python" / "tests")]

import ncp  # noqa: E402
import zenoh  # noqa: E402
from echo_owner import Echo  # noqa: E402
from ncp import frame as F  # noqa: E402

import ncp_zenoh  # noqa: E402

CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"sleep":{},"spikes":{}},"streams":{}}'
)

TIMEOUT_S = 0.5


class Quiet:
    """An observer that drops events: the tests inject failures on purpose."""

    def event(self, event) -> None:
        pass


QUIET = Quiet()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def plain_config(**endpoints: list[str]) -> zenoh.Config:
    config = zenoh.Config()
    config.insert_json5("mode", '"peer"')
    config.insert_json5("scouting/multicast/enabled", "false")
    config.insert_json5("scouting/gossip/enabled", "false")
    # A peer without an explicit listen setting can otherwise open a wildcard
    # listener. Tests with only a connect endpoint never need one.
    config.insert_json5("listen/endpoints", "[]")
    for name, values in endpoints.items():
        config.insert_json5(f"{name}/endpoints", json.dumps(values))
    return config


def wait_for_peer(session: zenoh.Session, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if list(session.info.peers_zid()):
            return True
        time.sleep(0.01)
    return False


class Counting(Echo):
    """The echo handler of the SDK tests, counting the executions of each body member `k`."""

    def __init__(self, counts: dict) -> None:
        super().__init__()
        self.counts = counts

    def execute(self, request):
        body = request.body
        if isinstance(body, dict) and "k" in body:
            self.counts[body["k"]] = self.counts.get(body["k"], 0) + 1
        if request.op == "sleep":  # a slow step
            time.sleep(body["seconds"])
            return body
        return super().execute(request)


class Service:
    """An owner session that serves `ncp/x/<service>`, and a client session."""

    def __init__(self, owner_config: zenoh.Config, client_config: zenoh.Config, **serve_options) -> None:
        self.counts: dict = {}
        self.name = f"test/{uuid.uuid4().hex[:8]}"
        self.owner_session = zenoh.open(owner_config)
        self.client_session = zenoh.open(client_config)

        def make_owner() -> ncp.Owner:
            return ncp.Owner(CONTRACT, Counting(self.counts), observer=QUIET)

        self.server = ncp_zenoh.Server(self.owner_session, self.name, make_owner, observer=QUIET, **serve_options)
        self.server.start()
        self.linked = wait_for_peer(self.client_session)

    def client(self, channel: ncp_zenoh.ZenohChannel | None = None, timeout: float = TIMEOUT_S) -> ncp.Client:
        channel = channel or ncp_zenoh.ZenohChannel(self.client_session, self.name)
        return ncp.Client(channel, CONTRACT, timeout=timeout, observer=QUIET)

    def answers(self) -> bool:
        """Wait until the service answers a request of an unknown session. A linked peer does not
        yet mean that the declaration of the service has reached the client; without this wait,
        a test that expects no reply could pass without reaching the owner."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            probe = {"ncp": 2, "session": str(uuid.uuid4()), "seq": 1, "op": "echo", "ack": "0" * 64, "body": {}}
            if self.raw(F.encode(probe), 0.3):
                return True
        return False

    def raw(self, frame: bytes, seconds: float = 1.0) -> list[bytes]:
        """Send one frame as a query and return every reply frame."""
        replies = self.client_session.get(ncp_zenoh.exchange_key(self.name), payload=frame, timeout=seconds)
        return [reply.ok.payload.to_bytes() for reply in replies if reply.ok is not None]

    def close(self, grace: float = 0.0) -> None:
        self.server.stop(grace)
        self.client_session.close()
        self.owner_session.close()


def plain_service(**serve_options) -> Service:
    endpoint = f"tcp/127.0.0.1:{free_port()}"
    service = Service(plain_config(listen=[endpoint]), plain_config(connect=[endpoint]), **serve_options)
    if not (service.linked and service.answers()):
        service.close()
        raise AssertionError("the service never answered")
    return service


def outcome(frame: bytes) -> tuple[str, str | None]:
    message = F.decode(frame, F.MAX_BOUND).message
    return message["outcome"], message["code"]


class Dropping(ncp_zenoh.ZenohChannel):
    """A channel that loses the first query or the first reply of one request, as a network can."""

    def __init__(self, session, service, *, lose: str, seq: int) -> None:
        super().__init__(session, service)
        self.lose, self.seq, self.lost = lose, seq, False

    def _seq(self, frame: bytes) -> int:
        return F.decode(frame, F.MAX_BOUND).message["seq"]

    def send(self, frame: bytes) -> None:
        if self.lose == "query" and not self.lost and self._seq(frame) == self.seq:
            self.lost = True
            return
        super().send(frame)

    def receive(self, bound: int, timeout: float | None) -> bytes:
        frame = super().receive(bound, timeout)
        if self.lose == "reply" and not self.lost and self._seq(frame) == self.seq:
            self.lost = True
            raise TimeoutError("the reply was lost")
        return frame


class ExchangeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = plain_service()
        self.assertTrue(self.service.linked)

    def tearDown(self) -> None:
        self.service.close()

    def test_a_session_runs_and_its_transcript_verifies(self) -> None:
        directory = Path(tempfile.mkdtemp())
        tap = ncp.Tap(directory / "client.ncpt")
        client = self.service.client(ncp_zenoh.ZenohChannel(self.service.client_session, self.service.name, tap=tap))
        info = client.open()
        self.assertEqual(info["contract"], CONTRACT.identity)
        self.assertEqual(client.call("echo", {"k": 1, "x": "y"}).body, {"k": 1, "x": "y"})
        spikes = client.call("spikes", {"n": 127})
        self.assertEqual(spikes.body["senders"].shape, (127,))
        self.assertEqual(client.call("echo", {"k": 3}).body, {"k": 3})
        client.close()
        tap.close()
        report = ncp.verify_transcript(directory / "client.ncpt")
        self.assertTrue(report.ok, report)
        (session,) = report.sessions.values()
        self.assertTrue(session.complete)
        self.assertEqual(session.problems, [])
        self.assertEqual(self.service.counts, {1: 1, 3: 1})
        shutil.rmtree(directory)

    def test_a_lost_reply_or_query_still_runs_each_step_once(self) -> None:
        for lose in ("reply", "query"):
            with self.subTest(lose=lose):
                self.service.counts.clear()
                channel = Dropping(self.service.client_session, self.service.name, lose=lose, seq=2)
                client = self.service.client(channel)
                client.open()
                for k in (1, 2, 3):
                    self.assertEqual(client.call("echo", {"k": k}).body, {"k": k})
                client.close()
                self.assertTrue(channel.lost)
                self.assertEqual(self.service.counts, {1: 1, 2: 1, 3: 1})

    def test_a_bad_frame_gets_no_reply(self) -> None:
        client = self.service.client()
        client.open()
        state = client.state
        good = F.encode(
            {"ncp": 2, "session": state.session, "seq": 1, "op": "echo", "ack": state.ack, "body": {"k": 9}}
        )
        bad = bytearray(good)
        bad[20] ^= 0x01
        self.assertEqual(self.service.raw(bytes(bad)), [])
        self.assertNotIn(9, self.service.counts)
        self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})  # the session goes on
        client.close()

    def test_sessions_are_independent(self) -> None:
        first, second = self.service.client(), self.service.client()
        first.open()
        second.open()
        self.assertEqual(first.call("echo", {"k": 1}).body, {"k": 1})
        self.assertEqual(second.call("echo", {"k": 2}).body, {"k": 2})
        first.close()
        self.assertEqual(second.call("echo", {"k": 3}).body, {"k": 3})
        second.close()
        self.assertEqual(self.service.counts, {1: 1, 2: 1, 3: 1})

    def test_a_long_step_does_not_delay_another_session(self) -> None:
        # Rule 9.2.8: each session runs in its own thread.
        slow, fast = self.service.client(timeout=5.0), self.service.client(timeout=5.0)
        slow.open()
        fast.open()
        done = threading.Event()
        thread = threading.Thread(target=lambda: (slow.call("sleep", {"k": 1, "seconds": 1.5}), done.set()))
        thread.start()
        time.sleep(0.2)  # the slow step is running
        started = time.monotonic()
        self.assertEqual(fast.call("echo", {"k": 2}).body, {"k": 2})
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(done.is_set())
        thread.join(5)
        self.assertTrue(done.is_set())

    def test_a_request_of_a_session_the_owner_does_not_hold(self) -> None:
        # seq > 0: the owner may have forgotten the session or restarted, so the request is
        # possibly executed (rule 9.2.7); seq 0 without open: not_open.
        for seq, op, expected in ((1, "echo", ("ended", "session_expired")), (0, "echo", ("rejected", "not_open"))):
            with self.subTest(seq=seq):
                ack = "0" * 64 if seq else None
                frame = F.encode({"ncp": 2, "session": str(uuid.uuid4()), "seq": seq, "op": op, "ack": ack, "body": {}})
                (reply,) = self.service.raw(frame)
                self.assertEqual(outcome(reply), expected)

    def test_a_failing_handler_ends_the_session_possibly_executed(self) -> None:
        client = self.service.client()
        client.open()
        with self.assertRaises(ncp.Ended) as caught:
            client.call("fail", {})
        self.assertEqual((caught.exception.code, caught.exception.executed), ("owner_failure", ncp.Executed.UNKNOWN))

    def test_closed_zenoh_session_ends_client_with_unknown_verdict(self) -> None:
        # Spec 7.6 rule 7: closing the client's Zenoh session ends the NCP session with
        # local.closed and Executed.UNKNOWN, naming the affected request, with no pending call left.
        service = plain_service()
        try:
            client = service.client()
            client.open()
            self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})
            service.client_session.close()
            with self.assertRaises(ncp.Ended) as caught:
                client.call("echo", {"k": 2})
            self.assertEqual((caught.exception.code, caught.exception.executed), ("local.closed", ncp.Executed.UNKNOWN))
            self.assertIsNotNone(caught.exception.request)
            self.assertTrue(client.ended)
            self.assertIsNone(client.state.pending)
        finally:
            service.close()

    def test_closed_zenoh_session_during_resend_ends_client_with_unknown_verdict(self) -> None:
        # Also test transport closure between the initial send (reply lost) and the retry send.
        service = plain_service()
        try:
            base = ncp_zenoh.ZenohChannel(service.client_session, service.name, timeout=0.15)
            sends = [0]

            class CloseBeforeResend:
                lossy = True
                local = False

                def send(self, frame: bytes) -> None:
                    sends[0] += 1
                    if sends[0] == 1:
                        return  # simulate a lost first query
                    service.client_session.close()
                    base.send(frame)

                def receive(self, bound: int, timeout: float | None) -> bytes:
                    return base.receive(bound, timeout)

            client = ncp.Client(CloseBeforeResend(), CONTRACT, retries=2)
            with self.assertRaises(ncp.Ended) as caught:
                client.open()
            self.assertEqual((caught.exception.code, caught.exception.executed), ("local.closed", ncp.Executed.UNKNOWN))
            self.assertIsNotNone(caught.exception.request)
            self.assertTrue(client.ended)
            self.assertIsNone(client.state.pending)
        finally:
            service.close()


class StopTests(unittest.TestCase):
    def test_a_stopping_server_answers_as_rule_9_2_9_says(self) -> None:
        service = plain_service()
        try:
            session = str(uuid.uuid4())
            open_frame = F.encode({"ncp": 2, "session": session, "seq": 0, "op": "open", "ack": None,
                                   "body": {"application": "echo", "contract": CONTRACT.identity,
                                            "bound": F.HANDSHAKE_BOUND}})
            (opened,) = service.raw(open_frame)
            step = F.encode({"ncp": 2, "session": session, "seq": 1, "op": "echo", "ack": F.identity(opened),
                             "body": {"k": 1}})
            (kept,) = service.raw(step)
            self.assertEqual(outcome(kept), ("ok", None))
            stopper = threading.Thread(target=service.server.stop, args=(1.5,))
            stopper.start()
            time.sleep(0.3)  # the owners have stopped; the queryable is still declared
            self.assertEqual(service.raw(step), [kept])  # a copy of the kept request: the kept response
            later = F.encode({"ncp": 2, "session": session, "seq": 2, "op": "echo", "ack": F.identity(kept),
                              "body": {"k": 2}})
            (ended,) = service.raw(later)
            self.assertEqual(outcome(ended), ("ended", "shutdown"))
            with self.assertRaises(ncp.Rejected) as refused:
                service.client().open()
            self.assertEqual(refused.exception.code, "refused")
            stopper.join(5)
            self.assertEqual(service.raw(step, 0.5), [])  # the service is undeclared
            self.assertEqual(service.counts, {1: 1})
            self.assertEqual(service.server.sessions, 0)
        finally:
            service.close()


class FakeQuery:
    """A query without a network, for the server's routing."""

    def __init__(self, frame: bytes, replies: queue.SimpleQueue) -> None:
        self.payload = zenoh.ZBytes(frame)
        self.replies = replies

    def reply(self, key: str, payload: bytes) -> None:
        self.replies.put(bytes(payload))

    def drop(self) -> None:
        pass


class Gate(Counting):
    """Counting, with a validation that declines `{"bad": true}` and fails on `{"boom": true}`."""

    def validate(self, request):
        body = request.body
        if isinstance(body, dict) and body.get("bad"):
            raise ncp.Declined("bad")
        if isinstance(body, dict) and body.get("boom"):
            raise KeyError("boom")
        return super().validate(request)


class Direct:
    """A lossy channel straight into a server's routing, without a network: it can lose the reply
    of one request and replace the server, as an owner restart does."""

    lossy = True
    local = False

    def __init__(self, server) -> None:
        self.server = server
        self.replies: queue.SimpleQueue = queue.SimpleQueue()
        self.lose_reply_of: int | None = None
        self.then_restart = None

    def send(self, frame: bytes) -> None:
        seq = F.decode(frame, F.MAX_BOUND, check_digest=False).message["seq"]  # also a keyed frame
        if seq == self.lose_reply_of:
            self.lose_reply_of = None
            lost: queue.SimpleQueue = queue.SimpleQueue()
            self.server._on_query(FakeQuery(frame, lost))
            lost.get(timeout=5)  # the owner answered; the reply is lost
            if self.then_restart is not None:
                self.server, self.then_restart = self.then_restart(), None
            return
        self.server._on_query(FakeQuery(frame, self.replies))

    def receive(self, bound: int, timeout: float | None) -> bytes:
        try:
            return self.replies.get(timeout=0.5)
        except queue.Empty:
            raise TimeoutError from None

    def close(self) -> None:
        pass


class RoutingTests(unittest.TestCase):
    """The routing of the Python server, driven directly."""

    def setUp(self) -> None:
        self.counts: dict = {}
        self.servers: list = []

    def tearDown(self) -> None:
        for server in self.servers:
            server.stop(0.0)

    def server(self, max_sessions: int = 4096):
        def make_owner() -> ncp.Owner:
            return ncp.Owner(CONTRACT, Gate(self.counts), observer=QUIET)

        server = ncp_zenoh.Server(None, "test/direct", make_owner, max_sessions=max_sessions, observer=QUIET)
        self.servers.append(server)
        return server

    def client(self, channel) -> ncp.Client:
        return ncp.Client(channel, CONTRACT, timeout=0.2, retries=1, observer=QUIET)

    def test_lost_reply_after_start_cannot_reexecute_or_become_a_decline(self) -> None:
        for profile in ("core", "lockstep", "rounds"):
            for conversion in ("strided", "failed"):
                with self.subTest(profile=profile, conversion=conversion):
                    self.check_result_retry(profile, conversion)

    def check_result_retry(self, profile: str, conversion: str) -> None:
        starts = []

        class Unavailable:
            @property
            def __array_interface__(self):
                raise RuntimeError("sensor view unavailable")  # not FrameError or BufferError

        class World(Echo):
            def execute(self, req):
                starts.append(req)
                data = memoryview(b"abcdefgh")[::2]
                return {"sensor": ncp.Array("u8", [4], data) if conversion == "strided" else Unavailable()}

        app = World()
        features = {}
        body = {}
        if profile == "rounds":
            rounds = ncp.Rounds(CONTRACT, "echo", ["a"], lambda number, inputs: {"a": app.execute(number)}, deadline=1)

            def factory():
                owner = rounds.owner()
                owner.observer = QUIET
                return owner

            features = {ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}
            body = {"ncp.round": {"agent": "a", "round": 1}}
        else:
            handler = app
            if profile == "lockstep":
                handler = ncp.Lockstep(app, ["echo"])
                features = {ncp.lockstep.FEATURE: ncp.lockstep.PARAMETERS}

            def factory():
                return ncp.Owner(CONTRACT, handler, observer=QUIET)

        server = ncp_zenoh.Server(None, "test/retry", factory, observer=QUIET)
        self.servers.append(server)
        channel = Direct(server)
        client = ncp.Client(channel, CONTRACT, features=features, retries=1, timeout=1, observer=QUIET)
        client.open()
        if profile == "rounds":
            ncp.rounds.report(client)
        call = ncp.LockstepClient(client).step if profile == "lockstep" else client.call
        channel.lose_reply_of = client.state.seq + 1
        if conversion == "strided":
            self.assertEqual(call("echo", body).body["sensor"].tolist(), [97, 99, 101, 103])
        else:
            with self.assertRaises(ncp.Ended) as caught:
                call("echo", body)
            self.assertEqual(
                (caught.exception.code, caught.exception.executed), ("owner_failure", ncp.Executed.UNKNOWN)
            )
        self.assertIsNone(channel.lose_reply_of)
        self.assertEqual(len(starts), 1)
        client.close()

    def test_failed_terminal_encoding_forgets_the_opening_before_retry(self) -> None:
        server = self.server()
        channel = Direct(server)
        client = self.client(channel)
        client.open()
        with patch("ncp.owner._encode_reply", side_effect=RuntimeError("encoder unavailable")):
            with self.assertRaises(ncp.Ended) as caught:
                client.call("echo", {"k": 1})
        self.assertEqual((caught.exception.code, caught.exception.executed), ("session_expired", ncp.Executed.UNKNOWN))
        self.assertEqual(self.counts, {1: 1})
        self.assertNotIn(client.session, server.workers)

    def test_after_a_restart_an_executed_request_is_possibly_executed(self) -> None:
        channel = Direct(self.server())
        client = self.client(channel)
        client.open()
        channel.lose_reply_of, channel.then_restart = 1, self.server
        with self.assertRaises(ncp.Ended) as caught:
            client.call("echo", {"k": 1})
        self.assertEqual((caught.exception.code, caught.exception.executed), ("session_expired", ncp.Executed.UNKNOWN))
        self.assertEqual(self.counts, {1: 1})  # it did run, and the client was not told otherwise

    def test_a_repeated_declined_request_gets_the_same_answer(self) -> None:
        channel = Direct(self.server())
        client = self.client(channel)
        client.open()
        channel.lose_reply_of = 1  # the first copy's reply is lost, the client sends the frame again
        with self.assertRaises(ncp.Declined) as caught:
            client.call("echo", {"bad": True})
        self.assertEqual(caught.exception.code, "body_invalid")
        self.assertEqual(client.call("echo", {"k": 2}).body, {"k": 2})  # the session goes on

    def test_a_failing_validation_ends_only_its_own_session(self) -> None:
        server = self.server()
        failing, healthy = self.client(Direct(server)), self.client(Direct(server))
        failing.open()
        healthy.open()
        with self.assertRaises(ncp.Ended) as caught:
            failing.call("echo", {"boom": True})
        self.assertEqual((caught.exception.code, caught.exception.executed), ("owner_failure", ncp.Executed.UNKNOWN))
        self.assertEqual(healthy.call("echo", {"k": 3}).body, {"k": 3})

    def test_a_deeply_nested_payload_is_dropped(self) -> None:
        server = self.server()
        region = b"[" * 1_000_000
        frame = F.HEADER.pack(F.MAGIC, len(region), 0) + region + bytes(32)
        replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(frame, replies))
        self.assertTrue(replies.empty())
        client = self.client(Direct(server))
        client.open()
        self.assertEqual(client.call("echo", {"k": 4}).body, {"k": 4})

    def test_above_the_limit_an_open_is_refused(self) -> None:
        server = self.server(max_sessions=1)
        self.client(Direct(server)).open()
        with self.assertRaises(ncp.Rejected) as caught:
            self.client(Direct(server)).open()
        self.assertEqual(caught.exception.code, "refused")

    def test_a_rejected_open_keeps_no_session(self) -> None:
        server = self.server()
        frame = F.encode({"ncp": 2, "session": str(uuid.uuid4()), "seq": 0, "op": "open", "ack": None,
                          "body": {"application": "echo", "contract": "0" * 64, "bound": F.HANDSHAKE_BOUND}})
        replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(frame, replies))
        self.assertEqual(outcome(replies.get(timeout=5)), ("rejected", "contract_mismatch"))
        deadline = time.monotonic() + 5
        while server.sessions and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(server.sessions, 0)


class Holding(Direct):
    """Direct, but it holds back every frame with the sequence number `hold`, as a slow network
    delays a request."""

    def __init__(self, server, hold: int) -> None:
        super().__init__(server)
        self.hold, self.held, self.frames = hold, [], []

    def send(self, frame: bytes) -> None:
        self.frames.append(bytes(frame))
        if F.decode(frame, F.MAX_BOUND, check_digest=False).message["seq"] == self.hold:
            self.held.append(bytes(frame))
            return
        super().send(frame)


class RoundsAndTimeoutRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.servers: list = []

    def tearDown(self) -> None:
        for server in self.servers:
            server.stop(0.0)

    def test_close_releases_rounds_member_immediately_while_retaining_close_reply(self) -> None:
        contract = ncp.Contract.from_bytes(
            b'{"ncp_contract":1,"application":"world","version":"1","operations":{"act":{}},"streams":{}}'
        )
        rounds = ncp.Rounds(
            contract,
            "act",
            ["a"],
            lambda number, inputs: {agent: {"round": number} for agent, _ in inputs},
            deadline=5.0,
        )
        server = ncp_zenoh.Server(None, "test/rounds", rounds.owner, expire_after_s=600.0, observer=QUIET)
        self.servers.append(server)
        ch1 = Direct(server)
        c1 = ncp.Client(
            ch1, contract, features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}, timeout=0.5, retries=1, observer=QUIET
        )
        c1.open()
        r1 = c1.call("act", {"ncp.round": {"agent": "a", "round": 1}})
        self.assertEqual(ncp.RoundRecord.of(r1, "a", expected_round=1).agents, ("a",))
        # Capture close frame to confirm retransmission still returns the kept reply after finish().
        orig_send = ch1.send
        sent_frames: list[bytes] = []

        def record_send(frame: bytes) -> None:
            sent_frames.append(frame)
            orig_send(frame)

        ch1.send = record_send  # type: ignore[method-assign]
        c1.close()
        # A new session for member "a" must bind immediately without waiting for expire_after_s.
        c2 = ncp.Client(
            Direct(server),
            contract,
            features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS},
            timeout=0.5,
            retries=1,
            observer=QUIET,
        )
        c2.open()
        r2 = c2.call("act", {"ncp.round": {"agent": "a", "round": 2}})
        self.assertEqual(ncp.RoundRecord.of(r2, "a", expected_round=2).agents, ("a",))
        c2.close()
        # Retransmitting session 1's close frame still yields the kept ok response.
        replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(sent_frames[-1], replies))
        replayed = F.decode(replies.get(timeout=2.0), F.MAX_BOUND).message
        self.assertEqual((replayed["outcome"], replayed["seq"]), ("ok", 2))

    def test_query_timeout_scales_with_channel_timeout(self) -> None:
        seen_timeouts: list[float] = []

        class FakeSession:
            def get(self, key, callback, *, payload, timeout):
                seen_timeouts.append(timeout)

            def is_closed(self) -> bool:
                return False

        ch_short = ncp_zenoh.ZenohChannel(FakeSession(), "svc", timeout=1.0)
        ch_short.send(b"frame")
        ch_long = ncp_zenoh.ZenohChannel(FakeSession(), "svc", timeout=30.0)
        ch_long.send(b"frame")
        self.assertEqual(seen_timeouts, [ncp_zenoh.QUERY_TIMEOUT_S, 30.0])


class ResponseBudgetTests(unittest.TestCase):
    def test_ignored_reply_consumes_the_attempt_and_only_a_resend_restarts_it(self) -> None:
        for delay, expected_sends in ((0.75, 1), (1.0, 2)):
            with self.subTest(delay=delay):
                self._check_delay(delay, expected_sends)

    def _check_delay(self, delay: float, expected_sends: int) -> None:
        from unittest.mock import Mock, patch

        with patch.object(ncp_zenoh, "time") as clock:
            clock.monotonic.return_value = 100.0
            counts: dict = {}
            owner = ncp.Owner(CONTRACT, Counting(counts), observer=QUIET)
            session = Mock()
            session.is_closed.return_value = False
            tap = Mock()
            channel = ncp_zenoh.ZenohChannel(session, "svc", timeout=1.0, tap=tap)
            sent = []

            def send(key, callback, *, payload, timeout):
                sent.append(payload)
                channel._replies.put_nowait(owner.handle(payload))

            session.get.side_effect = send
            client = ncp.Client(channel, CONTRACT, retries=1, observer=QUIET)
            client.open()
            prior = owner.handle(sent.pop())
            channel._replies.put_nowait(prior)

            def record(direction, frame):
                if frame == prior:
                    clock.monotonic.return_value += delay

            tap.record.side_effect = record
            self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})
            self.assertEqual(len(sent), expected_sends)
            self.assertEqual(sent[0], sent[-1])
            self.assertEqual(counts, {1: 1})

    def test_explicit_wait_cannot_extend_the_query_or_a_previous_wait(self) -> None:
        from unittest.mock import Mock, patch

        with patch.object(ncp_zenoh, "time") as clock:
            clock.monotonic.return_value = 100.0
            session = Mock()
            session.is_closed.return_value = False
            channel = ncp_zenoh.ZenohChannel(session, "svc", timeout=1.0)
            channel.send(b"request")
            channel._replies.put_nowait(b"prior")
            channel._replies.put_nowait(b"late")
            clock.monotonic.return_value += 2.0
            self.assertEqual(channel.receive(F.MAX_BOUND, 30.0), b"prior")
            clock.monotonic.return_value = 100.0 + ncp_zenoh.QUERY_TIMEOUT_S
            with self.assertRaises(TimeoutError):
                channel.receive(F.MAX_BOUND, 30.0)
            channel.send(b"retry")
            self.assertEqual(channel.receive(F.MAX_BOUND, 0.5), b"late")
            channel._replies.put_nowait(b"later")
            clock.monotonic.return_value += 0.5
            with self.assertRaises(TimeoutError):
                channel.receive(F.MAX_BOUND, 1.0)

    def test_call_all_does_not_restart_a_delayed_channels_budget_on_first_read(self) -> None:
        from unittest.mock import Mock, patch

        with patch.object(ncp_zenoh, "time") as clock:
            clock.monotonic.return_value = 100.0
            clients = []
            for name in ("first", "second"):
                owner = ncp.Owner(CONTRACT, Counting({}), observer=QUIET)
                session = Mock()
                session.is_closed.return_value = False
                channel = ncp_zenoh.ZenohChannel(session, name, timeout=1.0)

                def send(key, callback, *, payload, timeout, receiver=channel, handler=owner):
                    receiver._replies.put_nowait(handler.handle(payload))

                session.get.side_effect = send
                client = ncp.Client(channel, CONTRACT, retries=0, observer=QUIET)
                client.open()
                clients.append(client)

            def record(direction, frame):
                if direction == ncp_zenoh.RECEIVED:
                    clock.monotonic.return_value += 1.0

            clients[0].channel.tap = Mock(record=record)
            first, second = ncp.call_all(clients, "echo", [{"k": 1}, {"k": 2}])
            self.assertEqual(first.body, {"k": 1})
            self.assertIsInstance(second, ncp.Ended)
            self.assertEqual((second.code, second.executed), ("local.timeout", ncp.Executed.UNKNOWN))


class LockstepRoutingTests(unittest.TestCase):
    """The lockstep profile behind the routing of the Python server, which keeps one owner for each
    session identifier (profile revision 4; finding R1 of the review of revision 5)."""

    WORLD = ncp.Contract.from_bytes(
        b'{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{}},"streams":{}}'
    )

    class World:
        def __init__(self) -> None:
            self.position = 0

        def validate(self, request) -> None:
            pass

        def execute(self, request) -> dict:
            self.position += request.body["dx"]
            return {"position": self.position}

        def state(self) -> str:
            return f"p{self.position}"

    def setUp(self) -> None:
        self.lockstep = ncp.Lockstep(self.World(), ["step"])

        def make_owner() -> ncp.Owner:
            return ncp.Owner(self.WORLD, self.lockstep, observer=QUIET)

        self.server = ncp_zenoh.Server(None, "test/lockstep", make_owner, observer=QUIET)

    def tearDown(self) -> None:
        self.server.stop(0.0)

    def client(self, channel, session: str | None = None) -> ncp.Client:
        return ncp.Client(channel, self.WORLD, features={"ncp.lockstep": {"rev": [5]}}, session=session, timeout=0.2,
                          retries=1, observer=QUIET)

    def test_a_recovery_that_reuses_its_session_identifier_gives_no_verdict(self) -> None:
        session = str(uuid.uuid4())
        channel = Holding(self.server, hold=3)  # open 0, take 1, step 2; step 3 is delayed
        stepper = ncp.LockstepClient(self.client(channel, session))
        stepper.step("step", {"dx": 2})
        with self.assertRaises(ncp.Ended) as caught:
            stepper.step("step", {"dx": 1})
        self.assertEqual(caught.exception.executed, ncp.Executed.UNKNOWN)
        # The same open reaches the session that the server still holds: it is stale there.
        with self.assertRaises(ncp.Rejected) as rejected:
            stepper.recover(self.client(Direct(self.server), session))
        self.assertEqual(rejected.exception.code, "seq_stale")
        self.assertIsNotNone(stepper.uncertain)
        # The delayed step arrives and runs; no verdict said that it would not.
        replies: queue.SimpleQueue = queue.SimpleQueue()
        self.server._on_query(FakeQuery(channel.held[0], replies))
        self.assertEqual(outcome(replies.get(timeout=5)), ("ok", None))
        # A recovery with a new session identifier takes the ticks and finds that it ran.
        self.assertEqual(stepper.recover(self.client(Direct(self.server))), ncp.Executed.YES)
        self.assertEqual((stepper.tick, stepper.state), (2, "p3"))
        self.assertEqual(stepper.step("step", {"dx": 10}).body["position"], 13)

    def test_a_copy_of_open_takes_nothing_and_a_late_take_is_declined(self) -> None:
        abandoned = self.client(Holding(self.server, hold=1))  # its take is delayed
        abandoned.open()  # its report names term 0
        with self.assertRaises(ncp.Ended):
            abandoned.call("ncp.lockstep.take", {"term": 0})
        channel = Holding(self.server, hold=-1)  # it holds nothing back and records its frames
        stepper = ncp.LockstepClient(self.client(channel))  # it takes with term 0, so the term is 1
        stepper.step("step", {"dx": 1})
        holder = self.lockstep.holder
        replies: queue.SimpleQueue = queue.SimpleQueue()
        # A copy of the stepper's open reaches its session again: it is stale and takes nothing.
        self.server._on_query(FakeQuery(channel.frames[0], replies))
        self.assertEqual(outcome(replies.get(timeout=5)), ("rejected", "seq_stale"))
        # The late take names term 0, but the term is 1: declined, with the owner's term.
        self.server._on_query(FakeQuery(abandoned.channel.held[0], replies))
        answer = F.decode(replies.get(timeout=5), F.MAX_BOUND).message
        self.assertEqual((answer["outcome"], answer["code"]), ("declined", "conflict"))
        self.assertEqual(answer["body"]["ncp.reason"], "ncp.lockstep.term")
        self.assertEqual(answer["body"]["ncp.lockstep"], {"term": 1})
        self.assertEqual(self.lockstep.holder, holder)
        self.assertEqual(stepper.step("step", {"dx": 1}).body["position"], 2)


class KeyedRoutingTests(unittest.TestCase):
    """A server with a key (section 13.2), driven directly: it checks each frame's authentication
    code before it reads the message, and authenticates the responses that it makes itself."""

    KEY = bytes(range(32))

    def setUp(self) -> None:
        self.counts: dict = {}
        self.servers: list = []

    def tearDown(self) -> None:
        for server in self.servers:
            server.stop(0.0)

    def server(self, *, owner_key: bytes | None = KEY, server_key: bytes | None = KEY):
        def make_owner() -> ncp.Owner:
            return ncp.Owner(CONTRACT, Gate(self.counts), observer=QUIET, key=owner_key)

        server = ncp_zenoh.Server(None, "test/keyed", make_owner, observer=QUIET, key=server_key)
        self.servers.append(server)
        return server

    def client(self, server, **options) -> ncp.Client:
        options = {"key": self.KEY, "timeout": 0.2, "retries": 1, **options}
        return ncp.Client(Direct(server), CONTRACT, observer=QUIET, **options)

    def route(self, server, frame: bytes) -> list[bytes]:
        replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(frame, replies))
        try:
            return [replies.get(timeout=1)]
        except queue.Empty:
            return []

    def test_a_keyed_session_runs_and_frames_without_the_key_get_no_reply(self) -> None:
        server = self.server()
        client = self.client(server)
        client.open()
        self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})
        state = client.state
        request = {"ncp": 2, "session": state.session, "seq": 2, "op": "echo", "ack": state.ack, "body": {"k": 2}}
        self.assertEqual(self.route(server, F.encode(request)), [])  # a digest, not the key's code
        self.assertEqual(self.route(server, F.encode(request, key=bytes(32))), [])  # another key
        self.assertNotIn(2, self.counts)
        self.assertEqual(client.call("echo", {"k": 3}).body, {"k": 3})  # the session goes on
        client.close()

    def test_the_responses_of_the_server_itself_carry_the_key(self) -> None:
        server = self.server()
        unknown = {"ncp": 2, "session": str(uuid.uuid4()), "seq": 1, "op": "echo", "ack": "0" * 64, "body": {}}
        (reply,) = self.route(server, F.encode(unknown, key=self.KEY))
        message = F.decode(reply, F.MAX_BOUND, key=self.KEY).message
        self.assertEqual((message["outcome"], message["code"]), ("ended", "session_expired"))
        with self.assertRaises(F.FrameError):
            F.decode(reply, F.MAX_BOUND)  # not a plain digest

    def test_an_owner_without_the_servers_key_gets_no_session(self) -> None:
        server = self.server(owner_key=None)
        with self.assertRaises(ncp.CallError):
            self.client(server).open()
        self.assertEqual(server.sessions, 0)

    def test_a_large_frame_of_a_session_the_server_does_not_hold_is_dropped(self) -> None:
        server = self.server()
        client = self.client(server, bound=F.DEFAULT_BOUND)
        client.open()  # the server now holds a session with a bound above the handshake bound
        large = {"ncp": 2, "session": str(uuid.uuid4()), "seq": 1, "op": "echo", "ack": "0" * 64,
                 "body": {"x": "y" * F.HANDSHAKE_BOUND}}
        self.assertEqual(self.route(server, F.encode(large, key=self.KEY)), [])
        self.assertEqual(client.call("echo", {"x": "y" * F.HANDSHAKE_BOUND}).body["x"], "y" * F.HANDSHAKE_BOUND)

    def test_the_server_raises_its_bound_before_it_answers_open(self) -> None:
        # A client can send a frame of the session bound as soon as it has the `open` response,
        # so the server must check frames against that bound before it sends the response.
        server = self.server()
        at_reply: list[int] = []

        class Recording(FakeQuery):
            def reply(self, key: str, payload: bytes) -> None:
                at_reply.append(server.largest)
                super().reply(key, payload)

        session = str(uuid.uuid4())
        opening = F.encode({"ncp": 2, "session": session, "seq": 0, "op": "open", "ack": None,
                            "body": {"application": "echo", "contract": CONTRACT.identity, "bound": F.DEFAULT_BOUND}},
                           key=self.KEY)
        replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(Recording(opening, replies))
        opened = F.decode(replies.get(timeout=5), F.MAX_BOUND, key=self.KEY)
        self.assertEqual((opened.message["outcome"], opened.message["body"]["bound"]), ("ok", F.DEFAULT_BOUND))
        self.assertEqual(at_reply, [F.DEFAULT_BOUND])
        large = {"x": "y" * (2 * F.HANDSHAKE_BOUND)}
        step = F.encode({"ncp": 2, "session": session, "seq": 1, "op": "echo", "ack": opened.identity, "body": large},
                        key=self.KEY)
        (reply,) = self.route(server, step)
        self.assertEqual(F.decode(reply, F.MAX_BOUND, key=self.KEY).message["body"], large)

    def test_a_request_of_another_protocol_version_gets_wrong_protocol(self) -> None:
        server = self.server()
        later = {"ncp": 3, "session": str(uuid.uuid4()), "seq": 0, "later": [1]}
        (reply,) = self.route(server, F.encode(later, key=self.KEY))
        message = F.decode(reply, F.MAX_BOUND, key=self.KEY).message
        self.assertEqual((message["outcome"], message["code"]), ("rejected", "wrong_protocol"))
        self.assertEqual(server.sessions, 0)

    def test_worker_drains_queued_queries_on_close(self) -> None:
        gate = threading.Event()
        entered = threading.Event()

        class Slow:
            def validate(self, request) -> None:
                pass

            def execute(self, request) -> dict:
                entered.set()
                gate.wait(5)
                return dict(request.body)

        server = ncp_zenoh.Server(
            None, "test/drain", lambda: ncp.Owner(CONTRACT, Slow(), observer=QUIET), observer=QUIET
        )
        self.servers.append(server)
        session = str(uuid.uuid4())
        opening = F.encode({"ncp": 2, "session": session, "seq": 0, "op": "open", "ack": None,
                            "body": {"application": "echo", "contract": CONTRACT.identity, "bound": F.HANDSHAKE_BOUND}})
        open_replies: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(opening, open_replies))
        opened = F.decode(open_replies.get(timeout=5), F.MAX_BOUND)
        step1 = F.encode(
            {"ncp": 2, "session": session, "seq": 1, "op": "echo", "ack": opened.identity, "body": {"k": 1}}
        )
        replies1: queue.SimpleQueue = queue.SimpleQueue()
        replies2: queue.SimpleQueue = queue.SimpleQueue()
        server._on_query(FakeQuery(step1, replies1))
        self.assertTrue(entered.wait(5))
        # Enqueue a second copy while the first is in progress, then close the worker before releasing it.
        server._on_query(FakeQuery(step1, replies2))
        worker = server.workers[session]
        worker.close()
        gate.set()
        worker.thread.join(timeout=5)
        self.assertFalse(worker.thread.is_alive())
        first = F.decode(replies1.get(timeout=5), F.MAX_BOUND).message
        second = F.decode(replies2.get(timeout=5), F.MAX_BOUND).message
        self.assertEqual((first["outcome"], first["body"]), ("ok", {"k": 1}))
        self.assertEqual((second["outcome"], second["body"]), ("ok", {"k": 1}))


class ExpiryTests(unittest.TestCase):
    def test_large_frame_needs_a_live_negotiated_bound(self) -> None:
        service = plain_service(expire_after_s=1.0)
        self.addCleanup(service.close)
        channel = ncp_zenoh.ZenohChannel(service.client_session, service.name, timeout=TIMEOUT_S)
        client = ncp.Client(channel, CONTRACT, retries=0, observer=QUIET)
        client.open()
        body = {"k": 1, "x": "y" * F.HANDSHAKE_BOUND}
        self.assertEqual(client.call("echo", body).body, body)
        # Another live session's larger bound does not apply to an unknown session.
        unknown = {"ncp": 2, "session": str(uuid.uuid4()), "seq": 1, "op": "echo", "ack": "0" * 64, "body": body}
        self.assertEqual(service.raw(F.encode(unknown)), [])
        deadline = time.monotonic() + 5.0
        while service.server.sessions and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(service.server.sessions, 0)
        with self.assertRaises(ncp.Ended) as caught:
            client.call("echo", {**body, "k": 2})
        self.assertEqual((caught.exception.code, caught.exception.executed), ("local.timeout", ncp.Executed.UNKNOWN))
        self.assertTrue(service.answers())  # small unknown-session probe still receives a reply
        self.assertEqual(service.counts, {1: 1})

    def test_a_forgotten_session_ends_with_session_expired(self) -> None:
        service = plain_service(expire_after_s=0.3)
        try:
            client = service.client()
            client.open()
            self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})
            time.sleep(0.8)
            with self.assertRaises(ncp.Ended) as caught:
                client.call("echo", {"k": 2})
            self.assertEqual(
                (caught.exception.code, caught.exception.executed), ("session_expired", ncp.Executed.UNKNOWN)
            )
            self.assertNotIn(2, service.counts)
        finally:
            service.close()


class SlowStepTests(unittest.TestCase):
    def test_a_step_longer_than_the_expiry_time_keeps_its_session(self) -> None:
        service = plain_service(expire_after_s=0.4)
        try:
            client = service.client(timeout=2.0)
            client.open()
            self.assertEqual(client.call("sleep", {"k": 1, "seconds": 0.8}).body, {"k": 1, "seconds": 0.8})
            self.assertEqual(client.call("echo", {"k": 2}).body, {"k": 2})  # the session is still known
            client.close()
            self.assertEqual(service.counts, {1: 1, 2: 1})
        finally:
            service.close()


class StreamTests(unittest.TestCase):
    def test_a_subscriber_accepts_every_message_in_order(self) -> None:
        endpoint = f"tcp/127.0.0.1:{free_port()}"
        publishing, subscribing = (
            zenoh.open(plain_config(listen=[endpoint])),
            zenoh.open(plain_config(connect=[endpoint])),
        )
        try:
            self.assertTrue(wait_for_peer(subscribing))
            contract = "a" * 64
            checker, deliveries, done = ncp.Subscriber({contract}), [], threading.Event()

            def on_frame(frame: bytes) -> None:
                deliveries.append(checker.receive(frame))
                if len(deliveries) == 20:
                    done.set()

            subscriber = ncp_zenoh.subscribe(subscribing, "test/sensors", on_frame)
            time.sleep(0.3)  # let the subscription reach the publisher
            publisher = ncp.Publisher("sensors", contract, ncp_zenoh.stream_sender(publishing, "test/sensors"))
            for t in range(20):
                publisher.publish({"t": t})
            self.assertTrue(done.wait(5))
            self.assertEqual([d.status for d in deliveries], ["accepted"] * 20)
            self.assertEqual([d.message["body"]["t"] for d in deliveries], list(range(20)))
            subscriber.undeclare()
        finally:
            subscribing.close()
            publishing.close()

    def test_names_must_be_plain_keys(self) -> None:
        for name in ("", "a/*", "a//b", "a/$b", "a b", "x" * 300):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ncp_zenoh.exchange_key(name)


@unittest.skipUnless(os.environ.get("NCP_ZENOH_RUST_EXAMPLES"), "needs the Rust examples of the binding")
class CrossLanguageTests(unittest.TestCase):
    """The Python client against the Rust owner (bindings/zenoh/rust/examples/zenoh_echo_owner.rs)."""

    def test_python_client_with_the_rust_owner(self) -> None:
        endpoint = f"tcp/127.0.0.1:{free_port()}"
        name = f"test/{uuid.uuid4().hex[:8]}"
        log = Path(tempfile.mkdtemp()) / "executions.jsonl"
        owner = subprocess.Popen(
            [str(Path(os.environ["NCP_ZENOH_RUST_EXAMPLES"]) / "zenoh_echo_owner"), name, endpoint],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=dict(os.environ, NCP_EXECUTION_LOG=str(log)),
        )
        session = zenoh.open(plain_config(connect=[endpoint]))
        try:
            self.assertEqual(owner.stdout.readline().strip(), "ready")
            self.assertTrue(wait_for_peer(session))
            channel = Dropping(session, name, lose="reply", seq=2)
            client = ncp.Client(channel, CONTRACT, timeout=TIMEOUT_S, observer=QUIET)
            client.open()
            values = ncp.Array("u32", (3,), b"\x01\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00")
            for k in (1, 2, 3):
                result = client.call("echo", {"k": k, "a": values})
                self.assertEqual(result.body["k"], k)
                self.assertEqual(result.body["a"].tolist(), [1, 2, 3])
            client.close()
            self.assertTrue(channel.lost)
            executed = [json.loads(line)["k"] for line in log.read_text().splitlines()]
            self.assertEqual(executed, [1, 2, 3])  # the lost reply did not run step 2 again
        finally:
            session.close()
            owner.stdin.close()
            owner.wait(10)
            owner.stdout.close()
            shutil.rmtree(log.parent)


def openssl(*args: str, cwd: Path) -> None:
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True)


def make_ca(directory: Path, name: str) -> None:
    openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", f"{name}.key", cwd=directory)
    (directory / f"{name}.ext").write_text(
        "basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n"
    )
    openssl("req", "-new", "-key", f"{name}.key", "-subj", f"/CN={name}", "-out", f"{name}.csr", cwd=directory)
    openssl(
        "x509", "-req", "-in", f"{name}.csr", "-signkey", f"{name}.key", "-days", "30",
        "-extfile", f"{name}.ext", "-out", f"{name}.pem", cwd=directory,
    )  # fmt: skip


def make_certificate(directory: Path, ca: str, name: str) -> None:
    openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", f"{name}.key", cwd=directory)
    (directory / f"{name}.ext").write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth,clientAuth\nsubjectAltName=DNS:localhost\n"
    )
    openssl("req", "-new", "-key", f"{name}.key", "-subj", f"/CN={name}", "-out", f"{name}.csr", cwd=directory)
    openssl(
        "x509", "-req", "-in", f"{name}.csr", "-CA", f"{ca}.pem", "-CAkey", f"{ca}.key", "-CAcreateserial",
        "-days", "30", "-extfile", f"{name}.ext", "-out", f"{name}.pem", cwd=directory,
    )  # fmt: skip


def tls(directory: Path, ca: str, name: str, **endpoints: list[str]) -> zenoh.Config:
    return ncp_zenoh.secure_config(
        root_ca_certificate=str(directory / f"{ca}.pem"),
        certificate=str(directory / f"{name}.pem"),
        private_key=str(directory / f"{name}.key"),
        **endpoints,
    )


def access_control(config: zenoh.Config, service: str, allowed: str) -> zenoh.Config:
    """Allow only the peer whose certificate names `allowed` to query the service."""
    key = ncp_zenoh.exchange_key(service)
    rules = {
        "enabled": True,
        "default_permission": "deny",
        "rules": [
            {
                "id": "ncp-exchange",
                "messages": ["query", "reply", "declare_queryable"],
                "flows": ["ingress", "egress"],
                "permission": "allow",
                "key_exprs": [key],
            }
        ],
        "subjects": [{"id": "allowed-client", "cert_common_names": [allowed]}],
        "policies": [{"rules": ["ncp-exchange"], "subjects": ["allowed-client"]}],
    }
    config.insert_json5("access_control", json.dumps(rules))
    return config


def client_access_control(config: zenoh.Config, service: str, owner: str) -> zenoh.Config:
    """Rule 9.2.6, the client's side: admit only the peer whose certificate names `owner` as the one
    that may declare the queryable of the service and reply on its key."""
    key = ncp_zenoh.exchange_key(service)
    rules = {
        "enabled": True,
        "default_permission": "deny",
        "rules": [
            {"id": "send-queries", "messages": ["query"], "flows": ["egress"], "permission": "allow",
             "key_exprs": [key]},
            {"id": "owner-replies", "messages": ["reply", "declare_queryable"], "flows": ["ingress"],
             "permission": "allow", "key_exprs": [key]},
        ],
        "subjects": [{"id": "owner", "cert_common_names": [owner]}],
        "policies": [{"rules": ["send-queries", "owner-replies"], "subjects": ["owner"]}],
    }
    config.insert_json5("access_control", json.dumps(rules))
    return config


class ConfigTests(unittest.TestCase):
    def test_secure_config_disables_compression_independently_of_wheel_defaults(self) -> None:
        from unittest.mock import patch

        defaults = zenoh.Config()
        keys = [f"transport/{kind}/compression/enabled" for kind in ("unicast", "multicast")]
        for key in keys:
            defaults.insert_json5(key, "true")
        with patch.object(zenoh, "Config", return_value=defaults):
            config = ncp_zenoh.secure_config(
                root_ca_certificate="ca.pem",
                certificate="cert.pem",
                private_key="key.pem",
                listen=["tls/localhost:7447"],
            )
        for key in keys:
            self.assertIs(json.loads(config.get_json(key)), False, key)


@unittest.skipUnless(shutil.which("openssl"), "needs the openssl command")
class TlsTests(unittest.TestCase):
    """Rule 9.2.6: mutual TLS, and access control by the client's certificate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = Path(tempfile.mkdtemp())
        make_ca(cls.directory, "ca")
        make_ca(cls.directory, "other-ca")
        for name in ("owner", "client-a", "client-b"):
            make_certificate(cls.directory, "ca", name)
        make_certificate(cls.directory, "other-ca", "intruder")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.directory)

    def service(
        self, client: str, ca: str = "ca", allowed: str | None = None, owner: str = "owner",
        trusted_owner: str | None = None,
    ) -> Service:
        endpoint = f"tls/localhost:{free_port()}"
        name = f"test/{uuid.uuid4().hex[:8]}"
        owner_config = tls(self.directory, "ca", owner, listen=[endpoint])
        if allowed is not None:
            owner_config = access_control(owner_config, name, allowed)
        client_config = tls(self.directory, ca, client, connect=[endpoint])
        if trusted_owner is not None:
            client_config = client_access_control(client_config, name, trusted_owner)
        service = Service.__new__(Service)
        service.counts, service.name = {}, name
        service.owner_session = zenoh.open(owner_config)
        service.client_session = zenoh.open(client_config)

        def make_owner() -> ncp.Owner:
            return ncp.Owner(CONTRACT, Counting(service.counts), observer=QUIET)

        service.server = ncp_zenoh.Server(service.owner_session, name, make_owner, observer=QUIET).start()
        service.linked = wait_for_peer(service.client_session, 3.0)
        return service

    def test_mutual_tls_admits_a_client_with_a_certificate_of_the_ca(self) -> None:
        service = self.service("client-a")
        try:
            self.assertTrue(service.linked)
            client = service.client()
            client.open()
            self.assertEqual(client.call("echo", {"k": 1}).body, {"k": 1})
            client.close()
        finally:
            service.close()

    def test_mutual_tls_refuses_a_client_of_another_ca(self) -> None:
        service = self.service("intruder", ca="other-ca")
        try:
            self.assertFalse(service.linked)
            with self.assertRaises(ncp.Ended) as caught:
                service.client().open()
            self.assertEqual(caught.exception.code, "local.timeout")
            self.assertEqual(service.counts, {})
        finally:
            service.close()

    def test_access_control_admits_only_the_named_certificate(self) -> None:
        # The last case is the control: without access control, client-b is admitted, so its refusal
        # in the second case comes from the access control, not from its certificate.
        for client, allowed, admitted in (
            ("client-a", "client-a", True),
            ("client-b", "client-a", False),
            ("client-b", None, True),
        ):
            with self.subTest(client=client, allowed=allowed):
                service = self.service(client, allowed=allowed)
                try:
                    self.assertTrue(service.linked)  # both certificates come from the CA
                    session = service.client()
                    if admitted:
                        session.open()
                        self.assertEqual(session.call("echo", {"k": 1}).body, {"k": 1})
                        session.close()
                    else:
                        with self.assertRaises(ncp.Ended) as caught:
                            session.open()
                        self.assertEqual(caught.exception.code, "local.timeout")
                        self.assertEqual(service.counts, {})
                finally:
                    service.close()


    def test_the_client_admits_only_the_owner_it_trusts(self) -> None:
        # The client's side of rule 9.2.6. An impostor with a certificate of the same CA declares
        # the service. The last case is the control: without the client's access control, the
        # impostor answers, so the refusal in the second case comes from the access control.
        for owner, trusted, answered in (
            ("owner", "owner", True),
            ("client-b", "owner", False),
            ("client-b", None, True),
        ):
            with self.subTest(owner=owner, trusted=trusted):
                service = self.service("client-a", owner=owner, trusted_owner=trusted)
                try:
                    self.assertTrue(service.linked)
                    session = service.client()
                    if answered:
                        session.open()
                        self.assertEqual(session.call("echo", {"k": 1}).body, {"k": 1})
                        session.close()
                    else:
                        with self.assertRaises(ncp.Ended) as caught:
                            session.open()
                        self.assertEqual(caught.exception.code, "local.timeout")
                        self.assertEqual(service.counts, {})
                finally:
                    service.close()

if __name__ == "__main__":
    os.environ.setdefault("RUST_LOG", "error")
    unittest.main()
