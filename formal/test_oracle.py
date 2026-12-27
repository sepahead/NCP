"""Focused SDK comparisons. Run with python3 -I test_oracle.py after lake build."""

import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "python"))

import ncp  # noqa: E402
from ncp import Contract, client, frame, messages, transcript  # noqa: E402

CONTRACT = Contract.from_bytes(
    b'{"ncp_contract":1,"application":"model","version":"1","operations":{"step":{}},"streams":{}}'
)
TYPED = Contract.from_bytes(
    b'{"ncp_contract":1,"application":"model","version":"1","operations":{"step":{"ncp.schema":'
    b'{"request":{"type":"integer"},"result":{"type":"integer"}}}},"streams":{}}'
)
SESSION = "6f1c2e4a-9b3d-4c8e-a1f0-2d4b6c8e0a1b"
OTHER = "1b2c3d4e-5f60-4718-9a2b-3c4d5e6f7a8b"
OPEN = "2 1 0 open - 0 1 0 = ok - opened:65536:9"


def response(state, body, outcome="ok", code=None):
    return frame.encode(dict(ncp=2, session=SESSION, seq=state.pending.seq, request=state.pending.identity,
                             outcome=outcome, code=code, body=body))


class Recorder:
    def event(self, event):
        pass


class Direct:
    lossy = False
    local = True

    def __init__(self, owner, lose_step=False):
        self.owner = owner
        self.lose_step = lose_step

    def send(self, wire):
        self.reply = self.owner.handle(wire)

    def receive(self, bound, timeout):
        if self.lose_step and frame.decode(self.reply, bound).message["seq"] == 2:
            raise EOFError("lost step response")
        return self.reply

    def close(self):
        self.owner.finish()


def opened(owner, contract=CONTRACT, features=None):
    initial = client.new_state(contract, session=SESSION, bound=65536)
    state, wire = client.request(initial, "open", features=features)
    reply = owner.handle(wire)
    opened_state, result = client.receive(state, reply, lossy=False)
    if not isinstance(result, client.Result):
        raise AssertionError(result)
    return opened_state, (wire, reply)


def verdict(state, wire):
    _, result = client.receive(state, wire, lossy=False)
    if isinstance(result, client.Result):
        return "yes:ok"
    if isinstance(result, client.Declined):
        return "no:" + result.code
    return result.executed.value + ":" + result.code


class OracleCase(unittest.TestCase):
    def setUp(self):
        self.oracle = subprocess.Popen([HERE / ".lake/build/bin/ncp2-oracle"], text=True,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def tearDown(self):
        self.oracle.stdin.close()
        self.assertEqual(self.oracle.wait(timeout=10), 0)
        self.oracle.stdout.close()

    def ask(self, line):
        print(line, file=self.oracle.stdin, flush=True)
        result = self.oracle.stdout.readline().split()
        self.assertTrue(result, line)
        return result


class OracleTests(OracleCase):
    def pending(self, lossy):
        self.assertEqual(self.ask(f"creset {int(lossy)} 2"), ["-"])
        state = client.new_state(CONTRACT, session=SESSION, bound=65536)
        state, request = client.request(state, "open")
        self.assertEqual(self.ask("csend open 0")[0], "send")
        reply = response(state, dict(bound=65536, application=state.application, contract=state.contract,
                                     implementation="test", nonce=f"{9:032x}", features={}))
        state, value = client.receive(state, reply, lossy=lossy)
        self.assertIsInstance(value, client.Result)
        answer = self.ask("crecv 1 0 = ok - opened:65536:9")
        self.assertEqual(answer, ["ran", "0", answer[2], "1", "0", "-", "-", "-"])
        self.assertEqual(self.ask("tscan " + OPEN), ["last", "65536", answer[2]])
        self.open_pair = (request, reply)
        state, _ = client.request(state, "step", 8)
        self.sent = self.ask("csend step 8")
        self.assertEqual(self.sent, ["send", "0", answer[2], "1", "0", "1", self.sent[6], "1"])
        return state

    def test_notices(self):
        for lossy in (False, True):
            for code in ("shutdown", "bad_frame", "other"):
                for mode in ("bound", "session", "kept", "empty"):
                    with self.subTest(lossy=lossy, code=code, mode=mode):
                        state = self.pending(lossy)
                        s, k = SESSION, state.ack
                        a, b = "1", self.sent[2]
                        if mode == "session":
                            s, a = OTHER, "2"
                        if mode == "kept":
                            k, b = "0" * 64, "0"
                        if mode == "empty":
                            s = k = None
                            a = b = "-"
                        notice = messages.nameless_response(code, session=s, kept=k)
                        after, value = client.receive(state, notice, lossy=lossy)
                        line = self.ask(f"cnameless {code} {a} {b}")
                        if lossy:
                            self.assertIsNone(value)
                            self.assertEqual(after, state)
                            self.assertEqual(line, ["idle", *self.sent[1:]])
                        else:
                            verdict = {"no": "notRun", "unknown": "unknown"}[value.executed.value]
                            self.assertEqual(verdict, "notRun" if mode == "bound" and code != "other" else "unknown")
                            self.assertTrue(after.ended)
                            self.assertEqual(line, [verdict, "0", self.sent[2], "1", "1", "-", "-", "-"])

    def test_notice_version(self):
        for lossy, version in itertools.product((False, True), (1, 2, 3)):
            with self.subTest(lossy=lossy, version=version):
                state = self.pending(lossy)
                raw = messages.nameless_response("shutdown", session=SESSION, kept=state.ack)
                notice = frame.encode({**frame.decode(raw, 65536).message, "ncp": version})
                after, result = client.receive(state, notice, lossy=lossy)
                prediction = self.ask(f"cnotice {version} 1 {self.sent[2]}")
                actual = "idle" if result is None else {"unknown": "unknown", "no": "notRun"}[result.executed.value]
                self.assertEqual([actual, str(int(after.ended))], [prediction[0], prediction[4]])

    def test_staged_worker(self):
        class BrokenView:
            @property
            def __array_interface__(self):
                raise RuntimeError("result conversion")

        for outcome, stop in itertools.product(("ok", "large", "error", "invalid", "abandon"), (False, True)):
            with self.subTest(outcome=outcome, stop=stop):
                entered, resume, retrying = Event(), Event(), Event()
                starts = []

                class Handler:
                    def validate(self, request):
                        pass

                    def execute(self, request):
                        starts.append(request.identity)
                        entered.set()
                        if not resume.wait(5):
                            raise TimeoutError("callback not released")
                        if outcome == "error":
                            raise ValueError("callback")
                        return {"invalid": BrokenView(), "large": "x" * 70000}.get(outcome, 8)

                owner = ncp.Owner(CONTRACT, Handler(), observer=Recorder())
                state, _ = opened(owner)
                pending, wire = client.request(state, "step", 8)
                predicted = self.ask("x worker offer pass offer " + ("stop " if stop else "") + outcome + " offer")

                def retry():
                    retrying.set()
                    return owner.handle_decoded(owner.decode(wire))

                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(owner.handle, wire)
                    try:
                        self.assertTrue(entered.wait(5))
                        other = pool.submit(retry)
                        self.assertTrue(retrying.wait(5))
                        if stop:
                            owner.stop()
                        if outcome == "abandon":
                            # Even encoding the small terminal reply fails. This is
                            # not evidence of a bad request or of no execution.
                            with patch("ncp.owner._encode_reply", side_effect=frame.FrameError("lost commit")):
                                resume.set()
                                for result in (first, other):
                                    with self.assertRaises(RuntimeError):
                                        result.result(5)
                            self.assertTrue(owner.retired)
                            self.assertEqual(predicted[-2:], ["-", "-"])
                            _, lost = client.closed(pending)
                            self.assertEqual(lost.executed.value, "unknown")
                        else:
                            resume.set()
                            reply, replay = first.result(5), other.result(5)
                            self.assertEqual(reply, replay)
                            self.assertEqual([verdict(pending, value) for value in (reply, replay)], predicted[-2:])
                            self.assertEqual(owner.state.stopping, stop)
                    finally:
                        resume.set()
                self.assertEqual(predicted[:3], ["-", "start", "busy"])
                self.assertEqual(starts, [frame.identity(wire)] * predicted.count("start"))

    def test_validation_is_not_entry(self):
        for result in ("fault", "decline"):
            entered = []

            class Handler:
                def validate(self, request):
                    if result == "fault":
                        raise RuntimeError("validation")
                    raise ncp.Declined("body")

                def execute(self, request):
                    entered.append(request)

            owner = ncp.Owner(CONTRACT, Handler(), observer=Recorder())
            state, _ = opened(owner)
            pending, wire = client.request(state, "step", 8)
            reply = owner.handle(wire)
            replay = owner.handle(wire)
            self.assertEqual(reply, replay)
            self.assertEqual(self.ask(f"x worker offer {result} offer"),
                             ["-", verdict(pending, reply), verdict(pending, replay)])
            self.assertEqual(entered, [])

    def test_checkpoint_cut(self):
        def connection(world, lose=False):
            return ncp.Client(Direct(ncp.Owner(CONTRACT, world, observer=Recorder()), lose), CONTRACT,
                              features={"ncp.lockstep": ncp.lockstep.PARAMETERS})

        for complete, failed, retain in itertools.product((0, 1), repeat=3):
            with self.subTest(complete=complete, failed=failed, retain=retain):
                entered, resume = Event(), Event()
                checks = []

                class Simulation:
                    value = 0

                    def validate(self, request):
                        checks.append(world.try_checkpoint(lambda app: app.value))

                    def execute(self, request):
                        entered.set()
                        if not resume.wait(5):
                            raise TimeoutError("step not released")
                        self.value += 1
                        if failed:
                            raise RuntimeError("interrupted after start")
                        return {"value": self.value}

                    def state(self):
                        return str(self.value)

                world = ncp.Lockstep(Simulation(), ["step"])
                driver = ncp.LockstepClient(connection(world, True))
                before = world.try_checkpoint(lambda app: app.value)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    call = pool.submit(driver.step, "step", {})
                    try:
                        self.assertTrue(entered.wait(5))
                        checks.append(world.try_checkpoint(lambda app: app.value))
                        monitor = world.clock()["tick"]
                    finally:
                        resume.set()
                    with self.assertRaises(ncp.Ended) as lost:
                        call.result(5)
                    self.assertEqual(lost.exception.executed.value, "unknown")
                after = world.try_checkpoint(lambda app: app.value)
                self.assertEqual((before[1], after[1]), (0, 1))
                self.assertEqual(checks, [None, None])
                saved, value = after if complete else before
                # Incomplete + retain is a deliberately invalid operator choice.
                if not retain:
                    del saved["history"]
                saved["term"] = 0
                copy = Simulation()
                copy.value = value
                recovered = driver.recover(connection(ncp.Lockstep(copy, ["step"], **saved)))
                actual = [*(str(int(c is not None)) for c in checks), str(monitor), str(after[0]["tick"]),
                          recovered.value]
                self.assertEqual(actual, self.ask(f"x recovery {complete} {failed} {retain}"))
                driver.client.close()

    def test_round_payloads(self):
        members = ["1", "2", "3"]
        data = {"1": 0, "2": 255, "3": 11}
        for order in itertools.permutations(members):
            with self.subTest(order=order):
                reserved = {m: Event() for m in members}
                batches = []

                class Observed(ncp.Rounds):
                    def _accept(self, handler, request):
                        super()._accept(handler, request)
                        reserved[request.body["ncp.round"]["agent"]].set()

                def apply(number, inputs):
                    batches.append((number, inputs))
                    return {m: {} for m, _ in inputs}

                coordinator = Observed(CONTRACT, "step", members, ncp.rounds.RequestStep(apply), deadline=10)
                calls = {}
                with ThreadPoolExecutor(max_workers=3) as pool:
                    for name in order:
                        owner = coordinator.owner()
                        state, _ = opened(owner, features={"ncp.rounds": ncp.rounds.PARAMETERS})
                        body = {"ncp.round": {"agent": name, "round": 1},
                                "value": frame.Array("u8", [1], bytes([data[name]])),
                                "empty": frame.Array("u8", [0], b"")}
                        pending, wire = client.request(state, "step", body)
                        calls[name] = pending, pool.submit(owner.handle, wire)
                        # Check actual reservation order, not thread creation order.
                        self.assertTrue(reserved[name].wait(5))
                self.assertEqual(len(batches), 1)
                number, inputs = batches[0]
                self.assertEqual(number, 1)
                delivered = []
                for name, req in inputs:
                    pending, result = calls[name]
                    self.assertEqual(req.identity, pending.pending.identity)
                    self.assertEqual(bytes(req.body["empty"].data), b"")
                    delivered.append(f"{name}:{req.body['value'].tolist()[0]}:{len(req.arrays)}")
                    _, response = client.receive(pending, result.result(), lossy=False)
                    record = ncp.RoundRecord.of(response, name, expected_round=1)
                    self.assertEqual(tuple(record.requests), tuple(calls[m][0].pending.identity for m in members))
                schedule = " ".join(f"{name}:{data[name]}" for name in order)
                self.assertEqual(delivered, self.ask("x rounds " + schedule))

    def test_lease_window(self):
        from ncp.calls import FEATURE, CheckedOwner

        issue, grant = 300, 2
        expiry = issue + grant * 1_000_000
        for check, invoke in ((issue - 1, issue), (issue, issue), (issue, issue - 1),
                              (expiry - 1, expiry - 1), (expiry - 1, expiry),
                              (expiry, expiry), (expiry + 1, expiry + 2)):
            with self.subTest(check=check, invoke=invoke), patch(
                "ncp.calls.monotonic_ns", side_effect=[issue, check, invoke]
            ):
                callbacks = []

                def execute(request):
                    callbacks.append(request.identity)
                    return request.body

                owner = ncp.Owner(TYPED, CheckedOwner(execute, max_lease_ms=grant), observer=Recorder())
                state, _ = opened(owner, TYPED, {FEATURE: {"rev": [1], "lease_ms": 4}})
                pending, wire = client.request(state, "step", 8)
                reply = owner.handle(wire)
                self.assertEqual(reply, owner.handle(wire))
                predicted, = self.ask(f"x lease {issue} {grant} {check} {invoke}")
                expected = {"callback": "yes:ok", "decline": "no:conflict", "unknown": "unknown:owner_failure"}
                self.assertEqual(verdict(pending, reply), expected[predicted])
                self.assertEqual(callbacks, [frame.identity(wire)] if predicted == "callback" else [])

    def test_queue_budget(self):
        from ncp.calls import CallStream, CheckedOwner, Full

        # Compute the envelope cost independently of the SDK's running counter.
        size = len(frame.encode(dict(ncp=2, session="-" * 36, seq=2**53 - 1, op="step", ack="-" * 64, body=8)))
        for count, limit in ((2, size * 3), (3, size * 3 - 1)):
            with self.subTest(count=count, limit=limit):
                entered, resume = Event(), Event()

                def execute(request):
                    entered.set()
                    if not resume.wait(5):
                        raise TimeoutError("not released")
                    raise RuntimeError("execution stopped")

                owner = ncp.Owner(TYPED, CheckedOwner(execute, max_lease_ms=60000), observer=Recorder())
                stream = CallStream(Direct(owner), TYPED, lease_ms=60000, max_calls=count, max_bytes=limit)
                queue = stream.queue
                usage, turns = [], []

                def observe(action):
                    turns.append(action)
                    usage.append("%s:%s" % queue.usage)

                t1 = queue.submit("step", 8)
                observe(f"submit:{size}")
                with ThreadPoolExecutor(max_workers=1) as pool:
                    call = pool.submit(stream.advance)
                    try:
                        self.assertTrue(entered.wait(5))
                        observe("dispatch")
                        t2 = queue.submit("step", 8)
                        observe(f"submit:{size}")
                        with self.assertRaises(Full):
                            queue.submit("step", 8)
                        observe(f"submit:{size}")
                        self.assertFalse(queue.cancel(t1))
                        observe("cancel:1")
                        self.assertTrue(queue.cancel(t2))
                        observe("cancel:2")
                        t3 = queue.submit("step", 8)
                        observe(f"submit:{size}")
                        queue.seal()
                        observe("seal")
                    finally:
                        resume.set()
                    self.assertEqual(call.result(5).executed.value, "unknown")
                    observe("terminal")
                self.assertEqual(queue.unsent, (t3,))
                self.assertEqual(usage, self.ask(f"x queue {count} {limit} " + " ".join(turns)))

    def test_route_policy(self):
        # The selector is pure Python. Do not load a transport or connect.
        sys.path.insert(0, str(HERE.parent / "bindings" / "iceoryx2" / "python"))
        try:
            from ncp_route import Protection, Requirements, Route, Transport
        finally:
            sys.path.pop(0)

        def check(request, choices):
            def encode(r):
                return ":".join(map(str, (list(Transport).index(r.transport), int(r.offered), int(r.available),
                                         r.capacity, list(Protection).index(r.protection), r.credential or "-")))

            tokens = " ".join(map(encode, choices))
            wanted = f"{int(request.same_host)} {request.bound} {request.credential or '-'}"
            predicted, = self.ask(f"x route {wanted} {tokens}")
            actual = request.select(choices)
            self.assertEqual(actual, None if predicted == "-" else int(predicted), (request, choices))

        fallback = Route(Transport.ZENOH, True, True, 67108864, Protection.MUTUAL_TLS_ACL, "group")
        for local, transport, protection, label in itertools.product((False, True), Transport, Protection, (None, "group")):
            first = Route(transport, True, True, 65536, protection, label)
            request = Requirements(local, 65536, "group")
            check(request, [first])
            check(request, [first, fallback])
        for bound in (65535, 65536, 65537, 67108864, 67108865):
            for offered, available in itertools.product((False, True), repeat=2):
                route = Route(Transport.ICEORYX2, offered, available, 65536, Protection.PRIVATE_LOCAL, "group")
                check(Requirements(True, bound, "group"), [route, fallback])

    def test_wave_barrier(self):
        from ncp.topology import Failure, Owner, Port, Receipt, Route, Topology

        port = Port("network", "output", 0)
        keys = ["k1", "k2", "k3", "w4", "w5"]
        routes = [Route(k, port, w, "arm") for w in keys[3:] for k in reversed(keys[:3])]
        for width, failed in itertools.product((1, 2, 3), range(6)):
            with self.subTest(width=width, failed=failed):
                calls, inputs = [], {}

                def make(i):
                    def advance(stamp, batch):
                        calls.append(i)
                        if i == failed:
                            return Failure.UNKNOWN
                        if i > 3:
                            inputs[i] = [(x.route.kernel, x.count) for x in batch]
                        return Receipt(stamp, f"{i:064x}", ((port, 10 * i),) if i <= 3 else ())
                    return Owner(keys[i - 1], advance)

                owners = [make(i) for i in range(1, 6)]
                waves = [phase[i:i + width] for phase in ((1, 2, 3), (4, 5)) for i in range(0, len(phase), width)]
                command = " ".join(",".join(map(str, wave)) for wave in waves)
                nxt, sent = self.ask(f"x waves {failed} {command}")
                with Topology("run", 10, routes, owners[:3], owners[3:], workers=width) as graph:
                    result = graph.step(1)
                    self.assertEqual(sorted(calls), list(map(int, sent.split(","))))
                    self.assertEqual(result.complete, nxt == "2")
                    for batch in inputs.values():
                        self.assertEqual(batch, [("k3", 30), ("k2", 20), ("k1", 10)])
                    if nxt == "0":
                        with self.assertRaises(RuntimeError):
                            graph.step(2)

    def test_retries(self):
        for lossy in (False, True):
            state = self.pending(lossy)
            original = state.pending.frame
            for _ in range(3 if lossy else 1):
                state, action = client.time_out(state, lossy=lossy, retries=2)
                line = self.ask("ctimeout")
                if isinstance(action, bytes):
                    self.assertEqual(action, original)
                    self.assertEqual(line, ["resend", *self.sent[1:7], str(state.pending.sends)])
                else:
                    self.assertEqual(action.executed.value, "unknown")
                    self.assertEqual(line, ["unknown", "0", self.sent[2], "1", "1", "-", "-", "-"])
            self.assertTrue(state.ended)

    def test_unmatched_and_closed(self):
        for lossy in (False, True):
            for command in ("cinvalid", "crecv 1 1 0 ok - result:1", "cclosed"):
                state = self.pending(lossy)
                if command == "cclosed":
                    state, value = client.closed(state)
                else:
                    wire = b"invalid" if command == "cinvalid" else frame.encode(
                        dict(ncp=2, session=SESSION, seq=1, request="0" * 64, outcome="ok", code=None, body=1))
                    state, value = client.receive(state, wire, lossy=lossy)
                line = self.ask(command)
                self.assertEqual(line[0], "idle" if value is None else "unknown")
                self.assertEqual(line[4], str(int(state.ended)))

    def test_transcript(self):
        self.assertEqual(self.ask("tscan"), ["fresh"])
        for bad in (False, True):
            state = self.pending(False)
            if bad:
                state, _ = client.request(client.ClientState(SESSION, state.application, state.contract,
                                                             opened=True, ack="0" * 64), "step", 8)
            reply = response(state, {}, "declined", "conflict")
            ack = "0" if bad else "="
            scan = self.ask(f"tscan {OPEN} 2 1 1 step {ack} 8 1 1 = declined conflict detail")
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "trace.ncpt"
                with transcript.Tap(path) as tap:
                    for req, resp in (self.open_pair, (state.pending.frame, reply)):
                        tap.record(transcript.SENT, req)
                        tap.record(transcript.RECEIVED, resp)
                report = transcript.verify(path)
                self.assertEqual(report.ok, not bad, report)
                self.assertEqual(scan[0], "last" if report.ok else "invalid")
            if not bad:
                state, verdict = client.receive(state, reply, lossy=False)
                self.assertIsInstance(verdict, client.Declined)
                named = self.ask("crecv 1 1 = declined conflict detail")
                self.assertEqual(named, ["notRun", "1", scan[2], "1", "0", "-", "-", "-"])
        for pair in ("2 1 1 step = 8 1 1 0 ok - result:1", "2 2 1 step = 8 2 1 = ok - result:1",
                     "2 1 1 close = 0 1 1 = ok - empty 2 1 2 step = 8 1 2 = ok - result:1"):
            self.assertEqual(self.ask(f"tscan {OPEN} {pair}"), ["invalid"])


class RustOracleTests(OracleCase):
    @classmethod
    def setUpClass(cls):
        build = subprocess.run(
            [
                "cargo",
                "build",
                "--locked",
                "--release",
                "--example",
                "oracle_probe",
                "--example",
                "round_receipts",
                "--message-format=json",
            ],
            cwd=HERE.parent / "rust",
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        )
        artifacts = [entry for entry in map(json.loads, build.stdout.splitlines())
                     if entry["reason"] == "compiler-artifact"]

        def executable(target):
            path, = [entry["executable"] for entry in artifacts
                     if entry["target"]["name"] == target and entry.get("executable")]
            return Path(path)

        cls.probe = executable("oracle_probe")
        cls.receipts = executable("round_receipts")
        library, = [name for entry in artifacts if entry["target"]["name"] == "ncp"
                    for name in entry["filenames"] if name.endswith(".rlib")]
        # Cargo can place each crate in its own directory. Keep the SDK exact
        # and discover its transitive dependencies from this locked build only.
        directories = {Path(name).parent for entry in artifacts for name in entry["filenames"]
                       if name.endswith((".rlib", ".rmeta", ".dylib", ".so", ".dll"))}
        search = [f"-Ldependency={directory}" for directory in sorted(directories)]
        temp = tempfile.TemporaryDirectory(dir=HERE / ".lake")
        cls.addClassCleanup(temp.cleanup)
        cls.ledger_probe = Path(temp.name) / "ledger_probe"
        subprocess.run(["rustc", "--edition=2021", "-Dwarnings", HERE / "ledger_probe.rs",
                        "--extern", f"ncp={library}", *search, "-o", cls.ledger_probe],
                       cwd=HERE.parent / "rust", check=True, timeout=60)

    def test_receipts_in_both_directions(self):
        fields = ("before", "during", "after", "wrong_id", "after_next", "after_failure",
                  "held_after_failure", "restarted", "retained")
        expected = dict(zip(fields, self.ask("x receipts"), strict=True))
        expected["retained"] = {"true": True, "false": False}[expected["retained"]]
        helper = HERE.parent / "python" / "tests" / "test_round_receipts.py"
        flags = ["-IB", "-O"] if sys.flags.optimize else ["-IB"]
        peers = subprocess.run([sys.executable, *flags, helper, "--projection", self.receipts],
                               cwd=HERE.parent, check=True, timeout=120, stdout=subprocess.PIPE, text=True)
        actual = json.loads(peers.stdout)
        self.assertEqual(actual, {"python_owner": expected, "rust_owner": expected})
        for trace in actual.values():
            self.assertIs(trace["retained"], expected["retained"])

    def test_rust_client_and_transcript(self):
        with tempfile.TemporaryDirectory(dir=HERE / ".lake") as tmp:
            subprocess.run([self.probe, Path(tmp) / "probe.ncpt"], cwd=HERE, check=True, timeout=30)

    def test_owner_ledger(self):
        pairs = {}
        for n in (1, 2, 3):
            owner = ncp.Owner(CONTRACT, object())
            state, pair = opened(owner)
            pairs[f"open:{n}"] = pair
            pairs[f"pending:{n}"] = pair[0], None
            _, wire = client.request(state, "close", {})
            pairs[f"close:{n}"] = wire, owner.handle(wire)
        for schedule in ("open:1 close:1", "open:1 open:2", "open:1 open:2 close:1",
                         "open:2 open:1 close:1 close:2", "open:1 open:2 open:3 close:2 close:3 close:1",
                         "open:1 open:1 close:1 close:1", "open:1 close:1 open:1",
                         "open:1 close:1 pending:1", "pending:1 open:1 close:1", "close:1 open:1"):
            with self.subTest(schedule=schedule), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "owner.ncpt"
                with transcript.Tap(path) as writer:
                    for token in schedule.split():
                        request, reply = pairs[token]
                        writer.record(transcript.RECEIVED, request)
                        if reply is not None:
                            writer.record(transcript.SENT, reply)
                report = transcript.verify(path)
                actual = [str(int(report.ok)), str(int(report.sessions[SESSION].complete))]
                rust = subprocess.run([self.ledger_probe, path], check=True, timeout=10,
                                      capture_output=True, text=True)
                predicted = self.ask("x book " + schedule)
                self.assertEqual(actual, predicted, report)
                self.assertEqual(rust.stdout.split(), predicted, schedule)


if __name__ == "__main__":
    unittest.main()
