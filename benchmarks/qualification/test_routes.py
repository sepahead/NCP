"""Offline Q1 controls. Read old records; do not start simulators or network services."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import content
import fault
from candidate import FAULT, STUDY, decode, exact, load, save


class Routes(unittest.TestCase):
    def test_original_fault_interpretation(self):
        for family, (number, _, count, _, _) in fault.ROUTES.items():
            original = FAULT / f"results-{number}"
            report = fault.analyze(original, family)
            self.assertEqual(report["rows"], count)
            self.assertEqual(exact(report), exact(load(original / "analysis.json")))
            scheduled = {r["seed"] for r in load(original / "schedule.json")["order"]}
            held = fault.holdouts(family)
            self.assertTrue(scheduled.isdisjoint(r["seed"] for r in held))
            settings = Counter((r["scenario"], r["owner"], r.get("binding"), r.get("client")) for r in held)
            self.assertEqual(set(settings.values()), {5})

    def test_changed_held_results_fail(self):
        for family, number, scenario in (("socket", 10, "duplicate-c2o"), ("zenoh", 11, "two-faults"),
                                         ("pipe", 12, "soak")):
            with (FAULT / f"results-{number}/trials.jsonl").open("rb") as stream:
                row = next(r for r in map(decode, stream) if r["scenario"] == scenario)
            fault.invariant(row, family)
            bad = deepcopy(row)
            if scenario == "soak":
                bad["result"]["samples"] = []
            elif family == "zenoh":
                bad["result"]["applied"] = []
            else:
                bad["result"]["invariants"]["known"] = False
            with self.assertRaises(ValueError):
                fault.invariant(bad, family)

    def test_distinct_attempts_and_missing_holdouts(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            save(out / "attempt", {"trial": 1})
            with self.assertRaises(FileExistsError):
                save(out / "attempt", {"trial": 2})
            (out / "held").mkdir()
            with self.assertRaisesRegex(ValueError, "inventory"):
                fault.held_rows(out, "pipe", fault.holdouts("pipe"))
            (out / "captures").mkdir()
            with self.assertRaisesRegex(ValueError, "inventory"):
                content.verify(out, content.roster(False), False)

    def test_reply_schedule_and_controls(self):
        original = load(STUDY / "results/plan.json")
        cases = content.roster(False)
        self.assertEqual(exact(cases), exact(original["cases"]))
        self.assertEqual(content.compare.controls(), original["controls"])
        self.assertNotIn(content.SMOKE, cases)
        seen = {}
        lock = threading.Lock()

        def record(i, spec):
            with lock:
                self.assertNotIn(i, seen)
                self.assertEqual(i // 72, spec["seed"] - 20261220)
                self.assertTrue(i < 72 or all(k in seen for k in range(72 * (i // 72))))
                seen[i] = spec

        content.dispatch(cases, record)
        self.assertEqual(seen, dict(enumerate(cases)))
        with self.assertRaisesRegex(ValueError, "unschedulable"):
            content.dispatch([{"threads": 13}], record)


if __name__ == "__main__":
    unittest.main()
