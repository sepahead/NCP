"""Checked exchange tests and the pipe peers for rust/tests/calls.rs."""

from __future__ import annotations

import json
import struct
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import ncp  # noqa: E402
from ncp.calls import FEATURE, CallStream, CheckedOwner, Full, ResultMismatch, Unsupported  # noqa: E402

CONTRACT = ncp.Contract.load(HERE / "calls-contract.json")
missing_type = json.loads(CONTRACT.data)
missing_type["operations"]["tick"]["ncp.schema"]["result"] = {}
UNTYPED = ncp.Contract.from_bytes(json.dumps(missing_type).encode())
SPIKES = struct.pack("<III", 17, 0, 0xFFFFFFFF)
OFFER = {FEATURE: {"rev": [1], "lease_ms": 1000}}
GRANT = {FEATURE: {"rev": 1, "lease_ms": 1000}}


class Direct:
    """A complete exchange over a deterministic channel with scripted loss."""

    local = True
    lossy = False

    def __init__(self, owner):
        self.owner = owner
        self.sent = []
        self.replies = []
        self.drop = 0
        self.closed = False

    def send(self, raw):
        self.sent.append(raw)
        self.replies.append(self.owner.handle(raw))

    def receive(self, bound, timeout=None):
        if self.drop:
            self.drop -= 1
            raise TimeoutError
        return self.replies[-1]

    def close(self):
        self.closed = True


class Peer:
    """An ordinary owner can ignore the feature or send an unusable grant or result."""

    def __init__(self, features):
        self.features = features
        self.starts = 0

    def open(self, info):
        return self.features

    def validate(self, request):
        pass

    def execute(self, request):
        self.starts += 1
        return False


def echo(request):
    return request.body


def direct(callback=echo, *, cap=60_000, **options):
    return Direct(ncp.Owner(CONTRACT, CheckedOwner(callback, max_lease_ms=cap), **options))


def stream(channel, *, count=2, size=4096, lease=1000, **options):
    return CallStream(channel, CONTRACT, lease_ms=lease, max_calls=count, max_bytes=size, **options)


class Calls(unittest.TestCase):
    def test_contract_and_local_limits_are_checked_before_open(self):
        ch = direct()
        for options in (
            dict(count=0),
            dict(count=65537),
            dict(size=True),
            dict(size=2**26 + 1),
            dict(lease=False),
            dict(lease=0),
            dict(lease=60001),
            dict(lease=1.0),
        ):
            with self.subTest(options=options), self.assertRaises(ncp.UsageError):
                stream(ch, **options)
        with self.assertRaises(Unsupported):
            CallStream(ch, UNTYPED, lease_ms=1, max_calls=1, max_bytes=512)
        self.assertEqual(ch.sent, [])
        ch = Direct(ncp.Owner(UNTYPED, CheckedOwner(echo, max_lease_ms=1000)))
        with self.assertRaises(ncp.Rejected):
            ncp.Client(ch, UNTYPED, features=OFFER).open()

    def test_owner_refuses_legacy_or_mixed_offers_without_a_start(self):
        starts = []
        for features in [None, {**OFFER, "ncp.lockstep": {"rev": [1]}}, GRANT] + [
            {FEATURE: {"rev": rev, "lease_ms": ms}}
            for rev, ms in (([True], 1), ([1.0], 1), ([1, 1], 1), ([2], 1), ([1], -1), ([1], True), ([1], 60001))
        ]:
            ch = direct(starts.append)
            with self.subTest(features=features), self.assertRaises(ncp.Rejected) as refused:
                ncp.Client(ch, CONTRACT, features=features).open()
            self.assertEqual(refused.exception.code, "refused")
            self.assertIsNone(ch.owner.state.session)
        self.assertEqual(starts, [])

    def test_offer_overflow_and_other_features_never_install_a_grant(self):
        starts = []
        for n, code in ((31, "refused"), (32, "body_invalid")):
            ch = direct(starts.append)
            features = {**OFFER, **{f"other{i}": {} for i in range(n)}}
            with self.assertRaises(ncp.Rejected) as refused:
                ncp.Client(ch, CONTRACT, features=features).open()
            self.assertEqual(refused.exception.code, code)
            self.assertIsNone(ch.owner.state.session)
        ch = direct(starts.append)
        features = {FEATURE: {"rev": [1], "lease_ms": (1 << 53) - 1}}
        with self.assertRaises(ncp.Rejected) as refused:
            ncp.Client(ch, CONTRACT, features=features).open()
        self.assertEqual(refused.exception.code, "refused")
        self.assertEqual(starts, [])

    def test_client_does_not_fall_back_or_send_after_an_invalid_grant(self):
        for params in (
            None,
            {},
            {"rev": 1, "lease_ms": 1, "extra": 0},
            *(
                {"rev": rev, "lease_ms": ms}
                for rev, ms in (([1], 1), (True, 1), (1.0, 1), (2, 1), (1, True), (1, 0), (1, 1001))
            ),
        ):
            peer = Peer({} if params is None else {FEATURE: params})
            ch = Direct(ncp.Owner(CONTRACT, peer))
            with self.subTest(params=params), self.assertRaises(Unsupported):
                stream(ch)
            self.assertTrue(ch.closed)
            self.assertEqual((len(ch.sent), peer.starts), (1, 0))

    def test_unextended_core_accepts_ok_but_checked_client_retains_wrong_result_as_executed(self):
        with ncp.Client(Direct(ncp.Owner(CONTRACT, Peer({}))), CONTRACT) as client:
            self.assertIs(client.call("tick", 0).body, False)
        peer = Peer(GRANT)
        with stream(Direct(ncp.Owner(CONTRACT, peer))) as calls:
            first = calls.queue.submit("tick", 0)
            later = calls.queue.submit("tick", 1)
            got = calls.advance()
            self.assertEqual((got.ticket, got.executed, got.result), (first, ncp.Executed.YES, None))
            self.assertIsInstance(got.error, ResultMismatch)
            self.assertIs(got.error.result.body, False)
            self.assertEqual(calls.queue.unsent, (later,))
            self.assertIsNone(calls.advance())
            self.assertEqual(peer.starts, 1)

    def test_wrong_request_does_not_enter_the_queue_or_the_callback(self):
        starts = []
        ch = direct(starts.append)
        with stream(ch) as calls:
            for op, body in (
                ("open", {}),
                ("ncp.ping", {}),
                ("tick", -1),
                ("tick", True),
                ("tick", 1.0),
                ("echo", ncp.Array("u8", [12], SPIKES)),
                ("echo", ncp.Array("u32", [3, 1], SPIKES)),
            ):
                with self.subTest(op=op, body=body), self.assertRaises(ncp.UsageError):
                    calls.queue.submit(op, body)
                self.assertEqual(calls.queue.usage, (0, 0))
            self.assertEqual(len(ch.sent), 1)
        with ncp.Client(direct(starts.append), CONTRACT, features=OFFER) as client, self.assertRaises(ncp.Declined):
            client.call("tick", True)
        self.assertEqual(starts, [])

    def test_fifo_cancel_seal_and_snapshot_attachment_bytes(self):
        data = bytearray(SPIKES)
        ch = direct()
        with stream(ch) as calls:
            q = calls.queue
            first = q.submit("echo", ncp.Array("u32", [3], data))
            data[:] = bytes(len(data))
            second = q.submit("tick", 2)
            with self.assertRaises(Full):
                q.submit("tick", 3)
            self.assertTrue(q.cancel(second))
            self.assertFalse(q.cancel(second))
            third = q.submit("tick", 3)
            q.seal()
            with self.assertRaises(ncp.UsageError):
                q.submit("tick", 4)
            got = calls.advance()
            self.assertEqual((got.ticket, got.result.seq, got.result.body.data), (first, 1, SPIKES))
            self.assertLessEqual(len(ch.sent[1]), 4096)
            self.assertFalse(q.cancel(first))
            got = calls.advance()
            self.assertEqual((got.ticket, got.result.seq, got.result.body), (third, 2, 3))
            self.assertEqual(q.usage, (0, 0))
            self.assertIsNone(calls.advance())
        self.assertTrue(ch.closed)

    def test_byte_limit_includes_attachments_and_releases_exactly(self):
        body = ncp.Array("u32", [3], SPIKES)
        with stream(direct()) as calls:
            calls.queue.submit("echo", body)
            _, size = calls.queue.usage
        with stream(direct(), size=size - 1) as calls, self.assertRaises(Full):
            calls.queue.submit("echo", body)
        ch = direct()
        with stream(ch, size=size) as calls:
            first = calls.queue.submit("echo", body)
            with self.assertRaises(Full):
                calls.queue.submit("tick", 1)
            self.assertEqual(calls.queue.usage, (1, size))
            self.assertTrue(calls.queue.cancel(first))
            later = calls.queue.submit("echo", body)
        self.assertEqual(calls.queue.unsent, (later,))
        self.assertEqual((calls.queue.usage, len(ch.sent)), ((0, 0), 2))  # open, close

    def test_active_work_stays_charged_while_another_thread_cancels_only_waiting_work(self):
        started, resume = threading.Event(), threading.Event()

        def execute(req):
            started.set()
            if not resume.wait(5):
                raise RuntimeError("missing test signal")
            return req.body

        with stream(direct(execute)) as calls:
            q = calls.queue
            first = q.submit("tick", 1)
            second = q.submit("tick", 2)
            usage = q.usage
            replies = []
            driver = threading.Thread(target=lambda: replies.append(calls.advance()))
            driver.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(q.usage, usage)
                self.assertFalse(q.cancel(first))
                with self.assertRaises(Full):
                    q.submit("tick", 3)
                with self.assertRaises(ncp.UsageError):
                    calls.advance()
                with self.assertRaises(ncp.UsageError):
                    calls.close()
                self.assertTrue(q.cancel(second))
                self.assertEqual(q.usage[0], 1)
            finally:
                resume.set()
                driver.join(5)
            self.assertFalse(driver.is_alive())
            self.assertEqual((replies[0].ticket, replies[0].result.body), (first, 1))
            self.assertEqual(q.usage, (0, 0))

    def test_exclusive_owner_lease_includes_queue_wait_not_client_time(self):
        starts = []
        now = [100]

        def execute(req):
            starts.append(req.body)
            now[0] = 1_000_100  # the reply may arrive after expiry
            return req.body

        with patch("ncp.calls.monotonic_ns", side_effect=lambda: now[0]), stream(direct(execute, cap=1)) as calls:
            self.assertEqual(calls.lease_ms, 1)
            calls.queue.submit("tick", 0)
            calls.queue.submit("tick", 1)
            now[0] = 1_000_099
            self.assertEqual(calls.advance().executed, ncp.Executed.YES)
            got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.NO, "conflict"))
            self.assertEqual(starts, [0])

    def test_expiry_between_validation_and_admission_does_not_start_or_decline_late(self):
        starts = []
        ch = direct(starts.append, cap=1)
        with patch("ncp.calls.monotonic_ns", side_effect=[100, 1_000_099, 1_000_100]), stream(ch) as calls:
            calls.queue.submit("tick", 0)
            with self.assertLogs("ncp", level="ERROR"):
                got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.UNKNOWN, "owner_failure"))
            self.assertEqual(starts, [])
            self.assertEqual(ch.owner.handle(ch.sent[-1]), ch.replies[-1])

    def test_unrelated_owner_origin_and_reading_before_issue(self):
        starts = []
        origin = (1 << 63) - 1

        def execute(request):
            starts.append(request.seq)
            return request.body

        with (
            patch("ncp.calls.monotonic_ns", side_effect=[origin, origin + 1, origin + 2]),
            stream(direct(execute)) as calls,
        ):
            calls.queue.submit("tick", 0)
            self.assertEqual(calls.advance().executed, ncp.Executed.YES)
        with patch("ncp.calls.monotonic_ns", side_effect=[origin, origin - 1]), stream(direct(execute)) as calls:
            calls.queue.submit("tick", 0)
            got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.NO, "conflict"))
        self.assertEqual(starts, [1])

    def test_held_request_from_a_previous_opening_cannot_use_the_new_lease(self):
        starts = []
        ch = direct(echo)
        with stream(ch) as calls:
            calls.queue.submit("tick", 1)
            self.assertEqual(calls.advance().executed, ncp.Executed.YES)
        fresh = direct(starts.append).owner
        self.assertNotEqual(fresh.handle(ch.sent[0]), ch.replies[0])
        rejected = ncp.decode(fresh.handle(ch.sent[1]), ncp.DEFAULT_BOUND)
        self.assertEqual(rejected.message["code"], "ack_mismatch")
        self.assertEqual(starts, [])

    def test_lost_ok_is_unknown_and_unsent_suffix_never_starts(self):
        starts = []

        def execute(req):
            starts.append(req.seq)
            return req.body

        ch = direct(execute)
        ch.lossy = True
        with stream(ch, retries=1) as calls:
            first = calls.queue.submit("tick", 1)
            second = calls.queue.submit("tick", 2)
            ch.drop = 2
            got = calls.advance()
            self.assertEqual((got.ticket, got.executed, got.error.code), (first, ncp.Executed.UNKNOWN, "local.timeout"))
            self.assertEqual(ch.sent[1], ch.sent[2])
            self.assertEqual(ch.replies[1], ch.replies[2])
            self.assertEqual(starts, [1])
            self.assertEqual(calls.queue.unsent, (second,))
            self.assertFalse(calls.queue.cancel(first))
            self.assertIsNone(calls.advance())
            with self.assertRaises(ncp.UsageError):
                calls.queue.submit("tick", 3)

    def test_wrong_owner_result_is_terminal_unknown_even_when_the_error_reply_is_retried(self):
        starts = []

        def invalid(req):
            starts.append(req.seq)
            return True

        ch = direct(invalid)
        ch.lossy = True
        with stream(ch) as calls:
            calls.queue.submit("tick", 1)
            ch.drop = 1
            with self.assertLogs("ncp", level="ERROR"):
                got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.UNKNOWN, "owner_failure"))
            self.assertEqual(ch.replies[1], ch.replies[2])
            self.assertEqual(starts, [1])

    def test_exception_after_start_cannot_become_a_late_decline(self):
        starts = []

        def execute(request):
            starts.append(request.seq)
            raise ncp.Declined("too late")

        ch = direct(execute)
        with stream(ch) as calls:
            calls.queue.submit("tick", 0)
            with self.assertLogs("ncp", level="ERROR"):
                got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.UNKNOWN, "owner_failure"))
            self.assertEqual(ch.owner.handle(ch.sent[-1]), ch.replies[-1])
            self.assertEqual(starts, [1])

    def test_too_large_valid_result_keeps_yes_even_if_channel_cleanup_fails(self):
        ch = direct(lambda req: ncp.Array("u32", [16384], bytes(65536)))
        with stream(ch, bound=65536) as calls:
            ch.close = unittest.mock.Mock(side_effect=OSError("close failed"))
            calls.queue.submit("echo", ncp.Array("u32", [0], b""))
            got = calls.advance()
            self.assertEqual((got.executed, got.error.code), (ncp.Executed.YES, "result_too_large"))
            self.assertIsInstance(calls.cleanup_error, OSError)


def pipe_client():
    with stream(ncp.StreamChannel.from_fds(0, 1), lease=60_000) as calls:
        item = calls.queue.submit("echo", ncp.Array("u32", [3], SPIKES))
        got = calls.advance()
        if got.ticket != item or got.error is not None or got.result.body.data != SPIKES:
            raise RuntimeError("Rust peer did not return the requested spikes")


if __name__ == "__main__":
    if sys.argv[1:] == ["--pipe-owner"]:
        if ncp.serve_stdio(ncp.Owner(CONTRACT, CheckedOwner(echo, max_lease_ms=60_000))) != "closed":
            raise RuntimeError("incomplete session")
    elif sys.argv[1:] == ["--pipe-client"]:
        pipe_client()
    else:
        unittest.main()
