"""Python host for protocol 6 of the NEST step-timing campaign (see ../PROTOCOL-6.md),
on revision 7 / December 2026 SDKs.

Exact rev-7 port of ncp2_host.py: drives ncp2_owner6.py, records NCP_CALL_TIMES, and prints the
exact same JSON summary line.
"""

from __future__ import annotations

import sys
from pathlib import Path

import ncp
from common import T_BIO_MS, emit, load1, now, save_times, spec_from, tick

HERE = Path(__file__).resolve().parent
CONTRACT = ncp.Contract.load(HERE / "ncp2_contract.json")


def main() -> None:
    payload, spec = sys.argv[1], spec_from(sys.argv[2:])
    channel = ncp.spawn([sys.executable, "-s", str(HERE / "ncp2_owner6.py")], cwd=str(HERE))
    client = ncp.Client(channel, CONTRACT, timeout=300)
    client.open()
    client.call("prepare", {**spec, "payload": payload})
    steps = round(T_BIO_MS / spec["delta_ms"])
    load = load1()
    spikes = 0
    calls: list[int] = []
    t0 = now()
    for _ in range(steps):
        start = tick()
        body = client.call("step", {"stimulus": 0}).body
        calls.append(tick() - start)
        spikes += body["count"] if payload == "count" else body["senders"].shape[0]
    t1 = now()
    save_times("NCP_CALL_TIMES", calls)
    finished = client.call("finish", {}).body
    client.close()
    channel.close()
    code = channel.process.wait(timeout=120)
    emit(
        {
            "arm": f"ncp2-py-{payload}",
            **spec,
            "wall_s": t1 - t0,
            "spikes": spikes,
            "recorded": finished["recorded"],
            "exchanges": steps,
            "load1": load,
            "child_exit": code,
        }
    )


if __name__ == "__main__":
    main()
