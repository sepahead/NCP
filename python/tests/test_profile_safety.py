"""Causal tests at the boundary of core exchanges and the two opt-in profiles."""

from __future__ import annotations

import os
import queue
import socket
import subprocess
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ncp  # noqa: E402

LIMIT = 5
CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{"ncp.schema":{"request":'
    b'{"type":"object","properties":{"cmd":{"ncp.array":{"dtype":"u32","shape":[1]}}}}}}},"streams":{}}'
)
ROUNDS = {ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}
LOCKSTEP = {ncp.lockstep.FEATURE: ncp.lockstep.PARAMETERS}


def command(name, k, value):
    return {"ncp.round": {"agent": name, "round": k}, "cmd": ncp.Array("u32", [1], value.to_bytes(4, "little"))}


class Direct:
    lossy = False
    local = True

    def __init__(self, owner):
        self.owner = owner
        self.lose = False

    def send(self, frame):
        self.reply = self.owner.handle(frame)

    def receive(self, bound, timeout):
        if self.lose:
            raise EOFError("lost after execution")
        return self.reply

    def close(self):
        self.owner.finish("lost")


def control(handler):
    return ncp.Client(Direct(ncp.Owner(CONTRACT, handler)), CONTRACT, features=LOCKSTEP)


class ProfileTests(unittest.TestCase):
    def spawn(self, action):
        result = queue.Queue()

        def run():
            try:
                result.put(action())
            except BaseException as error:  # return simulated interruption to the test thread
                result.put(error)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()

        def finish():
            worker.join(LIMIT)
            self.assertFalse(worker.is_alive(), "participant never woke")
            return result.get_nowait()

        return finish

    def socket_client(self, rounds, bound):
        left, right = socket.socketpair()
        channel = ncp.StreamChannel.from_socket(left)
        server = ncp.StreamChannel.from_socket(right)
        done = self.spawn(lambda: ncp.serve(rounds.owner(), server))
        client = ncp.Client(channel, CONTRACT, features=ROUNDS, bound=bound, timeout=LIMIT)
        self.addCleanup(channel.close)
        client.open()
        return client, done

    @unittest.skipUnless("NCP_RUST_EXAMPLES" in os.environ, "set NCP_RUST_EXAMPLES to the Rust examples directory")
    def test_typed_commands_and_receipts_in_both_language_directions(self):
        binary = Path(os.environ["NCP_RUST_EXAMPLES"]) / "rounds_frames"
        channel = ncp.spawn([str(binary)])
        with ncp.Client(channel, CONTRACT, features=ROUNDS, timeout=LIMIT) as client:
            self.assertEqual(ncp.rounds.report(client)["closed"], 0)
            for k, value in enumerate([7, 11], 1):
                pending = client.start("step", command("a", k, value))
                ok = client.finish(pending)
                record = ncp.RoundRecord.of(ok, "a", expected_round=k)
                self.assertEqual(record.requests, (pending.identity,))
                self.assertEqual((ok.body["input"], ok.body["value"]), (pending.identity, value))
                self.assertEqual(int.from_bytes(ok.body["echo"].data, "little"), value)
        self.assertEqual(channel.returncode, 0)
        python = [sys.executable, "-B", "-I"]
        if sys.flags.optimize:
            python.append("-O")
        subprocess.run([binary, "--check", *python, __file__, "--typed-owner"], check=True, timeout=2 * LIMIT)

    def test_typed_round_rebinds_before_terminal_delivery_and_preserves_replay(self):
        seen = []

        def step(k, entries):
            replies = {}
            for name, request in entries:
                cmd = request.body["cmd"]
                self.assertEqual((cmd.dtype, tuple(cmd.shape)), ("u32", (1,)))
                self.assertEqual(bytes(cmd.data), bytes(request.arrays[0].data))
                seen.append((name, int.from_bytes(cmd.data, "little"), request.identity))
                replies[name] = {"echo": cmd, "pad": "x" * 70000 if k == 1 else ""}
            return replies

        rounds = ncp.Rounds(CONTRACT, "step", ["b", "a"], ncp.rounds.RequestStep(step), deadline=LIMIT)
        small, first_done = self.socket_client(rounds, 65536)
        large, second_done = self.socket_client(rounds, 131072)
        first = small.start("step", command("a", 1, 7))
        second = large.start("step", command("b", 1, 11))
        with self.assertRaises(ncp.Ended) as caught:
            small.finish(first)
        self.assertEqual((caught.exception.code, caught.exception.executed), ("result_too_large", ncp.Executed.YES))
        ok = large.finish(second)
        self.assertEqual(seen, [("b", 11, second.identity), ("a", 7, first.identity)])
        self.assertEqual(int.from_bytes(ok.body["echo"].data, "little"), 11)
        self.assertEqual(ncp.RoundRecord.of(ok, "b", expected_round=1).requests, (second.identity, first.identity))

        # Do not close the first socket until a replacement has already completed round 2.
        new, third_done = self.socket_client(rounds, 65536)
        a = new.start("step", command("a", 2, 11))
        b = large.start("step", command("b", 2, 7))
        self.assertEqual(ncp.RoundRecord.of(new.finish(a), "a"), ncp.RoundRecord.of(large.finish(b), "b"))
        self.assertEqual(seen[2:], [("b", 7, b.identity), ("a", 11, a.identity)])
        copies = []
        for _ in range(2):
            small.channel.send(first.frame)
            copies.append(small.channel.receive(65536, LIMIT))
        self.assertEqual(copies[0], copies[1])
        self.assertEqual(ncp.decode(copies[0], 65536).message["code"], "result_too_large")
        small.close()
        self.assertEqual(first_done(), "ended")
        other = ncp.Client(Direct(rounds.owner()), CONTRACT, features=ROUNDS)
        other.open()
        with self.assertRaises(ncp.Declined) as denied:
            other.call("step", command("a", 3, 7))
        self.assertEqual(denied.exception.reason, ncp.rounds.BOUND)
        other.close()
        new.close()
        large.close()
        self.assertEqual((second_done(), third_done()), ("closed", "closed"))

    def test_release_precedes_terminal_write_even_on_disconnect(self):
        # Check the actual write boundary, not how soon another ready thread happens to run.
        for serve in (ncp.serve, ncp.serve_channel):
            for reason in ("closed", "ended", "shutdown", "bad_frame"):
                with self.subTest(serve=serve.__name__, reason=reason):
                    self.check_release(serve, reason)
        self.check_release(ncp.serve_channel, "shutdown", lossy=True)

    def check_release(self, serve, reason, *, lossy=False):
        released, writes = [], []
        stop = threading.Event()
        session = "01234567-89ab-4cde-8f01-23456789abcd"

        class Handler:
            def validate(self, request):
                pass

            def execute(self, request):
                raise ValueError("failed after start")

            def close(self, why):
                released.append(why)

        class Channel:
            lossy = False
            local = True

            def receive(self, *args):
                if writes and reason == "bad_frame":
                    raise ncp.FrameError("incomplete input")
                op = ("close" if reason == "closed" else "step") if writes else "open"
                body = {} if writes else {"application": "world", "contract": CONTRACT.identity, "bound": 65536}
                return ncp.encode(
                    {
                        "ncp": 2,
                        "op": op,
                        "seq": int(bool(writes)),
                        "session": session,
                        "ack": ncp.identity(writes[0]) if writes else None,
                        "body": body,
                    }
                )

            def send(self, frame):
                if not writes and reason == "shutdown":
                    stop.set()
                writes.append(frame)
                if len(writes) == 2:
                    observed.extend(released)
                    raise BrokenPipeError("lost terminal reply")

            def close(self):
                pass

        observed = []
        channel = Channel()
        channel.lossy = lossy
        owner = ncp.Owner(CONTRACT, Handler())
        if reason == "ended":
            with self.assertLogs("ncp", level="ERROR"):
                serve(owner, channel, stop=stop)
        else:
            serve(owner, channel, stop=stop)
        self.assertEqual((observed, released), ([reason], [reason]))

    def test_overlapping_close_and_cleanup_cannot_unbind_the_replacement(self):
        world = ncp.Rounds(CONTRACT, "step", ["a"], lambda k, inputs: {"a": {"k": k}}, deadline=LIMIT)
        owner = world.owner()
        peer = ncp.Client(Direct(owner), CONTRACT, features=ROUNDS)
        peer.open()
        first = peer.call("step", command("a", 1, 7))
        close = ncp.encode(
            {"ncp": 2, "seq": 2, "session": peer.session, "ack": first.identity, "op": "close", "body": {}}
        )
        answer = owner.handle(close)
        entered, resume = threading.Event(), threading.Event()
        releases = []
        release = owner.handler.close

        def paused(reason):
            release(reason)
            releases.append(reason)
            entered.set()
            self.assertTrue(resume.wait(LIMIT))

        owner.handler.close = paused
        done = self.spawn(lambda: owner.finish("closed"))
        self.assertTrue(entered.wait(LIMIT))
        try:
            replacement = ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS)
            replacement.open()
            replacement.call("step", command("a", 2, 11))
            owner.finish("lost")  # a transport cleanup overlaps the still-running finalizer
            self.assertEqual(owner.handle(close), answer)
        finally:
            resume.set()
        self.assertIsNone(done())
        self.assertEqual(releases, ["closed"])
        with ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS) as other:
            with self.assertRaises(ncp.Declined) as caught:
                other.call("step", command("a", 3, 9))
            self.assertEqual(caught.exception.reason, ncp.rounds.BOUND)
        replacement.close()

    def test_named_shutdown_releases_live_binding_but_keeps_replay(self):
        world = ncp.Rounds(CONTRACT, "step", ["a"], lambda k, inputs: {"a": {"k": k}}, deadline=LIMIT)
        owner = world.owner()
        peer = ncp.Client(Direct(owner), CONTRACT, features=ROUNDS)
        peer.open()
        first = peer.start("step", command("a", 1, 7))
        ok = peer.finish(first)
        second = ncp.encode(
            {"ncp": 2, "seq": 2, "session": peer.session, "ack": ok.identity, "op": "step", "body": command("a", 2, 11)}
        )
        owner.stop()
        incoming = iter([second, first.frame, second])
        replies = []

        class Lossy:
            local = True
            lossy = True

            def receive(self, *args):
                packet = next(incoming, None)
                if packet is None:
                    raise EOFError
                return packet

            def send(self, reply):
                if not replies:
                    with ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS) as replacement:
                        replacement.call("step", command("a", 2, 11))
                replies.append(reply)

        self.assertEqual(ncp.serve_channel(owner, Lossy()), "shutdown")
        self.assertEqual(ncp.decode(replies[0], 65536).message["code"], "shutdown")
        self.assertEqual(ncp.identity(replies[1]), ok.identity)
        self.assertEqual(replies[2], replies[0])
        self.assertEqual(world.closed, 2)

    def test_elapsed_deadline_does_not_round_back_to_the_opening(self):
        # A short positive duration can disappear when added to a large float origin.
        # Neither request arrives late. A deadline based on origin + duration excludes b.
        waiting = threading.Event()
        origin = float(2**60)
        self.assertEqual(origin + 1.0, origin)

        def clock():
            if world._slots:
                waiting.set()
            return origin

        def step(k, inputs):
            return {name: {} for name, _ in inputs}

        world = ncp.Rounds(CONTRACT, "step", ["a", "b"], step, deadline=1.0, clock=clock)

        def act(agent):
            with ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS) as client:
                return ncp.RoundRecord.of(client.call("step", command(agent, 1, 7)), agent)

        first = self.spawn(lambda: act("a"))
        self.assertTrue(waiting.wait(LIMIT))
        second = act("b")
        self.assertEqual(first(), second)
        self.assertEqual(second.agents, ("a", "b"))

    def test_interrupted_reservation_wakes_added_slots_and_stops(self):
        added = threading.Event()
        starts = []

        def clock():
            if len(world._slots) == 2 and world._pending == 1:
                added.set()
            return 0.0

        world = ncp.Rounds(CONTRACT, "step", ["a", "b"], lambda *_: starts.append(1), clock=clock, deadline=LIMIT)
        first = world.owner().handler
        request = ncp.Request("step", command("a", 1, 7), [], 1, "a", "0" * 64, CONTRACT, None, ROUNDS, "1" * 32)
        first.validate(request)
        peer = ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS)
        peer.open()
        done = self.spawn(lambda: peer.call("step", command("b", 1, 11)))
        self.assertTrue(added.wait(LIMIT))
        # Synchronize with admission rather than relying on thread scheduling.
        with world._cond:
            self.assertIn("b", world._slots)
        with self.assertLogs("ncp", level="ERROR"):
            first.close("lost")  # reservation never reached execute
            error = done()
        self.assertIsInstance(error, ncp.Ended)
        self.assertEqual((error.code, error.executed), ("owner_failure", ncp.Executed.UNKNOWN))
        self.assertEqual((world.closed, starts), (1, []))
        self.assertIsNotNone(world.error)

    def test_interruption_stops_the_batch_and_releases_every_waiter(self):
        class Interrupted(BaseException):
            pass

        started, go = threading.Event(), threading.Event()
        calls = []

        def step(k, entries):
            calls.append([int.from_bytes(body["cmd"].data, "little") for _, body in entries])
            started.set()
            self.assertTrue(go.wait(LIMIT))
            raise Interrupted

        world = ncp.Rounds(CONTRACT, "step", ["b", "a"], step, deadline=LIMIT)

        def act(agent):
            with ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS) as client:
                client.call("step", command(agent, 1, 7 if agent == "a" else 11))

        a, b = self.spawn(lambda: act("a")), self.spawn(lambda: act("b"))
        self.assertTrue(started.wait(LIMIT))
        with ncp.Client(Direct(world.owner()), CONTRACT, features=ROUNDS) as monitor:
            self.assertEqual(ncp.rounds.report(monitor)["closed"], 1)
            with self.assertLogs("ncp", level="ERROR"):
                go.set()
                errors = [a(), b()]
            self.assertCountEqual([type(e) for e in errors], [Interrupted, ncp.Ended])
            self.assertEqual([e.code for e in errors if isinstance(e, ncp.Ended)], ["owner_failure"])
            with self.assertRaises(ncp.Declined) as caught:
                monitor.call("step", command("a", 2, 7))
            self.assertEqual(caught.exception.reason, ncp.rounds.STOPPED)
        self.assertEqual(calls, [[11, 7]])

    def test_a_reserved_take_is_not_a_checkpoint(self):
        world = ncp.Lockstep(Sim(), ["step"])
        take = ncp.Request(ncp.lockstep.TAKE, {"term": 0}, [], 1, "s", "0" * 64, CONTRACT, None, LOCKSTEP, "1" * 32)
        world.validate(take)
        self.assertIsNone(world.try_checkpoint(lambda _: self.fail("reserved take")))
        world.execute(take)
        self.assertEqual(world.try_checkpoint(lambda app: app.x)[0]["term"], 1)

    def test_checkpoint_requires_quiescence_and_history_covers_all_starts(self):
        for complete in (False, True):
            sim = Sim()
            world = ncp.Lockstep(sim, ["step"])
            stepper = ncp.LockstepClient(control(world))
            stepper.client.channel.lose = True
            before = world.try_checkpoint(lambda app: app.x)
            done = self.spawn(lambda client=stepper: client.step("step", {}))
            self.assertTrue(sim.begun.wait(LIMIT))
            self.assertEqual(world.clock()["tick"], 0)  # a monitor read, not a restart checkpoint
            self.assertIsNone(world.try_checkpoint(lambda _: self.fail("busy snapshot")))
            sim.go.set()
            self.assertEqual(done().executed, ncp.Executed.UNKNOWN)
            saved, x = world.try_checkpoint(lambda app: app.x) if complete else before
            self.assertEqual(saved["tick"], x)
            if not complete:
                saved.pop("history")  # the prefix is missing a start
            saved.pop("term")  # terms may repeat across restart; holders do not survive
            restored = ncp.Lockstep(Sim(x), ["step"], **saved)
            self.assertEqual((restored.term, restored.holder), (0, None))
            verdict = stepper.recover(control(restored))
            self.assertEqual(verdict, ncp.Executed.YES if complete else ncp.Executed.UNKNOWN)

    def test_overlapping_take_is_rejected_until_the_prior_tick_is_published(self):
        sim = Sim()
        sim.go.set()
        world = ncp.Lockstep(sim, ["step"])
        client = control(world)
        stepper = ncp.LockstepClient(client)
        call = client.call
        replied, publish = threading.Event(), threading.Event()

        def pause(op, body):
            result = call(op, body)
            if op == "step":
                replied.set()
                self.assertTrue(publish.wait(LIMIT))
            return result

        client.call = pause
        done = self.spawn(lambda: stepper.step("step", {}))
        self.assertTrue(replied.wait(LIMIT))
        with self.assertRaises(ncp.UsageError):
            stepper.take()
        publish.set()
        self.assertIsInstance(done(), ncp.Result)
        self.assertEqual((world.term, stepper.tick, stepper.state), (1, 1, "1"))

    def test_digest_interruption_still_counts_the_step_and_releases_the_clock(self):
        class Interrupted(Sim):
            def state(self):
                if self.x:
                    raise KeyboardInterrupt
                return "0"

        sim = Interrupted()
        sim.go.set()
        world = ncp.Lockstep(sim, ["step"])
        stepper = ncp.LockstepClient(control(world))
        with self.assertRaises(KeyboardInterrupt):
            stepper.step("step", {})
        clock, value = world.try_checkpoint(lambda app: app.x)
        self.assertEqual((clock["tick"], value, clock["state"]), (1, 1, None))
        self.assertEqual(clock["request"], sim.entered[0])
        recovery = ncp.LockstepClient(control(world))
        self.assertEqual((recovery.tick, recovery.request), (1, sim.entered[0]))

    def test_schema_then_reader_then_profile_then_application(self):
        sim = Sim()
        world = ncp.Lockstep(sim, ["step"])
        reader = control(world.reader())
        reader.open()
        with self.assertRaises(ncp.Declined) as invalid:
            reader.call("step", {"cmd": 7})
        self.assertIsNone(invalid.exception.reason)
        with self.assertRaises(ncp.Declined) as forbidden:
            reader.call("step", {})
        self.assertEqual(forbidden.exception.reason, ncp.lockstep.READER)
        controller = control(world)
        controller.open()
        with self.assertRaises(ncp.Declined) as holder:
            controller.call("step", {"ncp.tick": {"tick": 2, "state": None}})
        self.assertEqual(holder.exception.reason, ncp.lockstep.NOT_HOLDER)
        self.assertEqual(sim.checked, 0)
        stepper = ncp.LockstepClient(controller)
        with self.assertRaises(ncp.Declined) as app:
            stepper.step("step", {"decline": True})
        self.assertEqual((app.exception.reason, sim.checked, sim.entered), ("test.decline", 1, []))
        self.assertIsNotNone(world.try_checkpoint(lambda state: state.x))
        with self.assertLogs("ncp", level="ERROR"), self.assertRaises(ncp.Ended) as failed:
            stepper.step("step", {"fail_check": True})
        self.assertEqual(failed.exception.executed, ncp.Executed.UNKNOWN)
        self.assertEqual(stepper.recover(control(world)), ncp.Executed.NO)
        self.assertEqual((world.tick, sim.entered), (0, []))


class Sim:
    def __init__(self, x=0):
        self.x = x
        self.begun, self.go = threading.Event(), threading.Event()
        self.checked = 0
        self.entered = []

    def validate(self, request):
        self.checked += 1
        if request.body.get("fail_check"):
            raise RuntimeError("failed while checking")
        if request.body.get("decline"):
            raise ncp.Declined("not accepted", reason="test.decline")

    def execute(self, request):
        self.entered.append(request.identity)
        self.begun.set()
        if not self.go.wait(LIMIT):
            raise TimeoutError("blocked test step")
        self.x += 1
        return {"value": self.x}

    def state(self):
        return str(self.x)


def typed_owner():
    def apply(k, entries):
        replies = {}
        for name, request in entries:
            cmd = request.body["cmd"]
            replies[name] = {"input": request.identity, "value": int.from_bytes(cmd.data, "little"), "echo": cmd}
        return replies

    world = ncp.Rounds(CONTRACT, "step", ["a"], ncp.rounds.RequestStep(apply), deadline=LIMIT)
    if ncp.serve_stdio(world.owner()) != "closed":
        raise SystemExit("round session did not close normally")


if __name__ == "__main__":
    if sys.argv[1:] == ["--typed-owner"]:
        typed_owner()
    else:
        unittest.main()
