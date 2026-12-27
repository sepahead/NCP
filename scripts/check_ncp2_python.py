"""Run a complete Python SDK suite with its mandatory cross-language fixtures.

Use a fresh interpreter per file, as for direct execution. Fail on an empty or
partial suite, a missing file, disabled assertions that erase a test, an
unexpected skip or a test which no longer builds its required peer.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The counts are lower bounds. Adding a case does not require changing a count.
MINIMUM = {
    "test_ncp": 148,
    "test_calls": 17,
    "test_topologies": 2,
    "test_topology": 9,
    "test_rounds": 16,
    "test_profile_safety": 13,
    "test_round_receipts": 9,
    "test_conformance": 15,
    "test_composition": 7,
}


def main() -> None:
    tests = ROOT / "python" / "tests"
    roster = {path.stem for path in tests.glob("test_*.py")}
    if roster != MINIMUM.keys():
        raise SystemExit(f"SDK test roster changed: {sorted(roster ^ MINIMUM.keys())}")
    if len(sys.argv) != 2 or sys.argv[1] not in roster:
        raise SystemExit("specify a suite name, for example test_profile_safety")
    name = sys.argv[1]
    rust = Path(os.environ["NCP_RUST_EXAMPLES"])
    for binary in ("echo_owner", "lockstep_owner", "rounds_frames", "round_receipts"):
        if not (rust / binary).is_file():
            raise SystemExit(f"missing Rust peer: {binary}")
    # The examples can be invoked from subprocesses in either test mode. Import
    # the checked-out SDK, never an unrelated installation in a site directory.
    sys.path[:0] = [str(ROOT / "python"), str(tests)]
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    result = unittest.TextTestRunner().run(suite)
    if not result.wasSuccessful() or result.testsRun < MINIMUM[name]:
        raise SystemExit(f"{name}: expected at least {MINIMUM[name]} passing cases before optional skips")
    if result.skipped:
        if not (
            name == "test_ncp"
            and importlib.util.find_spec("numpy") is None
            and len(result.skipped) == 2
            and all(reason == "numpy is not installed" for _, reason in result.skipped)
        ):
            raise SystemExit(f"{name}: unexpected skips {result.skipped}")
        print("Two optional NumPy checks not run. Run with NumPy for array qualification.")
    print(f"{name}: {result.testsRun - len(result.skipped)} passed, {len(result.skipped)} skipped")


if __name__ == "__main__":
    main()
