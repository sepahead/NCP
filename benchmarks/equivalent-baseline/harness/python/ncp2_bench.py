"""NCP 2 Python pipe benchmark client with optional transcript recording & verification.

Usage:
  ncp2_bench.py [--transcript] CALLS WARMUP SPIKES -- OWNER COMMAND...
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "benchmarks" / "comparison" / "harness" / "python")]

import ncp  # noqa: E402
from common import measure, report  # noqa: E402

CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"spikes":{}},"streams":{}}'
)


def main() -> None:
    args = sys.argv[1:]
    with_transcript = "--transcript" in args[:2]
    if with_transcript:
        args.remove("--transcript")
    calls, warmup, spikes = int(args[0]), int(args[1]), int(args[2])
    sep = args.index("--")
    owner_cmd = args[sep + 1 :]

    tdir = tempfile.TemporaryDirectory(prefix="ncp2-tr-") if with_transcript else None
    tpath = Path(tdir.name) / "session.ncp" if tdir is not None else None
    verify_ms: float | None = None
    try:
        bound = max(ncp.DEFAULT_BOUND, 1 << (spikes * 12 + 65536 - 1).bit_length())
        tap = ncp.Tap(tpath, buffered=True) if tpath is not None else None
        channel = ncp.spawn(owner_cmd, tap=tap)
        try:
            client = ncp.Client(channel, CONTRACT, bound=min(bound, ncp.MAX_BOUND))
            client.open()

            def call(index: int) -> None:
                body = client.call("spikes", {"step": index, "n": spikes}).body
                if spikes:
                    if len(body["senders"].data) != spikes * 4 or len(body["times"].data) != spikes * 8:
                        raise SystemExit("wrong response")
                elif body != {"count": 13}:
                    raise SystemExit("wrong response")

            times = measure(call, calls, warmup)
            client.close()
        finally:
            channel.close()
            if tap is not None:
                tap.close()
            if channel.process.wait(timeout=30) != 0:
                raise SystemExit("owner failed")
        if tpath is not None:
            t0 = time.perf_counter()
            report_tr = ncp.verify_transcript(tpath)
            verify_ms = (time.perf_counter() - t0) * 1000.0
            if not report_tr.ok or len(report_tr.sessions) != 1 or not next(iter(report_tr.sessions.values())).complete:
                raise SystemExit(f"ncp2 transcript verify failed: {report_tr}")
    finally:
        if tdir is not None:
            tdir.cleanup()

    extra = {"verify_ms": round(verify_ms, 3)} if verify_ms is not None else {}
    report(times, warmup=warmup, spikes=spikes, transcript=with_transcript, **extra)


if __name__ == "__main__":
    main()
