"""G1: drive two cells with and without a NEST electrical synapse. No device or external service."""

from __future__ import annotations

import argparse
import os
import platform
import re
import signal
import subprocess
import sys
import threading
import traceback
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
# Load the owner driver before checks adds step-replay (which also has a run.py).
OWNER = HERE.parent / "rust-owner"
sys.path.insert(0, str(OWNER))
import run as paired
import checks
from worker import (
    CONTRACT,
    TICKS,
    PythonOwner,
    Setup,
    direct,
    exact,
    extension,
    ncp,
    np,
    require,
)

require(Path(paired.__file__).resolve() == OWNER / "run.py", "wrong owner driver")
require(Path(checks.__file__).resolve() == OWNER / "checks.py", "wrong transcript reader")
SDK = "52716db0f7448b1caf7ddc1bb9ddd788d34f69a0"
PLAN = "f84cb8f7d9eab8808b584480124cace8e1e30ada82bcc5914bffc58257f003a2"
DIRECT = ("disconnected", "whole", "stepped")
OWNERS = ("python", "rust")
ARMS = DIRECT + OWNERS
BUILDS = {"3.10.0": ("3.11.15", "1.26.4"), "3.11.0": ("3.11.13", "2.4.6")}
MODEL = "hh_psc_alpha_gap"
KERNEL = {
    "resolution": 0.1,
    "use_wfr": True,
    "wfr_comm_interval": 1.0,
    "wfr_interpolation_order": 3,
    "wfr_tol": 0.0001,
    "wfr_max_iterations": 30,
}


def settings(pilot):
    if pilot:
        return [(205, 101, 2)]
    return [(drive, 20261291 + i, n) for i, drive in enumerate((170, 185, 200, 215, 230)) for n in (1, 2)]


def config(build, drive, seed, threads, connected=True):
    require(build in BUILDS and (drive, seed, threads) in settings(False) + settings(True), "wrong setting")
    return {
        "model": MODEL,
        "cells": 2,
        "ticks": TICKS,
        "interval_ms": 1,
        "nest": build,
        "drive_pA": drive,
        "weight": 0.5 if connected else 0.0,
        "kernel": {**KERNEL, "local_num_threads": threads, "rng_seed": seed},
    }


def validate_setup(data, spec):
    threads = spec["kernel"]["local_num_threads"]
    edges = [[1, 2, 0.5], [2, 1, 0.5]] if spec["weight"] else []
    expected = {
        "nest": spec["nest"],
        "model": MODEL,
        "kernel": spec["kernel"],
        "total_num_virtual_procs": threads,
        "threads_model": "openmp",
        "cell_ids": [1, 2],
        "vp": [0, threads - 1],
        "edges": edges,
        "inputs_pA": [float(spec["drive_pA"]), 0.0],
    }
    require(exact(data) == exact(expected), f"incorrect NEST configuration: {data!r}")


class ElectricalPair(Setup):
    """Only the NEST builder changes. Both previously tested owners still make all advances."""

    def __init__(self, nest, spec, log, folder):
        super().__init__(nest, spec, log)
        self.folder = folder

    def build(self):
        n, spec = self.nest, self.spec
        require(threading.current_thread() is threading.main_thread(), "foreign caller")
        n.ResetKernel()
        n.verbosity = n.VerbosityLevel.WARNING
        n.set(**spec["kernel"])
        cells = n.Create(MODEL, 2)
        cells[0].I_e = float(spec["drive_pA"])
        cells[1].I_e = 0.0
        if spec["weight"]:
            n.Connect(
                cells[0],
                cells[1],
                {"rule": "one_to_one", "make_symmetric": True},
                {"synapse_model": "gap_junction", "weight": spec["weight"]},
            )
        recorder = n.Create("spike_recorder", params={"record_to": "memory", "time_in_steps": True})
        meter = n.Create(
            "multimeter",
            params={"record_from": ["V_m"], "interval": 0.1, "record_to": "memory", "time_in_steps": True},
        )
        n.Connect(cells, recorder)
        n.Connect(meter, cells)
        connection = n.GetConnections(synapse_model="gap_junction")
        edges = []
        if len(connection):
            table = connection.get(["source", "target", "weight"])
            edges = sorted(
                [int(a), int(b), float(w)]
                for a, b, w in zip(table["source"], table["target"], table["weight"], strict=True)
            )
        observed = {
            "nest": n.__version__,
            "model": MODEL,
            "threads_model": n.build_info["threads_model"],
            "kernel": {key: getattr(n, key) for key in spec["kernel"]},
            "total_num_virtual_procs": n.total_num_virtual_procs,
            "cell_ids": list(map(int, cells.global_id)),
            "vp": sorted(map(int, cells.vp)),
            "inputs_pA": list(map(float, cells.I_e)),
            "edges": edges,
        }
        paired.save(self.folder / "setup.json", observed)
        validate_setup(observed, spec)
        return recorder, meter


def child(arm, build, drive, seed, threads, dest, library):
    folder = Path(dest)
    # Preserve the one output pipe for NCP. Native solver messages must not enter the frames.
    with (folder / "solver.log").open("xb") as log:
        frames = os.dup(1)
        for fd in (1, 2):
            os.dup2(log.fileno(), fd)
    sys.stdout = sys.stderr
    import nest

    spec = config(build, int(drive), int(seed), int(threads), arm != "disconnected")
    if arm in DIRECT:
        os.close(frames)
        direct(ElectricalPair(nest, spec, None, folder), folder / "read.bin", arm == "whole")
    else:
        with (folder / "history.jsonl").open("x") as history:
            setup = ElectricalPair(nest, spec, history, folder)
            if arm == "rust":
                with os.fdopen(frames, "wb", buffering=0) as out:
                    extension(library).serve(setup, out)
            else:
                # from_fds takes ownership of frames. Do not also wrap it in a file.
                require(arm == "python", "wrong owner")
                reason = ncp.serve(
                    ncp.Owner(CONTRACT, PythonOwner(setup)), ncp.StreamChannel.from_fds(0, frames)
                )
                require(reason == "closed", reason)
    require(nest.biological_time == 100.0, "wrong terminal clock")


def requests(spec, nonce):
    prep = {"opening": nonce, "config": spec}
    first = {"opening": nonce, "model": MODEL, "tick": 0}
    finish = {**first, "tick": TICKS}
    changed = {
        **spec,
        "kernel": {**spec["kernel"], "local_num_threads": 3 - spec["kernel"]["local_num_threads"]},
    }
    yield "step", first, "conflict"
    yield "prepare", {"opening": nonce, "config": changed}, "body_invalid"
    yield "prepare", prep, None
    yield "prepare", prep, "conflict"
    yield "step", {**first, "tick": 1}, "conflict"
    yield "finish", finish, "conflict"
    for tick in range(TICKS):
        yield "step", {**first, "tick": tick}, None
        if tick == 0:
            yield "step", first, "conflict"
    yield "finish", finish, None
    yield "step", first, "conflict"


def serve_case(folder, arm, spec, cmd, env):
    fingerprint = sha256()
    with ExitStack() as stack:
        tap = stack.enter_context(ncp.Tap(folder / "client.ncpt", recorder=arm))
        channel = ncp.spawn(cmd, tap=tap, env=env)
        stack.callback(channel.close)
        client = stack.enter_context(ncp.Client(channel, CONTRACT, timeout=120, retries=0))
        for op, body, decline in requests(spec, client.nonce):
            pending = client.start(op, body)
            try:
                reply = client.finish(pending)
            except ncp.Declined as refusal:
                require(decline is not None and refusal.code == decline, f"unexpected decline: {refusal}")
                continue
            require(decline is None and reply.request == pending.identity, "wrong acceptance")
            if op == "step":
                fingerprint.update(checks.serialize(reply.body, body))
            else:
                require(exact(reply.body) == exact(body), "control receipt")
    require(channel.returncode == 0, f"{arm} failed: {channel.returncode}")
    return {
        "pid": channel.process.pid,
        "session": client.session,
        "opening": client.nonce,
        "payload": fingerprint.hexdigest(),
        "exit": channel.returncode,
    }


def launch(folder, build, setting, lib):
    folder.mkdir()
    env = {**paired.environment(setting[2], build), "OMP_DYNAMIC": "FALSE"}
    for arm in ARMS:
        dest = folder / arm
        dest.mkdir()
        cmd = [
            sys.executable,
            "-IB",
            str(HERE / "study.py"),
            "child",
            arm,
            build,
            *map(str, setting),
            str(dest),
            str(lib),
        ]
        if arm in DIRECT:
            with subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL) as process:
                try:
                    code = process.wait(timeout=120)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise
            require(code == 0, f"{arm}: {code}")
            receipt = {"exit": code, "pid": process.pid, "payload": paired.digest(dest / "read.bin")}
        else:
            signal.alarm(120)
            try:
                receipt = serve_case(dest, arm, config(build, *setting), cmd, env)
            finally:
                signal.alarm(0)
        paired.save(dest / "receipt.json", receipt)


def recorded(folder, receipt, spec, arm):
    path = folder / "client.ncpt"
    report = ncp.verify_transcript(path)
    require(report.ok and report.closed and report.chain_ok and not report.streams, "transcript")
    ((session, state),) = report.sessions.items()
    require(state.complete and state.role == "client", "incomplete session")
    frames = ncp.transcript.read(path).records
    opened, admitted = [ncp.decode(r.frame, ncp.HANDSHAKE_BOUND).message["body"] for r in frames[:2]]
    nonce = admitted["nonce"]
    expected = "ncp-python/2.0.0rc8" if arm == "python" else "ncp-rust/2.0.0-rc.8"
    require(
        opened["contract"] == admitted["contract"] == CONTRACT.identity
        and admitted["implementation"] == expected,
        "wrong owner identity",
    )
    schedule = list(requests(spec, nonce))
    require(len(frames) == 2 * (len(schedule) + 2), "wrong exchange count")
    history, output = [], bytearray()
    for seq, (op, body, decline) in enumerate(schedule, 1):
        tx, rx = frames[seq * 2 : seq * 2 + 2]
        require((tx.kind, rx.kind) == (ncp.transcript.SENT, ncp.transcript.RECEIVED), "bad direction")
        q = ncp.decode(tx.frame, ncp.DEFAULT_BOUND)
        r = ncp.decode(rx.frame, ncp.DEFAULT_BOUND).message
        require(
            q.message["seq"] == seq
            and q.message["op"] == op
            and exact(q.message["body"]) == exact(body)
            and r["request"] == q.identity,
            "bad schedule",
        )
        require(r["outcome"] == ("declined" if decline else "ok") and r["code"] == decline, "bad verdict")
        if decline:
            continue
        if op != "step":
            require(exact(r["body"]) == exact(body), "bad receipt")
            continue
        output.extend(checks.serialize(r["body"], body))
        for shift, phase in enumerate(("start", "return")):
            history.append(
                {
                    "phase": phase,
                    "tick": body["tick"],
                    "time_ms": float(body["tick"] + shift),
                    "model": MODEL,
                    "opening": nonce,
                    "session": session,
                    "seq": seq,
                    "request": q.identity,
                }
            )
    observed = [checks.decode(row) for row in (folder / "history.jsonl").read_text().splitlines()]
    checks.check_history(observed, history, receipt["pid"])
    require(
        exact(receipt)
        == exact(
            {
                "pid": receipt["pid"],
                "session": session,
                "opening": nonce,
                "payload": sha256(output).hexdigest(),
                "exit": 0,
            }
        ),
        "changed client output",
    )
    return bytes(output)


def inspect(blob, whole=False):
    arrays, bounds = checks.compare.unpack(blob, 1 if whole else TICKS)
    for k in (0, 3):
        cells, steps, values = arrays[k : k + 3]
        require(len(cells) > 0 and np.all((cells == 1) | (cells == 2)), "missing device or wrong cell")
        require(np.all((steps > 0) & (steps <= TICKS * 10)) and np.isfinite(values).all(), "grid or value")
    require(whole or 0 in bounds[0], "missing quiet read")
    traces = []
    for cell in (1, 2):
        mask = arrays[3] == cell
        stamps = arrays[4][mask]
        order = np.argsort(stamps)
        require(np.array_equal(stamps[order], np.arange(1, 991)), "incomplete voltage grid")
        traces.append(arrays[5][mask][order])
    return arrays, bounds, traces


def reject(f, *args):
    try:
        f(*args)
    except ValueError:
        return
    raise ValueError("negative control passed unexpectedly")


def controls(data, spec, stepped):
    reject(validate_setup, {**data, "edges": data["edges"][:1]}, spec)
    reject(validate_setup, {**data, "kernel": {**data["kernel"], "local_num_threads": 3}}, spec)
    arrays, bounds, _ = stepped
    ref = checks.compare.normalized(arrays, bounds, True)
    for k in (0, 5):
        bad = [a.copy() for a in arrays]
        if k == 0:
            bad[k][0] = 3 - bad[k][0]
        else:
            bad[k].view("<u8")[0] ^= np.uint64(1)
        reject(checks.compare.require_match, ref, checks.compare.normalized(bad, bounds, True), "mutation")
    bad = [list(b) for b in bounds]
    first = next(i for i, count in enumerate(bad[1]) if count)
    bad[1][first] -= 1
    bad[1][(first + 1) % TICKS] += 1
    reject(checks.compare.require_match, ref, checks.compare.normalized(arrays, bad, True), "reply shift")


def evaluate(folder, build, setting):
    reads, pids, sessions = {}, set(), set()
    for arm in ARMS:
        path = folder / arm
        expected = {"solver.log", "setup.json", "receipt.json"} | (
            {"read.bin"} if arm in DIRECT else {"history.jsonl", "client.ncpt"}
        )
        require({f.name for f in path.iterdir()} == expected, "changed file roster")
        log = (path / "solver.log").read_text(errors="replace")
        require(
            not re.search(r"converg|waveform relaxation|wfr_max_iterations", log, re.IGNORECASE),
            "see solver log",
        )
        spec = config(build, *setting, arm != "disconnected")
        setup = checks.decode((path / "setup.json").read_bytes())
        validate_setup(setup, spec)
        receipt = checks.decode((path / "receipt.json").read_bytes())
        pid = receipt["pid"]
        require(type(pid) is int and pid > 0 and pid not in pids, "wrong process")
        pids.add(pid)
        if arm in DIRECT:
            blob = (path / "read.bin").read_bytes()
            require(
                exact(receipt) == exact({"pid": pid, "exit": 0, "payload": sha256(blob).hexdigest()}),
                "direct input changed",
            )
        else:
            blob = recorded(path, receipt, spec, arm)
            sessions.add(receipt["session"])
        reads[arm] = inspect(blob, arm == "whole")
    require(len(sessions) == 2, "duplicate session")
    require(not ({f.name for f in folder.iterdir()} - set(ARMS) - {"result.json"}), "unexpected entry")
    arrays, bounds, traces = reads["stepped"]
    controls(checks.decode((folder / "stepped/setup.json").read_bytes()), spec, reads["stepped"])
    reference = checks.compare.normalized(arrays, bounds, True)
    checks.compare.require_match(
        checks.compare.normalized(arrays, bounds, False),
        checks.compare.normalized(*reads["whole"][:2], False),
        "whole",
    )
    for arm in OWNERS:
        checks.compare.require_match(reference, checks.compare.normalized(*reads[arm][:2], True), arm)
    effect = np.abs(traces[1] - reads["disconnected"][2][1])
    require(float(effect.max()) > 0, "no response to electrical connection")
    drive, seed, threads = setting
    return {
        "nest": build,
        "drive_pA": drive,
        "seed": seed,
        "threads": threads,
        "spikes": len(arrays[0]),
        "quiet": bounds[0].count(0),
        "voltage": len(arrays[3]),
        "max_change_mV": float(effect.max()),
        "peak_step": int(effect.argmax()) + 1,
        "spike_digest": checks.compare.identity(reference[0]),
        "voltage_digest": checks.compare.identity(reference[1]),
    }


def sources():
    return {**paired.inputs(), **paired.sources([HERE / "PROTOCOL.md", HERE / "study.py"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pilot", "run", "check-pilot", "check"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--lib", type=Path, required=True)
    parser.add_argument("--nest-version", required=True, choices=BUILDS)
    args = parser.parse_args()
    pilot = args.mode.endswith("pilot")
    do_launch = not args.mode.startswith("check")
    root, lib, build = args.out.resolve(), args.lib.resolve(strict=True), args.nest_version
    require(paired.digest(HERE / "PROTOCOL.md") == PLAN, "changed plan")
    require((platform.python_version(), np.__version__) == BUILDS[build], "wrong interpreter")
    require(TICKS == 100 and ncp.IMPLEMENTATION == "ncp-python/2.0.0rc8", "wrong SDK")
    manifest = {
        "sdk": SDK,
        "nest": build,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "plan": settings(pilot),
        "sources": sources(),
        "extension_sha256": paired.digest(lib),
    }
    if do_launch:
        subprocess.run(
            [
                "git",
                "diff",
                "--exit-code",
                SDK,
                "--",
                "python/ncp",
                "rust",
                "benchmarks/nest-campaign/rust-owner",
                "benchmarks/nest-campaign/harness",
                "benchmarks/nest-campaign/step-replay/compare.py",
            ],
            cwd=ROOT,
            check=True,
        )
        root.mkdir()
        signal.signal(signal.SIGALRM, paired.timeout)
        paired.save(root / "plan.json", manifest)
    require(exact(checks.decode((root / "plan.json").read_bytes())) == exact(manifest), "input mismatch")
    for setting in settings(pilot):
        folder = root / f"{setting[0]}-{setting[2]}"
        try:
            if do_launch:
                launch(folder, build, setting, lib)
            row = evaluate(folder, build, setting)
            if do_launch:
                paired.save(folder / "result.json", row)
            require(
                exact(checks.decode((folder / "result.json").read_bytes())) == exact(row), "changed result"
            )
            print(exact(row), flush=True)
        except Exception:
            if do_launch:
                paired.save(root / "failure.json", {"setting": setting, "reason": traceback.format_exc()})
            raise
    require(
        {f.name for f in root.iterdir()} == {"plan.json"} | {f"{d}-{t}" for d, _, t in settings(pilot)},
        "trial roster",
    )
    require(
        sources() == manifest["sources"] and paired.digest(lib) == manifest["extension_sha256"],
        "source drift",
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        child(*sys.argv[2:])
    else:
        main()
