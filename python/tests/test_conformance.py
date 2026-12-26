"""Run the shared conformance vectors (conformance/vectors.json) against the Python SDK."""

from __future__ import annotations

import logging
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from ncp import conformance as K  # noqa: E402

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
        with self.assertRaisesRegex(ValueError, "revision 7"):
            K.run_all({**VECTORS, "revision": 7.0})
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
            bad = {} if value is None else {"ok": value}
            failures = K.run_frames(VECTORS, lambda frame, bound, result=bad: result)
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

    def test_contracts(self) -> None:
        self.assertEqual(K.run_contracts(VECTORS), [])

    def test_schemas(self) -> None:
        self.assertEqual(K.run_schemas(VECTORS), [])


if __name__ == "__main__":
    unittest.main()
