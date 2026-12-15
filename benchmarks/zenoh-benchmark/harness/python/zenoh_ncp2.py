"""NCP 2 Python Zenoh binding benchmark server and client.

Usage:
  zenoh_ncp2.py server SERVICE LISTEN_ENDPOINT
  zenoh_ncp2.py client CALLS WARMUP SPIKES SERVICE CONNECT_ENDPOINT
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [
    str(ROOT / "bindings" / "zenoh" / "python"),
    str(ROOT / "python"),
    str(ROOT / "python" / "tests"),
    str(ROOT / "benchmarks" / "comparison" / "harness" / "python"),
]

import ncp  # noqa: E402
import ncp_zenoh  # noqa: E402
import zenoh  # noqa: E402
from common import measure, report  # noqa: E402
from echo_owner import CONTRACT, Echo  # noqa: E402


class Quiet:
    def event(self, event) -> None:
        pass


def peer_config(**endpoints: str) -> zenoh.Config:
    cfg = zenoh.Config()
    cfg.insert_json5("mode", '"peer"')
    cfg.insert_json5("scouting/multicast/enabled", "false")
    for kind, ep in endpoints.items():
        cfg.insert_json5(f"{kind}/endpoints", f'["{ep}"]')
    return cfg


def wait_for_peer(session: zenoh.Session) -> None:
    deadline = time.monotonic() + 10.0
    while not session.info.peers_zid():
        if time.monotonic() > deadline:
            raise SystemExit("timed out waiting for Zenoh peer")
        time.sleep(0.01)


def run_server(service: str, listen: str) -> None:
    logging.disable(logging.CRITICAL)
    session = zenoh.open(peer_config(listen=listen))
    echo = Echo()

    def make_owner() -> ncp.Owner:
        return ncp.Owner(CONTRACT, echo, max_bound=ncp.MAX_BOUND, observer=Quiet())

    server = ncp_zenoh.Server(session, service, make_owner).start()
    print(f"ready {listen}", flush=True)
    try:
        sys.stdin.read()
    finally:
        server.stop(grace=0.0)
        session.close()


def run_client(calls: int, warmup: int, spikes: int, service: str, connect: str) -> None:
    session = zenoh.open(peer_config(connect=connect))
    try:
        wait_for_peer(session)
        channel = ncp_zenoh.ZenohChannel(session, service, timeout=10.0)
        bound = max(ncp.DEFAULT_BOUND, 1 << (spikes * 12 + 65536 - 1).bit_length())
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
        channel.close()
    finally:
        session.close()
    report(times, warmup=warmup, spikes=spikes, integrity="SHA-256 at both ends")


if __name__ == "__main__":
    if sys.argv[1] == "server":
        run_server(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "client":
        run_client(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6])
    else:
        raise SystemExit(f"unknown command: {sys.argv[1]}")
