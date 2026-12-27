"""Bounded application receipts. The CLI emits the two live owner projections as JSON."""

from __future__ import annotations

import json
import os
import select
import socket
import subprocess
import sys
import threading
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
import ncp  # noqa: E402
from ncp import receipts as R  # noqa: E402

WAIT = 10
CONTRACT = ncp.Contract.load(ROOT / "rust/examples/round_receipts.json")
EXPECTED = {
    "before": "unknown",
    "during": "pending",
    "after": "committed",
    "wrong_id": "unknown",
    "after_next": "unknown",
    "after_failure": "unknown",
    "held_after_failure": "committed",
    "restarted": "unknown",
    "retained": True,
}


def command(word):
    return {"cmd": ncp.Array("u32", [1], word.to_bytes(4, "little"))}


class Application:
    def __init__(self):
        self.entered = threading.Event()
        self.go = threading.Event()
        self.seen = []

    def __call__(self, k, inputs):
        word = int.from_bytes(inputs[0][1]["cmd"].data, "little")
        self.seen.append(word)
        if k == 1:
            self.entered.set()
            if not self.go.wait(WAIT):
                raise TimeoutError("missing projection barrier")
        if k == 3:
            raise RuntimeError("application failed after entry")
        return {"a": {"value": command(word + 1)["cmd"], "pad": "x" * 70000 if k == 1 else ""}}


class Cut:
    lossy = False
    local = False

    def __init__(self, port):
        self.stream = ncp.connect_tcp("127.0.0.1", port, timeout=WAIT)
        self.discard = False

    def send(self, frame):
        self.stream.send(frame)

    def receive(self, bound, timeout):
        data = self.stream.receive(bound, timeout)
        if self.discard:
            self.discard = False
            raise EOFError("lost original reply")
        return data

    def close(self):
        self.stream.close()


def opened(port, bound=262144):
    c = ncp.Client(Cut(port), CONTRACT, features=R.features("a"), bound=bound, timeout=WAIT)
    c.open()
    return c


@contextmanager
def peer(binary, *args):
    with subprocess.Popen([binary, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:

        def read():
            if not select.select([process.stdout], [], [], WAIT)[0]:
                raise TimeoutError("missing Rust control line")
            value = process.stdout.readline().rstrip("\n")
            if not value:
                raise RuntimeError("Rust peer stopped before completing the projection")
            return value

        def send(line):
            print(line, file=process.stdin, flush=True)

        try:
            yield read, send
            if process.wait(timeout=WAIT) != 0:
                raise RuntimeError("Rust peer failed")
        finally:
            if process.poll() is None:
                process.kill()


def server(app):
    world = ncp.Rounds(CONTRACT, "step", ["a"], app, deadline=WAIT, receipts=R.Policy(1, 131072))
    return ncp.TcpServer(lambda: world.owner_for("a")).start()


def projection(binary):
    # Use explicit checks here: the oracle runs under ordinary and optimized Python.
    check = unittest.TestCase()
    with peer(binary, "serve") as (read, send):
        port = int(read())
        first = opened(port, 65536)
        reader = opened(port)
        absent = R.Ticket(CONTRACT.identity, ncp.rounds.report(first)["history"], "a", 1, "0" * 64)
        trace = {"before": R.lookup(reader, absent).status}
        first.channel.discard = True
        pending, ticket = R.start(first, "a", "step", 1, command(7))
        check.assertEqual(read(), "entered")
        trace["during"] = R.lookup(reader, ticket).status
        send("release")
        with check.assertRaises(ncp.Ended) as lost:
            first.finish(pending)
        check.assertEqual(lost.exception.executed, ncp.Executed.UNKNOWN)
        trace["after"] = R.lookup(reader, ticket).status
        receipt = R.lookup(reader, ticket, include_result=True)
        check.assertEqual(receipt.status, "committed")
        check.assertIsNone(CONTRACT.check_result("step", receipt.result))
        check.assertEqual(int.from_bytes(receipt.result["value"].data, "little"), 8)
        trace["retained"] = receipt.retained
        trace["wrong_id"] = R.lookup(reader, absent).status
        pending, second = R.start(reader, "a", "step", 2, command(11))
        ncp.RoundRecord.of(reader.finish(pending), "a", expected_round=2)
        first.close()
        trace["after_next"] = R.lookup(reader, ticket).status
        pending, failed = R.start(reader, "a", "step", 3, command(13))
        with check.assertRaises(ncp.Ended) as stopped:
            reader.finish(pending)
        check.assertEqual((stopped.exception.code, stopped.exception.executed), ("owner_failure", ncp.Executed.UNKNOWN))
        reader.close()
        inspector = opened(port)
        trace["after_failure"] = R.lookup(inspector, failed).status
        trace["held_after_failure"] = R.lookup(inspector, second).status
        inspector.close()
        send("restart")
        restarted = opened(int(read()))
        check.assertNotEqual(ncp.rounds.report(restarted)["history"], second.history)
        trace["restarted"] = R.lookup(restarted, second).status
        restarted.close()
        send("stop")

    app = Application()
    host = server(app)
    try:
        with check.assertLogs("ncp", level="ERROR"), peer(binary, "check", str(host.address[1])) as (read, send):
            check.assertTrue(app.entered.wait(WAIT))
            send("entered")
            check.assertEqual(read(), "release")
            app.go.set()
            check.assertEqual(read(), "restart")
            host.stop()
            check.assertEqual(app.seen, [7, 11, 13])
            fresh = Application()
            host = server(fresh)
            send(host.address[1])
            reverse = json.loads(read())
            check.assertEqual(fresh.seen, [])
    finally:
        app.go.set()
        host.stop()
    return {"rust_owner": trace, "python_owner": reverse}


CASES = json.loads((ROOT / "rust/tests/data/round_receipts.json").read_text())


class Local:
    lossy = False
    local = True

    def __init__(self, owner):
        self.owner = owner

    def send(self, frame):
        self.response = self.owner.handle(frame)
        if self.owner.handle(frame) != self.response:
            raise RuntimeError("changed reply on duplicate")

    def receive(self, bound, timeout):
        return self.response

    def close(self):
        self.owner.finish("lost")


def connected(world, member="a", bound=262144):
    c = ncp.Client(Local(world.owner_for(member)), CONTRACT, features=R.features(member), bound=bound)
    c.open()
    return c


def world_for(app, *, members=("a",), size=131072):
    return ncp.Rounds(CONTRACT, "step", members, app, deadline=WAIT, receipts=R.Policy(2, size))


class Reports:
    """A peer returning deliberately inconsistent application evidence."""

    def __init__(self, grant=None, evidence=None, with_record=False):
        self.grant, self.evidence, self.with_record = grant or {}, evidence or {}, with_record
        self.calls = 0

    def open(self, info):
        return {
            "ncp.rounds": {"rev": 3, "history": "0" * 32, "closed": 1},
            R.FEATURE: {"member": "a", "version": 1, "window": 1, "step": "step", "result_bytes": 4096, **self.grant},
        }

    def validate(self, request):
        pass

    def execute(self, request):
        self.calls += 1
        body = {
            "status": "committed",
            "member": "a",
            "round": 1,
            "history": "0" * 32,
            "request": "b" * 64,
            "retained": False,
            **self.evidence,
        }
        if self.with_record:
            # A well-formed row must attest the original command, not this query.
            body["retained"] = True
            body["result"] = {
                "ncp.round_record": {
                    "round": 1,
                    "agents": ["a"],
                    "missing": [],
                    "requests": ncp.Array("u8", [1, 32], bytes.fromhex(request.identity)),
                }
            }
        return body

    def client(self):
        client = ncp.Client(Local(ncp.Owner(CONTRACT, self)), CONTRACT, features=R.features("a"))
        client.open()
        return client


class ReceiptTests(unittest.TestCase):
    def test_limits_include_roster_and_staging_and_pin_is_mandatory(self):
        for case in CASES["limits"]:
            with self.subTest(**case):
                try:
                    ncp.Rounds(
                        CONTRACT,
                        "step",
                        [str(i) for i in range(case["members"])],
                        self.fail,
                        deadline=WAIT,
                        receipts=R.Policy(case["window"], case["bytes"]),
                    )
                    accepted = True
                except ValueError:
                    accepted = False
                self.assertIs(accepted, case["valid"])
        for window, size in [(True, 0), (1, False), (1.0, 4096)]:
            with self.assertRaises(ValueError):
                R.Policy(window, size)
        w = world_for(self.fail)
        with self.assertRaises(ValueError):
            w.owner()
        with self.assertRaises(ValueError):
            w.owner_for("missing")
        with self.assertRaises(ValueError):
            ncp.Rounds(CONTRACT, "reconcile", ["a"], self.fail, deadline=WAIT, receipts=R.Policy(1, 1))

    def test_no_downgrade_or_cross_member_lookup(self):
        calls = []
        w = world_for(lambda *args: calls.append(args), members=["a", "b"])
        for features in [
            {},
            {"ncp.rounds": {"rev": [3]}},
            R.features("b"),
            {**R.features("a"), "ncp.rounds": {"rev": [2]}},
            {**R.features("a"), R.FEATURE: {"version": True, "member": "a"}},
        ]:
            c = ncp.Client(Local(w.owner_for("a")), CONTRACT, features=features)
            with self.assertRaises(ncp.Rejected) as refused:
                c.open()
            self.assertEqual(refused.exception.code, "refused")
        other = ncp.Contract.from_bytes(CONTRACT.data.replace(b'"receipt-world"', b'"other-world"'))
        with self.assertRaises(ncp.Rejected) as bad:
            ncp.Client(Local(w.owner_for("a")), other, features=R.features("a")).open()
        self.assertEqual(bad.exception.code, "contract_mismatch")
        legacy = ncp.Rounds(CONTRACT, "step", ["a"], self.fail, deadline=WAIT)
        old = ncp.Client(Local(legacy.owner()), CONTRACT, features=R.features("a"))
        old.open()
        with self.assertRaises(ncp.ProtocolError):
            R.start(old, "a", "step", 1, command(7))
        self.assertEqual(old.state.seq, 0)
        c = connected(w)
        with self.assertRaises(ncp.Declined):
            c.call("step", {**command(7), "ncp.round": {"agent": "b", "round": 1}})
        query = {"history": w.history, "member": "a", "round": 1, "request": "1" * 64, "include_result": False}
        for changed in CASES["bad_queries"]:
            with self.subTest(changed=changed), self.assertRaises(ncp.Declined):
                c.call(R.OP, {**query, **changed})
        self.assertEqual((w.closed, calls), (0, []))

    def test_client_checks_grants_evidence_and_embedded_request_identity(self):
        for fields in CASES["bad_grants"]:
            app = Reports(grant=fields)
            with self.subTest(grant=fields), self.assertRaises(ncp.ProtocolError):
                R.start(app.client(), "a", "step", 1, command(7))
            self.assertEqual(app.calls, 0)
        ticket = R.Ticket(CONTRACT.identity, "0" * 32, "a", 1, "b" * 64)
        for fields in CASES["bad_evidence"]:
            with self.subTest(evidence=fields), self.assertRaises(ncp.ProtocolError):
                inspector = Reports(evidence=fields).client()
                R.lookup(inspector, ticket)
            self.assertTrue(inspector.ended)
        with self.assertRaises(ncp.ProtocolError):
            R.lookup(Reports(with_record=True).client(), ticket, include_result=True)
        with self.assertRaises(ncp.ProtocolError):
            R.lookup(Reports().client(), replace(ticket, history="2" * 32))
        with self.assertRaises(ncp.UsageError):
            R.lookup(Reports().client(), replace(ticket, contract="0" * 64))

    def test_mutable_results_disconnect_and_late_cleanup(self):
        source = bytearray((8).to_bytes(4, "little"))
        entered, release = threading.Event(), threading.Event()
        calls = []

        def app(k, inputs):
            calls.append(k)
            entered.set()
            self.assertTrue(release.wait(WAIT))
            return {"a": {"value": ncp.Array("u32", [1], source)}}

        w = world_for(app)
        left, right = socket.socketpair()
        host = ncp.StreamChannel.from_socket(right)
        worker = threading.Thread(target=ncp.serve, args=(w.owner_for("a"), host), daemon=True)
        worker.start()
        c = ncp.Client(ncp.StreamChannel.from_socket(left), CONTRACT, features=R.features("a"), timeout=WAIT)
        c.open()
        _, ticket = R.start(c, "a", "step", 1, command(7))
        self.assertTrue(entered.wait(WAIT))
        c.channel.close()  # peer disappears during execution, before the application returns
        inspector = connected(w)
        self.assertEqual(R.lookup(inspector, ticket, include_result=True), R.Receipt("pending"))
        release.set()
        worker.join(WAIT)
        self.assertFalse(worker.is_alive())
        source[:] = (99).to_bytes(4, "little")
        receipt = R.lookup(inspector, ticket, include_result=True)
        self.assertEqual(int.from_bytes(receipt.result["value"].data, "little"), 8)
        receipt.result.clear()  # a lookup cannot destroy the owner's copy
        again = R.lookup(inspector, ticket, include_result=True)
        self.assertEqual(int.from_bytes(again.result["value"].data, "little"), 8)
        self.assertEqual(R.lookup(inspector, replace(ticket, round=2)), R.Receipt("unknown"))
        self.assertEqual(calls, [1])

    def test_two_members_distinct_commands_and_per_result_budget(self):
        def app(k, inputs):
            return {name: {"value": body["cmd"], "extra": "x" * 4096 if name == "b" else ""} for name, body in inputs}

        w = world_for(app, members=["b", "a"], size=1024)
        clients = {}
        workers = []
        for name in ("a", "b"):
            left, right = ncp.channel_pair()
            worker = threading.Thread(target=ncp.serve_channel, args=(w.owner_for(name), right), daemon=True)
            worker.start()
            workers.append(worker)
            clients[name] = ncp.Client(left, CONTRACT, features=R.features(name), timeout=WAIT)
            clients[name].open()
        a, b = clients["a"], clients["b"]
        p, t = R.start(a, "a", "step", 1, command(7))
        q, u = R.start(b, "b", "step", 1, command(11))
        self.assertEqual(ncp.RoundRecord.of(a.finish(p), "a"), ncp.RoundRecord.of(b.finish(q), "b"))
        self.assertEqual(R.lookup(a, replace(t, request=u.request)), R.Receipt("unknown"))
        self.assertEqual(R.lookup(b, u, include_result=True), R.Receipt("committed", False))
        result = R.lookup(a, t, include_result=True).result
        self.assertEqual(int.from_bytes(result["value"].data, "little"), 7)
        self.assertEqual(result["ncp.round_record"]["agents"], ["b", "a"])
        for client in (a, b):
            client.close()
        for worker in workers:
            worker.join(WAIT)
            self.assertFalse(worker.is_alive())

    def test_tiny_query_bound_does_not_evict_or_reapply(self):
        calls = []

        def app(k, inputs):
            calls.append(k)
            return {"a": {"value": inputs[0][1]["cmd"], "extra": "x" * 70000}}

        w = world_for(app)
        first = connected(w)
        p, t = R.start(first, "a", "step", 1, command(7))
        first.finish(p)
        small = connected(w, bound=65536)
        self.assertEqual(R.lookup(small, t), R.Receipt("committed", True))
        with self.assertRaises(ncp.Ended) as caught:
            R.lookup(small, t, include_result=True)
        self.assertEqual(caught.exception.code, "result_too_large")
        self.assertNotEqual(caught.exception.request, t.request)
        self.assertIsNotNone(R.lookup(first, t, include_result=True).result)
        self.assertEqual(calls, [1])

    def test_zero_retention_keeps_positive_evidence_without_output(self):
        w = world_for(lambda _, entries: {"a": {"value": entries[0][1]["cmd"]}}, size=0)
        c = connected(w)
        pending, ticket = R.start(c, "a", "step", 1, command(7))
        ncp.RoundRecord.of(c.finish(pending), "a", expected_round=1)
        self.assertEqual(R.lookup(c, ticket, include_result=True), R.Receipt("committed", False))
        self.assertEqual(w.closed, 1)

    def test_bad_output_and_interrupted_reservation_publish_nothing(self):
        w = world_for(lambda *_: {"a": {"value": 11}})
        c = connected(w)
        with self.assertLogs("ncp", level="ERROR"):
            p, t = R.start(c, "a", "step", 1, command(7))
            with self.assertRaises(ncp.Ended):
                c.finish(p)
        self.assertEqual(R.lookup(connected(w), t), R.Receipt("unknown"))
        w = world_for(self.fail)
        a = connected(w)
        observer = connected(w)
        req = ncp.Request(
            "step",
            {**command(7), "ncp.round": {"agent": "a", "round": 1}},
            [],
            1,
            a.session,
            "1" * 64,
            CONTRACT,
            None,
            a.enabled,
            a.nonce,
        )
        a.channel.owner.handler.validate(req)
        ticket = R.Ticket(CONTRACT.identity, w.history, "a", 1, req.identity)
        self.assertEqual(R.lookup(observer, ticket), R.Receipt("pending"))
        a.channel.owner.finish("lost")
        self.assertEqual(R.lookup(observer, ticket), R.Receipt("unknown"))

    @unittest.skipUnless("NCP_RUST_EXAMPLES" in os.environ, "set NCP_RUST_EXAMPLES to the Rust examples directory")
    def test_typed_recovery_against_both_live_owners(self):
        found = projection(Path(os.environ["NCP_RUST_EXAMPLES"]) / "round_receipts")
        self.assertEqual(found, {"rust_owner": EXPECTED, "python_owner": EXPECTED})
        for row in found.values():
            self.assertIs(row["retained"], True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--projection":
        print(json.dumps(projection(Path(sys.argv[2]).resolve()), sort_keys=True))
    else:
        unittest.main()
