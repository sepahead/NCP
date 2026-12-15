"""Focused SDK comparisons. Run with python3 -I test_oracle.py after lake build."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "python"))

from ncp import Contract, client, frame, messages, transcript  # noqa: E402

CONTRACT = Contract.from_bytes(
    b'{"ncp_contract":1,"application":"model","version":"1","operations":{"step":{}},"streams":{}}'
)
SESSION = "6f1c2e4a-9b3d-4c8e-a1f0-2d4b6c8e0a1b"
OTHER = "1b2c3d4e-5f60-4718-9a2b-3c4d5e6f7a8b"
OPEN = "2 1 0 open - 0 1 0 = ok - opened:65536:9"


def response(state, body, outcome="ok", code=None):
    return frame.encode(dict(ncp=2, session=SESSION, seq=state.pending.seq, request=state.pending.identity,
                             outcome=outcome, code=code, body=body))


class OracleTests(unittest.TestCase):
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


class RustOracleTests(unittest.TestCase):
    def test_rust_client_and_transcript(self):
        # Use the exact libraries selected by the SDK lockfile, even in a populated target.
        build = subprocess.run(
            ["cargo", "build", "--locked", "--release", "--lib", "--message-format=json"],
            cwd=HERE.parent / "rust", check=True, stdout=subprocess.PIPE, text=True,
        )
        libraries = {
            entry["target"]["name"]: Path(path)
            for entry in map(json.loads, build.stdout.splitlines())
            if entry["reason"] == "compiler-artifact"
            for path in entry["filenames"] if path.endswith(".rlib")
        }
        with tempfile.TemporaryDirectory(dir=HERE / ".lake") as tmp:
            program = Path(tmp) / "rust-oracle-test"
            subprocess.run(
                ["rustc", "--edition=2021", "-Dwarnings", "test_oracle_rust.rs",
                 "-L", f"dependency={libraries['ncp'].parent / 'deps'}",
                 "--extern", f"ncp={libraries['ncp']}", "--extern", f"serde_json={libraries['serde_json']}",
                 "-o", program], cwd=HERE, check=True,
            )
            subprocess.run([program, Path(tmp) / "probe.ncpt"], cwd=HERE, check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
