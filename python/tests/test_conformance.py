"""Run the shared conformance vectors (conformance/vectors.json) against the Python SDK."""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import ncp  # noqa: E402
from ncp import client as C  # noqa: E402
from ncp import conformance as K  # noqa: E402
from ncp import frame as F  # noqa: E402
from ncp import transcript as T  # noqa: E402

VECTORS = K.load(os.path.join(HERE, "..", "..", "conformance", "vectors.json"))


class ConformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)  # the scenarios make the application fail on purpose
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_frames(self) -> None:
        self.assertEqual(K.run_frames(VECTORS, K.python_decode), [])

    def test_require_the_planned_inputs(self) -> None:
        self.assertTrue(K.same(K.load(), VECTORS))
        with self.assertRaisesRegex(ValueError, "empty vectors"):
            K.run_all({})
        with self.assertRaisesRegex(ValueError, "wrong contract identity"):
            K.run_all({**VECTORS, "contract_identity": "0" * 64})
        with self.assertRaisesRegex(ValueError, "revision 8"):
            K.run_all({**VECTORS, "revision": 8.0})
        for field in ("frames", "messages", "auth", "scenarios", "clients", "streams",
                      "transcripts", "contracts", "schemas"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, f"{field}: missing"):
                K.run_all({**VECTORS, field: []})
        with self.assertRaisesRegex(ValueError, "empty script"):
            K.run_all({**VECTORS, "scenarios": [{"steps": []}]})
        with self.assertRaisesRegex(ValueError, "requires a Boolean"):
            K.run_all({**VECTORS, "messages": [{**VECTORS["messages"][0], "valid": 1}]})
        with self.assertRaisesRegex(ValueError, "wrong owner interface"):
            K.run_all({**VECTORS, "scenarios": [{**VECTORS["scenarios"][0], "api": ["stop"]}]})

    def test_strict_decoder(self) -> None:
        for value in (None, "false", 0, 1):
            bad: dict[str, object] = {} if value is None else {"ok": value}

            def invalid_output(_frame: bytes, _bound: int, result: dict[str, object] = bad) -> dict[str, object]:
                return result

            failures = K.run_frames(VECTORS, invalid_output)
            self.assertEqual(len(failures), 64)
            self.assertTrue(all("requires a Boolean" in item for item in failures))
        for line, reason in (('{"ok":1,"ok":true}', "duplicate key"),
                             ('{"ok":true,"value":1e999}', "nonfinite number")):
            with self.assertRaisesRegex(ValueError, reason):
                K._read(line)
        with self.assertRaisesRegex(RuntimeError, "unterminated"):
            K.decode_with_program([sys.executable, "-Ic", "print('{}');print('tail',end='')"], [(b"x", 8)])

    def test_stop_is_separate(self) -> None:
        stop = [row for row in VECTORS["scenarios"] if "stop" in row.get("api", [])]
        self.assertEqual(len(stop), 1)
        names = {row["name"] for row in VECTORS["scenarios"]}
        self.assertEqual(len(names), 10)
        self.assertEqual(len(stop[0]["steps"]), 8)
        observable = {**VECTORS, "scenarios": stop}
        self.assertEqual(K.run_scenarios(observable, K.python_owner(VECTORS)), ([], 0))
        def partial(stopping: bool):
            return (lambda payload: b"", None, lambda: None)

        self.assertEqual(K.run_scenarios(observable, partial), (["no owner scenario ran"], 1))

    def test_messages(self) -> None:
        self.assertEqual(K.run_messages(VECTORS), [])

    def test_authenticated_frames(self) -> None:
        self.assertEqual(K.run_auth(VECTORS), [])

    def test_owner_scenarios(self) -> None:
        failures, skipped = K.run_scenarios(VECTORS, K.python_owner(VECTORS))
        self.assertEqual((failures, skipped), ([], 0))

    def test_client_rules(self) -> None:
        self.assertEqual(K.run_clients(VECTORS), [])

    def test_streams(self) -> None:
        self.assertEqual(K.run_streams(VECTORS), [])

    def test_transcripts(self) -> None:
        self.assertEqual(K.run_transcripts(VECTORS), [])

    def test_interleaved_owner_transcripts(self) -> None:
        contract = ncp.Contract.from_bytes(VECTORS["contract"].encode())
        pending, opening = C.request(C.new_state(contract), "open")

        def connection() -> list[bytes]:
            owner = ncp.Owner(contract, object())
            opened = owner.handle(opening)
            state, _ = C.receive(pending, opened, lossy=False)
            state, close = C.request(state, "close", {})
            closed = owner.handle(close)
            C.receive(state, closed, lossy=False)
            return [opening, opened, close, closed]

        chains = [connection(), connection()]
        expected = {F.identity(root): F.identity(end) for _, root, _, end in chains}
        self.assertEqual(len(expected), 2)
        with tempfile.TemporaryDirectory() as directory:
            # Every merge of two four-record connections that preserves each local order.
            for first in combinations(range(8), 4):
                path = os.path.join(directory, f"{first}.ncpt")
                offset = [0, 0]
                with T.Tap(path, clock=lambda: 1) as tap:
                    for i in range(8):
                        side = 0 if i in first else 1
                        j = offset[side]
                        tap.record(T.RECEIVED if j % 2 == 0 else T.SENT, chains[side][j])
                        offset[side] += 1
                report, openings = T.verify_with_openings(path)
                self.assertTrue(report.ok, (first, report))
                (session,) = report.sessions.values()
                self.assertEqual((session.requests, session.repeats, session.complete), (4, 1, True))
                self.assertEqual({o.root: o.kept for o in openings}, expected)
                self.assertEqual([(o.high, o.status) for o in openings], [(1, "closed")] * 2)

    def test_transcript_opening_evidence(self) -> None:
        files = {case["name"]: case["file"] for case in VECTORS["transcripts"]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.ncpt"
            for name, repeats, statuses in [
                ("owner continues first of two openings", 1, ["closed", "open"]),
                ("owner stop applies only to the named opening", 1, ["ended", "closed"]),
                ("expiry on another connection leaves an opening intact", 1, ["closed"]),
                ("owner repeats a kept terminal response", 2, ["closed"]),
                ("client ignores late opening and duplicate replies", 2, ["closed", "unselected"]),
            ]:
                path.write_bytes(bytes.fromhex(files[name]))
                report, openings = T.verify_with_openings(path)
                self.assertTrue(report.ok, name)
                self.assertEqual(report, T.verify(path))
                (session,) = report.sessions.values()
                self.assertEqual(session.repeats, repeats, name)
                self.assertIsNone(session.ended, name)
                if statuses[0] == "ended":
                    self.assertEqual(openings[0].end_code, "shutdown", name)
                self.assertEqual([opening.status for opening in openings], statuses, name)

    def test_version_one_opening_evidence(self) -> None:
        files = {case["name"]: case["file"] for case in VECTORS["transcripts"]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.ncpt"
            for name, nonce in [("version 1", VECTORS["nonce"]), ("version 1 client before opening nonces", None)]:
                path.write_bytes(bytes.fromhex(files[name]))
                report, (opening,) = T.verify_with_openings(path)
                self.assertTrue(report.ok, name)
                self.assertEqual((report.version, report.chain_ok, opening.status, opening.nonce),
                                 (1, None, "closed", nonce), name)

    def test_contracts(self) -> None:
        self.assertEqual(K.run_contracts(VECTORS), [])

    def test_schemas(self) -> None:
        self.assertEqual(K.run_schemas(VECTORS), [])


if __name__ == "__main__":
    unittest.main()
