"""Adverse controls for schedule, measurement arithmetic, and full-content checks."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiment as e
import worker
import spikes


def synthetic(job, ns=1000):
    """A checker fixture, not a benchmark run."""
    return dict(
        checked=job["calls"] + job["warmup"],
        digest=e.expected_digest(job),
        samples_ns=[ns] * job["calls"],
        elapsed_ns=ns * job["calls"] + 1,
        client_rss_bytes=100,
        server_rss_bytes=None if job["carrier"] == "local" else 101,
    )


class StudyTests(unittest.TestCase):
    def test_complete_balanced_design(self):
        for study, arms, calls in (("world", 100, 1200), ("spikes", 27, 5000), ("graph", 18, 1000)):
            order = e.schedule("measure", study)
            self.assertEqual(len(order), 6 * arms)
            self.assertEqual(len({e.config(job) for job in order}), arms)
            for b in range(6):
                block = [j for j in order if j["block"] == b]
                self.assertEqual(len({e.config(job) for job in block}), arms)
                self.assertEqual({j["seed"] for j in block}, {1009 + 97 * b})
                self.assertEqual({j["calls"] for j in block}, {calls})
            self.assertTrue(
                {e.config(j) for j in order}.isdisjoint(e.config(j) for j in e.schedule("smoke", study))
            )

    def test_closed_form_matches_direct_all_shapes_and_seeds(self):
        for job in e.schedule("measure", "world"):
            if job["layer"] == "direct" and job["language"] == "python":
                world = worker.World(job)
                for request, expected in e.pairs(dict(job, calls=20, warmup=0)):
                    self.assertEqual(world.step(request), expected)

    def test_mismatched_channel_tick_and_numeric_type(self):
        job = e.schedule("smoke", "world")[0]
        request, expected = next(e.pairs(job))
        world = worker.World(job)
        for bad in ([False, *request[1:]], [0, *reversed(request[1:])], [1, *request[1:]]):
            with self.assertRaisesRegex(ValueError, "input mismatch"):
                world.step(bad)
        self.assertEqual(world.tick, 0)
        self.assertFalse(worker.matches([0, *reversed(expected[1:])], expected))
        self.assertFalse(worker.matches([False, *expected[1:]], expected))
        self.assertFalse(worker.matches([0.0, *expected[1:]], expected))
        self.assertEqual(world.step(request), expected)

    def test_lost_reply_exact_copy_does_not_step_again(self):
        job = e.schedule("smoke", "world")[0]
        for layer in ("sdk", "diy"):
            world = worker.World(job)
            handle = worker.responder(layer, world)

            def lose_first(data):
                lost = handle(data)
                replay = handle(data)
                self.assertEqual(lost, replay)
                return replay

            with worker.caller(layer, lose_first) as step:
                for request, expected in e.pairs(job):
                    self.assertEqual(step(request), expected)
            self.assertEqual(world.tick, job["warmup"] + job["calls"])

    def test_equal_length_corruption_is_not_a_match(self):
        for n in (0, 13, 127, 1788):
            expected = spikes.reference(n)
            self.assertEqual(expected, spikes.common.spikes_bytes(n))
            client = worker.ncp.Client(
                worker.Channel(spikes.echo_owner.make_owner().handle), spikes.echo_owner.CONTRACT
            )
            with client:
                reply = client.call("spikes", {"step": 0, "n": n})
            senders, times = expected[: n * 4], expected[n * 4 :]
            self.assertTrue(spikes.check_sdk(reply, n, senders, times))
            if n:
                # Keep the byte count, change the channel order.
                reply.body["senders"] = worker.ncp.Array("u32", [n], senders[4:] + senders[:4])
            else:
                reply.body["count"] = 13.0
            self.assertFalse(spikes.check_sdk(reply, n, senders, times))

    def test_nearest_rank_and_elapsed_throughput(self):
        job = dict(e.schedule("smoke", "world")[0], calls=100)
        result = synthetic(job)
        result.update(samples_ns=list(range(1000, 101000, 1000)), elapsed_ns=10_000_000)
        row = e.trial_metrics(job, result)
        self.assertEqual((row["p50_us"], row["p99_us"], row["calls_s"]), (50, 99, 10000))
        # Historical Python H5 uses nearest index, not nearest rank.
        spikes_job = dict(e.schedule("smoke", "spikes")[0], calls=100)
        other = dict(synthetic(spikes_job), samples_ns=result["samples_ns"], elapsed_ns=result["elapsed_ns"])
        self.assertEqual(e.trial_metrics(spikes_job, other)["p50_us"], 51)

    def test_h5_includes_all_nine_plain_comparisons_and_ties_fail(self):
        jobs = [dict(j, calls=7, warmup=2) for j in e.schedule("measure", "spikes")]
        rows = [dict(job=j, result=synthetic(j, 1000 if j["carrier"] == "pipe" else 2000)) for j in jobs]
        arms = e.summarize(rows)
        decisions = e.h5(arms)
        self.assertTrue(decisions["holds"])
        self.assertEqual(len(decisions["pipe_faster"]), 9)
        arms["python-tcp-http-sha-1-1788"]["blocks"][2]["p50_us"] = 0.5
        self.assertTrue(e.h5(arms)["holds"])
        arms["python-tcp-http-1-1788"]["blocks"][2]["p50_us"] = 1
        self.assertFalse(e.h5(arms)["holds"])

    def test_bad_metrics_fail_even_under_optimized_python(self):
        job = e.schedule("smoke", "world")[0]
        for bad in (
            dict(checked=True),
            dict(digest="0" * 64),
            dict(samples_ns=[]),
            dict(elapsed_ns=1),
            dict(samples_ns=[True] * 7),
            dict(client_rss_bytes=0),
            dict(extra=True),
        ):
            with self.assertRaises(ValueError):
                e.trial_metrics(job, synthetic(job) | bad)

    def test_changed_schedule_or_record_is_rejected_after_rehash(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            order = e.schedule("smoke", "graph")
            source = dict(revision="1" * 40, clean=False, inputs=e.input_hashes(), binary="2" * 64)
            plan = dict(
                mode="smoke",
                source=source,
                order=order,
                started="test",
                python="test",
                host="test",
                rust="test",
                extensions_sha256=e.sha256((e.HERE / "EXTENSIONS.md").read_bytes()).hexdigest(),
                protocol_sha256=e.sha256((e.HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
                packages={k: "test" for k in ("grpcio", "pyzmq", "eclipse-zenoh")},
                cpu_count=1,
                pilot_sha256=None,
            )
            rows = [dict(job=j, load_before=0, load_after=0, failure=None, result=synthetic(j)) for j in order]

            def check(p, a):
                (root / "schedule.json").write_text(e.exact(p))
                (root / "runs.jsonl").write_text("\n".join(e.exact(r) for r in a))
                end = dict(source=source, finished="test")
                for f in ("schedule.json", "runs.jsonl"):
                    end[f] = e.sha256((root / f).read_bytes()).hexdigest()
                (root / "end.json").write_text(e.exact(end))
                return e.read(root, "smoke", "graph")

            self.assertEqual(check(plan, rows)["missing"], 0)
            self.assertEqual(check(plan, rows[:-1])["missing"], 1)
            changed = deepcopy(plan)
            changed["order"][0]["block"] = False
            with self.assertRaisesRegex(ValueError, "wrong schedule"):
                check(changed, rows)
            with self.assertRaisesRegex(ValueError, "trial order"):
                check(plan, [rows[1], *rows[1:]])
            bad = deepcopy(rows)
            bad[0].update(failure="timeout", result=None)
            self.assertEqual(len(check(plan, bad)["failed"]), 1)
            bad[1]["result"]["digest"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "digest"):
                check(plan, bad)


if __name__ == "__main__":
    unittest.main()
