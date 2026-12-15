#!/usr/bin/env python3
"""Run the NCP 2 Zenoh binding benchmark (see PROTOCOL.md). Resumable.

Usage:
  run.py RESULTS_DIR --python PYTHON [--smoke]

Compares NCP 2 over the Zenoh binding (`sepahead-ncp-zenoh` / `ncp_zenoh`) against
raw Zenoh query/reply (plain and +SHA-256) and NCP 2 over TCP (byte-stream binding),
in Rust, in Python, and across languages (Python<->Rust), over loopback TCP in peer mode.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import random
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
import conditions  # noqa: E402

PROTOCOL = "PROTOCOL.md"
SEED = 20261214
BLOCKS = 3
SPIKES = (0, 127, 1788, 87381)
CALLS = {0: (3000, 300), 127: (3000, 300), 1788: (3000, 300), 87381: (300, 30)}
SMOKE_CALLS = (100, 10)


def now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def out(command: list[str], **kwargs) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, **kwargs).stdout.strip()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def cargo_build(manifest: Path, target: Path, examples: bool = False, locked: bool = True) -> None:
    cmd = ["cargo", "build", "--release", "--quiet", "--manifest-path", str(manifest)]
    if locked:
        cmd.append("--locked")
    if examples:
        cmd.append("--examples")
    subprocess.run(cmd, check=True, env=dict(os.environ, CARGO_TARGET_DIR=str(target)))


def build(work: Path) -> dict[str, Path]:
    cargo_build(ROOT / "rust" / "Cargo.toml", work / "ncp2-target", examples=True, locked=True)
    cargo_build(
        HERE / "harness" / "rust" / "Cargo.toml",
        work / "zenoh-target",
        examples=False,
        locked=(HERE / "harness" / "rust" / "Cargo.lock").exists(),
    )
    cargo_build(
        ROOT / "benchmarks" / "nest-campaign" / "harness" / "ncp2-rust7" / "Cargo.toml",
        work / "probe-target",
        examples=False,
        locked=True,
    )
    examples = work / "ncp2-target" / "release" / "examples"
    return {
        "bench_client": examples / "bench_client",
        "echo_owner": examples / "echo_owner",
        "zenoh_rust": work / "zenoh-target" / "release" / "ncp-zenoh-bench",
        "clock_probe": work / "probe-target" / "release" / "clock-probe",
    }


def configurations(python: str, binaries: dict[str, Path]) -> dict[str, dict]:
    py = [python, "-s"]
    zrs = str(binaries["zenoh_rust"])
    zpy = str(HERE / "harness" / "python" / "zenoh_ncp2.py")
    raw_zpy = str(ROOT / "benchmarks" / "comparison" / "harness" / "python" / "zenoh_echo.py")
    ncp2_py_client = str(ROOT / "benchmarks" / "comparison" / "harness" / "python" / "ncp2_client7.py")
    ncp2_py_owner = str(ROOT / "python" / "tests" / "echo_owner.py")
    rust_client = str(binaries["bench_client"])
    rust_owner = str(binaries["echo_owner"])

    configs: dict[str, dict] = {}

    def add(
        name: str,
        spikes: int,
        client: list[str],
        server: list[str] | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        configs[f"{name}-n{spikes}"] = {
            "arm": name,
            "spikes": spikes,
            "client": client,
            "server": server,
            "env": env or {},
        }

    for n in SPIKES:
        args = ["{calls}", "{warmup}", str(n)]
        # Rust Zenoh arms
        add("ncp2-zenoh-rust-rust", n, [zrs, "ncp2-client"] + args + ["bench", "{endpoint}"], [zrs, "ncp2-server", "bench", "{endpoint}"])
        add("raw-zenoh-rust", n, [zrs, "raw-client"] + args + ["{endpoint}"], [zrs, "raw-server", "{endpoint}"])
        add("raw-zenoh-rust-sha256", n, [zrs, "raw-client"] + args + ["{endpoint}"], [zrs, "raw-server", "{endpoint}"], {"BENCH_SHA256": "1"})
        add("ncp2-tcp-rust-rust", n, [rust_client] + args + ["--connect", "{address}"], [rust_owner, "tcp"])
        # Python Zenoh arms
        add("ncp2-zenoh-python-python", n, py + [zpy, "client"] + args + ["bench", "{endpoint}"], py + [zpy, "server", "bench", "{endpoint}"])
        add("raw-zenoh-python", n, py + [raw_zpy, "client"] + args)
        add("raw-zenoh-python-sha256", n, py + [raw_zpy, "client"] + args, env={"BENCH_SHA256": "1"})
        add("ncp2-tcp-python-python", n, py + [ncp2_py_client] + args + ["--connect", "{address}"], py + [ncp2_py_owner, "tcp"])
        # Cross-language Zenoh arms
        add("ncp2-zenoh-python-rust", n, py + [zpy, "client"] + args + ["bench", "{endpoint}"], [zrs, "ncp2-server", "bench", "{endpoint}"])
        add("ncp2-zenoh-rust-python", n, [zrs, "ncp2-client"] + args + ["bench", "{endpoint}"], py + [zpy, "server", "bench", "{endpoint}"])
    return configs


def run_one(cfg: dict, calls: int, warmup: int, base_env: dict[str, str]) -> tuple[int, str, str]:
    env = dict(base_env, **cfg["env"])
    endpoint = f"tcp/127.0.0.1:{free_port()}"
    server_proc = None
    address = endpoint
    try:
        if cfg["server"] is not None:
            scmd = [part.format(endpoint=endpoint) for part in cfg["server"]]
            server_proc = subprocess.Popen(
                scmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env
            )
            line = server_proc.stdout.readline().strip()
            parts = line.split(maxsplit=1)
            if len(parts) != 2 or parts[0] != "ready":
                stderr = server_proc.stderr.read() if server_proc.stderr else ""
                return 1, "", f"server failed to start: {line!r} {stderr[-500:]}"
            address = parts[1].strip()
        ccmd = [part.format(calls=calls, warmup=warmup, endpoint=endpoint, address=address) for part in cfg["client"]]
        res = subprocess.run(ccmd, capture_output=True, text=True, env=env, timeout=300)
        return res.returncode, res.stdout, res.stderr
    finally:
        if server_proc is not None:
            if server_proc.stdin:
                try:
                    server_proc.stdin.close()
                except OSError:
                    pass
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
                    server_proc.wait()
            if server_proc.stdout:
                server_proc.stdout.close()
            if server_proc.stderr:
                server_proc.stderr.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    args.results.mkdir(parents=True, exist_ok=True)
    work = args.results / ".work"
    binaries = build(work)
    configs = configurations(args.python, binaries)

    schedule_path = args.results / "schedule.json"
    if not schedule_path.exists():
        rng = random.Random(SEED)
        order = []
        blocks = 1 if args.smoke else BLOCKS
        for block in range(blocks):
            names = sorted(configs)
            rng.shuffle(names)
            order.extend({"block": block, "config": name} for name in names)
        schedule_path.write_text(
            json.dumps(
                {
                    "protocol": PROTOCOL,
                    "protocol_sha256": hashlib.sha256((HERE / PROTOCOL).read_bytes()).hexdigest(),
                    "seed": SEED,
                    "smoke": args.smoke,
                    "blocks": blocks,
                    "commit": out(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
                    "worktree_clean": out(["git", "-C", str(ROOT), "status", "--porcelain"]) == "",
                    "python": out([args.python, "-c", "import sys; print(sys.version.split()[0])"]),
                    "rustc": out(["rustc", "--version"]),
                    "platform": platform.platform(),
                    "power": out(["pmset", "-g", "batt"]).splitlines()[0],
                    "created_utc": now(),
                    "order": order,
                },
                indent=1,
            )
            + "\n"
        )

    schedule = json.loads(schedule_path.read_text())
    runs_path = args.results / "runs.jsonl"
    done: set[tuple[int, str]] = set()
    if runs_path.exists():
        for line in runs_path.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("returncode") == 0 and not row.get("disturbed"):
                done.add((row["block"], row["config"]))

    base_env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(
            [
                str(ROOT / "bindings" / "zenoh" / "python"),
                str(ROOT / "python"),
                str(ROOT / "python" / "tests"),
                str(ROOT / "benchmarks" / "comparison" / "harness" / "python"),
            ]
        ),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUNBUFFERED="1",
    )

    total = len(schedule["order"])
    probe = binaries["clock_probe"]
    for idx, entry in enumerate(schedule["order"], 1):
        key = (entry["block"], entry["config"])
        if key in done:
            continue
        cfg = configs[entry["config"]]
        calls, warmup = SMOKE_CALLS if args.smoke else CALLS[cfg["spikes"]]
        for attempt in range(1, 4):
            before, waited_s = conditions.wait(probe, require_ac=False) if not args.smoke else (None, 0.0)
            c0 = conditions.clocks()
            started = now()
            rc, stdout, stderr = run_one(cfg, calls, warmup, base_env)
            c1 = conditions.clocks()
            after = conditions.read(probe) if not args.smoke else None
            disturbed, slept_s = (
                conditions.disturbed(c0, c1, after, require_ac=False) if after is not None else (False, 0.0)
            )
            row = {
                "block": entry["block"],
                "config": entry["config"],
                "arm": cfg["arm"],
                "spikes": cfg["spikes"],
                "attempt": attempt,
                "started_utc": started,
                "finished_utc": now(),
                "returncode": rc,
                "disturbed": disturbed,
                "waited_s": round(waited_s, 2),
                "slept_s": round(slept_s, 3),
                "conditions_before": before,
                "conditions_after": after,
            }
            if rc == 0:
                row.update(json.loads(stdout.strip().splitlines()[-1]))
            else:
                row["stderr"] = stderr[-1500:]
            with open(runs_path, "a", encoding="utf-8") as fp:
                fp.write(json.dumps(row) + "\n")
                fp.flush()
                os.fsync(fp.fileno())
            status = f"{row.get('median_us', -1):.2f} us" if rc == 0 else f"FAIL rc={rc}"
            flag = " [disturbed]" if disturbed else ""
            print(f"[{idx}/{total}] b{entry['block']} {entry['config']} (try {attempt}): {status}{flag}", flush=True)
            if rc == 0 and not disturbed:
                break


if __name__ == "__main__":
    main()
