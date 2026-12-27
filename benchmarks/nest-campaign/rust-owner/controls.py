"""Excluded development checks. Use the pilot data and seed 101, never a scheduled seed."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # resolve this harness before checks imports the historical step-replay directory
import checks
import music_link
from worker import CONTRACT, MODELS, TICKS, config, exact, extension, ncp, networks7


class Controls(unittest.TestCase):
    def test_quiet_reply_cannot_disappear(self):
        # The loss is invisible after joining whole-run events.
        quiet = bytes(24)
        raw = (args.pilot / "101-2/precise/stepped.bin").read_bytes()
        self.assertEqual(raw[:24], quiet)
        full = checks.devices(raw, TICKS)
        short = checks.devices(raw[24:], TICKS - 1)
        self.assertEqual(checks.compare.normalized(*full, False), checks.compare.normalized(*short, False))
        with self.assertRaisesRegex(ValueError, "truncated size"):
            checks.devices(raw[24:], TICKS)

    def test_reply_types_and_identity(self):
        body = dict(tick=0, model="precise", opening="a")
        arrays = {k: ncp.Array(t, [0], b"") for k, t, _ in networks7.ARRAYS}
        reply = dict(body, **arrays)
        self.assertEqual(checks.serialize(reply, body), bytes(24))
        with self.assertRaisesRegex(ValueError, "wire type"):
            checks.serialize(dict(reply, steps=ncp.Array("f64", [0], b"")), body)
        for change in (dict(tick=False), dict(tick=1), dict(model="brunel_stdp"), dict(opening="b")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "response identity"):
                checks.serialize(dict(reply, **change), body)
        for text in ('{"tick":1,"tick":2}', '{"t":1e900}', '{"t":NaN}'):
            with self.assertRaises(ValueError):
                checks.decode(text)

    def test_history_and_transcript_cannot_diverge(self):
        spec = config(MODELS[0], 101, 2)
        root = args.pilot / "101-2"
        receipt = checks.decode((root / "receipts.json").read_bytes())["rust"][spec["model"]]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "rust"
            shutil.copytree(root / spec["model"] / "rust", folder)
            checks.coupled(folder, spec, receipt)
            history = folder / "history.jsonl"
            rows = [checks.decode(line) for line in history.read_text().splitlines()]
            for change in (dict(phase="start"), dict(thread=0), dict(pid=0), dict(request="another"),
                           dict(opening="old"), dict(time_ms=1), dict(tick=False)):
                bad = [rows[0], dict(rows[1], **change), *rows[2:]]
                history.write_text("".join(exact(row) + "\n" for row in bad))
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "execution history"):
                    checks.coupled(folder, spec, receipt)
            history.write_text("")
            with self.assertRaisesRegex(ValueError, "history length"):
                checks.coupled(folder, spec, receipt)
            (folder / "client.ncpt").write_bytes(b"")
            with self.assertRaises(ValueError):
                checks.coupled(folder, spec, receipt)

    def test_reject_foreign_thread_and_reuse_after_failure(self):
        owner = extension(args.lib)
        with ThreadPoolExecutor(1) as thread:
            with self.assertRaisesRegex(RuntimeError, "main-thread owner"):
                thread.submit(owner.serve, None, None).result(timeout=5)
        # This main-thread attempt claims the process but fails before it can initialize a kernel.
        with self.assertRaisesRegex(AttributeError, "config_json"):
            owner.serve(None, None)
        with self.assertRaisesRegex(RuntimeError, "main-thread owner"):
            owner.serve(None, None)

    def test_lost_reply_leaves_one_recorded_step_but_unknown_client_outcome(self):
        spec = config(MODELS[0], 101, 2)
        for arm in run.ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "history.jsonl"
                channel = ncp.spawn(run.command(spec, arm, path, args.lib),
                                    env=run.environment(2, args.nest_version), capture_stderr=True)
                with ncp.Client(channel, CONTRACT, timeout=120, retries=0) as client:
                    client.call("prepare", dict(config=spec, opening=client.nonce))
                    p = client.start("step", dict(model=spec["model"], opening=client.nonce, tick=0))
                    receive = channel.receive
                    discarded = []

                    def drop(bound, timeout):
                        reply = ncp.decode(receive(bound, timeout), bound).message
                        self.assertEqual((reply["request"], reply["outcome"]), (p.identity, "ok"))
                        discarded.append(reply["request"])
                        raise TimeoutError("response discarded by test")

                    channel.receive = drop
                    with self.assertRaises(ncp.Ended) as error:
                        client.finish(p)
                    self.assertEqual(discarded, [p.identity])
                    self.assertEqual((error.exception.executed, error.exception.request, client.ended),
                                     (ncp.Executed.UNKNOWN, p.identity, True))
                self.assertEqual(channel.returncode, 1)  # intentional missing close
                self.assertIn("lost", "".join(channel.stderr_tail))
                history = [checks.decode(line) for line in path.read_text().splitlines()]
                self.assertEqual([(r["phase"], r["time_ms"], r["request"]) for r in history],
                                 [("start", 0.0, p.identity), ("return", 1.0, p.identity)])

    def test_equal_totals_do_not_repair_wrong_channels_or_multiplicities(self):
        local = music_link.events([(0, .001), (0, .001), (1, .002)])
        other = music_link.events([(0, .001), (1, .001), (1, .002)])
        self.assertEqual(local.total(), other.total())
        self.assertEqual((local - other).total(), 1)
        self.assertEqual((other - local).total(), 1)
        self.assertNotEqual(music_link.trains(local), music_link.trains(other))
        for pair in ((True, .001), (0, float("nan")), (0, .00101)):
            with self.assertRaises(ValueError):
                music_link.events([pair])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("--lib", required=True, type=Path)
    parser.add_argument("--nest-version", choices=("3.10.0", "3.11.0"), default="3.10.0")
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]], verbosity=2)
