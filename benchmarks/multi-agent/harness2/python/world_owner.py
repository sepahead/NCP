"""The Python world owner of part R of multi-agent protocol 2 (../../PROTOCOL-2.md), revision 7 SDKs.

Usage: world_owner.py MODE PATH N
"""

from __future__ import annotations

import hashlib
import json
import signal
import sys
import threading
from typing import Any

import ncp

WORLD = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"world","version":"1","operations":{"act":{}},"streams":{}}'
)
DEADLINE_S = 60.0


def compact(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


def main() -> None:
    mode, path, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    members = [f"agent-{i:03}" for i in range(n)]
    lock = threading.Lock()
    state = bytes(32)
    arrivals: dict[int, list[str]] = {}
    rounds_object: ncp.Rounds | None = None

    if mode == "rounds":

        def step(number: int, inputs: list[tuple[str, Any]]) -> dict[str, dict[str, Any]]:
            nonlocal state
            state = hashlib.sha256(state + compact([[agent, body["action"]] for agent, body in inputs])).digest()
            text = state.hex()
            return {agent: {"state": text} for agent, _ in inputs}

        rounds_object = ncp.Rounds(WORLD, "act", members, step, deadline=DEADLINE_S)

        def make_owner() -> ncp.Owner:
            owner = rounds_object.owner()
            inner = owner.handler

            class Recording:
                def open(self, info: ncp.OpenInfo) -> dict[str, Any]:
                    return inner.open(info)

                def validate(self, request: ncp.Request) -> None:
                    inner.validate(request)
                    member = request.body["ncp.round"]
                    with lock:
                        arrivals.setdefault(member["round"], []).append(member["agent"])

                def execute(self, request: ncp.Request) -> Any:
                    return inner.execute(request)

                def close(self, reason: str) -> None:
                    inner.close(reason)

            owner.handler = Recording()
            return owner

    elif mode == "arrival":

        class Shared:
            def validate(self, request: ncp.Request) -> None:
                body = request.body
                if type(body) is not dict or body.keys() != {"agent", "round", "action"}:
                    raise ncp.Declined("agent, round, and action")

            def execute(self, request: ncp.Request) -> Any:
                nonlocal state
                body = request.body
                with lock:
                    state = hashlib.sha256(state + compact([body["agent"], body["action"]])).digest()
                    return {"state": state.hex()}

        def make_owner() -> ncp.Owner:
            return ncp.Owner(WORLD, Shared())

    else:
        raise SystemExit(f"unknown mode {mode}")

    limits = ncp.Limits(max_sessions=max(256, n) + 16)
    server = ncp.UnixServer(make_owner, path, limits=limits).start()
    finished = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: finished.set())
    print(f"ready {path}", flush=True)
    finished.wait()
    server.stop()
    with lock:
        report: dict[str, Any] = {"mode": mode, "n": n, "final_state": state.hex()}
        if rounds_object is not None:
            orders = [arrivals[k] for k in sorted(arrivals)]
            report.update(
                {
                    "rounds_closed": rounds_object.closed,
                    "excluded": sorted(rounds_object.excluded),
                    "rounds_out_of_member_order": sum(order != members for order in orders),
                    "rounds_recorded": len(orders),
                }
            )
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
