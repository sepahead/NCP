"""Local graph scheduling, adverse completion orders and a lost NCP reply."""

import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock, Thread
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ncp  # noqa: E402
from ncp.topology import Failure, Owner, Port, Receipt, Route, Stamp, Topology  # noqa: E402

A = Port("net", "out")
B = Port("second", "in", 0)
EDGE = Route("kernel", A, "world", "arm")
ID = "a" * 64


def reply(stamp, inputs):
    return Receipt(stamp, ID, () if inputs else ((A, stamp.tick),))


def world():
    return Owner("world", lambda s, items: reply(s, items))


def single(kernel, **kwargs):
    return Topology("run", 10, [EDGE], [kernel], [world()], **kwargs)


class Scheduling(unittest.TestCase):
    def test_direct_reference_all_shapes(self):
        for n, m in [(1, 1), (1, 4), (3, 1), (3, 4)]:
            routes = [
                Route(f"k{i}", port, f"w{j}", part)
                for j in range(m)
                for i in reversed(range(n))
                for port, part in [(A, "body.left"), (B, "body.right"), (A, "other.tail")]
            ]
            for workers in [1, 2, 5]:
                with self.subTest(shape=(n, m), workers=workers):
                    calls = {}
                    batches = {}
                    lock = Lock()

                    def adapter(index, source, lock=lock, calls=calls, batches=batches):
                        def advance(s, inputs):
                            key = s.tick, s.owner
                            with lock:
                                calls[key] = calls.get(key, 0) + 1
                                if not source:
                                    batches[key] = inputs
                            counts = ((B, 100 * s.tick + index), (A, index)) if source else ()
                            return Receipt(s, f"{s.tick * 10 + index:064x}", counts)

                        return advance

                    kernels = [Owner(f"k{i}", adapter(i, True), lag_us=3) for i in range(n)]
                    worlds = [Owner(f"w{j}", adapter(j, False)) for j in range(m)]
                    with Topology("run", 10, routes, kernels, worlds, workers=workers) as graph:
                        for t in range(1, 9):
                            report = graph.step(t)
                            self.assertTrue(report.complete, report)
                            self.assertEqual(len(report.outcomes), n + m)
                            for j in range(m):
                                batch = batches[t, f"w{j}"]
                                expected = [e for e in routes if e.world == f"w{j}"]
                                self.assertEqual([c.route for c in batch], expected)
                                for c in batch:
                                    i = int(c.route.kernel[1:])
                                    self.assertEqual(c.source, Stamp("run", t, 10, f"k{i}", 3))
                                    self.assertEqual(c.source.start_us, max(0, (t - 1) * 10 - 3))
                                    self.assertEqual(c.source.end_us, t * 10 - 3)
                                    self.assertEqual(c.identity, f"{10 * t + i:064x}")
                                    self.assertEqual(c.count, i if c.route.port == A else 100 * t + i)
                    self.assertEqual(len(calls), (n + m) * 8)
                    self.assertEqual(set(calls.values()), {1})

    def test_reverse_order_barrier_and_competing_caller(self):
        both = Barrier(3, timeout=5)
        second_done = Event()
        release = Event()
        trace = []

        def first(stamp, inputs):
            both.wait()
            if not (second_done.wait(5) and release.wait(5)):
                raise TimeoutError
            trace.append("a")
            return reply(stamp, inputs)

        def second(stamp, inputs):
            both.wait()
            trace.append("b")
            second_done.set()
            return reply(stamp, inputs)

        def target(stamp, inputs):
            trace.append([item.source.owner for item in inputs])
            return reply(stamp, inputs)

        routes = [replace(EDGE, kernel=k) for k in "ab"]
        owners = [Owner("a", first), Owner("b", second)]
        with Topology("run", 10, routes, owners, [Owner("world", target)], workers=2) as graph:
            with ThreadPoolExecutor(max_workers=1) as outside:
                task = outside.submit(graph.step, 1)
                both.wait()
                try:
                    self.assertTrue(second_done.wait(5))
                    self.assertEqual(trace, ["b"])
                    for contender in [lambda: graph.step(1), lambda: graph.step(2), graph.close]:
                        with self.assertRaisesRegex(RuntimeError, "in progress"):
                            contender()
                finally:
                    release.set()
                self.assertTrue(task.result(timeout=5).complete)
            self.assertEqual(trace, ["b", "a", ["a", "b"]])
            with self.assertRaises(ValueError):
                graph.step(1)

    def test_wave_oracle_at_each_failure_position(self):
        # Independent arithmetic oracle: how many registrations could be dispatched?
        names = [f"k{i}" for i in range(4)] + [f"w{j}" for j in range(5)]
        routes = [Route(names[j % 4], A, name, "part") for j, name in enumerate(names[4:])]
        for width in [1, 2, 3]:
            for failed in range(len(names)):
                calls = []
                lock = Lock()

                def make(i, failed=failed, calls=calls, lock=lock):
                    def advance(s, inputs):
                        with lock:
                            calls.append(i)
                        return Failure.UNKNOWN if i == failed else reply(s, inputs)

                    return Owner(names[i], advance)

                owners = [make(i) for i in range(len(names))]
                with Topology("run", 10, routes, owners[:4], owners[4:], workers=width) as graph:
                    report = graph.step(1)
                    self.assertFalse(report.complete)
                    start, end = (0, 4) if failed < 4 else (4, 9)
                    limit = min(end, start + ((failed - start) // width + 1) * width)
                    self.assertEqual(sorted(calls), list(range(limit)))
                    self.assertEqual([o.stamp.owner for o in report.outcomes], names)
                    for i, outcome in enumerate(report.outcomes):
                        if i == failed:
                            self.assertIs(outcome.result, Failure.UNKNOWN)
                        elif i < limit:
                            self.assertIsInstance(outcome.result, Receipt)
                        else:
                            self.assertIsNone(outcome.result)
                    for t in [1, 2]:
                        with self.assertRaisesRegex(RuntimeError, "fenced"):
                            graph.step(t)
                    self.assertEqual(len(calls), limit)

    def test_lost_reply_after_real_ncp_start(self):
        contract = ncp.Contract.from_bytes(
            b'{"ncp_contract":1,"application":"lab","version":"1","operations":{"step":{}},"streams":{}}'
        )
        starts = []

        class Simulator:
            def validate(self, request):
                pass

            def execute(self, request):
                starts.append(request.identity)
                return {"tick": request.body["tick"]}

        class LostReply:
            local = True
            lossy = False
            owner = ncp.Owner(contract, Simulator())

            def send(self, frame):
                self.response = self.owner.handle(frame)

            def receive(self, bound, timeout=None):
                if starts:
                    raise TimeoutError
                return self.response

            def close(self):
                pass

        client = ncp.Client(LostReply(), contract, retries=0)
        client.open()
        errors = []

        def kernel(s, inputs):
            try:
                client.call("step", {"tick": s.tick})
            except ncp.Ended as error:
                errors.append((error.executed, error.request))
                raise
            return reply(s, inputs)

        with single(Owner("kernel", kernel)) as graph:
            report = graph.step(1)
            self.assertEqual([o.result for o in report.outcomes], [Failure.UNKNOWN, None])
            with self.assertRaises(RuntimeError):
                graph.step(1)
        self.assertEqual(len(starts), 1)
        self.assertEqual(errors, [(ncp.Executed.UNKNOWN, starts[0])])

    def test_neuron_fan_out_maps_to_owner_calls_not_neuron_jobs(self):
        ports = [Port("net", "cells", i) for i in range(4096)]
        routes = [replace(EDGE, port=p) for p in ports]
        calls = []

        def source(s, inputs):
            calls.append((s.owner, len(inputs)))
            return Receipt(s, ID, tuple((p, p.neuron) for p in reversed(ports)))

        def destination(s, inputs):
            calls.append((s.owner, len(inputs)))
            self.assertEqual([item.count for item in inputs], list(range(4096)))
            return Receipt(s, ID)

        with Topology("run", 10, routes, [Owner("kernel", source)], [Owner("world", destination)], workers=2) as graph:
            self.assertTrue(graph.step(1).complete)
        self.assertEqual(calls, [("kernel", 0), ("world", 4096)])

    def test_thread_launch_failure_precedes_any_owner_operation(self):
        calls = []
        kernel = Owner("kernel", lambda s, i: calls.append(s) or reply(s, i))
        with patch.object(Thread, "start", side_effect=RuntimeError("resource limit")):
            with self.assertRaisesRegex(RuntimeError, "resource limit"):
                single(kernel)
        self.assertEqual(calls, [])
        with single(kernel) as graph:
            self.assertTrue(graph.step(1).complete)
        self.assertEqual(len(calls), 1)

    def test_operation_verdict_and_interrupt(self):
        self.assertIs(Failure.from_execution(ncp.Executed.NO), Failure.NOT_STARTED)
        self.assertIs(Failure.from_execution(ncp.Executed.YES), Failure.STARTED_WITHOUT_OUTPUT)
        self.assertIs(Failure.from_execution(ncp.Executed.UNKNOWN), Failure.UNKNOWN)

        def interrupt(stamp, inputs):
            if stamp.tick == 2:
                raise KeyboardInterrupt
            return reply(stamp, inputs)

        with single(Owner("kernel", interrupt)) as graph:
            self.assertTrue(graph.step(1).complete)
            with self.assertRaises(KeyboardInterrupt):
                graph.step(2)
            with self.assertRaisesRegex(RuntimeError, "fenced"):
                graph.step(2)

    def test_invalid_receipts_cannot_release_world(self):
        good = Receipt(Stamp("run", 1, 10, "kernel"), ID, ((A, 1),))
        bad = [
            replace(good, stamp=replace(good.stamp, **{name: value}))
            for name, value in [
                ("run", "old"),
                ("owner", "other"),
                ("tick", 2),
                ("tick", True),
                ("lag_us", False),
                ("tick_us", 9),
            ]
        ]
        bad.extend(
            replace(good, counts=c)
            for c in [(), ((B, 1),), ((A, True),), ((A, -1),), ((A, 2**32),), ((A, 1), (A, 2)), [(A, 1)]]
        )
        bad.extend([None, replace(good, identity="not-a-response")])
        for result in bad:
            with self.subTest(result=result), single(Owner("kernel", lambda s, i, r=result: r)) as graph:
                self.assertEqual([o.result for o in graph.step(1).outcomes], [Failure.INVALID, None])
        for failure in Failure:
            with single(Owner("kernel", lambda s, i, f=failure: f)) as graph:
                self.assertIs(graph.step(1).outcomes[0].result, failure)

    def test_plan_and_clock_checks_before_dispatch(self):
        kernel = Owner("kernel", reply)
        for width in [0, -1, True, 65]:
            with self.assertRaises(ValueError):
                single(kernel, workers=width)
        for routes in [
            [],
            [EDGE, EDGE],
            [replace(EDGE, port=Port("net", "x", False))],
            {EDGE},
            [replace(EDGE, world="missing")],
            [replace(EDGE, part="")],
        ]:
            with self.assertRaises(ValueError):
                Topology("run", 1, routes, [kernel], [world()])
        with self.assertRaisesRegex(ValueError, "shared callback"):
            Topology("run", 1, [EDGE], [kernel], [Owner("world", reply)])
        with self.assertRaisesRegex(ValueError, "one registration"):
            Topology("run", 1, [EDGE], [kernel, kernel], [world()])
        with self.assertRaises(ValueError):
            single(Owner("kernel", reply, lag_us=10))
        with Topology("run", 2**53 - 1, [EDGE], [kernel], [world()]) as graph:
            with self.assertRaisesRegex(ValueError, "already registered"):
                single(kernel)
            for tick in [True, 1.0, 0, 2]:
                with self.assertRaises(ValueError):
                    graph.step(tick)
            self.assertTrue(graph.step(1).complete)
            with self.assertRaises(ValueError):
                graph.step(2)
        with self.assertRaises(RuntimeError):
            graph.step(2)


if __name__ == "__main__":
    unittest.main()
