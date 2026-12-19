"""Reject placeholder evidence. Exercise the actual command line in both Python modes."""

import dataclasses
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "conformance")]
import fuzz
import lockstep

PROGRAMS = Path(os.environ["NCP_RUST_EXAMPLES"])
PYTHON = [sys.executable, "-IBS"] + (["-O"] if sys.flags.optimize else [])


class ControlTests(unittest.TestCase):
    def reject(self, command, status, reason):
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, status, result)
        self.assertIn(reason, result.stderr)
        self.assertNotIn("defects detected", result.stdout)

    def test_incomplete_search_is_not_a_counterexample(self):
        self.reject([*PYTHON, HERE / "lockstep.py", "--self-test", "--max-worlds", "1"],
                    1, "search incomplete: more than 1 worlds")
        for model in ("simulate", "rounds", "lockstep"):
            self.reject([*PYTHON, HERE / f"{model}.py", "--faults", "-1"], 2, "--faults >= 0")
        for arg in ("--unknown-option", "wrong", "-1", "4"):
            self.reject([PROGRAMS / "rust_model_check", arg], 2, "usage: rust_model_check")

    def test_after_state_replacement(self):
        clock = (5, "p1000", "restored", 0, None, 1000, lockstep.history(1))
        w = lockstep.World(clock=clock, rewound=True, history=((5, "p1000", "restored", 1000),))
        lockstep.check_tick(w, 6)
        for state, tick in ((w, 7), (dataclasses.replace(w, current=("extra",)), 6)):
            with self.assertRaisesRegex(lockstep.Violation, "S3: the tick"):
                lockstep.check_tick(state, tick)

    def test_comparison_requires_two_subjects(self):
        self.reject([*PYTHON, HERE / "conformance.py", "--traces", "2000"], 2, "supply --oracle or --owner")
        self.reject([*PYTHON, HERE / "conformance.py", "--traces", "0"], 2, "positive trace count")
        self.reject([*PYTHON, HERE / "conformance.py", "--owner"], 2, "empty comparison command")

    def test_corpus(self):
        decoder = PROGRAMS / "decode_corpus"
        self.reject([*PYTHON, ROOT / "conformance/fuzz.py", "--decoder", decoder, "--cases", "0"],
                    2, "positive case count")
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "corpus"
            for data, reason in ((b"", "empty corpus"), (bytes(9), "short header"),
                                 (bytes(7) + b"\x02x", "short frame")):
                path.write_bytes(data)
                self.reject([decoder, path], 1, reason)

    def test_decoder_types(self):
        row = dict(ok=True, shapes={"request": True}, arrays=[], message={"step": 1}, identity="a")
        self.assertTrue(fuzz.compare(row, row))
        self.assertFalse(fuzz.compare(row, {**row, "message": {"step": True}}))
        self.assertFalse(fuzz.compare(row, {**row, "message": {"step": 1.0}}))
        self.assertFalse(fuzz.compare(row, {**row, "extra": False}))
        for invalid, cause in ((dict(ok=1), "decoder"), (dict(shapes={"request": 1}), "shape")):
            with self.assertRaisesRegex(ValueError, "non-Boolean " + cause):
                fuzz.compare(row, {**row, **invalid})
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            json.loads('{"ok":false,"ok":true}', object_pairs_hook=fuzz.unique_items)


if __name__ == "__main__":
    unittest.main()
