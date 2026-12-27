"""Local process tests. Run with check.sh, or pass the built exchange example as argv[1]."""

import json
import select
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import ncp
from ncp_iceoryx2 import IceoryxChannel
from ncp_route import Protection, Requirements, Route, Transport

CAP = 2 << 20
CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"spikes":{}},"streams":{}}'
)
BINARY = Path(__file__).resolve().parents[1] / "target/debug/examples/exchange"
IPC = Route(Transport.ICEORYX2, True, True, CAP, Protection.PRIVATE_LOCAL, None)


@contextmanager
def owner(*, disconnected: bool = False) -> Iterator[str]:
    name = uuid.uuid4().hex
    with subprocess.Popen(
        [BINARY, "iox2-server", name], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        try:
            if proc.stdout is None or not select.select([proc.stdout], [], [], 8)[0]:
                raise TimeoutError("owner did not start")
            if proc.stdout.readline().strip() != f"ready {name}":
                raise RuntimeError("owner did not confirm readiness")
            yield name
            _, error = proc.communicate(timeout=8)
            if disconnected:
                if proc.returncode != 1 or "BrokenPipe" not in error:
                    raise RuntimeError(f"expected a disconnected client: {proc.returncode} {error}")
            elif proc.returncode != 0:
                raise RuntimeError(f"owner exited {proc.returncode}: {error}")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill()


class Exchange(unittest.TestCase):
    def test_native_python_to_rust_preserves_all_attachment_bytes_and_transcript(self) -> None:
        data = bytes(range(256)) * 4096
        with owner() as name, tempfile.TemporaryDirectory() as work:
            path = Path(work) / "tap.ncpt"
            channel = IceoryxChannel(name, CAP, 5)
            with self.assertRaises(ValueError):
                ncp.Client(channel, CONTRACT, check_digests=False)
            with ncp.Tap(path) as tap, ncp.Client(ncp.TappedChannel(channel, tap), CONTRACT, bound=CAP) as client:
                with self.assertRaises(ncp.Declined):
                    client.call("echo", {"invalid": True})
                result = client.call("echo", {"a": ncp.Array("u8", [len(data)], data)})
                self.assertEqual(bytes(result.body["a"].data), data)
                client.ping()
            report = ncp.verify_transcript(path)
            self.assertTrue(report.ok and report.closed and report.sessions[client.session].complete)
            self.assertEqual(report.sessions[client.session].declined, 1)
            channel.close()
            with self.assertRaises(EOFError):
                channel.send(b"closed")

    def test_expired_pending_step_ends_unknown_even_if_a_response_waits(self) -> None:
        attempts = []
        with owner(disconnected=True) as name:

            def connect(index: int) -> IceoryxChannel:
                attempts.append(index)
                return IceoryxChannel(name, CAP, 0.3)

            policy = Requirements(True, CAP, None)
            routes = [replace(IPC, available=False), IPC, replace(IPC, transport=Transport.UNIX)]
            with policy.prepare(routes, CONTRACT, None, connect, timeout=3) as client:
                pending = client.start("echo", {"step": 2})
                with self.assertRaises(BlockingIOError):
                    client.channel.send(pending.frame)
                time.sleep(0.35)
                with self.assertRaises(ncp.Ended) as failure:
                    client.finish(pending)
                self.assertEqual(failure.exception.executed, ncp.Executed.UNKNOWN)
                self.assertEqual(failure.exception.code, "local.timeout")
                self.assertTrue(client.ended)
                with self.assertRaises(ncp.UsageError):
                    client.call("echo", {"step": 2})
            self.assertEqual(attempts, [1])

    def test_python_multi_session_fanout(self) -> None:
        with (
            owner() as a,
            owner() as b,
            ncp.Client(IceoryxChannel(a, CAP, 3), CONTRACT) as left,
            ncp.Client(IceoryxChannel(b, CAP, 3), CONTRACT) as right,
        ):
            for step in range(10):
                results = ncp.call_all([left, right], "echo", [[0, step], [1, step]])
                for index, result in enumerate(results):
                    if isinstance(result, Exception):
                        raise result
                    self.assertEqual(result.body, [index, step])

    def test_rust_process_pairs(self) -> None:
        def pair(size: int) -> None:
            with owner() as name:
                output = subprocess.check_output([BINARY, "iox2-client", "2", "1", str(size), name], timeout=8)
                record = json.loads(output)
                self.assertEqual((record["calls"], record["warmup"], record["spikes"]), (2, 1, size))
                self.assertEqual(len(record["quantiles_us"]), 101)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(pair, [87381, 1788, 127, 0]))

    def test_reject_invalid_preflight_without_contacting_a_peer(self) -> None:
        for timeout in [float("inf"), float("nan"), -1, 0, True]:
            with self.assertRaises(ValueError):
                IceoryxChannel("not-used", CAP, timeout)
        for name in ("", "a/b", " ", "a" * 49):
            with self.assertRaises(ValueError):
                IceoryxChannel(name, CAP, 1)
        with self.assertRaises(ConnectionError):
            IceoryxChannel(uuid.uuid4().hex, CAP, 1)
        remote = Requirements(False, CAP, "pair")
        zenoh = Route(Transport.ZENOH, True, True, CAP, Protection.MUTUAL_TLS_ACL, "pair")
        self.assertEqual(remote.select([replace(IPC, credential="pair"), zenoh]), 1)
        for bad in [
            replace(zenoh, credential=None),
            replace(zenoh, capacity=CAP - 1),
            replace(zenoh, protection=Protection.MUTUAL_TLS),
            replace(zenoh, offered=False),
        ]:
            self.assertIsNone(remote.select([bad]))
        with self.assertRaises(ValueError):
            remote.prepare([zenoh], CONTRACT, None, lambda _: self.fail("missing key"), timeout=2)


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
