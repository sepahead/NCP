"""Read the two A1 application fixtures with the NCP SDK alone, without either simulator."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import zipfile
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "python"), str(HERE)]
import ncp
from check import CONTRACTS, PYTHON, RUST, check_open, controls, digest, require

ARCHIVE = "1b5c2983beaf430086acd765632dc1fffdfcf13c4ba0059762fec2733ac4328d"
MIX = "4b22032507229d1e2f43e62baadbc4ae01a7990b27647cb8dbe61770457530cb"
BODY = "46df238708ce175babc3f4f58015a60d614675971027721ff92209703ddb5435"


def same(a, b, reason):
    # Preserve Boolean vs integer and integer vs real, including inside nested messages.
    require(
        json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False),
        reason,
    )


def load(path, role, run, build, loss, sessions):
    report = ncp.verify_transcript(path)
    require(
        report.ok and report.chain_ok and report.closed and len(report.sessions) == 1, "unverified recording"
    )
    rec = ncp.transcript.read(path).records
    steps = 2 if loss else 8
    ops = ["open"]
    if role.startswith("m"):
        ops.extend(["mix"] * steps)
        opening = ("lab.reducer", MIX, PYTHON)
    else:
        ops.extend(["prepare", *(["step"] * steps)])
        if not loss:
            ops.append("finish")
        opening = (
            ("engram.nest", CONTRACTS[build][1], PYTHON)
            if role.startswith("k")
            else ("crebain.body", BODY, RUST)
        )
    if not (loss and role == "w1"):
        ops.append("close")
    require(len(rec) == 2 * len(ops), "unexpected exchange count")
    calls = []
    for op, sent, received in zip(ops, rec[::2], rec[1::2], strict=True):
        require(
            (sent.kind, received.kind) == (ncp.transcript.SENT, ncp.transcript.RECEIVED), "wrong direction"
        )
        q, r = (ncp.decode(x.frame, ncp.DEFAULT_BOUND) for x in (sent, received))
        require(
            (q.message["op"], q.identity, "ok") == (op, r.message["request"], r.message["outcome"]),
            "wrong exchange",
        )
        if op == "open":
            check_open(role, q.message["body"], r.message["body"], opening, run)
            session = q.message["session"]
            require(session not in sessions, "reused opening")
            sessions.add(session)
        elif op != "close":
            calls.append((q.message["body"], r.message["body"], r.identity))
    return calls, len(ops)


def trace(calls, kernels, worlds, build, loss):
    """Recompute the complete application loop in a different order from the host."""
    count = 2 if loss else 8
    for k in range(kernels):
        source = calls[f"k{k}"]
        prep = source[0][1]
        require(prep["native_version"] == build and prep["min_delay_us"] == 1000, "wrong neural runtime")
        require(prep["plan"]["seed"] == k + 1 and prep["plan"]["steps"] == 8, "wrong plan")
        if not loss:
            end = source[-1][1]
            same(
                [end[key] for key in ("steps", "executed_end_us", "completed_end_us", "unread_tail_us")],
                [8, 160000, 159000, 1000],
                "lost terminal window",
            )
    for tick in range(1, count + 1):
        states = [calls[f"w{i}"][tick - 1][1]["observation"] for i in range(worlds)]
        velocity = sum(state["velocity_mps"][0] for state in states)
        feedback = 1000.0 + min(100.0, abs(velocity))
        rows = []
        sums = [0, 0]
        for k in reversed(range(kernels)):
            name = f"k{k}"
            q, r, identity = calls[name][tick]
            t = 20000 * tick
            same(
                q,
                {
                    "expected_start_us": t - 20000,
                    "duration_us": 20000,
                    "currents": [
                        {"name": "drive", "amplitude_pA": feedback},
                        {"name": "brake", "amplitude_pA": 500.0},
                    ],
                },
                "wrong world feedback",
            )
            same(
                [
                    r[key]
                    for key in (
                        "executed_start_us",
                        "executed_end_us",
                        "completed_start_us",
                        "completed_end_us",
                        "status",
                    )
                ],
                [t - 20000, t, max(0, t - 21000), t - 1000, "complete"],
                "wrong neural window",
            )
            drive, brake = r["readings"]
            for i, (reading, pop, size, axis) in enumerate(
                ((drive, "drive", 4 + k, "alpha.x"), (brake, "brake", 2, "alpha.y"))
            ):
                value = reading["count"]
                require(
                    type(value) is int and value >= 0 and (reading["name"], reading["size"]) == (pop, size),
                    "wrong port",
                )
                rows.append(
                    {
                        "owner": name,
                        "population": pop,
                        "part": axis,
                        "count": value,
                        "response": identity,
                        "completed_end_us": t - 1000,
                    }
                )
                sums[i] += len(rows) * value
        for i, state in enumerate(states):
            mix, proposal, identity = calls[f"m{i}"][tick - 1]
            v = state["velocity_mps"]
            previous = state["state_digest"]
            same(
                mix,
                {"tick": tick, "state": previous, "velocity_mps": v, "rows": rows},
                "mismatched contribution",
            )
            expected = [
                min(5.0, max(-5.0, total / 100 - speed)) + 0.0
                for total, speed in zip(sums, v[:2], strict=True)
            ] + [0.0]
            same(
                proposal, {"tick": tick, "state": previous, "acceleration_mps2": expected}, "wrong reduction"
            )
            command, reply, _ = calls[f"w{i}"][tick]
            same(
                command,
                {
                    "tick_index": tick,
                    "source_state_digest": previous,
                    "actuator_intent_acceleration_mps2": expected,
                    "proposals": [{"response": identity, "drone_ids": ["alpha"]}],
                },
                "wrong state or proposal",
            )
            frame = reply["frame"]
            same(
                [
                    frame["authority"],
                    frame["prior_state_digest"],
                    frame["actuator_intent_acceleration_mps2"],
                    reply["observation"]["tick_index"],
                ],
                ["simulator-only", previous, expected, tick],
                "wrong body reply",
            )
    return {key: [reply for _, reply, _ in messages] for key, messages in calls.items()}


def check_recordings():
    require(
        digest(HERE / "README.md") == "7b46ef1cb37a40442c8e2a633212ff0e1fbda2cbafe7a54ab5448657e77e3c84",
        "changed plan",
    )
    require(
        digest(HERE / "check.py") == "e684c246023d728f38ad0f6f23667886b95bf5330af84d0f2923a740fa24950a",
        "changed live runner",
    )
    archive = HERE / "recordings.zip"
    require(digest(archive) == ARCHIVE, "changed recording archive")
    runs, sessions = set(), set()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        require(len(names) == len(z.namelist()) == 94, "changed archive roster")
        for build in CONTRACTS:
            total = 0
            for k, w in product((1, 2), repeat=2):
                roles = [f"k{i}" for i in range(k)] + [f"{p}{i}" for p in "mw" for i in range(w)]
                for mode in ("serial", "scheduled", "loss") if w == 2 else ("serial", "scheduled"):
                    prefix = f"{build}/{k}x{w}-{mode}/"
                    (run,) = {p.removeprefix(prefix).rsplit("-", 1)[0] for p in names if p.startswith(prefix)}
                    require(re.fullmatch(r"[a-f0-9-]{36}", run) and run not in runs, "wrong run")
                    runs.add(run)
                    calls = {}
                    loss = mode == "loss"
                    for role in roles:
                        filename = f"{prefix}{run}-{role}.ncpt"
                        names.remove(filename)
                        path = Path(tmp) / f"{run}-{role}.ncpt"
                        require(z.getinfo(filename).file_size <= 65536, "oversized recording")
                        path.write_bytes(z.read(filename))
                        calls[role], n = load(path, role, run, build, loss, sessions)
                        total += n
                    current = trace(calls, k, w, build, loss)
                    if mode == "serial":
                        ref = current
                    elif mode == "scheduled":
                        same(current, ref, "different replies")
                    else:
                        for role, values in current.items():
                            same(values, ref[role][: len(values)], "loss changed a recorded reply")
            require(total == 457, "incomplete build")
            print(
                f"NEST {build}: 457 recorded exchanges, four serial/scheduled pairs and two loss prefixes agree"
            )
        require(not names and len(runs) == 20 and len(sessions) == 94, "wrong study size")


if __name__ == "__main__":
    controls()
    check_recordings()
    print("A1 recordings passed. This cannot prove what the host observed after recording.")
