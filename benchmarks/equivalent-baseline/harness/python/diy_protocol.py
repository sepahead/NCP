"""Layered DIY equivalent-semantics baseline in Python (pipe and ZeroMQ IPC).

Implements four incremental layers on the exact benchmark spike workload so the
cost of each semantic guarantee is measured separately against NCP 2:
  l0: raw binary request/reply (no integrity, no idempotency, no transcript)
  l1: + SHA-256 digest at both ends
  l2: + opening nonce, session ID, seq, ack of previous response digest,
        single-slot idempotency cache, ok/declined/rejected/ended outcomes,
        and client YES/NO/UNKNOWN verdict state machine
  l3: + hash-chained transcript written to disk and verified offline

Usage:
  diy_protocol.py self-test
  diy_protocol.py sloc
  diy_protocol.py server pipe|zmq l0|l1|l2|l3
  diy_protocol.py client pipe|zmq l0|l1|l2|l3 CALLS WARMUP SPIKES
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "benchmarks" / "comparison" / "harness" / "python"))
from common import measure, report, spikes_bytes  # noqa: E402

try:
    import zmq
except ImportError:  # pragma: no cover - optional for pipe-only invocation
    zmq = None

# ── BEGIN SLOC: L0 ───────────────────────────────────────────────────────────
def read_exact(fd: int, size: int) -> bytes:
    parts, remaining = [], size
    while remaining:
        chunk = os.read(fd, min(remaining, 1 << 20))
        if not chunk:
            raise EOFError
        parts.append(chunk)
        remaining -= len(chunk)
    return b"".join(parts)


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def pipe_send(fd: int, payload: bytes) -> None:
    write_all(fd, struct.pack(">I", len(payload)) + payload)


def pipe_recv(fd: int) -> bytes:
    return read_exact(fd, struct.unpack(">I", read_exact(fd, 4))[0])
# ── END SLOC: L0 ─────────────────────────────────────────────────────────────

# ── BEGIN SLOC: L1 ───────────────────────────────────────────────────────────
def seal_sha256(payload: bytes) -> bytes:
    return payload + hashlib.sha256(payload).digest()


def unseal_sha256(frame: bytes) -> tuple[bytes, bytes]:
    if len(frame) < 32:
        raise ValueError("truncated frame")
    body, digest = frame[:-32], frame[-32:]
    if hashlib.sha256(body).digest() != digest:
        raise ValueError("sha256 mismatch")
    return body, digest
# ── END SLOC: L1 ─────────────────────────────────────────────────────────────

# ── BEGIN SLOC: L2 ───────────────────────────────────────────────────────────
def pack_msg(header: dict, binary: bytes = b"") -> tuple[bytes, bytes]:
    raw_hdr = json.dumps(header, separators=(",", ":")).encode("utf-8")
    body = struct.pack(">I", len(raw_hdr)) + raw_hdr + binary
    digest = hashlib.sha256(body).digest()
    return body + digest, digest


def unpack_msg(frame: bytes) -> tuple[dict, bytes, bytes]:
    body, digest = unseal_sha256(frame)
    if len(body) < 4:
        raise ValueError("missing header length")
    hlen = struct.unpack_from(">I", body, 0)[0]
    if 4 + hlen > len(body):
        raise ValueError("truncated header")
    header = json.loads(body[4 : 4 + hlen])
    return header, body[4 + hlen :], digest


class DiyOwner:
    """Minimal opening-scoped at-most-once owner with single-slot idempotency."""

    def __init__(self, execute_fn) -> None:
        self._exec = execute_fn
        self.session: str | None = None
        self.high: int = -1
        self.kept_req_id: bytes | None = None
        self.kept_resp: bytes | None = None
        self.kept_resp_id: bytes | None = None
        self.ended: bool = False

    def _reply(self, req: dict, req_id: bytes, outcome: str, code: str | None, body: dict, binary: bytes = b""):
        hdr = {
            "session": req.get("session"),
            "seq": req.get("seq"),
            "request": req_id.hex(),
            "outcome": outcome,
            "code": code,
            "body": body,
        }
        return pack_msg(hdr, binary)

    def handle(self, frame: bytes) -> bytes:
        req, _, req_id = unpack_msg(frame)
        seq = req.get("seq")
        op = req.get("op")
        sess = req.get("session")
        if self.session is None:
            if seq == 0 and op == "open" and req.get("ack") is None:
                nonce = secrets.token_hex(16)
                resp, resp_id = self._reply(req, req_id, "ok", None, {"nonce": nonce})
                self.session, self.high = sess, 0
                self.kept_req_id, self.kept_resp, self.kept_resp_id = req_id, resp, resp_id
                return resp
            code = "session_expired" if isinstance(seq, int) and seq > 0 else "not_open"
            outcome = "ended" if code == "session_expired" else "rejected"
            return self._reply(req, req_id, outcome, code, {})[0]
        if sess != self.session:
            return self._reply(req, req_id, "rejected", "wrong_session", {})[0]
        if seq == self.high:
            if req_id == self.kept_req_id:
                return self.kept_resp  # exact retransmission: zero re-execution
            return self._reply(req, req_id, "rejected", "seq_conflict", {})[0]
        if not isinstance(seq, int) or seq < self.high:
            return self._reply(req, req_id, "rejected", "seq_stale", {})[0]
        if seq > self.high + 1:
            return self._reply(req, req_id, "rejected", "seq_gap", {})[0]
        if self.ended:
            return self._reply(req, req_id, "rejected", "session_ended", {})[0]
        if req.get("ack") != self.kept_resp_id.hex():
            return self._reply(req, req_id, "rejected", "ack_mismatch", {})[0]
        if op == "close":
            resp, resp_id = self._reply(req, req_id, "ok", None, {})
            self.ended = True
        elif op == "spikes":
            try:
                body, binary = self._exec(req.get("body", {}))
                resp, resp_id = self._reply(req, req_id, "ok", None, body, binary)
            except ValueError as err:
                resp, resp_id = self._reply(req, req_id, "declined", "body_invalid", {"detail": str(err)})
            except Exception:
                resp, resp_id = self._reply(req, req_id, "ended", "owner_failure", {})
                self.ended = True
        else:
            resp, resp_id = self._reply(req, req_id, "declined", "unknown_op", {})
        self.high = seq
        self.kept_req_id, self.kept_resp, self.kept_resp_id = req_id, resp, resp_id
        return resp


class DiyClient:
    """Minimal client implementing YES / NO / UNKNOWN verdict semantics."""

    def __init__(self, send_recv, transcript: "DiyTranscript | None" = None) -> None:
        self._sr = send_recv
        self._transcript = transcript
        self.session = secrets.token_hex(16)
        self.seq = 0
        self.ack: str | None = None
        self.opened = False
        self.ended = False

    def exchange(self, op: str, body: dict) -> tuple[str, dict, bytes]:
        if self.ended:
            raise RuntimeError("session ended")
        req_seq = 0 if op == "open" else self.seq + 1
        req_hdr = {"session": self.session, "seq": req_seq, "op": op, "ack": self.ack, "body": body}
        frame, req_id = pack_msg(req_hdr)
        if self._transcript is not None:
            self._transcript.record("req", frame)
        try:
            raw_resp = self._sr(frame)
        except Exception:
            self.ended = True
            return "UNKNOWN", {}, b""
        if self._transcript is not None:
            self._transcript.record("resp", raw_resp)
        resp, binary, resp_id = unpack_msg(raw_resp)
        if resp.get("session") != self.session or resp.get("seq") != req_seq or resp.get("request") != req_id.hex():
            self.ended = True
            return "UNKNOWN", {}, b""
        outcome = resp.get("outcome")
        if outcome == "ok":
            self.seq = req_seq
            self.ack = resp_id.hex()
            if op == "open":
                self.opened = True
            if op == "close":
                self.ended = True
            return "YES", resp["body"], binary
        if outcome == "declined":
            self.seq = req_seq
            self.ack = resp_id.hex()
            return "NO", resp["body"], b""
        if outcome == "rejected":
            if op != "open":
                self.ended = True
                return "UNKNOWN", resp["body"], b""
            return "NO", resp["body"], b""
        self.ended = True
        code = resp.get("code")
        if code == "result_too_large":
            return "YES", resp["body"], b""
        if code == "shutdown":
            return "NO", resp["body"], b""
        return "UNKNOWN", resp["body"], b""
# ── END SLOC: L2 ─────────────────────────────────────────────────────────────

# ── BEGIN SLOC: L3 ───────────────────────────────────────────────────────────
class DiyTranscript:
    """Append-only binary frame transcript with offline hash-chain verification."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fp = open(path, "wb", buffering=65536)

    def record(self, kind: str, frame: bytes) -> None:
        tag = b"Q" if kind == "req" else b"R"
        self._fp.write(struct.pack(">cI", tag, len(frame)))
        self._fp.write(frame)

    def close(self) -> None:
        self._fp.flush()
        self._fp.close()


def verify_diy_transcript(path: Path) -> tuple[bool, int]:
    """Verify SHA-256 integrity, seq order, request binding, and ack hash-chain."""
    data = path.read_bytes()
    pos = 0
    expected_seq = 0
    last_resp_id: str | None = None
    last_req_id: str | None = None
    last_op: str | None = None
    exchanges = 0
    ended = False
    while pos < len(data):
        if pos + 5 > len(data):
            return False, exchanges
        tag, length = struct.unpack_from(">cI", data, pos)
        pos += 5
        if pos + length > len(data):
            return False, exchanges
        frame = data[pos : pos + length]
        pos += length
        try:
            hdr, _, digest = unpack_msg(frame)
        except ValueError:
            return False, exchanges
        if tag == b"Q":
            if ended or last_req_id is not None or hdr.get("seq") != expected_seq or hdr.get("ack") != last_resp_id:
                return False, exchanges
            last_req_id = digest.hex()
            last_op = hdr.get("op")
        elif tag == b"R":
            if last_req_id is None or hdr.get("request") != last_req_id or hdr.get("seq") != expected_seq:
                return False, exchanges
            if hdr.get("outcome") not in ("ok", "declined", "ended"):
                return False, exchanges
            last_resp_id = digest.hex()
            if hdr.get("outcome") == "ended" or (last_op == "close" and hdr.get("outcome") == "ok"):
                ended = True
            expected_seq += 1
            last_req_id = None
            last_op = None
            exchanges += 1
        else:
            return False, exchanges
    return last_req_id is None and exchanges > 0, exchanges
# ── END SLOC: L3 ─────────────────────────────────────────────────────────────


def count_sloc() -> dict[str, int]:
    """Count exact non-blank, non-comment SLOC per incremental DIY layer."""
    lines = Path(__file__).read_text(encoding="utf-8").splitlines()
    layers: dict[str, int] = {}
    current: str | None = None
    for line in lines:
        s = line.strip()
        if s.startswith("# ── BEGIN SLOC: "):
            current = s.split(": ", 1)[1].split()[0]
            layers[current] = 0
            continue
        if s.startswith("# ── END SLOC: "):
            current = None
            continue
        if current and s and not s.startswith("#"):
            layers[current] += 1
    cumulative = {}
    total = 0
    for key in ("L0", "L1", "L2", "L3"):
        total += layers[key]
        cumulative[key] = total
    return {"per_layer": layers, "cumulative": cumulative}


def make_spike_executor():
    cache: dict[int, bytes] = {}

    def execute(body: dict) -> tuple[dict, bytes]:
        n = body.get("n")
        if type(n) is not int or n < 0 or n > 1 << 22:
            raise ValueError("invalid n")
        if n == 0:
            return {"count": 13}, b""
        if n not in cache:
            cache[n] = spikes_bytes(n)
        return {"n": n}, cache[n]

    return execute


def self_test() -> None:
    calls = 0

    def exec_fn(body: dict):
        nonlocal calls
        calls += 1
        return {"n": body["n"], "calls": calls}, b""

    owner = DiyOwner(exec_fn)
    with tempfile.TemporaryDirectory() as tmp:
        tpath = Path(tmp) / "t.bin"
        tr = DiyTranscript(tpath)
        client = DiyClient(owner.handle, transcript=tr)
        verdict, body, _ = client.exchange("open", {})
        assert verdict == "YES" and "nonce" in body
        # Retransmission of exact seq=1 frame must NOT execute twice
        req1, _ = pack_msg({"session": client.session, "seq": 1, "op": "spikes", "ack": client.ack, "body": {"n": 0}})
        r1a = owner.handle(req1)
        r1b = owner.handle(req1)
        assert r1a == r1b and calls == 1, f"retransmission failed: calls={calls}"
        # Bad ack rejected without advancing state
        bad_ack, _ = pack_msg({"session": client.session, "seq": 2, "op": "spikes", "ack": "00" * 32, "body": {"n": 0}})
        bad_hdr, _, _ = unpack_msg(owner.handle(bad_ack))
        assert bad_hdr["outcome"] == "rejected" and bad_hdr["code"] == "ack_mismatch"
        # Clean new session with full transcript verification & tamper detection
        owner2 = DiyOwner(make_spike_executor())
        c2 = DiyClient(owner2.handle, transcript=tr)
        assert c2.exchange("open", {})[0] == "YES"
        assert c2.exchange("spikes", {"step": 0, "n": 127})[0] == "YES"
        assert c2.exchange("close", {})[0] == "YES"
        tr.close()
        # Separate clean transcript for verify + tamper test
        tpath2 = Path(tmp) / "t2.bin"
        tr2 = DiyTranscript(tpath2)
        owner3 = DiyOwner(make_spike_executor())
        c3 = DiyClient(owner3.handle, transcript=tr2)
        assert c3.exchange("open", {})[0] == "YES"
        assert c3.exchange("spikes", {"step": 0, "n": 127})[0] == "YES"
        assert c3.exchange("close", {})[0] == "YES"
        tr2.close()
        ok, count = verify_diy_transcript(tpath2)
        assert ok and count == 3, f"verify failed: {(ok, count)}"
        # Flip 1 byte in transcript -> MUST fail verification
        raw = bytearray(tpath2.read_bytes())
        raw[-10] ^= 0x01
        tpath2.write_bytes(bytes(raw))
        ok2, _ = verify_diy_transcript(tpath2)
        assert not ok2, "tampered transcript passed verification"
    print("diy_protocol self-test ok", json.dumps(count_sloc()))


def run_server(transport: str, layer: str) -> None:
    cache: dict[int, bytes] = {}

    def raw_respond(data: bytes) -> bytes:
        if layer == "l1":
            data, _ = unseal_sha256(data)
        n = struct.unpack_from("<QQ", data)[1]
        if n not in cache:
            cache[n] = spikes_bytes(n)
        out = data[:16] + cache[n]
        return seal_sha256(out) if layer == "l1" else out

    owner = DiyOwner(make_spike_executor()) if layer in ("l2", "l3") else None

    if transport == "pipe":
        rfd, wfd = sys.stdin.fileno(), sys.stdout.fileno()
        while True:
            try:
                frame = pipe_recv(rfd)
            except EOFError:
                return
            resp = owner.handle(frame) if owner is not None else raw_respond(frame)
            pipe_send(wfd, resp)
    else:
        context = zmq.Context()
        sock = context.socket(zmq.REP)
        endpoint = f"ipc://{tempfile.mkdtemp(prefix='diy', dir='/tmp')}/s"
        sock.bind(endpoint)
        print(f"ready {endpoint}", flush=True)
        while True:
            frame = sock.recv()
            resp = owner.handle(frame) if owner is not None else raw_respond(frame)
            sock.send(resp, copy=len(resp) < 65536)


def run_client(transport: str, layer: str, calls: int, warmup: int, spikes: int) -> None:
    argv = [sys.executable, "-s", os.path.abspath(__file__), "server", transport, layer]
    tdir = tempfile.TemporaryDirectory(prefix="diy-tr-") if layer == "l3" else None
    tpath = Path(tdir.name) / "transcript.bin" if tdir is not None else None
    transcript = DiyTranscript(tpath) if tpath is not None else None
    verify_ms: float | None = None
    try:
        if transport == "pipe":
            proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            wfd, rfd = proc.stdin.fileno(), proc.stdout.fileno()

            def sr(payload: bytes) -> bytes:
                pipe_send(wfd, payload)
                return pipe_recv(rfd)

            def cleanup() -> None:
                proc.stdin.close()
                proc.wait(timeout=30)
                proc.stdout.close()
        else:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONUNBUFFERED="1"))
            ready = proc.stdout.readline().split(maxsplit=1)
            if len(ready) != 2 or ready[0] != "ready":
                proc.kill()
                raise SystemExit(f"server did not start: {ready!r}")
            ctx = zmq.Context()
            sock = ctx.socket(zmq.REQ)
            sock.connect(ready[1].strip())

            def sr(payload: bytes) -> bytes:
                sock.send(payload)
                return sock.recv()

            def cleanup() -> None:
                sock.close(linger=0)
                ctx.term()
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()

        try:
            if layer in ("l0", "l1"):
                def call_raw(index: int) -> None:
                    req = struct.pack("<QQ", index, spikes)
                    resp = sr(seal_sha256(req) if layer == "l1" else req)
                    body = unseal_sha256(resp)[0] if layer == "l1" else resp
                    if len(body) != 16 + 12 * spikes or body[:16] != req:
                        raise SystemExit("wrong response")

                times = measure(call_raw, calls, warmup)
            else:
                client = DiyClient(sr, transcript=transcript)
                v, _, _ = client.exchange("open", {})
                if v != "YES":
                    raise SystemExit("open failed")

                def call_diy(index: int) -> None:
                    verdict, body, binary = client.exchange("spikes", {"step": index, "n": spikes})
                    if verdict != "YES":
                        raise SystemExit(f"call failed: {verdict}")
                    if spikes:
                        if len(binary) != 12 * spikes:
                            raise SystemExit("wrong spike length")
                    elif body != {"count": 13}:
                        raise SystemExit("wrong empty body")

                times = measure(call_diy, calls, warmup)
                v, _, _ = client.exchange("close", {})
                if v != "YES":
                    raise SystemExit("close failed")
        finally:
            cleanup()
            if transcript is not None:
                transcript.close()
                t0 = time.perf_counter()
                ok, count = verify_diy_transcript(tpath)
                verify_ms = (time.perf_counter() - t0) * 1000.0
                if not ok or count != calls + warmup + 2:
                    raise SystemExit(f"transcript verify failed: ok={ok} count={count}")
    finally:
        if tdir is not None:
            tdir.cleanup()

    extra = {"verify_ms": round(verify_ms, 3)} if verify_ms is not None else {}
    report(times, warmup=warmup, spikes=spikes, transport=transport, layer=layer, **extra)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "self-test":
        self_test()
    elif cmd == "sloc":
        print(json.dumps(count_sloc(), indent=2))
    elif cmd == "server":
        run_server(sys.argv[2], sys.argv[3])
    elif cmd == "client":
        run_client(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]))
    else:
        raise SystemExit(f"unknown command: {cmd}")
